"""Canva Connect routes.

``/api/canva/callback`` is deliberately public: it is a browser redirect from
Canva, so it carries no Authorization header. The unguessable ``state`` value
ties the redirect to the account that started the connection.
"""

from __future__ import annotations

import html
import secrets
import time

from fastapi import APIRouter, Depends
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session

from ..auth import current_principal
from ..canva import (
    authorize_url,
    check_credentials,
    configured,
    exchange_code,
    import_pptx,
    masked_client_id,
    message_for,
    new_pkce_pair,
    refresh_token,
)
from ..config import settings
from ..db import get_session
from ..errors import ApiError
from ..models import CanvaAuth, CanvaPending, FileAsset
from ..pptx_view import build_cv_pptx, pptx_filename
from ..service import certificate_assets
from ..storage import UploadRejected, read_asset_bytes
from ..util import utcnow_iso
from .common import cv_out, get_cv_or_404

router = APIRouter(prefix="/api/canva", tags=["canva"])


def _account_key() -> str:
    principal = current_principal() if settings.auth_enabled else None
    return principal.id if principal else "local"


def _shared_row(session: Session) -> CanvaAuth | None:
    """The deployment-wide connection, if one has been made."""
    return session.query(CanvaAuth).filter(CanvaAuth.is_shared.is_(True)).first()


def _token_row(session: Session) -> CanvaAuth | None:
    """The token this request may use: the shared one first, then its own."""
    shared = _shared_row(session)
    if shared is not None:
        return shared
    return session.get(CanvaAuth, _account_key())


