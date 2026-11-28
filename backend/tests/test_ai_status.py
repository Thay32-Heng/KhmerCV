"""``GET /api/ai/status`` — the endpoint a volunteer reads when nothing generated.

Configuration alone is not evidence: on 2026-11-26 this deployment was perfectly
configured and pointed at a retired gateway, and every failure read "HTTP 503".
These tests pin the two things that made that afternoon expensive — the status
page must be reachable before sign-in, and it must be able to say the truth.
"""

from __future__ import annotations

from dataclasses import replace
from types import SimpleNamespace

from app import auth
from app.ai import provider as provider_module
from app.config import settings


def test_the_status_page_is_public(client) -> None:
    """Config is public; a live call that spends quota requires sign-in."""
    config_request = SimpleNamespace(
        url=SimpleNamespace(path="/api/ai/status"),
        query_params={},
    )
    probe_request = SimpleNamespace(
        url=SimpleNamespace(path="/api/ai/status"),
        query_params={"probe": "1"},
    )
    assert auth._is_public_request(config_request) is True
    assert auth._is_public_request(probe_request) is False

    response = client.get("/api/ai/status")

    assert response.status_code == 200
    body = response.json()
    assert "configured" in body
    assert "ai_api_key" not in body and "api_key" not in body


def test_the_probe_reports_a_reason_and_a_message(monkeypatch) -> None:
    provider_module._probe_cache.clear()

    def retired(*_args, **_kwargs):
        return {
            "provider": "openai",
            "configured": True,
            "model": "deep-reasoning",
            "timeout_seconds": 45.0,
            "reasoning_effort": "",
            "detail": "",
            "ok": False,
            "code": "provider_retired",
            "latency_ms": 120,
            "endpoint_host": "provider.test",
            "checked_at": "2026-11-26T00:00:00+00:00",
            "cached": False,
        }

    monkeypatch.setattr("app.routers.ai.probe_provider", retired)

    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as test_client:
        body = test_client.get("/api/ai/status?probe=1").json()

    assert body["ok"] is False
    assert body["code"] == "provider_retired"
    # The message must tell a human what to do, not just print a status code.
    assert "retired" in body["message"].lower()


def test_an_unconfigured_deployment_still_answers_the_probe() -> None:
    provider_module._probe_cache.clear()

    result = provider_module.probe_provider(replace(settings, ai_provider="none"))

    assert result["configured"] is False
    assert result["ok"] is False
    assert result["code"] == "provider_disabled"
    assert result["latency_ms"] == 0
