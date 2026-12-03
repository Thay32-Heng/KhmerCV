"""Sign-in, session and account-administration routes."""

from __future__ import annotations

from collections.abc import Sequence

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from ..auth import (
    AdminUser,
    CurrentUser,
    create_user,
    issue_token,
    read_token,
    reset_password,
    verify_password,
)
from ..config import settings
from ..db import get_session
from ..errors import ApiError
from ..models import CV, CVImportChunk, CVImportUpload, JobListing, User
from ..util import utcnow_iso

router = APIRouter(prefix="/api", tags=["auth"])


class LoginPayload(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    password: str = Field(min_length=1, max_length=200)


class UserPayload(BaseModel):
    email: str = Field(min_length=3, max_length=320)
    name: str = Field(default="", max_length=120)
    role: str = Field(default="user", pattern="^(admin|user)$")
    password: str = Field(min_length=8, max_length=200)


class PasswordPayload(BaseModel):
    password: str = Field(min_length=8, max_length=200)


class ActivePayload(BaseModel):
    is_active: bool


class RolePayload(BaseModel):
    role: str = Field(pattern="^(admin|user)$")


def _other_active_admins(session: Session, user: User) -> Sequence[User]:
    """The other administrators, with the whole admin set locked for this
    transaction.

    The lock must cover **every** active admin row, including the caller's own,
    and be taken in one fixed order. Locking only the *other* rows let two
    admins demote each other while holding disjoint locks — both saw a survivor,
    both committed, and the deployment was left with nobody who could
    administer it. Including the row being changed also turns a demote/demote
    pair into a queue instead of a Postgres deadlock.

    SQLite ignores ``FOR UPDATE`` and has no concurrent writers to guard against.
    """
    everyone = session.scalars(
        select(User)
        .where(User.role == "admin", User.is_active.is_(True))
        .order_by(User.id)
        .with_for_update()
    ).all()
    return [item for item in everyone if item.id != user.id]


def _user_out(user: User) -> dict:
    return {
        "id": user.id,
        "email": user.email,
        "name": user.name,
        "role": user.role,
        "is_active": user.is_active,
        "created_at": user.created_at,
        "last_login_at": user.last_login_at,
    }


def _bearer(request: Request) -> str:
    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    return value.strip()


@router.get("/auth/config")
def auth_config() -> dict:
    """Public: tells the client which sign-in screen to show."""
    return {
        "mode": settings.auth_mode,
        "enabled": settings.auth_enabled,
        "supabase_url": settings.supabase_url if settings.supabase_mode else "",
    }


@router.post("/auth/login")
def login(payload: LoginPayload, session: Session = Depends(get_session)) -> dict:
    if settings.supabase_mode:
        raise ApiError(
            400,
            "supabase_signin",
            "This deployment signs in through Supabase in the browser.",
        )
    email = payload.email.strip().lower()
    user = session.scalar(select(User).where(User.email == email))
    if user is None or not user.password_hash or not verify_password(payload.password, user.password_hash):
        # Same message for unknown email and wrong password.
        raise ApiError(401, "invalid_credentials", "That email and password do not match.")
    if not user.is_active:
        raise ApiError(403, "account_disabled", "This account has been disabled by an administrator.")
    user.last_login_at = utcnow_iso()
    session.commit()
    session.refresh(user)
    return {"token": issue_token(user), "user": _user_out(user)}


@router.get("/auth/me")
def me(user: CurrentUser) -> dict:
    return {
        "user": {
            "id": user.id,
            "email": user.email,
            "name": user.name,
            "role": user.role,
        }
    }


@router.post("/auth/logout")
def logout() -> dict:
    # Tokens are stateless; the client discards its copy.
    return {"ok": True}


@router.get("/users")
def list_users(admin: AdminUser, session: Session = Depends(get_session)) -> dict:
    users = session.scalars(select(User).order_by(User.created_at.desc())).all()
    return {"users": [_user_out(user) for user in users], "current_user_id": admin.id}


@router.post("/users")
def add_user(payload: UserPayload, admin: AdminUser, session: Session = Depends(get_session)) -> dict:
    user = create_user(
        session,
        email=payload.email,
        name=payload.name,
        role=payload.role,
        password=payload.password,
        created_by=admin.id,
    )
    return {"user": _user_out(user)}


@router.post("/users/{user_id}/password")
def set_password(
    user_id: str,
    payload: PasswordPayload,
    admin: AdminUser,
    session: Session = Depends(get_session),
) -> dict:
    user = session.get(User, user_id)
    if user is None:
        raise ApiError(404, "user_not_found", "That account does not exist.")
    reset_password(session, user, payload.password)
    if user.id == admin.id:
        # The reset just revoked the caller's own token; hand them a new one.
        session.refresh(user)
        return {"ok": True, "token": issue_token(user)}
    return {"ok": True}


@router.post("/users/{user_id}/active")
def set_active(
    user_id: str,
    payload: ActivePayload,
    admin: AdminUser,
    session: Session = Depends(get_session),
) -> dict:
    user = session.get(User, user_id)
    if user is None:
        raise ApiError(404, "user_not_found", "That account does not exist.")
    if user.id == admin.id and not payload.is_active:
        raise ApiError(409, "cannot_disable_self", "You cannot disable your own account.")
    if not payload.is_active and user.role == "admin":
        if not _other_active_admins(session, user):
            raise ApiError(
                409,
                "last_admin",
                "This is the only active administrator. Promote another account first.",
            )
    user.is_active = payload.is_active
    if not payload.is_active:
        user.token_version = int(user.token_version or 0) + 1
    session.commit()
    return {"user": _user_out(user)}


@router.post("/users/{user_id}/role")
def set_role(
    user_id: str,
    payload: RolePayload,
    admin: AdminUser,
    session: Session = Depends(get_session),
) -> dict:
    """Promote or demote an account.

    The role is read from the user row on every request, so the change applies
    to that account's next request without forcing it to sign in again.
    """
    user = session.get(User, user_id)
    if user is None:
        raise ApiError(404, "user_not_found", "That account does not exist.")
    if user.role == payload.role:
        return {"user": _user_out(user)}
    if user.role == "admin" and payload.role != "admin" and user.is_active:
        if not _other_active_admins(session, user):
            raise ApiError(
                409,
                "last_admin",
                "This is the only administrator. Promote another account first.",
            )
    user.role = payload.role
    session.commit()
    return {"user": _user_out(user)}


@router.delete("/users/{user_id}")
def delete_user(
    user_id: str,
    admin: AdminUser,
    session: Session = Depends(get_session),
) -> dict:
    """Remove a sign-in, keeping the records it created.

    The CVs are the volunteer's work, not the login's, so they stay: they are
    released (``owner_id`` NULL) and remain visible to administrators. Only the
    password, the Canva connection and any unfinished uploads go away.
    """
    user = session.get(User, user_id)
    if user is None:
        raise ApiError(404, "user_not_found", "That account does not exist.")
    if user.id == admin.id:
        raise ApiError(409, "cannot_delete_self", "You cannot delete your own account.")
    if user.role == "admin" and user.is_active and not _other_active_admins(session, user):
        raise ApiError(
            409,
            "last_admin",
            "This is the only administrator. Promote another account first.",
        )

    for model in (CV, JobListing):
        # Marked, not just unowned: ``adopt_orphan_rows`` runs on every boot and
        # would otherwise hand these to the administrator within minutes.
        session.execute(
            update(model)
            .where(model.owner_id == user.id)
            .values(owner_id=None, released_at=utcnow_iso())
        )
    # A half-finished import is not a record: its chunks would sit in the
    # database for ever with no owner able to assemble or cancel them.
    stale_uploads = session.scalars(
        select(CVImportUpload.id).where(CVImportUpload.owner_id == user.id)
    ).all()
    if stale_uploads:
        session.execute(delete(CVImportChunk).where(CVImportChunk.upload_id.in_(stale_uploads)))
        session.execute(delete(CVImportUpload).where(CVImportUpload.id.in_(stale_uploads)))
    session.delete(user)
    session.commit()
    return {"ok": True}


@router.get("/auth/verify")
def verify(request: Request, session: Session = Depends(get_session)) -> dict:
    """Cheap check used by the client on load (honours token revocation)."""
    payload = read_token(_bearer(request))
    if payload is None:
        raise ApiError(401, "invalid_token", "That session has expired. Sign in again.")
    user = session.get(User, payload["sub"])
    if user is None or not user.is_active or int(user.token_version or 0) != int(payload.get("tv", 0)):
        raise ApiError(401, "invalid_token", "That session has expired. Sign in again.")
    return {"user_id": user.id, "role": user.role}
