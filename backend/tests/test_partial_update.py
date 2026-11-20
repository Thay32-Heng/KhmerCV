"""A partial PUT must add to a CV, never wipe the fields it did not mention.

The wizard always sends the whole candidate, so a full replace was invisible
until something else called the same endpoint. A body carrying one section is
now treated as a patch; a body carrying every field keeps the old behaviour.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def _full_cv() -> dict:
    return {
        "template": "modern",
        "wizard_step": 2,
        "name_km": "សេង ហួរ",
        "name_en": "Seng Huor",
        "position_en": "Sales Assistant",
        "phone": "0883364466",
        "phone_telegram": True,
        "email": "hour@example.test",
        "birth_date": "1987-07-08",
        "gender": "Male",
        "address_km": "ភូមិសណ្ដោរ",
        "address_en": "Sandaor Village, Takeo",
        "experiences": [
            {
                "id": "e1",
                "title_en": "Farm Worker",
                "company": "Family farm",
                "location": "Cambodia",
                "start": "2019",
                "end": "2026",
                "description_en": "Raised chickens and sold them at the market.",
            },
            {
                "id": "e2",
                "title_en": "Garment Worker",
                "location": "Cambodia",
                "start": "2009",
                "end": "2010",
            },
        ],
        "education": [
            {
                "id": "d1",
                "institution": "Ang Serei Primary School",
                "start": "1999",
                "end": "2002",
                "level": "Primary",
            }
        ],
        "certificates": [
            {"id": "c1", "date": "2008", "name": "Basic Computer"},
            {"id": "c2", "date": "2014", "name": "Driving Certificate"},
        ],
        "skills_en": ["Teamwork", "Time management"],
        "languages": [
            {"id": "l1", "name": "Khmer", "proficiency": "Native"},
            {"id": "l2", "name": "Korean", "proficiency": "Basic"},
        ],
        "references": [
            {"id": "r1", "name": "Seang Mengsang", "relationship": "HRCC", "phone": "092 499 747"}
        ],
    }


def _created(client: TestClient) -> str:
    response = client.post("/api/cvs", json={"template": "modern"})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_a_partial_put_keeps_every_field_it_does_not_name(client: TestClient) -> None:
    cv_id = _created(client)
    saved = client.put(f"/api/cvs/{cv_id}", json=_full_cv())
    assert saved.status_code == 200, saved.text

    patched = client.put(
        f"/api/cvs/{cv_id}",
        json={"certificates": [{"id": "c1", "date": "2008", "name": "Basic Computer"}]},
        headers={"If-Match": str(saved.json()["version"])},
    )
    assert patched.status_code == 200, patched.text
    body = patched.json()

    assert body["name_en"] == "Seng Huor"
    assert body["phone"] == "0883364466"
    assert body["position_en"] == "Sales Assistant"
    assert body["address_en"] == "Sandaor Village, Takeo"
    assert len(body["experiences"]) == 2
    assert len(body["education"]) == 1
    assert body["skills_en"] == ["Teamwork", "Time management"]
    assert [item["name"] for item in body["languages"]] == ["Khmer", "Korean"]
    assert [item["name"] for item in body["references"]] == ["Seang Mengsang"]
    assert [item["name"] for item in body["certificates"]] == ["Basic Computer"]


def test_a_partial_put_can_still_clear_one_field_on_purpose(client: TestClient) -> None:
    cv_id = _created(client)
    saved = client.put(f"/api/cvs/{cv_id}", json=_full_cv())
    version = saved.json()["version"]

    cleared = client.put(
        f"/api/cvs/{cv_id}",
        json={"position_en": ""},
        headers={"If-Match": str(version)},
    )

    assert cleared.status_code == 200, cleared.text
    assert cleared.json()["position_en"] == ""
    assert cleared.json()["name_en"] == "Seng Huor"


def test_a_full_put_still_replaces_the_whole_cv(client: TestClient) -> None:
    cv_id = _created(client)
    saved = client.put(f"/api/cvs/{cv_id}", json=_full_cv())
    version = saved.json()["version"]

    emptied = {**_full_cv(), "experiences": [], "certificates": [], "skills_en": []}
    replaced = client.put(f"/api/cvs/{cv_id}", json=emptied, headers={"If-Match": str(version)})

    assert replaced.status_code == 200, replaced.text
    assert replaced.json()["experiences"] == []
    assert replaced.json()["certificates"] == []
    assert replaced.json()["skills_en"] == []


def test_an_approval_survives_a_save_that_does_not_mention_it(client: TestClient) -> None:
    cv_id = _created(client)
    base = {"name_km": "សេង ហួរ", "name_en": "Seng Huor"}
    first = client.put(
        f"/api/cvs/{cv_id}", json={**base, "review_approvals": {"contact-name": True}}
    )
    assert first.status_code == 200, first.text

    # A wizard save always sends the text but may not repeat every approval.
    saved = client.put(f"/api/cvs/{cv_id}", json=base, headers={"If-Match": str(first.json()["version"])})

    assert saved.status_code == 200, saved.text
    assert saved.json()["review_approvals"].get("contact-name") is True


def test_an_explicit_false_still_revokes_the_approval(client: TestClient) -> None:
    cv_id = _created(client)
    base = {"name_km": "សេង ហួរ", "name_en": "Seng Huor"}
    first = client.put(
        f"/api/cvs/{cv_id}", json={**base, "review_approvals": {"contact-name": True}}
    )

    revoked = client.put(
        f"/api/cvs/{cv_id}",
        json={**base, "review_approvals": {"contact-name": False}},
        headers={"If-Match": str(first.json()["version"])},
    )

    assert revoked.status_code == 200, revoked.text
    assert revoked.json()["review_approvals"].get("contact-name") is False


def test_partial_put_of_one_skill_list_keeps_the_other(client: TestClient) -> None:
    cv_id = _created(client)
    full = {**_full_cv(), "skills_km": ["ខ្មែរ", "កុំព្យូទ័រ"]}
    saved = client.put(f"/api/cvs/{cv_id}", json=full)
    version = saved.json()["version"]
    assert saved.json()["skills_km"] == ["ខ្មែរ", "កុំព្យូទ័រ"]

    renamed = client.put(
        f"/api/cvs/{cv_id}", json={"skills_en": ["Teamwork"]}, headers={"If-Match": str(version)}
    )

    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["skills_en"] == ["Teamwork"]
    assert renamed.json()["skills_km"] == ["ខ្មែរ", "កុំព្យូទ័រ"]
    assert renamed.json()["name_en"] == "Seng Huor"


def test_experience_approval_survives_a_save_that_omits_the_flag(client: TestClient) -> None:
    cv_id = _created(client)
    saved = client.put(f"/api/cvs/{cv_id}", json=_full_cv())
    experiences = [{**item, "approved": True} for item in saved.json()["experiences"]]
    approved = client.put(
        f"/api/cvs/{cv_id}",
        json={"experiences": experiences},
        headers={"If-Match": str(saved.json()["version"])},
    )
    assert approved.status_code == 200, approved.text
    # Only an experience with English text has a review row to approve.
    first_id = approved.json()["experiences"][0]["id"]
    assert approved.json()["review_approvals"][f"experience:{first_id}"] is True

    # The wizard sends the text again; the flag can be absent from a patch.
    plain = [{k: v for k, v in item.items()} for item in approved.json()["experiences"]]
    for item in plain:
        item.pop("approved", None)
    again = client.put(
        f"/api/cvs/{cv_id}",
        json={"experiences": plain},
        headers={"If-Match": str(approved.json()["version"])},
    )

    assert again.status_code == 200, again.text
    assert again.json()["review_approvals"][f"experience:{first_id}"] is True
