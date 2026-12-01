"""Tests for the spreadsheet import: parsing, defaults, and the route."""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.ai.provider import NoopTranslator
from app.import_cv import (
    DEFAULT_REFERENCE,
    MAX_JOBS_IN_PROMPT,
    ImportPerson,
    build_update,
    extract_person,
    trim_row,
)

ROW = """Name\tGender\tDOB\tPhone\tAddress\tEducation\tWork\t2nd\t3rd\tCerts\tLangs\tReference\tRecommendation\tPosition\tSoft skills
Seng Hour\tMale\t08.07.1987\t0883364466\tSandaor Village\t1999-2002 Primary School
2007-2009 High School\t2009-2010 Garment Factory Worker
2019-2025 Machine Operator\t\t\t2008 Basic Computer
12.10.2014 Driving Certificate\tKorean a little
English a little\tHem Chankanha Farmer 0883364466\t\t\t"""

PERSON_JSON = {
    "name_km": "សេង ហួរ",
    "name_en": "Seng Huor",
    "gender": "Male",
    "birth_date": "8 July 1987",
    "phone": "0883364466",
    "email": "",
    "address_km": "ភូមិសណ្ដោរ",
    "address_en": "Sandaor Village",
    "position_km": "",
    "position_en": "",
    "recommendation": "",
    "experiences": [
        {
            "start": "2009",
            "end": "2010",
            "current": False,
            "title_en": "Garment Factory Worker",
            "company": "",
            "location": "",
            "description_km": "ធ្វើការរោងចក្រ",
            "description_en": "Worked in a garment factory.",
        }
    ],
    "education": [
        {
            "start": "1999",
            "end": "2002",
            "level": "Primary",
            "institution": "Ang Serei Primary School",
            "field": "",
            "description": "",
        }
    ],
    "certificates": [
        {"date": "2008", "name": "Basic Computer", "provider": ""},
        {"date": "12 October 2014", "name": "Driving Certificate", "provider": ""},
    ],
    "skills": ["Teamwork", "Time management"],
    "languages": [
        {"name": "Korean", "proficiency": "Basic"},
        {"name": "English", "proficiency": "Basic"},
    ],
    "reference": {"name": "Hem Chankanha", "occupation": "Farmer", "phone": "0883364466"},
}


class JsonProvider:
    """A provider that returns one fixed JSON object."""

    name = "fake"

    def __init__(self, payload: dict | None = None, code: str = "") -> None:
        self.payload = payload if payload is not None else PERSON_JSON
        self.code = code
        self.calls = 0
        self.prompts: list[str] = []

    def complete_json(self, system: str, user: str, **_kwargs) -> tuple[dict | None, str]:
        self.calls += 1
        self.prompts.append(user)
        if self.code:
            return None, self.code
        return self.payload, ""


def test_extract_builds_the_whole_person() -> None:
    provider = JsonProvider()

    person, code = extract_person(ROW, translator=provider)  # type: ignore[arg-type]

    assert code == ""
    assert person is not None
    assert provider.calls == 1
    update = build_update(person)
    assert update.name_km == "សេង ហួរ"
    assert update.name_en == "Seng Huor"
    assert update.birth_date == "8 July 1987"
    assert update.gender == "Male"
    assert len(update.experiences) == 1
    assert update.experiences[0].result_type == "ai"
    assert update.experiences[0].approved is False
    assert update.experiences[0].source_snapshot == "ធ្វើការរោងចក្រ"
    assert [c.name for c in update.certificates] == ["Basic Computer", "Driving Certificate"]


def test_khmer_is_added_first_and_never_duplicated() -> None:
    person = ImportPerson.model_validate(
        {**PERSON_JSON, "languages": [{"name": "Khmer", "proficiency": "Native"}, {"name": "Korean", "proficiency": "Basic"}]}
    )

    update = build_update(person)

    assert [(item.name, item.proficiency) for item in update.languages] == [
        ("Khmer", "Native"),
        ("Korean", "Basic"),
    ]


