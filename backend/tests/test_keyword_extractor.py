"""Tests for bilingual (Khmer + English) job keyword extraction."""

from __future__ import annotations

import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
if str(BACKEND_ROOT) not in sys.path:
    sys.path.insert(0, str(BACKEND_ROOT))

from app.keyword_extractor import extract_job_keywords  # noqa: E402


def test_khmer_qc_officer_keywords() -> None:
    kw = extract_job_keywords(
        title="QC Officer",
        qualifications=(
            "• បញ្ចប់បរិញ្ញាបត្រ ឬសញ្ញាបត្រជាន់ខ្ពស់ផ្នែក វិទ្យាសាស្ត្រអាហារ បច្ចេកវិទ្យាអាហារ កសិកម្ម "
            "ក្សេត្រសាស្ត្រ ជីវវិទ្យា Quality Management ឬជំនាញពាក់ព័ន្ធ។\n"
            "• មានបទពិសោធន៍ 1–2 ឆ្នាំក្នុង Quality Control, Food Safety, Agriculture, Food Processing ឬ Fresh Produce។\n"
            "• មានចំណេះដឹងអំពី GAP, GMP, HACCP និង Food Hygiene។\n"
            "• មានជំនាញប្រើប្រាស់ Microsoft Word និង Excel។\n"
            "• មានជំនាញរៀបចំរបាយការណ៍ និងឯកសារ។\n"
            "• អាចទំនាក់ទំនងជាភាសាអង់គ្លេសកាន់តែប្រសើរ។"
        ),
        responsibilities=(
            "• ត្រួតពិនិត្យគុណភាពបន្លែពេលទទួលចូល\n"
            "• ធានាការអនុវត្តគោលការណ៍ ចូលមុន ចេញមុន (FIFO/FEFO)\n"
            "• ត្រួតពិនិត្យសីតុណ្ហភាព និងសំណើម\n"
            "• របាយការណ៍ត្រួតពិនិត្យគុណភាពប្រចាំថ្ងៃ"
        ),
        category="Engineering, Construction & Technical",
    )

    assert "Bachelor's Degree" in kw.education
    assert "Master's Degree" in kw.education
    assert kw.experience == ["1-2 Years' Experience"]
    assert "Khmer" in kw.languages
    assert "English" in kw.languages
    for field in ("Food Science", "Food Technology", "Agriculture", "Agronomy", "Biology", "Quality Management"):
        assert field in kw.education_fields
    for skill in ("Excel", "Word", "GAP", "GMP", "HACCP", "Food Hygiene", "Food Safety", "Quality Control", "FIFO", "Report Writing"):
        assert skill in kw.skills
    assert "Daily QC Reporting" in kw.duty_keywords
    assert kw.inferred_note == ""


def test_operation_coordinator_keywords() -> None:
    kw = extract_job_keywords(
        title="Operation Coordinator",
        qualifications=(
            "• University-level study in Business Administration, Operations or related field; current students considered\n"
            "• Minimum 1 year in operations coordination, service delivery or administrative support\n"
            "• Strong documentation, scheduling and organization skills\n"
            "• Accurate data entry, spreadsheet and KPI reporting skills\n"
            "• Understanding of SOPs, service quality and safety checks\n"
            "• Clear communication across HQ and multiple station teams\n"
            "• Ability to track faults, complaints and follow-up deadlines"
        ),
        responsibilities=(
            "• Check daily station readiness and service activities\n"
            "• Log station faults and incidents promptly in CMS\n"
            "• Coordinate technician dispatch within applicable SLAs\n"
            "• Submit weekly KPI summaries to Territory Manager / COO"
        ),
        category="Logistics, Warehouse & Driver",
    )

    assert "Bachelor's Degree" in kw.education
    assert kw.experience == ["1 Year's Experience"]
    assert "Business Administration" in kw.education_fields
    assert "Operations" in kw.education_fields
    for skill in ("Spreadsheets", "CMS", "SOP Compliance", "KPI Reporting", "Documentation", "Scheduling", "Fault Tracking", "Complaint Handling", "SLA Management"):
        assert skill in kw.skills
    assert "Station Readiness" in kw.duty_keywords
    assert "Incident Logging" in kw.duty_keywords
    assert "Technician Dispatch" in kw.duty_keywords


def test_duties_only_infers_education_and_experience() -> None:
    kw = extract_job_keywords(
        title="Warehouse Assistant",
        qualifications="",
        responsibilities="• រៀបចំស្តុកក្នុងឃ្លាំង និងត្រួតពិនិត្យ FIFO",
        category="Logistics, Warehouse & Driver",
    )

    assert kw.inferred_note.startswith("Education and experience inferred from duties")
    assert kw.education == ["High School / Vocational"]
    assert kw.experience == ["Logistics, Warehouse & Driver"]
    assert "Khmer" in kw.languages


def test_detects_soft_skills_and_school_levels() -> None:
    kw = extract_job_keywords(
        title="Team Leader",
        qualifications="• Primary school or Grade 12\n• Collaborate across teams",
        responsibilities="• Lead and supervise daily station operations",
        category="Operations",
    )
    assert "Primary School" in kw.education
    assert "High School / Vocational" in kw.education
    assert "Team Leader" in kw.skills
    assert "Collaboration" in kw.skills