def _page(title: str, body: str, *, ok: bool, status_code: int = 400) -> HTMLResponse:
    """Landing page for the Canva redirect.

    Canva opens this in a tab the app did not navigate, so a bare ``<p>`` left
    the volunteer with no way back and no hint that the first tab was still
    waiting. Every outcome now offers the app and a close button.
    """
    accent = "#14344f" if ok else "#b42318"
    auto_close = (
        "<script>window.setTimeout(function(){try{window.close()}catch(e){}},2500);</script>"
        if ok
        else ""
    )
    return HTMLResponse(
        f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title>
<style>
  body {{ margin:0; min-height:100vh; display:grid; place-items:center; background:#f3f6fa;
    color:#1c2b3a; font:16px/1.55 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif; }}
  main {{ width:min(460px,calc(100vw - 32px)); background:#fff; border:1px solid #dce5ef;
    border-radius:16px; padding:28px; box-shadow:0 12px 32px rgba(20,52,79,.08); }}
  h1 {{ margin:0 0 10px; font-size:20px; color:{accent}; }}
  p {{ margin:0 0 18px; color:#44586c; }}
  .actions {{ display:flex; flex-wrap:wrap; gap:10px; }}
  a {{ text-decoration:none; border-radius:10px; padding:10px 16px; font-size:14px;
    font-weight:600; }}
  .primary {{ background:{accent}; color:#fff; }}
  .secondary {{ border:1px solid #cbd8e5; color:#1c2b3a; }}
</style></head>
<body><main>
  <h1>{html.escape(title)}</h1>
  <p>{html.escape(body)}</p>
  <div class="actions">
    <a class="primary" href="{html.escape(settings.app_url)}">Back to KhmerCV</a>
    <a class="secondary" href="#" onclick="window.close();return false;">Close this window</a>
  </div>
</main>{auto_close}</body></html>""",
        status_code=status_code,
    )


@router.get("/status")
def canva_status(session: Session = Depends(get_session)) -> dict:
    row = _token_row(session)
    return {
        "configured": configured(),
        "connected": bool(row and row.access_token),
        "message": "" if configured() else message_for("not_configured"),
        "client_id": masked_client_id(),
        "redirect_uri": settings.canva_redirect_uri,
        "shared": settings.canva_shared_account,
    }


@router.get("/check")
def canva_check() -> dict:
    """True credential test: a throwaway refresh attempt, never a real token."""
    return check_credentials()


@router.get("/connect")
def canva_connect(session: Session = Depends(get_session)) -> dict:
    if not configured():
        raise ApiError(503, "not_configured", message_for("not_configured"))
    # No role gate in shared mode: the Canva app decides who may authorise it, and
    # while it is a draft that is only the owner. Gating on our own role blocked
    # that owner whenever their account was not an admin.
    state = secrets.token_urlsafe(24)
    verifier, challenge = new_pkce_pair()
    session.add(
        CanvaPending(
            state=state,
            user_id=_account_key(),
            verifier=verifier,
            created_at=utcnow_iso(),
        )
    )
    session.commit()
    return {"url": authorize_url(state, challenge)}


@router.get("/callback", response_class=HTMLResponse, include_in_schema=False)
def canva_callback(
    code: str = "",
    state: str = "",
    error: str = "",
    session: Session = Depends(get_session),
) -> HTMLResponse:
    pending = session.get(CanvaPending, state) if state else None
    if pending is None:
        return _page(
            "That Canva link has expired",
            "That Canva sign-in link is unknown or expired. Start again from the export dialog.",
            ok=False,
        )
    if error or not code:
        session.delete(pending)
        session.commit()
        return _page(
            "Canva sign-in cancelled",
            "Canva sign-in was cancelled. Nothing changed.",
            ok=False,
        )

    payload, code_error = exchange_code(code, pending.verifier)
    session.delete(pending)
    if payload is None:
        session.commit()
        return _page("Canva did not connect", message_for(code_error), ok=False)

    now = utcnow_iso()
    row = session.get(CanvaAuth, pending.user_id)
    if row is None:
        row = CanvaAuth(user_id=pending.user_id, created_at=now, updated_at=now)
    row.access_token = str(payload.get("access_token", ""))
    row.refresh_token = str(payload.get("refresh_token", ""))
    row.expires_at = int(time.time()) + int(payload.get("expires_in") or 3600)
    # In shared mode this connection serves every account in the deployment.
    row.is_shared = bool(settings.canva_shared_account)
    row.updated_at = now
    session.add(row)
    session.commit()
    return _page(
        "Canva connected",
        "You can close this window and press Edit in Canva again — the design is created in "
        "your Canva account.",
        ok=True,
        status_code=200,
    )


@router.post("/import/{cv_id}")
def canva_import(cv_id: str, session: Session = Depends(get_session)) -> dict:
    if not configured():
        raise ApiError(503, "not_configured", message_for("not_configured"))
    row = _token_row(session)
    if row is None or not row.access_token:
        if settings.canva_shared_account:
            raise ApiError(
                409,
                "shared_not_connected",
                "This deployment uses one shared Canva account and nobody has connected it yet. "
                "Open Settings → Canva connection → Connect Canva once (with the Canva account "
                "that owns the app), then press Edit in Canva again. Until then, download the "
                "Editable PowerPoint and upload it at canva.com.",
            )
        raise ApiError(409, "not_connected", message_for("not_connected"))

    # Refresh a minute before expiry so the import never starts on a dead token.
    if row.expires_at and row.expires_at < time.time() + 60:
        payload, error = refresh_token(row.refresh_token)
        if payload is None:
            raise ApiError(401, "token_expired", message_for("token_expired"))
        row.access_token = str(payload.get("access_token", row.access_token))
        row.refresh_token = str(payload.get("refresh_token") or row.refresh_token)
        row.expires_at = int(time.time()) + int(payload.get("expires_in") or 3600)
        row.updated_at = utcnow_iso()
        session.commit()

    cv = get_cv_or_404(session, cv_id)
    photo_bytes: bytes | None = None
    if cv.photo_file_id and cv.photo_crop_confirmed:
        asset = session.get(FileAsset, cv.photo_file_id)
        if asset and asset.cv_id == cv.id:
            try:
                photo_bytes = read_asset_bytes(asset)
            except (OSError, ValueError, UploadRejected):
                photo_bytes = None

    appendix = [raw for raw, _mime in certificate_assets(session, cv)]
    data = build_cv_pptx(cv_out(cv), photo_bytes, appendix, template=cv.template)
    filename = pptx_filename(cv.name_en or cv.name_km)
    edit_url, code = import_pptx(row.access_token, filename, data)
    if not edit_url:
        raise ApiError(502, code or "import_failed", message_for(code))
    return {"edit_url": edit_url}
