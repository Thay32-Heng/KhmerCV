"""Job listing fields used by company-sheet imports."""

from __future__ import annotations

from uuid import uuid4

from fastapi import Response


def test_job_listing_persists_a_per_position_headcount(client) -> None:
    payload = {
        "client_id": f"import-{uuid4().hex}",
        "title": "Warehouse Worker",
        "company": f"Import Test {uuid4()}",
        "headcount": 8,
        "location": "Phnom Penh",
        "work_type": "Monday-Friday",
        "summary": "",
        "requirements": {
            "skills": [],
            "experience": [],
            "education": [],
            "languages": [],
        },
    }
    response = client.post(
        "/api/jobs",
        json=payload,
    )

    assert response.status_code == 201
    assert response.json()["headcount"] == 8
    retried = client.post("/api/jobs", json=payload)
    assert retried.status_code == 200
    assert retried.json()["id"] == response.json()["id"]
    assert (
        len(
            [
                item
                for item in client.get("/api/jobs?include_archived=true").json()
                if item["id"] == response.json()["id"]
            ]
        )
        == 1
    )

    updated = client.put(
        f"/api/jobs/{response.json()['id']}",
        json={
            "title": "Warehouse Worker",
            "company": response.json()["company"],
            "headcount": None,
            "location": "Phnom Penh",
            "work_type": "Monday-Friday",
            "summary": "",
            "requirements": {
                "skills": [],
                "experience": [],
                "education": [],
                "languages": [],
            },
        },
    )
    assert updated.status_code == 200
    assert updated.json()["headcount"] is None


def test_job_listing_rejects_nonpositive_headcount(client) -> None:
    response = client.post(
        "/api/jobs",
        json={
            "title": "Cleaner",
            "company": f"Import Test {uuid4()}",
            "headcount": 0,
            "requirements": {},
        },
    )

    assert response.status_code == 422


