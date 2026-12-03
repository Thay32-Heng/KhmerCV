"""Accounts, sessions and role checks.

Two modes:

``local`` (default)
    Email + password accounts stored in the app database. Passwords are hashed
    with scrypt; sessions are signed, expiring tokens. The first administrator is
    created from ``KHMERCV_ADMIN_EMAIL`` / ``KHMERCV_ADMIN_PASSWORD`` on start.

``supabase``
    Server-side support only: the API verifies an HS256 Supabase access token and
    mirrors the user locally. The React client does not ship a Supabase sign-in
    screen yet, so keep ``local`` until that half is built.

Set ``KHMERCV_AUTH_MODE=off`` only for throwaway local experiments.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Annotated, Optional

from fastapi import Depends, Request
from fastapi.responses import JSONResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import settings
from .db import SessionLocal, get_session
from .errors import ApiError
from .models import User
from .util import new_id, utcnow_iso

TOKEN_TTL_SECONDS = 7 * 24 * 60 * 60
_SCRYPT_N = 2**14
_SCRYPT_R = 8
_SCRYPT_P = 1


@dataclass(frozen=True)
class Principal:
    id: str
    email: str
    name: str
    role: str

    @property
    def is_admin(self) -> bool:
        return self.role == "admin"


_principal: ContextVar[Optional[Principal]] = ContextVar("khmercv_principal", default=None)


def current_principal() -> Optional[Principal]:
    return _principal.get()


def principal_dependency() -> Principal:
    principal = _principal.get()
    if principal is None:
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    return principal


CurrentUser = Annotated[Principal, Depends(principal_dependency)]


def require_admin(user: CurrentUser) -> Principal:
    if not user.is_admin:
        raise ApiError(403, "admin_only", "Only an administrator can do that.")
    return user


AdminUser = Annotated[Principal, Depends(require_admin)]


# --------------------------------------------------------------- passwords


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P, dklen=32
    )
    return "scrypt${}${}${}${}${}".format(
        _SCRYPT_N,
        _SCRYPT_R,
        _SCRYPT_P,
        base64.urlsafe_b64encode(salt).decode("ascii").rstrip("="),
        base64.urlsafe_b64encode(digest).decode("ascii").rstrip("="),
    )


def verify_password(password: str, encoded: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, digest_b64 = encoded.split("$", 5)
        if scheme != "scrypt":
            return False
        salt = base64.urlsafe_b64decode(salt_b64 + "=" * (-len(salt_b64) % 4))
        expected = base64.urlsafe_b64decode(digest_b64 + "=" * (-len(digest_b64) % 4))
        actual = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n),
            r=int(r),
            p=int(p),
            dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


# ------------------------------------------------------------------ tokens


def _b64encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def _b64decode(value: str) -> bytes:
    return base64.urlsafe_b64decode(value + "=" * (-len(value) % 4))


def _signing_key() -> bytes:
    if settings.secret_key:
        return settings.secret_key.encode("utf-8")
    if settings.uses_postgres:
        raise RuntimeError(
            "KHMERCV_SECRET_KEY must be set for a hosted deployment. "
            "Generate one with: python -c \"import secrets;print(secrets.token_urlsafe(48))\""
        )
    # Local-only databases may run without an explicit secret; the value is
    # derived from the database path so tokens do not leak across installs.
    return hashlib.sha256(f"khmercv-local:{settings.db_path}".encode("utf-8")).digest()


def issue_token(user: User) -> str:
    payload = {
        "sub": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "tv": user.token_version,
        "exp": int(time.time()) + TOKEN_TTL_SECONDS,
    }
    body = _b64encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signature = hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest()
    return f"{body}.{_b64encode(signature)}"


def read_token(token: str) -> Optional[dict]:
    try:
        body, signature = token.split(".", 1)
        expected = hmac.new(_signing_key(), body.encode("ascii"), hashlib.sha256).digest()
        if not hmac.compare_digest(_b64decode(signature), expected):
            return None
        payload = json.loads(_b64decode(body))
    except (ValueError, TypeError, json.JSONDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    if not payload.get("sub"):
        return None
    return payload


def _decode_supabase_token(token: str) -> Optional[dict]:
    """Verify a Supabase HS256 access token. Asymmetric projects use local mode."""
    secret = settings.supabase_jwt_secret
    if not secret:
        return None
    try:
        header_b64, payload_b64, signature_b64 = token.split(".")
        header = json.loads(_b64decode(header_b64))
        if header.get("alg") != "HS256":
            return None
        expected = hmac.new(
            secret.encode("utf-8"),
            f"{header_b64}.{payload_b64}".encode("ascii"),
            hashlib.sha256,
        ).digest()
        if not hmac.compare_digest(_b64decode(signature_b64), expected):
            return None
        payload = json.loads(_b64decode(payload_b64))
    except (ValueError, TypeError, json.JSONDecodeError):
        return None
    if int(payload.get("exp", 0)) < int(time.time()):
        return None
    if not payload.get("sub"):
        return None
    return payload


def bearer_token(request: Request) -> Optional[str]:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


# --------------------------------------------------------------- principals


def _principal_from_local_token(session: Session, token: str) -> Optional[Principal]:
    payload = read_token(token)
    if payload is None:
        return None
    user = session.get(User, payload["sub"])
    if user is None or not user.is_active:
        return None
    # A password reset bumps token_version, which revokes older sessions.
    if int(payload.get("tv", 0)) != int(user.token_version or 0):
        return None
    return Principal(id=user.id, email=user.email, name=user.name, role=user.role)


def _principal_from_supabase(session: Session, token: str) -> Optional[Principal]:
    payload = _decode_supabase_token(token)
    if payload is None:
        return None
    subject = str(payload["sub"])
    email = str(payload.get("email") or "").strip().lower()
    metadata = payload.get("app_metadata") or {}
    role = "admin" if metadata.get("role") == "admin" or payload.get("role") == "admin" else "user"
    user = session.get(User, subject)
    if user is None:
        user = User(
            id=subject,
            email=email or f"{subject}@supabase.local",
            name=str((payload.get("user_metadata") or {}).get("name") or email or "Volunteer"),
            role=role,
            password_hash="",
            is_active=True,
            created_at=utcnow_iso(),
            created_by=None,
            last_login_at=utcnow_iso(),
        )
        session.add(user)
        session.commit()
    elif user.role != role:
        user.role = role
        session.commit()
    if not user.is_active:
        return None
    return Principal(id=user.id, email=user.email, name=user.name, role=user.role)


def resolve_principal(request: Request, session: Session) -> Optional[Principal]:
    if not settings.auth_enabled:
        return None
    token = bearer_token(request)
    if not token:
        return None
    if settings.supabase_mode:
        return _principal_from_supabase(session, token)
    return _principal_from_local_token(session, token)


# ---------------------------------------------------------------- bootstrap


def seed_admin(session: Session) -> Optional[User]:
    """Create the first administrator, and adopt records created before accounts."""
    existing = session.scalar(
        select(User).where(User.role == "admin").order_by(User.created_at).limit(1)
    )
    if existing is None:
        email = settings.admin_email
        password = settings.admin_password
        if not password:
            if settings.uses_postgres:
                raise RuntimeError(
                    "Set KHMERCV_ADMIN_EMAIL and KHMERCV_ADMIN_PASSWORD before the first "
                    "hosted start so the administrator account can be created."
                )
            password = "local-admin"
        user = User(
            id=new_id(),
            email=email,
            name=settings.admin_name or "Administrator",
            role="admin",
            password_hash=hash_password(password),
            is_active=True,
            created_at=utcnow_iso(),
            created_by=None,
            last_login_at=None,
        )
        session.add(user)
        session.commit()
        existing = user
    elif settings.admin_reset:
        if not settings.admin_password:
            raise RuntimeError(
                "KHMERCV_ADMIN_RESET=1 also needs KHMERCV_ADMIN_PASSWORD set to the new password."
            )
        # Documented recovery path: set KHMERCV_ADMIN_RESET=1, redeploy, then
        # remove it. It runs on every cold start while it is set.
        existing.password_hash = hash_password(settings.admin_password)
        existing.token_version = int(existing.token_version or 0) + 1
        session.commit()
    elif not existing.password_hash and settings.admin_password:
        # A Supabase-provisioned row cannot sign in locally; the operator's env
        # password repairs it on the next start.
        existing.password_hash = hash_password(settings.admin_password)
        existing.token_version = int(existing.token_version or 0) + 1
        session.commit()
    return existing


def adopt_orphan_rows(session: Session, admin: User) -> None:
    """Attach pre-account CVs and listings to the administrator.

    Rows released by a deleted account are skipped: deletion keeps the volunteer's
    work, and adopting it would quietly make it the administrator's own record on
    the next cold start.
    """
    from .models import CV, JobListing

    for cv in session.scalars(
        select(CV).where(CV.owner_id.is_(None), CV.released_at.is_(None))
    ):
        cv.owner_id = admin.id
    for listing in session.scalars(
        select(JobListing).where(
            JobListing.owner_id.is_(None),
            JobListing.is_demo.is_(False),
            JobListing.released_at.is_(None),
        )
    ):
        listing.owner_id = admin.id
    session.commit()


def create_user(
    session: Session,
    *,
    email: str,
    name: str,
    role: str,
    password: str,
    created_by: Optional[str],
) -> User:
    normalised = email.strip().lower()
    if "@" not in normalised or len(normalised) > 320:
        raise ApiError(422, "invalid_email", "Enter a valid email address.")
    if role not in {"admin", "user"}:
        raise ApiError(422, "invalid_role", "Role must be admin or user.")
    if len(password) < 8:
        raise ApiError(422, "weak_password", "Use a password with at least 8 characters.")
    if session.scalar(select(User).where(User.email == normalised)):
        raise ApiError(409, "email_taken", "That email already has an account.")
    user = User(
        id=new_id(),
        email=normalised,
        name=(name or normalised.split("@")[0]).strip(),
        role=role,
        password_hash=hash_password(password),
        is_active=True,
        created_at=utcnow_iso(),
        created_by=created_by,
        last_login_at=None,
    )
    session.add(user)
    session.commit()
    return user


def reset_password(session: Session, user: User, password: str) -> None:
    if len(password) < 8:
        raise ApiError(422, "weak_password", "Use a password with at least 8 characters.")
    user.password_hash = hash_password(password)
    user.token_version = int(user.token_version or 0) + 1
    session.commit()


# ----------------------------------------------------------------- middleware

PUBLIC_PATHS = {
    "/",
    "/api/health",
    "/api/auth/login",
    "/api/auth/config",
    # Canva redirects the browser here; the unguessable state proves the account.
    "/api/canva/callback",
}


def _is_public_request(request) -> bool:
    """Config-only AI health is public; a live provider call requires a session."""
    normalised = request.url.path.rstrip("/") or "/"
    if normalised in PUBLIC_PATHS:
        return True
    return normalised == "/api/ai/status" and request.query_params.get("probe") != "1"


class AuthMiddleware:
    """Resolve the caller once per request and reject unauthenticated API calls.

    Registered inside CORS so preflight requests are answered before this runs.
    """

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        from starlette.requests import Request

        request = Request(scope)
        path = request.url.path
        session = SessionLocal()
        try:
            principal = resolve_principal(request, session)
        finally:
            session.close()

        token = _principal.set(principal)
        try:
            normalised = path.rstrip("/") or "/"
            protected = (
                settings.auth_enabled
                and path.startswith("/api")
                and not _is_public_request(request)
            )
            if protected and principal is None:
                response = JSONResponse(
                    status_code=401,
                    content={
                        "error": {
                            "code": "not_signed_in",
                            "message": "Sign in to continue.",
                            "details": None,
                        }
                    },
                )
                await response(scope, receive, send)
                return
            await self.app(scope, receive, send)
        finally:
            _principal.reset(token)
