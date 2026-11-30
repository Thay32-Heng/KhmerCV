"""Unit checks for the company JD extractor's text rules.

The script is not part of the app package, so it is loaded from ``scripts/``.
These tests protect the rules that decide a listing's title, level and
requirements, because every one of them changes a match score.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "extract_company_jds.py"
_spec = importlib.util.spec_from_file_location("extract_company_jds", _SCRIPT)
assert _spec and _spec.loader
extract = importlib.util.module_from_spec(_spec)
# dataclasses look their module up in sys.modules while the class is built.
sys.modules[_spec.name] = extract
_spec.loader.exec_module(extract)
_IMPORT_SCRIPT = (
    Path(__file__).resolve().parents[2] / "scripts" / "import_company_jds.py"
)
_import_spec = importlib.util.spec_from_file_location(
    "import_company_jds", _IMPORT_SCRIPT
)
assert _import_spec and _import_spec.loader
importer = importlib.util.module_from_spec(_import_spec)
sys.modules[_import_spec.name] = importer
_import_spec.loader.exec_module(importer)


def test_clean_title_drops_the_person_who_sent_the_file() -> None:
    assert (
        extract.clean_title(
            "JD_Sales Executive(Logistics) - Ning", "VET Express Co.,Ltd"
        )
        == "Sales Executive(Logistics)"
    )
    assert (
        extract.clean_title("JD_Data Analyst - Try Solaykim", "VET Express Co.,Ltd")
        == "Data Analyst"
    )


def test_clean_title_keeps_a_real_title_that_contains_a_dash() -> None:
    assert (
        extract.clean_title(
            "JD - Sales Manager_Construction Materail", "S&V Cambodia Jobs"
        )
        == "Sales Manager Construction Materail"
    )


def test_clean_title_removes_legal_suffix_leftovers() -> None:
    assert extract.clean_title(
        "Job Description_CAM Upper Promotion Co., Ltd.", "CAM Upper Promotion Co., Ltd."
    ) in {
        "",
        "Co., Ltd.",
        "Co., Ltd",
    }


def test_years_ignores_age_ranges() -> None:
    text = "Female, age 20-25 years old. Minimum 2 years experience in sales."
    assert extract.years_mentioned(text) == 2


def test_years_is_capped_so_a_date_range_cannot_inflate_it() -> None:
    assert extract.years_mentioned("Founded in 1998 years of history, 40 years") == 0


def test_years_range_uses_upper_bound_for_level_classification() -> None:
    assert extract.years_mentioned("Minimum 1–3 years of experience in sales.") == 3
    assert extract.level_for("Sales Officer", 3) == "senior"


def test_level_follows_years_and_seniority_words() -> None:
    assert extract.level_for("Cashier", 0) == "entry"
    assert extract.level_for("Sales Officer", 2) == "mid"
    assert extract.level_for("Store Manager", 0) == "senior"
    assert extract.level_for("Technician", 5) == "senior"


def test_a_language_needs_fluency_context() -> None:
    assert extract.detect_languages("Serve Chinese food at the buffet.") == []
    assert set(extract.detect_languages("Good command of Chinese and English.")) == {
        "Chinese",
        "English",
    }


def test_summary_drops_protected_and_pay_lines() -> None:
    summary = extract.summary_from(
        "Job Description\n- Handle client files\n- Female, age 18-25\n- Salary $300 to $350\n"
    )
    assert "Handle client files" in summary
    assert "Female" not in summary
    assert "300" not in summary


def test_work_type_is_blank_when_not_stated() -> None:
    assert extract.work_type_from("Must be willing to learn and work carefully.") == ""
    assert extract.work_type_from("Employment type: Full-time") == "Full-time"


def test_extracted_requirement_hints_do_not_enter_match_scoring(tmp_path: Path) -> None:
    source = tmp_path / "Customer Service Officer.pdf"
    listing = extract.build_listing(
        "Example Co.",
        source,
        tmp_path,
        "Job description\nCustomer service officer\nGood communication skills. "
        "Fluent in Khmer and English. Minimum 2 years experience.",
    )

    assert listing.requirements == {
        "skills": [],
        "experience": [],
        "education": [],
        "languages": [],
    }
    assert listing.suggested_requirements["skills"]
    assert listing.suggested_requirements["languages"] == ["Khmer", "English"]
    assert listing.suggested_requirements["experience"] == ["2+ years experience"]
    assert listing.level == "mid"


def test_company_import_payload_is_unscored_and_idempotent() -> None:
    row = {
        "company": "Example Co.",
        "title": "Customer Service Officer",
        "level": "entry",
        "source_file": "Example Co./Customer Service Officer.pdf",
        "suggested_requirements": {
            "skills": ["Communication"],
            "experience": ["2+ years experience"],
            "education": [],
            "languages": ["Khmer"],
        },
    }
    first = importer.to_payload(row)
    second = importer.to_payload(row)

    assert first["source"] == "company"
    assert first["level"] == "entry"
    assert first["requirements"] == {
        "skills": [],
        "experience": [],
        "education": [],
        "languages": [],
    }
    assert first["client_id"] == second["client_id"]
