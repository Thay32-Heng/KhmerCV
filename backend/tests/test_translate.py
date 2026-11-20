"""In-place translation for single-language fields (education, certificates)."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.ai.provider import ProviderResult

SCHOOL_KHMER = "វិទ្យាល័យបាកាន"
SCHOOL_EN = "Bakan High School"


class FixedTranslator:
    name = "fake"

    def __init__(self, text: str = "", code: str = "") -> None:
        self.text = text
        self.code = code
        self.calls: list[tuple[str, str, str]] = []

    def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
        self.calls.append((field_key, source, mode))
        if self.code:
            return ProviderResult(ok=False, code=self.code, provider=self.name)
        return ProviderResult(ok=True, text=self.text, provider=self.name)


def _use(monkeypatch, provider: FixedTranslator) -> None:
    monkeypatch.setattr("app.translation.default_translator", lambda: provider)


def test_translate_returns_english_and_names_the_field(
    client: TestClient, monkeypatch
) -> None:
    provider = FixedTranslator(text=SCHOOL_EN)
    _use(monkeypatch, provider)

    response = client.post(
        "/api/translate", json={"text": SCHOOL_KHMER, "kind": "education-institution"}
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["available"] is True
    assert body["english"] == SCHOOL_EN
    # The model must be told this is a school name, not an experience line.
    assert provider.calls[0][0] == "education-institution"


def test_translate_refuses_english_input(client: TestClient, monkeypatch) -> None:
    _use(monkeypatch, FixedTranslator(text="unused"))

    body = client.post(
        "/api/translate", json={"text": "Bakan High School", "kind": "education-institution"}
    ).json()

    assert body["available"] is False
    assert "no Khmer text" in body["message"]


def test_translate_reports_an_inert_provider(client: TestClient) -> None:
    """No provider configured: an honest message, never a half-written field."""
    body = client.post(
        "/api/translate", json={"text": SCHOOL_KHMER, "kind": "education-institution"}
    ).json()

    assert body["available"] is False
    assert "provider" in body["message"].lower()


def test_translate_rejects_a_result_that_keeps_khmer(
    client: TestClient, monkeypatch
) -> None:
    _use(monkeypatch, FixedTranslator(text=f"{SCHOOL_EN} {SCHOOL_KHMER}"))

    body = client.post(
        "/api/translate", json={"text": SCHOOL_KHMER, "kind": "education-institution"}
    ).json()

    assert body["available"] is False
    assert "Khmer" in body["message"]


def test_an_unknown_kind_falls_back_instead_of_echoing_the_key(
    client: TestClient, monkeypatch
) -> None:
    provider = FixedTranslator(text=SCHOOL_EN)
    _use(monkeypatch, provider)

    response = client.post("/api/translate", json={"text": SCHOOL_KHMER, "kind": "nonsense"})

    assert response.status_code == 200
    assert provider.calls[0][0] == "education-description"


def test_the_khmer_original_survives_a_save(client: TestClient, monkeypatch) -> None:
    """The English replaces the Khmer in the same column, so the snapshot is the
    only copy of the volunteer's own words: it must come back after a reload."""
    created = client.post("/api/cvs", json={})
    cv_id = created.json()["id"]

    saved = client.put(
        f"/api/cvs/{cv_id}",
        json={
            "education": [
                {
                    "id": "edu-1",
                    "start": "2010",
                    "end": "2013",
                    "institution": SCHOOL_EN,
                    "level": "Grade 12",
                    "field": "",
                    "description": "",
                }
            ],
            "translations": {
                "education:edu-1:institution": {
                    "source_snapshot": SCHOOL_KHMER,
                    "state": "success",
                    "result_type": "ai",
                }
            },
        },
    )
    assert saved.status_code == 200, saved.text

    reloaded = client.get(f"/api/cvs/{cv_id}").json()
    binding = reloaded["translations"]["education:edu-1:institution"]
    assert binding["source_snapshot"] == SCHOOL_KHMER
    assert reloaded["education"][0]["institution"] == SCHOOL_EN


def test_restoring_the_khmer_drops_the_binding(client: TestClient) -> None:
    created = client.post("/api/cvs", json={})
    cv_id = created.json()["id"]
    client.put(
        f"/api/cvs/{cv_id}",
        json={
            "education": [{"id": "edu-1", "institution": SCHOOL_EN}],
            "translations": {
                "education:edu-1:institution": {
                    "source_snapshot": SCHOOL_KHMER,
                    "state": "success",
                }
            },
        },
    )

    client.put(
        f"/api/cvs/{cv_id}",
        json={"education": [{"id": "edu-1", "institution": SCHOOL_KHMER}]},
    )

    reloaded = client.get(f"/api/cvs/{cv_id}").json()
    assert "education:edu-1:institution" not in reloaded["translations"]
    assert reloaded["education"][0]["institution"] == SCHOOL_KHMER