def test_default_reference_comes_first_and_its_duplicate_is_skipped() -> None:
    person = ImportPerson.model_validate(PERSON_JSON)

    update = build_update(person)
    assert [item.name for item in update.references] == ["Seang Mengsang", "Hem Chankanha"]
    assert update.references[0].relationship == "HRCC"

    duplicate = ImportPerson.model_validate(
        {**PERSON_JSON, "reference": {"name": "seang mengsang", "occupation": "", "phone": ""}}
    )
    only_default = build_update(duplicate)
    assert [item.name for item in only_default.references] == [DEFAULT_REFERENCE["name"]]


def test_reference_override_replaces_the_default() -> None:
    person = ImportPerson.model_validate(PERSON_JSON)

    update = build_update(
        person,
        {"name": "Sok Dara", "relationship": "Coordinator", "phone": "012 345 678"},
    )

    assert update.references[0].name == "Sok Dara"
    assert update.references[0].relationship == "Coordinator"
    assert update.references[0].phone == "012 345 678"


def test_unreadable_json_is_a_code_not_a_crash() -> None:
    person, code = extract_person(ROW, translator=JsonProvider(code="malformed_response"))  # type: ignore[arg-type]

    assert person is None
    assert code == "malformed_response"


def test_missing_provider_is_reported() -> None:
    person, code = extract_person(ROW, translator=NoopTranslator())

    assert person is None
    assert code == "provider_disabled"


def test_empty_row_never_calls_the_provider() -> None:
    provider = JsonProvider()

    person, code = extract_person("   ", translator=provider)  # type: ignore[arg-type]

    assert person is None
    assert code == "empty_row"
    assert provider.calls == 0


def test_import_route_creates_a_reviewable_draft(
    client: TestClient, monkeypatch
) -> None:
    provider = JsonProvider()
    monkeypatch.setattr("app.import_cv._build_translator", lambda settings: provider)

    response = client.post("/api/cvs/import", json={"row": ROW})

    assert response.status_code == 201, response.text
    body = response.json()["cv"]
    assert body["status"] == "Draft"
    assert body["name_en"] == "Seng Huor"
    assert body["name_km"] == "សេង ហួរ"
    assert body["position_en"] == ""
    assert [item["name"] for item in body["languages"]][0] == "Khmer"
    assert [item["name"] for item in body["references"]] == ["Seang Mengsang", "Hem Chankanha"]
    assert body["experiences"][0]["approved"] is False
    # Every binding exists but none is approved: the CV cannot be completed yet.
    assert body["review_approvals"]
    assert not any(body["review_approvals"].values())


def test_import_route_reports_a_provider_failure(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.import_cv._build_translator",
        lambda settings: JsonProvider(code="provider_unreachable"),
    )

    response = client.post("/api/cvs/import", json={"row": ROW})

    # An unreachable provider is a service problem, not a bad request, so the
    # route answers 503 and keeps the machine-readable code for the UI.
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "provider_unreachable"


def test_import_route_rejects_an_empty_paste(client: TestClient) -> None:
    response = client.post("/api/cvs/import", json={"row": ""})

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "empty_row"


def test_import_route_fills_skills_when_the_model_returns_none(
    client: TestClient, monkeypatch
) -> None:
    provider = JsonProvider(payload={**PERSON_JSON, "skills": []})
    monkeypatch.setattr("app.import_cv._build_translator", lambda settings: provider)

    response = client.post("/api/cvs/import", json={"row": ROW})

    assert response.status_code == 201, response.text
    assert response.json()["cv"]["skills_en"], "an empty soft-skill list must fall back"


