"""The four matching layers and the rules that keep them honest.

These are unit tests on the scoring function itself: no client, no database.
They pin the layer weights, the hard/soft split inside a listing's ``skills``
field, the years rule and the education ladder.
"""

from __future__ import annotations

from app.matching import (
    CATEGORY_ORDER,
    calculate_match,
    experience_years,
    is_soft_skill,
)
from app.schemas import (
    CVOut,
    Certificate,
    Education,
    Experience,
    JobListingOut,
    JobRequirements,
    Language,
)


def _cv(**overrides) -> CVOut:
    """A Grade-12 candidate with four years of work, like a migrant CV."""
    base = dict(
        id="cv-test",
        created_at="2026-11-29T00:00:00Z",
        updated_at="2026-11-29T00:00:00Z",
        name_en="Test Candidate",
        skills_en=["Teamwork", "Microsoft Excel"],
        experiences=[
            Experience(
                id="e1",
                title_en="Packaging and Quality Control Operator",
                title_km="",
                description_en="Checked finished packages for defects and expiry dates.",
                description_km="",
                start="2023",
                end="2025",
            ),
            Experience(
                id="e2",
                title_en="Credit Officer",
                title_km="",
                description_en="Assessed loan applications.",
                description_km="",
                start="2016",
                end="2018",
            ),
        ],
        education=[
            Education(
                id="d1",
                level="Secondary school",
                field="",
                description="Chan Krisna Highschool 2006-2009",
            )
        ],
        languages=[Language(id="l1", name="Khmer", proficiency="Native")],
        certificates=[
            Certificate(
                id="c1",
                name="Electrical Engineering Level C1",
                organization="HRCC",
                date="2026-09",
                description="Short course in electrical engineering.",
            )
        ],
    )
    base.update(overrides)
    return CVOut(**base)


def _job(**requirements) -> JobListingOut:
    return JobListingOut(
        id="job-test",
        title="Test opening",
        company="Test company",
        created_at="2026-11-29T00:00:00Z",
        updated_at="2026-11-29T00:00:00Z",
        requirements=JobRequirements(**requirements),
    )


def _category(result, key: str):
    return next(item for item in result.category_scores if item.key == key)


def test_four_layers_and_their_weights() -> None:
    assert [(key, weight) for key, _label, weight in CATEGORY_ORDER] == [
        ("experience", 60),
        ("languages", 20),
        ("education", 15),
        ("skills", 5),
    ]
    assert sum(weight for _key, _label, weight in CATEGORY_ORDER) == 100


def test_hard_skill_scores_inside_work_experience() -> None:
    result = calculate_match(_cv(), _job(skills=["Microsoft Excel"]))

    experience = _category(result, "experience")
    assert (experience.matched, experience.total) == (1, 1)
    # The same requirement must not also be counted in the 5% soft-skill layer.
    assert _category(result, "skills").total == 0
    assert result.percentage == 100


def test_soft_skill_scores_in_the_five_percent_layer() -> None:
    result = calculate_match(_cv(), _job(skills=["Teamwork"]))

    soft = _category(result, "skills")
    assert (soft.matched, soft.total, soft.weight) == (1, 1, 5)
    assert _category(result, "experience").total == 0


def test_soft_skill_words_are_recognised() -> None:
    assert is_soft_skill("Effective Communication")
    assert is_soft_skill("Problem-Solving")
    assert not is_soft_skill("Microsoft Excel")
    assert not is_soft_skill("Customer Service")


def test_years_are_computed_from_the_cv_dates() -> None:
    assert experience_years(_cv(), current_year=2026) == 4.0


def test_overlapping_experience_periods_are_not_counted_twice() -> None:
    candidate = _cv(
        experiences=[
            Experience(
                id="e1",
                title_en="Role A",
                start="2018",
                end="2022",
            ),
            Experience(
                id="e2",
                title_en="Role B",
                start="2020",
                end="2024",
            ),
        ]
    )

    assert experience_years(candidate, current_year=2026) == 6.0


def test_years_requirement_is_checked_against_the_dates() -> None:
    met = calculate_match(
        _cv(), _job(experience=["2+ years experience"]), current_year=2026
    )
    assert _category(met, "experience").matched == 1
    assert "4 years on CV" in met.matched[0]

    missed = calculate_match(
        _cv(), _job(experience=["5 years of relevant experience"]), current_year=2026
    )
    assert _category(missed, "experience").matched == 0
    assert "4 years on CV" in missed.missing[0]


def test_category_items_are_the_same_requirements_used_for_the_count() -> None:
    result = calculate_match(
        _cv(),
        _job(
            experience=["5 years of relevant experience"],
            skills=["Microsoft Excel"],
            duty_keywords=["KPI reporting"],
        ),
        current_year=2026,
    )

    work = _category(result, "experience")
    assert work.total == len(work.items)
    assert sum(item.matched for item in work.items) == work.matched
    assert [item.requirement for item in work.items] == [
        "5 years of relevant experience (4 years on CV)",
        "Microsoft Excel",
        "KPI reporting",
    ]
    assert [item.requirement for item in work.items if not item.matched] == [
        "5 years of relevant experience (4 years on CV)",
        "KPI reporting",
    ]


def test_requirement_rows_distinguish_transferable_missing_and_minimum_evidence() -> None:
    result = calculate_match(
        _cv(),
        _job(
            skills=["Google Sheets"],
            experience=["Forklift operation", "5 years of relevant experience"],
        ),
        current_year=2026,
    )
    work = _category(result, "experience")
    evidence = {item.requirement: item.evidence for item in work.items}
    assert evidence["Forklift operation"] == "not_shown"
    assert (
        evidence["5 years of relevant experience (4 years on CV)"]
        == "does_not_meet_minimum"
    )
    assert evidence["Google Sheets"] == "transferable"


def test_education_is_compared_on_a_ladder() -> None:
    degree = calculate_match(_cv(), _job(education=["Bachelor's Degree"]))
    assert _category(degree, "education").matched == 0

    # The CV writes "Highschool" in the school name, which is a high-school level.
    high_school = calculate_match(_cv(), _job(education=["High School"]))
    assert _category(high_school, "education").matched == 1


def test_training_certificate_counts_as_work_experience_evidence() -> None:
    result = calculate_match(_cv(), _job(experience=["Electrical Engineering"]))

    assert _category(result, "experience").matched == 1


def test_only_layers_with_requirements_are_counted() -> None:
    result = calculate_match(_cv(), _job(languages=["Khmer"]))

    assert result.percentage == 100
    assert [item.total for item in result.category_scores] == [0, 1, 0, 0]


def test_duty_keywords_and_synonyms_match_in_work_experience() -> None:
    candidate = _cv(
        skills_en=["Team Leader", "Collaborate", "Excel"],
        experiences=[
            Experience(
                id="e1",
                title_en="Station Assistant",
                description_en="Logged faults in CMS and dispatched technicians to stations.",
                start="2023",
                end="2025",
            )
        ],
    )
    job = _job(
        skills=["Spreadsheets", "Leadership", "Collaboration"],
        duty_keywords=["Incident Logging", "Technician Dispatch"],
    )
    result = calculate_match(candidate, job)

    exp = _category(result, "experience")
    soft = _category(result, "skills")
    assert (exp.matched, exp.total) == (3, 3)
    assert (soft.matched, soft.total) == (2, 2)
    assert result.percentage == 100


def test_new_soft_skill_words_are_recognised() -> None:
    assert is_soft_skill("Collaboration")
    assert is_soft_skill("Team Leader")
    assert is_soft_skill("Accountability")
    assert is_soft_skill("Coaching & Training")
