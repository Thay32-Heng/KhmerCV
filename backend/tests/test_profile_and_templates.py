"""The About-me block and the newer template ids survive a round trip.

The profile is a normal reviewed contact pair: Khmer source, English result,
approval. It also has to behave like the other fields on a partial save.
"""

from __future__ import annotations

from fastapi.testclient import TestClient

NEW_TEMPLATES = ("navy", "sheet", "ribbon")


def _created(client: TestClient, template: str = "modern") -> str:
    response = client.post("/api/cvs", json={"template": template})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def test_profile_survives_a_save_and_a_reload(client: TestClient) -> None:
    cv_id = _created(client)
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={
            "name_en": "Seng Huor",
            "profile_km": "ខ្ញុំជាបុគ្គលិកដែលយកចិត្តទុកដាក់",
            "profile_en": "A careful worker who checks every form twice.",
        },
    )
    assert saved.status_code == 200, saved.text

    reloaded = client.get(f"/api/cvs/{cv_id}").json()

    assert reloaded["profile_km"] == "ខ្ញុំជាបុគ្គលិកដែលយកចិត្តទុកដាក់"
    assert reloaded["profile_en"] == "A careful worker who checks every form twice."


def test_a_partial_save_with_only_the_profile_keeps_the_rest(client: TestClient) -> None:
    cv_id = _created(client)
    base = {
        "name_en": "Seng Huor",
        "phone": "0883364466",
        "profile_km": "អំពីខ្ញុំ",
        "profile_en": "About me.",
    }
    first = client.put(f"/api/cvs/{cv_id}", json=base)
    assert first.status_code == 200, first.text

    patched = client.put(
        f"/api/cvs/{cv_id}",
        json={"profile_en": "About me, revised."},
        headers={"If-Match": str(first.json()["version"])},
    )

    assert patched.status_code == 200, patched.text
    body = patched.json()
    assert body["profile_en"] == "About me, revised."
    assert body["profile_km"] == "អំពីខ្ញុំ"
    assert body["name_en"] == "Seng Huor"
    assert body["phone"] == "0883364466"


def test_profile_approval_is_reported_and_can_be_granted(client: TestClient) -> None:
    cv_id = _created(client)
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={"profile_km": "អំពីខ្ញុំ", "profile_en": "About me."},
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["review_approvals"].get("contact-profile", False) is False

    approved = client.put(
        f"/api/cvs/{cv_id}",
        json={"review_approvals": {"contact-profile": True}},
        headers={"If-Match": str(saved.json()["version"])},
    )

    assert approved.status_code == 200, approved.text
    assert approved.json()["review_approvals"]["contact-profile"] is True


def test_new_templates_are_accepted_and_stored(client: TestClient) -> None:
    for template in NEW_TEMPLATES:
        cv_id = _created(client, template)
        assert client.get(f"/api/cvs/{cv_id}").json()["template"] == template

        switched = client.put(
            f"/api/cvs/{cv_id}",
            json={"template": "modern"},
            headers={"If-Match": str(client.get(f"/api/cvs/{cv_id}").json()["version"])},
        )
        assert switched.status_code == 200, switched.text
        assert switched.json()["template"] == "modern"


def test_an_unknown_template_is_rejected(client: TestClient) -> None:
    assert client.post("/api/cvs", json={"template": "magazine"}).status_code == 422
