"""Completion rules — the single source of truth for "can this CV be Completed?".

Mirrors the frontend contract: a name (Khmer or English), a contact method, and
an English result with a volunteer approval for every field that holds any text.
English is the language that prints, so no Khmer text is ever required.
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

    # English-only CVs are the norm here: a scanned CV arrives in English, so the
    # Khmer spelling is optional and only the name itself is required.
    if not clean(cv.name_km) and not clean(cv.name_en):
        issues.append(
            CompletionIssue(
                step=0,
                section="Personal Information",
                field="Name",
                message="Name is required in Khmer or English.",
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
        result = clean(getattr(cv, result_field))
        # English is the language that prints, so any text at all in the pair —
        # Khmer, English, or both — means the English result must exist and be
        # reviewed. Khmer itself is never required.
        if not source and not result:
            continue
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
        result = clean(experience.description_en)
        # Same rule as the contact pairs: any description at all means the English
        # that prints must exist and be approved. Khmer stays optional.
        if not source and not result:
            continue
        field = (
            clean(experience.title_en)
            or clean(experience.title_km)
            or f"Experience {index}"
        )
        if not result:
            issues.append(
                CompletionIssue(
                    step=1,
                    section="Work Experience",
                    field=field,
                    message="English result is missing.",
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
