"""Canva Connect: URL building, the import job, and the route surface."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from app import canva
from app.canva import authorize_url, import_pptx, new_pkce_pair
from app.config import settings


def test_authorize_url_carries_everything_canva_requires() -> None:
    _, challenge = new_pkce_pair()
    patched = replace(
        settings,
        canva_client_id="client-123",
        canva_redirect_uri="https://example.test/api/canva/callback",
    )

    original = canva.settings
    canva.settings = patched
    try:
        url = authorize_url("state-abc", challenge)
    finally:
        canva.settings = original

    assert "code_challenge_method=S256" in url
    assert f"code_challenge={challenge}" in url
    assert "client_id=client-123" in url
    assert "state=state-abc" in url
    assert "redirect_uri=https%3A%2F%2Fexample.test" in url
    assert "design%3Acontent%3Awrite" in url


def test_pkce_pair_is_s256(monkeypatch) -> None:
    import base64
    import hashlib

    verifier, challenge = new_pkce_pair()
    expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    assert challenge == expected


def test_import_returns_the_edit_url(monkeypatch) -> None:
    calls: list[tuple[str, str]] = []

    def fake_api(method, url, token, *, body=None, headers=None):
        calls.append((method, url))
        if method == "POST":
            return {"job": {"id": "job-1", "status": "in_progress"}}, ""
        return {
            "job": {
                "id": "job-1",
                "status": "success",
                "result": {"designs": [{"id": "D1", "urls": {"edit_url": "https://canva.test/edit/1"}}]},
            }
        }, ""

    monkeypatch.setattr(canva, "_api", fake_api)
    monkeypatch.setattr(canva.time, "sleep", lambda seconds: None)

    url, code = import_pptx("token", "CV.pptx", b"bytes")

    assert (url, code) == ("https://canva.test/edit/1", "")
    assert calls[0][0] == "POST"
    assert calls[1][0] == "GET"


def test_import_reports_a_failed_job(monkeypatch) -> None:
    monkeypatch.setattr(
        canva,
        "_api",
        lambda *args, **kwargs: ({"job": {"id": "j", "status": "failed"}}, ""),
    )
    monkeypatch.setattr(canva.time, "sleep", lambda seconds: None)

    url, code = import_pptx("token", "CV.pptx", b"bytes")

    assert url == ""
    assert code == "import_failed"


def test_import_reports_auth_failure(monkeypatch) -> None:
    monkeypatch.setattr(canva, "_api", lambda *args, **kwargs: (None, "auth_failed"))

    url, code = import_pptx("token", "CV.pptx", b"bytes")

    assert (url, code) == ("", "auth_failed")


def test_status_says_what_is_missing(client: TestClient) -> None:
    response = client.get("/api/canva/status")

    assert response.status_code == 200
    body = response.json()
    assert body["configured"] is False
    assert body["connected"] is False
    assert "CANVA_CLIENT_ID" in body["message"]


def test_connect_without_credentials_is_a_clear_error(client: TestClient) -> None:
    response = client.get("/api/canva/connect")

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "not_configured"


def test_callback_with_an_unknown_state_is_400(client: TestClient) -> None:
    response = client.get("/api/canva/callback?code=x&state=forged")

    assert response.status_code == 400
    assert "unknown or expired" in response.text


def test_import_without_a_connection_is_409(client: TestClient) -> None:
    created = client.post("/api/cvs", json={})
    cv_id = created.json()["id"]

    response = client.post(f"/api/canva/import/{cv_id}")

    assert response.status_code in (409, 503)
    assert response.json()["error"]["code"] in {"not_connected", "not_configured"}


def test_check_without_credentials_says_which_variable_is_missing(client: TestClient) -> None:
    body = client.get("/api/canva/check").json()

    assert body["ok"] is False
    assert body["code"] == "not_configured"
    assert "CANVA_CLIENT_ID" in body["message"]


def test_masked_client_id_never_shows_the_middle(monkeypatch) -> None:
    patched = replace(settings, canva_client_id="CAabcdefGHIJKLmnop1234")
    monkeypatch.setattr(canva, "settings", patched)

    masked = canva.masked_client_id()

    assert masked.startswith("CAab")
    assert masked.endswith("1234")
    assert "GHIJKL" not in masked


def test_check_reports_a_wrong_client_secret(monkeypatch) -> None:
    import io
    import urllib.error

    patched = replace(settings, canva_client_id="client-123", canva_client_secret="secret-123")
    monkeypatch.setattr(canva, "settings", patched)

    def reject(request, timeout=0):
        raise urllib.error.HTTPError(
            canva.TOKEN_URL,
            401,
            "Unauthorized",
            {},  # type: ignore[arg-type]
            io.BytesIO(b'{"error":"invalid_client"}'),
        )

    monkeypatch.setattr(canva.urllib.request, "urlopen", reject)

    result = canva.check_credentials()

    assert result["ok"] is False
    assert result["code"] == "invalid_client"
    assert "CANVA_CLIENT_ID" in result["message"]


def test_check_accepts_a_valid_pair(monkeypatch) -> None:
    """Canva answers 400 invalid_grant when only the probe token is bogus."""

    import io
    import urllib.error

    patched = replace(settings, canva_client_id="client-123", canva_client_secret="secret-123")
    monkeypatch.setattr(canva, "settings", patched)

    def reject(request, timeout=0):
        raise urllib.error.HTTPError(
            canva.TOKEN_URL,
            400,
            "Bad Request",
            {},  # type: ignore[arg-type]
            io.BytesIO(b'{"error":"invalid_grant"}'),
        )

    monkeypatch.setattr(canva.urllib.request, "urlopen", reject)

    result = canva.check_credentials()

    assert result["ok"] is True
    assert result["code"] == "ok"


def test_callback_page_offers_a_way_back(client: TestClient) -> None:
    response = client.get("/api/canva/callback?code=x&state=forged")

    assert response.status_code == 400
    assert "Back to KhmerCV" in response.text
    assert "Close this window" in response.text


def _http_error(status: int, body: bytes):
    import io
    import urllib.error

    def reject(request, timeout=0):
        raise urllib.error.HTTPError(
            canva.TOKEN_URL, status, "x", {}, io.BytesIO(body)  # type: ignore[arg-type]
        )

    return reject


def test_canva_error_envelope_is_read_instead_of_the_rfc_one(monkeypatch) -> None:
    """Canva answers {"code","message"}, not {"error"}: reading only `error` hid it."""
    monkeypatch.setattr(
        canva, "settings", replace(settings, canva_client_id="OCabc123", canva_client_secret="cnvcasecret")
    )
    monkeypatch.setattr(
        canva.urllib.request,
        "urlopen",
        _http_error(401, b'{"code":"invalid_client","message":"Client secret is invalid for OCabc123"}'),
    )

    result = canva.check_credentials()

    assert result["code"] == "invalid_client"
    assert result["canva_code"] == "invalid_client"
    assert "Client secret is invalid" in result["canva_message"]
    assert "Credentials" in result["message"]


def test_a_valid_pair_is_told_what_still_needs_registering(monkeypatch) -> None:
    monkeypatch.setattr(
        canva, "settings", replace(settings, canva_client_id="OCabc123", canva_client_secret="cnvcasecret")
    )
    monkeypatch.setattr(
        canva.urllib.request,
        "urlopen",
        _http_error(400, b'{"code":"invalid_grant","message":"Invalid refresh token"}'),
    )

    result = canva.check_credentials()

    assert result["ok"] is True
    assert "Redirect URLs" in result["message"]


def test_service_app_credentials_are_named(monkeypatch) -> None:
    """A Service app can never sign a volunteer in; the message has to say so."""
    monkeypatch.setattr(
        canva, "settings", replace(settings, canva_client_id="OCabc123", canva_client_secret="cnvcasecret")
    )
    monkeypatch.setattr(
        canva.urllib.request,
        "urlopen",
        _http_error(400, b'{"code":"unsupported_grant_type","message":"refresh_token not supported"}'),
    )

    result = canva.check_credentials()

    assert result["code"] == "service_app"
    assert "Service app" in result["message"]


def test_shape_warnings_name_the_field_without_leaking_the_value(monkeypatch) -> None:
    monkeypatch.setattr(
        canva,
        "settings",
        replace(settings, canva_client_id="not-a-canva-id", canva_client_secret="not-a-canva-secret"),
    )

    result = canva.check_credentials()

    joined = " ".join(result["warnings"])
    assert "client ID does not start with 'OC'" in joined
    assert "client secret does not start with 'cnvca'" in joined
    assert "not-a-canva-secret" not in joined
    assert "not-a-canva-id" not in joined


def test_status_says_the_connection_is_shared(client: TestClient) -> None:
    """A draft Canva app only authorises its owner: one account serves everyone."""
    body = client.get("/api/canva/status").json()

    assert body["shared"] is True


def test_the_shared_token_is_the_one_used_for_an_import(client: TestClient, monkeypatch) -> None:
    from app.db import SessionLocal
    from app.models import CanvaAuth, User
    from app.routers import canva as canva_router

    with SessionLocal() as session:
        if session.get(User, "local") is None:
            session.add(
                User(
                    id="local",
                    email="shared-owner@khmercv.test",
                    name="Shared owner",
                    role="admin",
                    created_at="2026-11-20T00:00:00Z",
                )
            )
            session.flush()
        session.merge(
            CanvaAuth(
                user_id="local",
                access_token="shared-token",
                refresh_token="shared-refresh",
                expires_at=0,
                is_shared=True,
                created_at="2026-11-20T00:00:00Z",
                updated_at="2026-11-20T00:00:00Z",
            )
        )
        session.commit()

    monkeypatch.setattr(canva_router, "configured", lambda: True)
    seen: list[str] = []

    def fake_import(token, filename, data):
        seen.append(token)
        return "https://canva.test/edit/1", ""

    monkeypatch.setattr(canva_router, "import_pptx", fake_import)

    cv_id = client.post("/api/cvs", json={}).json()["id"]
    response = client.post(f"/api/canva/import/{cv_id}")

    assert response.status_code == 200, response.text
    assert response.json()["edit_url"] == "https://canva.test/edit/1"
    assert seen == ["shared-token"]


def test_connect_is_allowed_for_any_signed_in_account_in_shared_mode(
    client: TestClient, monkeypatch
) -> None:
    """The Canva app itself decides who may authorise it; our roles must not block the owner."""
    from app.routers import canva as canva_router

    monkeypatch.setattr(canva_router, "configured", lambda: True)
    body = client.get("/api/canva/connect")

    assert body.status_code == 200, body.text
    assert body.json()["url"].startswith("https://www.canva.com/api/oauth/authorize?")
