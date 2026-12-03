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


def _mark_job_reviewed(job_id: str) -> None:
    with SessionLocal() as session:
        listing = session.get(JobListing, job_id)
        assert listing is not None
        listing.requirements_reviewed_at = "test-reviewed"
        session.commit()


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


def test_owner_email_is_visible_to_a_non_admin_viewer(
    client: TestClient, monkeypatch
) -> None:
    """The library filter needs whose CV it is, so every signed-in user sees it."""
    from app.db import SessionLocal
    from app.models import User

    with SessionLocal() as session:
        if session.get(User, "owner-visible") is None:
            session.add(
                User(
                    id="owner-visible",
                    email="owner-visible@example.org",
                    name="CV owner",
                    role="user",
                    created_at="2026-12-01T00:00:00Z",
                )
            )
            session.commit()

    owner_cv_id = _create_owned_cv(client, "owner-visible", "Owned CV")
    ownerless_cv_id = client.post("/api/cvs", json={}).json()["id"]

    viewer = Principal(
        id="owner-visible-viewer",
        email="viewer@example.org",
        name="Viewer",
        role="user",
    )
    authenticated_settings = replace(settings, auth_mode="local")
    monkeypatch.setattr(cvs, "settings", authenticated_settings)
    monkeypatch.setattr(common, "settings", authenticated_settings)
    monkeypatch.setattr(cvs, "current_principal", lambda: viewer)
    monkeypatch.setattr(common, "current_principal", lambda: viewer)

    rows = {row["id"]: row for row in client.get("/api/cvs").json()}
    assert rows[owner_cv_id]["owner_email"] == "owner-visible@example.org"
    assert rows[owner_cv_id]["can_edit"] is False
    assert rows[ownerless_cv_id]["owner_email"] is None

    opened = client.get(f"/api/cvs/{owner_cv_id}").json()
    assert opened["owner_email"] == "owner-visible@example.org"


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
        cv = session.get(CV, cv_id)
        assert cv is not None
        cv.status = "Completed"
        session.commit()
        listing = session.query(JobListing).filter(JobListing.id.like("ds-%")).first()
        assert listing is not None
        assert listing.is_shared is True
        job_id = listing.id
    _mark_job_reviewed(job_id)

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


def test_unreviewed_job_can_still_be_suggested(client: TestClient) -> None:
    """The review is advice, not a gate: the volunteer decides who matches."""
    response = client.post(
        "/api/jobs",
        json={
            "title": "Unreviewed role",
            "company": "Review gate test",
            "requirements": {"experience": ["Coordinate schedules"]},
        },
    )
    assert response.status_code == 201, response.text
    job_id = response.json()["id"]
    cv_id = _create_owned_cv(client, "review-gate-owner", "Review Gate CV")
    with SessionLocal() as session:
        cv = session.get(CV, cv_id)
        assert cv is not None
        cv.status = "Completed"
        session.commit()

    accepted = client.post(f"/api/cvs/{cv_id}/suggestions/{job_id}")
    assert accepted.status_code == 200, accepted.text
    assert job_id in accepted.json()["suggested_job_ids"]


def test_cv_suggestion_cap_is_ten_and_removal_frees_a_slot(client: TestClient) -> None:
    """A CV can be put forward for ten positions, and trimming one frees the slot."""
    cv_id = _create_owned_cv(client, "cv-cap-owner", "CV Cap")
    with SessionLocal() as session:
        cv = session.get(CV, cv_id)
        assert cv is not None
        cv.status = "Completed"
        session.commit()

    job_ids = []
    for index in range(11):
        response = client.post(
            "/api/jobs",
            json={"title": f"Opening {index}", "company": "CV cap test"},
        )
        assert response.status_code == 201, response.text
        job_ids.append(response.json()["id"])

    for job_id in job_ids[:10]:
        response = client.post(f"/api/cvs/{cv_id}/suggestions/{job_id}")
        assert response.status_code == 200, response.text

    over_limit = client.post(f"/api/cvs/{cv_id}/suggestions/{job_ids[10]}")
    assert over_limit.status_code == 409, over_limit.text
    assert over_limit.json()["error"]["code"] == "suggestion_cv_limit"

    removed = client.post(f"/api/cvs/{cv_id}/suggestions/{job_ids[0]}")
    assert removed.status_code == 200, removed.text
    added = client.post(f"/api/cvs/{cv_id}/suggestions/{job_ids[10]}")
    assert added.status_code == 200, added.text


