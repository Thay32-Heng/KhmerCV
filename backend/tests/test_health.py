"""Smoke tests: the app boots, the database answers, and health is honest."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.config import settings


def test_health_reports_ready_database(client: TestClient) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ready"
    assert body["auth_enabled"] is False


def test_tests_never_point_at_the_hosted_database() -> None:
    # Guards the guard: if conftest ever stops clearing DATABASE_URL, this fails
    # before a single row of real candidate data is touched.
    assert settings.uses_postgres is False
    assert settings.database_url.startswith("sqlite:///")
    assert "khmercv-tests-" in settings.database_url
