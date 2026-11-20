"""The About-me pair must work everywhere the other contact pairs do.

It is a normal reviewed pair, so the translation route, the duplicate route,
and the print disclosure all have to know about it.
"""

from __future__ import annotations

from fastapi.testclient import TestClient


def _cv_with_profile(client: TestClient) -> dict:
    created = client.post("/api/cvs", json={"template": "navy"})
    assert created.status_code == 201, created.text
    cv_id = created.json()["id"]
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={
            "name_km": "សេង ហួរ",
            "name_en": "Seng Huor",
            "phone": "0883364466",
            "phone_telegram": True,
            "profile_km": "អំពីខ្ញុំ",
            "profile_en": "About me.",
        },
    )
    assert saved.status_code == 200, saved.text
    return saved.json()


def test_translation_route_accepts_the_profile_key(client: TestClient) -> None:
    cv = _cv_with_profile(client)
    cv_id = cv["id"]

    written = client.put(
        f"/api/cvs/{cv_id}/translations/contact-profile",
        json={"english_result": "About me, rewritten.", "source_snapshot": "អំពីខ្ញុំ"},
        headers={"If-Match": str(cv["version"])},
    )
    assert written.status_code == 200, written.text
    assert written.json()["profile_en"] == "About me, rewritten."

    approved = client.post(
        f"/api/cvs/{cv_id}/translations/contact-profile/approve",
        headers={"If-Match": str(written.json()["version"])},
    )
    assert approved.status_code == 200, approved.text

    listing = client.get(f"/api/cvs/{cv_id}/translations").json()
    keys = {item["field_key"] for item in listing}
    assert "contact-profile" in keys


def test_duplicate_keeps_the_profile_and_the_telegram_flag(client: TestClient) -> None:
    cv = _cv_with_profile(client)

    copy = client.post(f"/api/cvs/{cv['id']}/duplicate")

    assert copy.status_code == 201, copy.text
    body = copy.json()
    assert body["profile_km"] == "អំពីខ្ញុំ"
    assert body["profile_en"] == "About me."
    assert body["phone_telegram"] is True
    assert body["template"] == "navy"


def test_print_view_discloses_an_unapproved_generated_profile(client: TestClient) -> None:
    created = client.post("/api/cvs", json={})
    cv_id = created.json()["id"]
    # A brand-new field keeps a supplied binding when the snapshot matches, so
    # this is a genuinely machine-written result with no approval.
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={
            "name_en": "Seng Huor",
            "profile_km": "អំពីខ្ញុំ",
            "profile_en": "Generated profile text.",
            "translations": {
                "contact-profile": {
                    "source_snapshot": "អំពីខ្ញុំ",
                    "generated_sample": "",
                    "state": "success",
                    "error": "",
                    "is_demo_output": False,
                    "result_type": "ai",
                }
            },
        },
    )
    assert saved.status_code == 200, saved.text
    assert saved.json()["review_approvals"].get("contact-profile") is False

    html = client.get(f"/api/cvs/{cv_id}/print").text

    assert "Generated profile text." in html
    assert "needs volunteer review" in html