def test_cv_suggestion_cap_holds_under_parallel_requests(client: TestClient) -> None:
    """Parallel adds never exceed ten.

    On SQLite the listing write lock serialises the whole add path, so this cannot
    exercise the CV row lock itself; that lock is what protects Postgres, where
    adds for different jobs do not contend on the listing row.
    """
    from concurrent.futures import ThreadPoolExecutor

    cv_id = _create_owned_cv(client, "cv-cap-concurrent", "Concurrent Cap")
    with SessionLocal() as session:
        cv = session.get(CV, cv_id)
        assert cv is not None
        cv.status = "Completed"
        session.commit()

    job_ids = []
    for index in range(11):
        response = client.post(
            "/api/jobs",
            json={"title": f"Concurrent opening {index}", "company": "CV cap race"},
        )
        assert response.status_code == 201, response.text
        job_ids.append(response.json()["id"])

    def suggest(job_id: str) -> int:
        return client.post(f"/api/cvs/{cv_id}/suggestions/{job_id}").status_code

    with ThreadPoolExecutor(max_workers=11) as executor:
        statuses = list(executor.map(suggest, job_ids))

    assert statuses.count(200) == 10
    assert statuses.count(409) == 1


def test_archived_listing_does_not_consume_a_position_slot(client: TestClient) -> None:
    """A suggestion on an archived listing is invisible, so it must not block a slot."""
    cv_id = _create_owned_cv(client, "archived-listing-owner", "Archived Listing CV")
    with SessionLocal() as session:
        cv = session.get(CV, cv_id)
        assert cv is not None
        cv.status = "Completed"
        session.commit()

    job_ids = []
    for index in range(11):
        response = client.post(
            "/api/jobs",
            json={"title": f"Archive slot {index}", "company": "Archive slot test"},
        )
        assert response.status_code == 201, response.text
        job_ids.append(response.json()["id"])

    for job_id in job_ids[:10]:
        assert client.post(f"/api/cvs/{cv_id}/suggestions/{job_id}").status_code == 200

    assert client.post(f"/api/cvs/{cv_id}/suggestions/{job_ids[10]}").status_code == 409

    archived = client.post(f"/api/jobs/{job_ids[0]}/archive")
    assert archived.status_code == 200, archived.text

    shown = client.get(f"/api/cvs/{cv_id}")
    assert shown.status_code == 200, shown.text
    assert job_ids[0] not in shown.json()["suggested_job_ids"]
    assert len(shown.json()["suggested_job_ids"]) == 9

    moved = client.post(f"/api/cvs/{cv_id}/suggestions/{job_ids[10]}")
    assert moved.status_code == 200, moved.text


def test_api_rejects_suggestions_for_ineligible_cvs(client: TestClient) -> None:
    with SessionLocal() as session:
        listing = session.query(JobListing).filter(JobListing.id.like("ds-%")).first()
        assert listing is not None
        job_id = listing.id
    _mark_job_reviewed(job_id)

    draft_id = _create_owned_cv(client, "draft-owner", "Draft")
    demo_id = _create_owned_cv(client, "demo-owner", "Demo")
    archived_id = _create_owned_cv(client, "archived-owner", "Archived")
    with SessionLocal() as session:
        demo = session.get(CV, demo_id)
        archived = session.get(CV, archived_id)
        assert demo is not None and archived is not None
        demo.status = "Completed"
        demo.is_demo = True
        archived.status = "Completed"
        archived.archived_at = "2026-11-30T00:00:00Z"
        session.commit()

    for cv_id in (draft_id, demo_id, archived_id):
        response = client.post(f"/api/cvs/{cv_id}/suggestions/{job_id}")
        assert response.status_code == 409, response.text
        assert response.json()["error"]["code"] == "suggestion_cv_ineligible"