def test_job_requirements_can_be_reviewed_and_editing_invalidates_review(client) -> None:
    created = client.post(
        "/api/jobs",
        json={
            "title": "Operations Assistant",
            "company": f"Review Test {uuid4()}",
            "requirements": {
                "experience": ["Coordinate operational follow-up"],
                "skills": ["Microsoft Excel", "Teamwork"],
                "languages": ["Thai"],
                "education": ["Secondary school"],
            },
        },
    )
    assert created.status_code == 201, created.text
    job = created.json()
    assert job["requirements_reviewed_at"] is None

    reviewed = client.put(
        f"/api/jobs/{job['id']}/requirements-review",
        json={
            "requirements": {
                "experience": ["Coordinate operational follow-up"],
                "skills": ["Microsoft Excel", "Teamwork"],
                "languages": ["Thai"],
                "education": ["Secondary school"],
                "priorities": [
                    {
                        "category": "experience",
                        "value": "Coordinate operational follow-up",
                        "priority": "essential",
                    },
                    {
                        "category": "skills",
                        "value": "Microsoft Excel",
                        "priority": "essential",
                    },
                ],
            }
        },
    )
    assert reviewed.status_code == 200, reviewed.text
    assert reviewed.json()["requirements_reviewed_at"]
    priorities = {
        (item["category"], item["value"]): item["priority"]
        for item in reviewed.json()["requirements"]["priorities"]
    }
    assert priorities[("experience", "Coordinate operational follow-up")] == "essential"
    assert priorities[("skills", "Microsoft Excel")] == "essential"
    assert priorities[("skills", "Teamwork")] == "preferred"

    edited = client.put(
        f"/api/jobs/{job['id']}",
        json={
            "title": "Operations Assistant",
            "company": job["company"],
            "requirements": {
                "experience": ["Coordinate operational follow-up", "Track records"],
                "skills": ["Microsoft Excel", "Teamwork"],
                "languages": ["Thai"],
                "education": ["Secondary school"],
            },
        },
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["requirements_reviewed_at"] is None


def test_job_requirements_review_rejects_empty_and_unlisted_priority(client) -> None:
    created = client.post(
        "/api/jobs",
        json={
            "title": "Review Test",
            "company": f"Review Test {uuid4()}",
            "requirements": {},
        },
    )
    assert created.status_code == 201, created.text
    job_id = created.json()["id"]

    empty = client.put(
        f"/api/jobs/{job_id}/requirements-review",
        json={"requirements": {}},
    )
    assert empty.status_code == 422
    assert empty.json()["error"]["code"] == "job_requirements_empty"

    invalid = client.put(
        f"/api/jobs/{job_id}/requirements-review",
        json={
            "requirements": {
                "experience": ["Quality checks"],
                "priorities": [
                    {
                        "category": "experience",
                        "value": "Not listed",
                        "priority": "essential",
                    }
                ],
            }
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["error"]["code"] == "invalid_requirement_priority"


def test_requirement_suggestions_are_explicit_bounded_and_not_saved(
    client, monkeypatch
) -> None:
    class FakeProvider:
        def complete_json(self, system, prompt, *, max_tokens=None):
            assert "untrusted data" in system
            assert "LISTING DATA" in prompt
            assert max_tokens == 900
            return {
                "skills": [
                    "Customer service",
                    " customer service ",
                    "Teamwork",
                    "Females only",
                    "Cambodian nationality",
                    "Genders",
                    "Religions",
                    "Women only",
                    "18 to 25 years old",
                    "Under 18",
                    "Buddhism",
                    "Muslims preferred",
                ],
                "experience": [
                    "Customer support",
                    "Applicants must attend church",
                    "Applicants must be active parishioners",
                    "Must attend chapel",
                    "Churchgoer",
                    "Must attend mass",
                    "Methodist",
                    "Presbyterian",
                    "Lutheran",
                    "Anglican",
                    "Pentecostal applicants only",
                ],
                "education": [
                    "Woman only",
                    "Hinduism",
                    "Catholicism",
                    "LDS",
                    "Sunni",
                    "Shia",
                    "Seventh-day Adventist",
                    "Orthodox applicants only",
                    "Islamic applicants only",
                    "Applicants must share our faith",
                    "Applicants must share our beliefs",
                    "Active members of a mosque",
                ],
                "languages": [
                    "Khmer",
                    "Man only",
                    "Catholic applicants only",
                    "Jewish only",
                    "Protestant",
                    "Baptist",
                    "Evangelical",
                    "Mormon",
                    "Latter-day Saint",
                    "Jehovah's Witness",
                    "Jews",
                ],
                "ignored": ["not a schema field"],
            }, ""

    monkeypatch.setattr(
        "app.routers.jobs.build_translator", lambda _settings: FakeProvider()
    )
    before = client.get("/api/jobs").json()
    response = client.post(
        "/api/jobs/suggest-requirements",
        json={
            "title": "Customer Support Assistant",
            "company": "Example Co",
            "summary": "Respond to customer questions and record service requests.",
        },
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "skills": ["Customer service", "Teamwork"],
        "experience": ["Customer support"],
        "education": [],
        "languages": ["Khmer"],
    }
    assert client.get("/api/jobs").json() == before


def test_requirement_suggestions_require_description_and_do_not_save(client) -> None:
    response = client.post(
        "/api/jobs/suggest-requirements",
        json={"title": "Office Assistant", "company": "Example Co"},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "listing_description_required"


def test_requirement_suggestions_fail_closed_on_provider_output(
    client, monkeypatch
) -> None:
    class InvalidProvider:
        def complete_json(self, _system, _prompt, **_kwargs):
            return {"skills": "all skills"}, ""

    monkeypatch.setattr(
        "app.routers.jobs.build_translator", lambda _settings: InvalidProvider()
    )
    response = client.post(
        "/api/jobs/suggest-requirements",
        json={
            "title": "Office Assistant",
            "summary": "Schedule meetings and keep records.",
        },
    )

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "malformed_response"


def _company_listing_payload(company: str) -> dict:
    return {
        "client_id": f"company-{uuid4().hex}",
        "title": "Customer Service Officer",
        "company": company,
        "headcount": 2,
        "location": "Phnom Penh",
        "work_type": "Full-time",
        "summary": "Answer client questions and keep loan files in order.",
        "requirements": {
            "skills": ["Communication"],
            "experience": [],
            "education": [],
            "languages": ["Khmer", "English"],
        },
        "source": "company",
        "source_file": "Prime MF Microfinace Plc,/Customer Service Officer - Lao Veasna.pdf",
    }


def test_company_listing_is_shared_and_traceable(client) -> None:
    from app.db import SessionLocal
    from app.models import JobListing

    payload = _company_listing_payload(f"Shared Test {uuid4()}")
    response = client.post("/api/jobs", json=payload)

    assert response.status_code == 201
    body = response.json()
    assert body["source"] == "company"
    assert body["is_shared"] is True
    assert body["source_file"] == ""
    assert body["level"] == "unclassified"
    assert body["requirements"]["skills"] == ["Communication"]
    with SessionLocal() as session:
        stored = session.get(JobListing, body["id"])
        assert stored is not None
        assert stored.source_file == payload["source_file"]

    listed = [
        item for item in client.get("/api/jobs").json() if item["id"] == body["id"]
    ]
    assert len(listed) == 1
    assert listed[0]["is_shared"] is True


def test_volunteer_listing_stays_private_and_has_no_source_file(client) -> None:
    response = client.post(
        "/api/jobs",
        json={
            "title": "Shop Assistant",
            "company": f"Private Test {uuid4()}",
            "requirements": {
                "skills": [],
                "experience": [],
                "education": [],
                "languages": [],
            },
            "source_file": "ignored.pdf",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["source"] == "volunteer"
    assert body["is_shared"] is False
    assert body["source_file"] == ""


def test_only_an_admin_may_edit_a_shared_company_listing(monkeypatch) -> None:
    from app import auth
    from app.config import settings
    from app.routers import jobs as jobs_router

    monkeypatch.setattr(type(settings), "auth_enabled", property(lambda self: True))
    listing = jobs_router.JobListing(
        id="company-1",
        owner_id=None,
        source="company",
        is_demo=False,
        is_shared=True,
        source_file="",
        company="AEON",
        title="Check out team",
        headcount=None,
        location="Phnom Penh",
        work_type="",
        summary="",
        active=True,
        created_at="2026-11-28T00:00:00Z",
        updated_at="2026-11-28T00:00:00Z",
        archived_at=None,
    )

    volunteer = auth.Principal(
        id="user-1", email="v@example.com", name="V", role="user"
    )
    token = auth._principal.set(volunteer)
    try:
        try:
            jobs_router._require_editable(listing)
        except Exception as error:  # noqa: BLE001 - asserting the API error shape
            assert getattr(error, "status_code", None) == 403
            assert getattr(error, "code", "") == "company_listing_readonly"
        else:
            raise AssertionError("a volunteer must not edit a shared company listing")
    finally:
        auth._principal.reset(token)

    admin = auth.Principal(id="admin-1", email="a@example.com", name="A", role="admin")
    token = auth._principal.set(admin)
    try:
        jobs_router._require_editable(listing)
    finally:
        auth._principal.reset(token)


def test_only_an_admin_may_create_a_shared_company_listing(monkeypatch) -> None:
    from app import auth
    from app.config import settings
    from app.db import SessionLocal
    from app.errors import ApiError
    from app.routers import jobs as jobs_router
    from app.schemas import JobListingCreate

    monkeypatch.setattr(type(settings), "auth_enabled", property(lambda self: True))
    payload = JobListingCreate(**_company_listing_payload(f"Admin Test {uuid4()}"))
    volunteer = auth.Principal(
        id="user-1", email="v@example.com", name="V", role="user"
    )
    token = auth._principal.set(volunteer)
    try:
        with SessionLocal() as session:
            try:
                jobs_router.create_job(payload, Response(), session)
            except ApiError as error:
                assert error.status_code == 403
                assert error.code == "admin_only"
            else:
                raise AssertionError(
                    "a volunteer must not publish a shared company listing"
                )
    finally:
        auth._principal.reset(token)

    admin = auth.Principal(id="admin-1", email="a@example.com", name="A", role="admin")
    token = auth._principal.set(admin)
    try:
        with SessionLocal() as session:
            created = jobs_router.create_job(payload, Response(), session)
            assert created.is_shared is True
            assert created.source_file == payload.source_file
    finally:
        auth._principal.reset(token)
