"""Canva Connect bridge: OAuth, and importing a CV as an editable design.

Flow
----
1. ``authorize_url()`` sends the volunteer to Canva with PKCE.
2. ``exchange_code()`` stores the access/refresh token for that account.
3. ``import_pptx()`` posts the generated .pptx to ``/v1/imports`` and polls the
   job; the result carries an ``edit_url`` for the new Canva design.

Nothing here raises into a request handler: every failure comes back as a code
and a message, so the export dialog can say what happened without leaking the
provider body or a token.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request

from .config import settings

AUTHORIZE_URL = "https://www.canva.com/api/oauth/authorize"
TOKEN_URL = "https://api.canva.com/rest/v1/oauth/token"
IMPORTS_URL = "https://api.canva.com/rest/v1/imports"
SCOPES = "design:content:write asset:write"

MESSAGES = {
    "not_configured": (
        "Canva is not connected yet. Add CANVA_CLIENT_ID and CANVA_CLIENT_SECRET to the API "
        "project, then press Connect Canva."
    ),
    "not_connected": "Connect your Canva account first.",
    "auth_failed": "Canva rejected the sign-in. Try connecting again.",
    "invalid_client": (
        "Canva rejected this app's client ID and secret. Update CANVA_CLIENT_ID and "
        "CANVA_CLIENT_SECRET on the API project, then reconnect."
    ),
    "service_app": (
        "These Canva credentials belong to a Service app, which cannot sign a volunteer in. "
        "Use a public or private app from Outside Canva."
    ),
    "token_expired": "The Canva session expired. Reconnect Canva.",
    "import_failed": "Canva could not import this CV. Nothing was created.",
    "import_timeout": "Canva is taking too long to import this CV. Try again in a moment.",
}


def configured() -> bool:
    return bool(settings.canva_client_id.strip() and settings.canva_client_secret.strip())


#: Canva issues client secrets beginning with ``cnvca`` (documented) and client
#: IDs beginning with ``OC`` (as in the docs' ``OCABC12-DeF`` example). A value
#: of the wrong shape is a copy/paste mix-up, and saying which field is wrong
#: beats "invalid client" with no clue.
CLIENT_ID_PREFIX = "OC"
CLIENT_SECRET_PREFIX = "cnvca"


def masked_client_id() -> str:
    """Enough of the client ID to spot a typo or a stale value, never the whole key."""
    raw = settings.canva_client_id.strip()
    if not raw:
        return ""
    if len(raw) <= 10:
        return "•" * len(raw)
    return f"{raw[:4]}…{raw[-4:]}"


def _shape_warnings() -> list[str]:
    """Pre-flight checks on the two values, so a paste error is named, not guessed.

    Only prefixes are reported — never the value itself.
    """
    warnings: list[str] = []
    client_id = settings.canva_client_id.strip()
    secret = settings.canva_client_secret.strip()
    if client_id and not client_id.startswith(CLIENT_ID_PREFIX):
        warnings.append(
            f"The client ID does not start with '{CLIENT_ID_PREFIX}'. Canva client IDs do "
            "(for example OCABC12-DeF); a value that starts differently is usually the app "
            "name, the app ID, or the secret pasted into the wrong field."
        )
    if secret and not secret.startswith(CLIENT_SECRET_PREFIX):
        warnings.append(
            f"The client secret does not start with '{CLIENT_SECRET_PREFIX}'. Canva secrets "
            "always do, so the wrong value was copied — regenerate it in Outside Canva → "
            "Configuration → Credentials and paste the whole secret."
        )
    return warnings


def _canva_error(payload: dict, status: int) -> tuple[str, str]:
    """Read Canva's real error envelope.

    Canva answers ``{"code": "...", "message": "..."}``, not the RFC 6749
    ``{"error": "..."}`` that most OAuth servers send. Reading only ``error``
    turned every rejection into "unrecognised error", which is how a wrong secret
    could hide behind a vague message.
    """
    code = str(payload.get("code") or payload.get("error") or "").strip()
    message = str(payload.get("message") or payload.get("error_description") or "").strip()
    if not code and status:
        code = f"http_{status}"
    return code, message


def check_credentials() -> dict:
    """Probe the token endpoint to prove the client ID and secret really match.

    Canva answers ``400 invalid_grant`` when the credentials are fine and only
    the refresh token is bogus, and ``401 invalid_client`` when the pair is
    wrong. That makes a throwaway refresh attempt a safe credential test: no
    account is touched and no token is minted.
    """
    result = {
        "ok": False,
        "code": "not_configured",
        "message": message_for("not_configured"),
        "client_id": masked_client_id(),
        "redirect_uri": settings.canva_redirect_uri,
        "authorize_host": "www.canva.com",
        "canva_code": "",
        "canva_message": "",
        "warnings": _shape_warnings(),
    }
    if not configured():
        return result

    body = urllib.parse.urlencode(
        {"grant_type": "refresh_token", "refresh_token": "khmercv-credential-probe"}
    ).encode()
    request = urllib.request.Request(TOKEN_URL, data=body, method="POST")
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    request.add_header("Authorization", _basic_auth())

    status = 0
    raw = b""
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            status = response.status
            raw = response.read() or b""
    except urllib.error.HTTPError as exc:
        status = exc.code
        try:
            raw = exc.read() or b""
        except OSError:
            raw = b""
    except (urllib.error.URLError, TimeoutError, OSError):
        result.update(
            code="unreachable",
            message="Canva's token endpoint could not be reached from the API. Check the "
            "deployment's outbound network and try again.",
        )
        return result

    try:
        payload = json.loads(raw or b"{}")
    except ValueError:
        payload = {}
    code, detail = _canva_error(payload, status)
    result.update(canva_code=code[:120], canva_message=detail[:300])

    if code == "invalid_grant":
        result.update(
            ok=True,
            code="ok",
            message=(
                "Canva accepted this client ID and secret. Register "
                f"{settings.canva_redirect_uri} under Outside Canva → Redirect URLs, then "
                "press Connect Canva."
            ),
        )
    elif code == "unsupported_grant_type" or (
        code == "unauthorized_client" and "grant" in detail.lower()
    ):
        result.update(
            code="service_app",
            message=(
                "These credentials belong to a Service app, which can only use the "
                "client-credentials grant. KhmerCV needs a public or private app that a "
                "volunteer signs in to: create one on the Outside Canva surface and use that "
                "app's client ID and secret."
            ),
        )
    elif code in {"invalid_client", "invalid_access_token"}:
        result.update(
            code="invalid_client",
            message=(
                "Canva rejected the client ID + secret pair, so neither field can be trusted "
                "yet. Open the Developer Portal → your app → Outside Canva → Configuration → "
                "Credentials, then copy the client ID and generate a fresh secret from the "
                "same app; update CANVA_CLIENT_ID and CANVA_CLIENT_SECRET on the API project "
                "and redeploy."
            ),
        )
    elif code == "invalid_field":
        result.update(
            code="malformed",
            message=(
                "Canva says one of the two values is malformed"
                + (f": {detail}." if detail else ".")
                + " Re-copy both from Outside Canva → Configuration → Credentials, with no "
                "quotes, no line breaks, and no leading or trailing space."
            ),
        )
    else:
        result.update(
            code="unknown",
            message=(
                "Canva answered HTTP "
                f"{status}"
                + (f" {code}" if code else "")
                + (f": {detail}" if detail else "")
                + ". Check that the app's redirect URL is registered and that it is a public "
                "or private app."
            ),
        )
    return result


def _basic_auth() -> str:
    raw = f"{settings.canva_client_id}:{settings.canva_client_secret}".encode()
    return "Basic " + base64.b64encode(raw).decode()


def new_pkce_pair() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(64)
    digest = hashlib.sha256(verifier.encode()).digest()
    challenge = base64.urlsafe_b64encode(digest).decode().rstrip("=")
    return verifier, challenge


def authorize_url(state: str, challenge: str) -> str:
    query = urllib.parse.urlencode(
        {
            "code_challenge_method": "S256",
            "code_challenge": challenge,
            "scope": SCOPES,
            "response_type": "code",
            "client_id": settings.canva_client_id,
            "redirect_uri": settings.canva_redirect_uri,
            "state": state,
        }
    )
    return f"{AUTHORIZE_URL}?{query}"


def _post_form(url: str, fields: dict[str, str], *, basic: str = "") -> tuple[dict | None, str]:
    body = urllib.parse.urlencode(fields).encode()
    request = urllib.request.Request(url, data=body, method="POST")
    request.add_header("Content-Type", "application/x-www-form-urlencoded")
    if basic:
        request.add_header("Authorization", basic)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"{}"), ""
    except urllib.error.HTTPError as exc:
        try:
            payload = json.loads(exc.read() or b"{}")
        except (ValueError, OSError):
            payload = {}
        code, _detail = _canva_error(payload, exc.code)
        if code == "unsupported_grant_type":
            return None, "service_app"
        if code in {"invalid_client", "invalid_access_token"}:
            return None, "invalid_client"
        return None, "auth_failed" if exc.code in (400, 401, 403) else "import_failed"
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None, "auth_failed"


def exchange_code(code: str, verifier: str) -> tuple[dict | None, str]:
    payload, code_error = _post_form(
        TOKEN_URL,
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": settings.canva_redirect_uri,
        },
        basic=_basic_auth(),
    )
    if payload is None:
        return None, code_error
    if not payload.get("access_token"):
        return None, "auth_failed"
    return payload, ""


def refresh_token(refresh: str) -> tuple[dict | None, str]:
    payload, error = _post_form(
        TOKEN_URL,
        {"grant_type": "refresh_token", "refresh_token": refresh},
        basic=_basic_auth(),
    )
    if payload is None:
        return None, error
    if not payload.get("access_token"):
        return None, "token_expired"
    return payload, ""


def _api(method: str, url: str, token: str, *, body: bytes | None = None,
         headers: dict[str, str] | None = None) -> tuple[dict | None, str]:
    request = urllib.request.Request(url, data=body, method=method)
    request.add_header("Authorization", f"Bearer {token}")
    for key, value in (headers or {}).items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read() or b"{}"), ""
    except urllib.error.HTTPError as exc:
        return None, "auth_failed" if exc.code == 401 else "import_failed"
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        return None, "import_failed"


def import_pptx(token: str, filename: str, data: bytes, *, wait_seconds: float = 45.0) -> tuple[str, str]:
    """Import one .pptx and return ``(edit_url, error_code)``."""
    metadata = json.dumps(
        {
            "title_base64": base64.b64encode(filename[:50].encode()).decode(),
            "mime_type": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
        }
    )
    created, error = _api(
        "POST",
        IMPORTS_URL,
        token,
        body=data,
        headers={"Content-Type": "application/octet-stream", "Import-Metadata": metadata},
    )
    if created is None:
        return "", error
    job = created.get("job") or {}
    job_id = job.get("id")
    if not job_id:
        return "", "import_failed"

    deadline = time.monotonic() + wait_seconds
    status = job.get("status")
    while status != "success" and time.monotonic() < deadline:
        if status == "failed":
            return "", "import_failed"
        time.sleep(1.5)
        polled, poll_error = _api("GET", f"{IMPORTS_URL}/{job_id}", token)
        if polled is None:
            return "", poll_error
        job = polled.get("job") or {}
        status = job.get("status")

    if status != "success":
        return "", "import_timeout"

    designs = ((job.get("result") or {}).get("designs") or [])
    if not designs:
        return "", "import_failed"
    edit_url = ((designs[0].get("urls") or {}).get("edit_url")) or ""
    return (edit_url, "") if edit_url else ("", "import_failed")


def message_for(code: str) -> str:
    return MESSAGES.get(code) or MESSAGES["import_failed"]
