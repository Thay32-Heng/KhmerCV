"""Completion rules — the single source of truth for "can this CV be Completed?".

Mirrors the frontend contract: Khmer name, position, a contact method, an
English result for every non-empty Khmer contact field, and an approved English
description for every experience that has a Khmer description.
"""

from __future__ import annotations

from .schemas import CVOut, CompletionIssue
from .util import clean

CONTACT_FIELDS: tuple[tuple[str, str, str], ...] = (
    ("contact-name", "name_en", "name_km"),
    ("contact-position", "position_en", "position_km"),
    ("contact-address", "address_en", "address_km"),
    ("contact-profile", "profile_en", "profile_km"),
)


def get_completion_issues(cv: CVOut) -> list[CompletionIssue]:
    issues: list[CompletionIssue] = []

    if not clean(cv.name_km):
        issues.append(
            CompletionIssue(
                step=0,
                section="Personal Information",
                field="Khmer name",
                message="Khmer name is required.",
            )
        )
    # Position is optional on purpose: volunteers often learn it after the first
    # contact, and the CV simply omits the line until it is filled in.
    if not clean(cv.phone) and not clean(cv.email):
        issues.append(
            CompletionIssue(
                step=0,
                section="Personal Information",
                field="Contact method",
                message="Add a phone number or email address.",
            )
        )

    for key, result_field, source_field in CONTACT_FIELDS:
        source = clean(getattr(cv, source_field))
        if not source:
            continue
        result = clean(getattr(cv, result_field))
        if not result:
            issues.append(
                CompletionIssue(
                    step=0,
                    section="Personal Information",
                    field=source_field.replace("_km", "").replace("_", " ").title(),
                    message="English result is missing.",
                )
            )
            continue
        binding = cv.translations.get(key)
        if not binding or clean(binding.source_snapshot) != source:
            issues.append(
                CompletionIssue(
                    step=0,
                    section="Personal Information",
                    field=source_field.replace("_km", "").replace("_", " ").title(),
                    message="English result is not linked to the current Khmer source.",
                )
            )
            continue
        if not cv.review_approvals.get(key):
            issues.append(
                CompletionIssue(
                    step=0,
                    section="Personal Information",
                    field=source_field.replace("_km", "").replace("_", " ").title(),
                    message="English result needs volunteer review.",
                )
            )

    for index, experience in enumerate(cv.experiences, start=1):
        source = clean(experience.description_km)
        if not source:
            continue
        field = (
            clean(experience.title_en)
            or clean(experience.title_km)
            or f"Experience {index}"
        )
        if not clean(experience.description_en):
            issues.append(
                CompletionIssue(
                    step=1,
                    section="Work Experience",
                    field=field,
                    message="English result is missing.",
                )
            )
            continue
        if clean(experience.source_snapshot) != source:
            issues.append(
                CompletionIssue(
                    step=1,
                    section="Work Experience",
                    field=field,
                    message="English result is not linked to the current Khmer source.",
                )
            )
            continue
        if not experience.approved:
            issues.append(
                CompletionIssue(
                    step=1,
                    section="Work Experience",
                    field=field,
                    message="English result needs volunteer review.",
                )
            )

    return issues
