"""About me / skills note generation: grounding, provenance, and the route."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.ai.provider import OpenAICompatTranslator
from app.enrich import generate
from app.schemas import CVOut, Experience


class FakeProvider(OpenAICompatTranslator):
    """No network: returns one canned JSON payload."""

    def __init__(self, payload: dict) -> None:
        super().__init__(name="fake", base_url="http://127.0.0.1", api_key="x", model="fake")
        self.payload = payload
        self.calls: list[tuple[str, str]] = []

    def complete_json(self, system: str, user: str, **_kwargs):  # type: ignore[override]
        self.calls.append((system, user))
        return self.payload, ""


def _cv(**kwargs) -> CVOut:
    base = CVOut(
        id="cv1",
        created_at="",
        updated_at="",
        name_en="Seng Hour",
        position_en="Electrician",
        skills_en=["Teamwork", "Attention to detail"],
        experiences=[
            Experience(
                id="e1",
                title_en="Electrician",
                company="HRCC",
                start="2020",
                end="2024",
                description_en="Installed wiring.\nRepaired fittings.",
            )
        ],
    )
    return base.model_copy(update=kwargs)


def test_medium_writes_a_grounded_profile_and_note() -> None:
    provider = FakeProvider(
        {
            "profile": "Electrician with four years of experience at HRCC, installing wiring and repairing fittings.",
            "skills_note": "Teamwork and attention to detail shown while installing wiring and repairing fittings.",
            "refused": False,
        }
    )
    profile, note, error = generate(_cv(), "medium", translator=provider)

    assert error == ""
    assert "HRCC" in profile
    assert "Teamwork" in note
    assert "2020" in provider.calls[0][1]  # the job period reached the prompt


def test_an_invented_number_is_rejected() -> None:
    provider = FakeProvider(
        {
            "profile": "Electrician with 15 years of experience at HRCC.",
            "skills_note": "",
            "refused": False,
        }
    )
    profile, note, error = generate(_cv(), "medium", translator=provider)

    assert (profile, note) == ("", "")
    assert error == "numbers_invented"


def test_markdown_is_rejected() -> None:
    provider = FakeProvider(
        {"profile": "**Electrician** at HRCC.", "skills_note": "", "refused": False}
    )
    assert generate(_cv(), "medium", translator=provider)[2] == "markdown"


def test_thin_cv_is_not_written() -> None:
    provider = FakeProvider({"profile": "x", "skills_note": "", "refused": False})
    assert generate(_cv(experiences=[], skills_en=[]), "medium", translator=provider)[2] == "not_enough_facts"


def test_enrich_route_keeps_the_text_unapproved(client: TestClient) -> None:
    cv = client.post("/api/cvs", json={}).json()
    body = {
        "name_en": "Seng Hour",
        "position_en": "Electrician",
        "skills_en": ["Teamwork"],
        "experiences": [
            {
                "id": "e1",
                "title_en": "Electrician",
                "company": "HRCC",
                "start": "2020",
                "end": "2024",
                "description_en": "Installed wiring.",
                "approved": True,
            }
        ],
    }
    assert client.put(f"/api/cvs/{cv['id']}", json=body).status_code == 200

    import app.routers.enrich as route

    original = route.generate
    route.generate = lambda out, level: (  # type: ignore[assignment]
        "Electrician at HRCC, installing wiring.",
        "Teamwork shown while installing wiring.",
        "",
    )
    try:
        response = client.post(f"/api/cvs/{cv['id']}/enrich", json={"level": "medium"})
    finally:
        route.generate = original  # type: ignore[assignment]

    assert response.status_code == 200, response.text
    payload = response.json()
    assert payload["available"] is True
    out = payload["cv"]
    assert out["profile_en"].startswith("Electrician at HRCC")
    assert out["skills_note_en"].startswith("Teamwork shown")
    assert out["detail_level"] == "medium"
    # The generated paragraph is still needs-review until the volunteer approves it.
    assert out["review_approvals"]["contact-profile"] is False

    approve = client.post(f"/api/cvs/{cv['id']}/translations/contact-profile/approve")
    assert approve.status_code == 200, approve.text
    assert approve.json()["review_approvals"]["contact-profile"] is True


def test_low_detail_is_refused_by_the_route(client: TestClient) -> None:
    cv = client.post("/api/cvs", json={}).json()
    response = client.post(f"/api/cvs/{cv['id']}/enrich", json={"level": "low"})
    assert response.status_code == 200
    assert response.json()["available"] is False
