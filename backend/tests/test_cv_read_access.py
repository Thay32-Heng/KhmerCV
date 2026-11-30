"""Signed-in users can read every CV but cannot change another account's CV."""

from __future__ import annotations

from dataclasses import replace

from fastapi.testclient import TestClient

from app.auth import Principal
from app.config import settings
from app.db import SessionLocal
from app.models import CV, JobListing
from app.routers import common, cvs


def _create_owned_cv(client: TestClient, owner_id: str, name: str) -> str:
    response = client.post("/api/cvs", json={})
    assert response.status_code == 201, response.text
    cv_id = response.json()["id"]
    response = client.put(f"/api/cvs/{cv_id}", json={"name_en": name})
    assert response.status_code == 200, response.text

    with SessionLocal() as session:
        cv = session.get(CV, cv_id)
        assert cv is not None
        cv.owner_id = owner_id
        session.commit()
    return cv_id


def test_user_can_read_all_cvs_but_cannot_change_another_users_cv(
    client: TestClient, monkeypatch
) -> None:
    own_id = _create_owned_cv(client, "volunteer-a", "Own CV")
    other_id = _create_owned_cv(client, "volunteer-b", "Other CV")
    viewer = Principal(
        id="volunteer-a",
        email="a@example.org",
        name="Volunteer A",
        role="user",
    )
    authenticated_settings = replace(settings, auth_mode="local")
    monkeypatch.setattr(cvs, "settings", authenticated_settings)
    monkeypatch.setattr(common, "settings", authenticated_settings)
    monkeypatch.setattr(cvs, "current_principal", lambda: viewer)
    monkeypatch.setattr(common, "current_principal", lambda: viewer)

    listed = client.get("/api/cvs")
    assert listed.status_code == 200, listed.text
    rows = {row["id"]: row for row in listed.json()}
    assert {own_id, other_id}.issubset(rows)
    assert rows[own_id]["can_edit"] is True
    assert rows[other_id]["can_edit"] is False

    opened = client.get(f"/api/cvs/{other_id}")
    assert opened.status_code == 200, opened.text
    assert opened.json()["name_en"] == "Other CV"
    assert opened.json()["can_edit"] is False

    edited = client.put(f"/api/cvs/{other_id}", json={"name_en": "Changed"})
    assert edited.status_code == 403
    duplicated = client.post(f"/api/cvs/{other_id}/duplicate")
    assert duplicated.status_code == 403
    archived = client.post(f"/api/cvs/{other_id}/archive")
    assert archived.status_code == 403

    unchanged = client.get(f"/api/cvs/{other_id}").json()
    assert unchanged["name_en"] == "Other CV"
    assert unchanged["archived_at"] is None

    own_edit = client.put(f"/api/cvs/{own_id}", json={"name_en": "Own CV Updated"})
    assert own_edit.status_code == 200, own_edit.text

    administrator = Principal(
        id="admin",
        email="admin@example.org",
        name="Administrator",
        role="admin",
    )
    monkeypatch.setattr(cvs, "current_principal", lambda: administrator)
    monkeypatch.setattr(common, "current_principal", lambda: administrator)
    admin_edit = client.put(f"/api/cvs/{other_id}", json={"name_en": "Admin Updated"})
    assert admin_edit.status_code == 200, admin_edit.text


def test_user_cannot_bulk_archive_another_users_cv(
    client: TestClient, monkeypatch
) -> None:
    other_id = _create_owned_cv(client, "volunteer-bulk-owner", "Protected CV")
    viewer = Principal(
        id="volunteer-bulk-viewer",
        email="viewer@example.org",
        name="Viewer",
        role="user",
    )
    authenticated_settings = replace(settings, auth_mode="local")
    monkeypatch.setattr(cvs, "settings", authenticated_settings)
    monkeypatch.setattr(common, "settings", authenticated_settings)
    monkeypatch.setattr(cvs, "current_principal", lambda: viewer)
    monkeypatch.setattr(common, "current_principal", lambda: viewer)

    response = client.post("/api/cvs/bulk/archive", json={"ids": [other_id]})

    assert response.status_code == 200, response.text
    assert response.json()["updated"] == []
    assert response.json()["skipped"] == [other_id]
    assert client.get(f"/api/cvs/{other_id}").json()["archived_at"] is None


def test_user_can_suggest_jobs_for_another_users_cv_without_editing_it(
    client: TestClient, monkeypatch
) -> None:
    from app.routers import jobs

    cv_id = _create_owned_cv(client, "suggestion-owner", "Protected CV")
    with SessionLocal() as session:
        listing = session.query(JobListing).filter(JobListing.id.like("ds-%")).first()
        assert listing is not None
        assert listing.is_shared is True
        job_id = listing.id

    viewer = Principal(
        id="suggestion-viewer",
        email="viewer@example.org",
        name="Viewer",
        role="user",
    )
    authenticated_settings = replace(settings, auth_mode="local")
    monkeypatch.setattr(jobs, "settings", authenticated_settings)
    monkeypatch.setattr(jobs, "current_principal", lambda: viewer)
    monkeypatch.setattr(common, "settings", authenticated_settings)
    monkeypatch.setattr(common, "current_principal", lambda: viewer)

    suggestion = client.post(f"/api/cvs/{cv_id}/suggestions/{job_id}")
    assert suggestion.status_code == 200, suggestion.text
    assert job_id in suggestion.json()["suggested_job_ids"]
    assert suggestion.json()["can_edit"] is False

    edit = client.put(f"/api/cvs/{cv_id}", json={"name_en": "Unauthorized edit"})
    assert edit.status_code == 403
    unchanged = client.get(f"/api/cvs/{cv_id}")
    assert unchanged.status_code == 200
    assert unchanged.json()["name_en"] == "Protected CV"