def test_missing_soft_skills_fall_back_to_the_product_list() -> None:
    for blank in ([], [""], ["   "]):
        person = ImportPerson.model_validate({**PERSON_JSON, "skills": blank})

        update = build_update(person)

        assert update.skills_en, f"blank skills {blank!r} must fall back"
        assert "Teamwork" in update.skills_en


def test_a_nameless_answer_creates_nothing() -> None:
    provider = JsonProvider(payload={"experiences": [], "education": []})

    person, code = extract_person(ROW, translator=provider)  # type: ignore[arg-type]

    assert person is None
    assert code == "row_unreadable"


def test_nulls_from_the_model_do_not_throw_the_row_away() -> None:
    provider = JsonProvider(
        payload={
            **PERSON_JSON,
            "email": None,
            "position_en": None,
            "experiences": None,
            "skills": [None],
        }
    )

    person, code = extract_person(ROW, translator=provider)  # type: ignore[arg-type]

    assert code == ""
    assert person is not None
    assert person.email == ""
    assert person.experiences == []
    assert person.skills == [""]
    assert build_update(person).name_en == "Seng Huor"


def test_a_whitespace_certificate_is_kept_when_it_has_any_field() -> None:
    person = ImportPerson.model_validate(
        {**PERSON_JSON, "certificates": [{"date": "", "name": "   ", "provider": "ITI"}]}
    )

    update = build_update(person)

    assert len(update.certificates) == 1
    assert update.certificates[0].organization == "ITI"


def test_import_keeps_a_new_template_instead_of_falling_back_to_modern(
    client: TestClient, monkeypatch
) -> None:
    provider = JsonProvider()
    monkeypatch.setattr("app.import_cv._build_translator", lambda settings: provider)

    response = client.post("/api/cvs/import", json={"row": ROW, "template": "navy"})

    assert response.status_code == 201, response.text
    assert response.json()["cv"]["template"] == "navy"


def _long_row(jobs: int) -> str:
    header = "Name\tGender\tDOB\tPhone\tAddress\tEducation\tWork"
    lines = [header, "Seng Hour\tMale\t08.07.1987\t0883364466\tSandaor Village\t1999-2002 Primary School"]
    lines += [f"{2000 + i}-{2001 + i} Factory work at line {i}" for i in range(jobs)]
    return "\n".join(lines)


def test_a_small_row_is_sent_untouched() -> None:
    text = "2010-2013 Bakan High School\n2018-2020 Factory work"

    assert trim_row(text) == (text, 0)


def test_a_very_long_row_keeps_its_newest_jobs_and_counts_the_rest() -> None:
    """70 jobs took 121.8s against the real gateway; 12 fit the budget."""
    text = _long_row(70)

    trimmed, dropped = trim_row(text)

    assert dropped == 70 - MAX_JOBS_IN_PROMPT
    assert "Factory work at line 69" in trimmed
    assert "Factory work at line 0" not in trimmed
    # The header and the school line are not job lines: they always stay.
    assert "Sandaor Village" in trimmed
    assert "Primary School" in trimmed


def test_trimming_keeps_school_lines_even_when_the_row_is_long() -> None:
    text = _long_row(30) + "\n2010-2013 Bakan High School\n2008-2010 Computer course"

    trimmed, _dropped = trim_row(text)

    assert "Bakan High School" in trimmed


def test_extract_person_reports_how_many_job_lines_were_left_out() -> None:
    provider = JsonProvider()

    person, code = extract_person(_long_row(40), translator=provider)  # type: ignore[arg-type]

    assert code == ""
    assert person is not None
    assert person.truncated_jobs == 40 - MAX_JOBS_IN_PROMPT
    assert "Factory work at line 0" not in provider.prompts[0]
    assert "Factory work at line 39" in provider.prompts[0]


def test_import_response_carries_the_dropped_count(client: TestClient, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.import_cv._build_translator", lambda settings: JsonProvider()
    )

    body = client.post("/api/cvs/import", json={"row": ROW}).json()

    assert body["dropped_jobs"] == 0
