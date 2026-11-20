"""Explainable job matching.

Weights are fixed: Skills 40, Work experience 30, Languages 20, Education 10.
Only categories that actually have requirements are counted, so a listing with
no language requirement cannot be penalised for it.

Personal details are never read: no name, phone, email, address, date of birth,
gender, or photo. The result is a recommendation a volunteer must review.
"""

from __future__ import annotations

import re

from .schemas import CategoryScore, CVOut, JobListingOut, MatchResult

CATEGORY_ORDER: tuple[tuple[str, str, int], ...] = (
    ("skills", "Skills", 40),
    ("experience", "Work experience", 30),
    ("languages", "Languages", 20),
    ("education", "Education", 10),
)

_NON_WORD = re.compile(r"[^a-z0-9\u1780-\u17ff]+")


def normalize(value: str) -> str:
    return _NON_WORD.sub(" ", value.lower()).strip()


def _haystacks(cv: CVOut) -> dict[str, str]:
    return {
        "skills": normalize(" ".join(cv.skills_en)),
        "experience": normalize(
            " ".join(
                " ".join(
                    [
                        item.title_en,
                        item.title_km,
                        item.description_en,
                        item.description_km,
                    ]
                )
                for item in cv.experiences
            )
        ),
        "education": normalize(
            " ".join(
                " ".join([item.level, item.field, item.description])
                for item in cv.education
            )
        ),
        "languages": normalize(" ".join(item.name for item in cv.languages)),
    }


def calculate_match(cv: CVOut, job: JobListingOut) -> MatchResult:
    haystacks = _haystacks(cv)
    requirements = {
        "skills": job.requirements.skills,
        "experience": job.requirements.experience,
        "languages": job.requirements.languages,
        "education": job.requirements.education,
    }

    matched: list[str] = []
    missing: list[str] = []
    categories: list[CategoryScore] = []
    score = 0.0
    available_weight = 0

    for key, label, weight in CATEGORY_ORDER:
        needle_pool = haystacks[key]
        matched_items: list[str] = []
        missing_items: list[str] = []
        for requirement in requirements[key]:
            normalized = normalize(requirement)
            if normalized and normalized in needle_pool:
                matched_items.append(requirement)
                matched.append(f"{label}: {requirement}")
            else:
                missing_items.append(requirement)
                missing.append(f"{label}: {requirement}")
        total = len(requirements[key])
        if total:
            available_weight += weight
            score += weight * (len(matched_items) / total)
        categories.append(
            CategoryScore(
                key=key,
                label=label,
                weight=weight,
                matched=len(matched_items),
                total=total,
                matched_items=matched_items,
                missing_items=missing_items,
                score=round((len(matched_items) / total) * 100) if total else 0,
            )
        )

    percentage = round((score / available_weight) * 100) if available_weight else 0
    return MatchResult(
        job=job,
        percentage=percentage,
        matched=matched,
        missing=missing,
        category_scores=categories,
    )
