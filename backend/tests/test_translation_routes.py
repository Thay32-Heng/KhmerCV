"""Route-level tests for the provider seam.

These prove the HTTP surface cannot write a CV field when generation fails, and
that the status endpoint describes configuration without leaking the key.
"""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from app.ai.provider import ProviderResult

UNMATCHED_KHMER = "គ្រូបង្រៀនភាសាអង់គ្លេសនៅសាលាឯកជន"
MATCHED_POSITION = "ជំនួយការរដ្ឋបាល"


def _new_cv(client: TestClient, **fields: str) -> str:
    created = client.post("/api/cvs", json={})
    assert created.status_code == 201
    cv_id = created.json()["id"]
    if fields:
        updated = client.put(f"/api/cvs/{cv_id}", json=fields)
        assert updated.status_code == 200, updated.text
    return cv_id


def test_ai_status_is_inert_by_default(client: TestClient) -> None:
    response = client.get("/api/ai/status")

    assert response.status_code == 200
    body = response.json()
    assert body["provider"] == "none"
    assert body["configured"] is False
    assert "api_key" not in body


def test_generate_without_provider_writes_nothing(client: TestClient) -> None:
    cv_id = _new_cv(client, position_km=UNMATCHED_KHMER)

    response = client.post(f"/api/cvs/{cv_id}/translations/contact-position/generate")

    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False
    assert body["cv"] is None
    assert "Nothing was generated" in body["message"]

    after = client.get(f"/api/cvs/{cv_id}").json()
    assert after["position_en"] == ""


def test_generate_romanises_candidate_names(client: TestClient) -> None:
    cv_id = _new_cv(client, name_km="សុខា ចាន់")

    response = client.post(f"/api/cvs/{cv_id}/translations/contact-name/generate")

    # No provider is configured in tests, so nothing is generated — but the name
    # is no longer refused outright; a configured provider may romanise it.
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available"] is False
    assert "provider" in body["message"].lower()


def test_generate_offline_falls_back_to_a_documented_sample(client: TestClient) -> None:
    cv_id = _new_cv(client, position_km=MATCHED_POSITION)

    response = client.post(
        f"/api/cvs/{cv_id}/translations/contact-position/generate?allow_sample=true"
    )

    assert response.status_code == 200
    body = response.json()
    assert body["available"] is True
    assert body["result_type"] == "prototype"
    assert "not a real translation" in body["message"]

    after = client.get(f"/api/cvs/{cv_id}").json()
    assert after["position_en"] == "Administrative Assistant"
    binding = after["translations"]["contact-position"]
    assert binding["result_type"] == "prototype"
    assert binding["state"] == "needs_review"


def test_offline_sample_requires_an_explicit_opt_in(client: TestClient) -> None:
    cv_id = _new_cv(client, position_km=MATCHED_POSITION)

    response = client.post(f"/api/cvs/{cv_id}/translations/contact-position/generate")

    assert response.status_code == 200
    assert response.json()["available"] is False
    after = client.get(f"/api/cvs/{cv_id}").json()
    assert after["position_en"] == ""


def test_a_rejected_provider_result_never_overwrites_existing_english(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    cv_id = _new_cv(
        client,
        position_km=UNMATCHED_KHMER,
        position_en="English written and approved by the volunteer",
    )

    class KhmerLeakingTranslator:
        name = "fake"

        def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
            return ProviderResult(ok=True, text="Worked as សន្តិសុខ", provider=self.name)

    monkeypatch.setattr("app.translation.default_translator", lambda: KhmerLeakingTranslator())

    response = client.post(f"/api/cvs/{cv_id}/translations/contact-position/generate")

    assert response.status_code == 200
    body = response.json()
    assert body["available"] is False
    assert body["cv"] is None
    after = client.get(f"/api/cvs/{cv_id}").json()
    assert after["position_en"] == "English written and approved by the volunteer"


class _FixedProvider:
    """A provider that answers with one fixed sentence."""

    name = "fixed"

    def __init__(self, text: str) -> None:
        self.text = text

    def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
        return ProviderResult(ok=True, text=self.text, provider=self.name)


def test_provenance_survives_an_ordinary_save(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.translation.default_translator", lambda: _FixedProvider("Production Assistant")
    )
    cv_id = _new_cv(client, position_km="ជំនួយការផលិតកម្ម")
    assert client.post(f"/api/cvs/{cv_id}/translations/contact-position/generate").status_code == 200

    # A normal wizard save sends the whole CV back, including the generated text.
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={"position_km": "ជំនួយការផលិតកម្ម", "position_en": "Production Assistant"},
    )
    assert saved.status_code == 200, saved.text

    binding = client.get(f"/api/cvs/{cv_id}").json()["translations"]["contact-position"]
    assert binding["result_type"] == "ai"
    assert binding["is_demo_output"] is False


def test_editing_khmer_and_english_together_makes_it_manual(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(
        "app.translation.default_translator", lambda: _FixedProvider("Production Assistant")
    )
    cv_id = _new_cv(client, position_km="ជំនួយការផលិតកម្ម")
    assert client.post(f"/api/cvs/{cv_id}/translations/contact-position/generate").status_code == 200

    # Both fields change in one save: the new English is the volunteer's own words,
    # and calling it AI-generated would be just as wrong as the reverse.
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={"position_km": "អ្នកគ្រប់គ្រងឃ្លាំង", "position_en": "Warehouse Supervisor"},
    )
    assert saved.status_code == 200, saved.text

    binding = client.get(f"/api/cvs/{cv_id}").json()["translations"]["contact-position"]
    assert binding["result_type"] == "manual"
    assert binding["is_demo_output"] is False


def test_editing_only_the_khmer_keeps_the_english_usable(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.translation.default_translator", lambda: _FixedProvider("Production Assistant")
    )
    cv_id = _new_cv(client, position_km="ជំនួយការផលិតកម្ម")
    assert client.post(f"/api/cvs/{cv_id}/translations/contact-position/generate").status_code == 200

    # Only the Khmer moved; the English sentence is still the model's, and it stays
    # linked to the text it now sits beside instead of being invalidated.
    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={"position_km": "អ្នកគ្រប់គ្រងឃ្លាំង", "position_en": "Production Assistant"},
    )
    assert saved.status_code == 200, saved.text

    binding = client.get(f"/api/cvs/{cv_id}").json()["translations"]["contact-position"]
    assert binding["result_type"] == "ai"
    assert binding["source_snapshot"] == "អ្នកគ្រប់គ្រងឃ្លាំង"
