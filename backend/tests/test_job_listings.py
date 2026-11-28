"""Job listing fields used by company-sheet imports."""

from __future__ import annotations

from uuid import uuid4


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
    assert retried.status_code == 201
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
