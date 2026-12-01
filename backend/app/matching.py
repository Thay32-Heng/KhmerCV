"""Explainable job matching.

Four layers: Work experience & hard skills 60, Languages 20, Education 15,
Soft skills 5. Only categories that actually have requirements are counted, so a
listing with no language requirement cannot be penalised for it.

A listing's ``skills`` field holds both kinds of skill, because that is how the
company-listing editor and the JD extractor fill it. A requirement that reads
like a soft skill is scored in the 5% layer; every other requirement in that
field is a hard skill and is scored inside Work experience, together with the
CV's training certificates. Edit ``SOFT_SKILLS`` to change that split; nothing
else depends on its contents.

Two rules keep the number honest for real CVs:

* ``5 years of relevant experience`` is compared with the years computed from
  the CV's own start/end dates, not searched for as text.
* Education levels are compared on a ladder, so ``Bachelor's Degree`` is never
  satisfied by ``Secondary school`` but ``High School`` is satisfied by a CV
  that writes ``Chan Krisna Highschool``.

Personal details are never read: no name, phone, email, address, date of birth,
gender, or photo. The result is a recommendation a volunteer must review.
"""

from __future__ import annotations

import re
from datetime import date
from typing import cast

from .schemas import (
    CategoryScore,
    CVOut,
    EvidenceStatus,
    JobListingOut,
    MatchResult,
    RequirementPriorityValue,
    RequirementScore,
)

CATEGORY_ORDER: tuple[tuple[str, str, int], ...] = (
    ("experience", "Work experience & hard skills", 60),
    ("languages", "Languages", 20),
    ("education", "Education", 15),
    ("skills", "Soft skills", 5),
)

#: Phrases that make a requirement a soft skill. Anything else in a listing's
#: ``skills`` field is treated as a hard skill and scored with Work experience.
SOFT_SKILLS: tuple[str, ...] = (
    "communication",
    "collaboration",
    "collaborate",
    "teamwork",
    "team work",
    "team player",
    "team leader",
    "team lead",
    "time management",
    "attention to detail",
    "detail oriented",
    "problem solving",
    "adaptability",
    "flexibility",
    "reliability",
    "responsibility",
    "accountability",
    "follow through",
    "leadership",
    "critical thinking",
    "negotiation",
    "interpersonal",
    "creativity",
    "self motivated",
    "willingness to learn",
    "hardworking",
    "organisation",
    "organization",
    "coaching",
    "mentoring",
    "conflict resolution",
    "proactive",
    "multitasking",
    "patience",
    "work ethic",
)

#: Equivalent terms / definitions so CVs written with different wording still match.
SYNONYM_GROUPS: tuple[tuple[str, ...], ...] = (
    ("leadership", "team leader", "team lead", "lead a team", "led a team", "supervise", "supervisor", "staff supervision"),
    ("collaboration", "collaborate", "teamwork", "team work", "team player", "across teams", "cross functional", "partner coordination"),
    ("communication", "communicate", "interpersonal", "interpersonal skills", "ទំនាក់ទំនង"),
    ("organization", "organisation", "organizing", "organize", "file management", "operational files"),
    ("time management", "deadline", "deadlines", "on time", "turnaround", "punctual"),
    ("attention to detail", "detail oriented", "accuracy", "accurate", "data quality"),
    ("problem solving", "troubleshoot", "troubleshooting", "corrective actions", "corrective action", "resolve issues"),
    ("accountability", "responsibility", "follow through", "follow up"),
    ("spreadsheets", "spreadsheet", "excel", "microsoft excel", "ms excel", "google sheets"),
    ("word", "ms word", "microsoft word"),
    ("powerpoint", "ms powerpoint"),
    ("data entry", "enter data", "input data", "record keeping"),
    ("documentation", "documenting", "document control", "maintain records", "maintaining records", "compliance records"),
    ("report writing", "kpi reporting", "kpi summaries", "daily qc reporting", "weekly report"),
    ("kpi data collection", "kpi reporting", "kpi data", "kpi", "performance verification", "performance figures"),
    ("incident logging", "fault tracking", "fault logs", "faults and incidents", "log faults", "issue tracking", "cms"),
    ("complaint handling", "customer complaints", "customer feedback", "complaint closures"),
    ("sop compliance", "sop audits", "sop", "sops", "standard operating procedure", "safety checks"),
    ("roster attendance", "scheduling", "duty rosters", "attendance tracking", "shift schedule"),
    ("refresher training", "coaching training", "coaching", "mentoring", "train staff"),
    ("station readiness", "station operations", "pre dispatch checks", "technician dispatch", "dispatch"),
    ("operations coordination", "coordinate", "service delivery", "administrative support"),
    ("khmer", "ខ្មែរ"),
    ("english", "អង់គ្លេស"),
    ("chinese", "mandarin", "ចិន"),
)

_STOP_WORDS = frozenset({"and", "or", "the", "of", "in", "for", "to", "with", "from", "skills", "skill"})

#: Ordered education ladder; a CV rank satisfies a requirement at or below it.
_EDUCATION_LADDER: tuple[tuple[int, tuple[str, ...]], ...] = (
    (1, ("elementary", "primary")),
    (2, ("secondary", "grade 9", "lower secondary")),
    (3, ("high school", "highschool", "grade 12", "upper secondary")),
    (4, ("short course", "vocational", "certificate", "training")),
    (5, ("associate", "diploma")),
    (6, ("bachelor", "degree", "university")),
    (7, ("master", "mba", "postgraduate")),
    (8, ("phd", "doctorate", "doctoral")),
)

_NON_WORD = re.compile(r"[^a-z0-9\u1780-\u17ff]+")
_YEARS_REQUIREMENT = re.compile(
    r"(\d{1,2})\s*(?:\+|to|-|–)?\s*(\d{1,2})?\s*\+?\s*years?\b", re.IGNORECASE
)
_YEAR = re.compile(r"\b(?:19|20)\d{2}\b")
_PRESENT = re.compile(r"\b(present|current|now|todate)\b", re.IGNORECASE)


def normalize(value: str) -> str:
    return _NON_WORD.sub(" ", value.lower()).strip()


def is_soft_skill(value: str) -> bool:
    text = normalize(value)
    if not text:
        return False
    return any(phrase in text for phrase in SOFT_SKILLS)


def _education_rank(text: str) -> int:
    """Highest education level mentioned, 0 when none is recognised."""
    rank = 0
    for level, phrases in _EDUCATION_LADDER:
        if any(phrase in text for phrase in phrases):
            rank = max(rank, level)
    return rank


def _years_required(requirement: str) -> int | None:
    """The lowest acceptable number of years, when the text states a duration."""
    match = _YEARS_REQUIREMENT.search(requirement)
    if match is None:
        return None
    return int(match.group(1))


def experience_years(cv: CVOut, current_year: int | None = None) -> float:
    """Total non-overlapping years of work recorded on the CV's dates."""
    now = current_year if current_year is not None else date.today().year
    intervals: list[tuple[int, int]] = []
    for item in cv.experiences:
        start = _YEAR.search(item.start or "")
        if start is None:
            continue
        begin = int(start.group(0))
        if item.current or _PRESENT.search(item.end or ""):
            finish = now
        else:
            end = _YEAR.search(item.end or "")
            if end is None:
                continue
            finish = int(end.group(0))
        if finish > begin:
            intervals.append((begin, finish))

    if not intervals:
        return 0.0
    intervals.sort()
    total_years = 0
    start, end = intervals[0]
    for next_start, next_end in intervals[1:]:
        if next_start <= end:
            end = max(end, next_end)
        else:
            total_years += end - start
            start, end = next_start, next_end
    total_years += end - start
    return float(total_years)


def _haystacks(cv: CVOut) -> dict[str, str]:
    return {
        "skills": normalize(" ".join(cv.skills_en)),
        "experience": normalize(
            " ".join(
                [
                    *(
                        " ".join(
                            [
                                item.title_en,
                                item.title_km,
                                item.description_en,
                                item.description_km,
                            ]
                        )
                        for item in cv.experiences
                    ),
                    *(
                        " ".join([item.name, item.organization, item.description])
                        for item in cv.certificates
                    ),
                    *cv.skills_en,
                ]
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


def _matches_synonym_or_definition(normalized: str, haystack: str) -> bool:
    if normalized in haystack:
        return True
    for group in SYNONYM_GROUPS:
        if any(term == normalized or term in normalized or normalized in term for term in group):
            if any(term in haystack for term in group):
                return True
    tokens = [t for t in normalized.split() if len(t) >= 4 and t not in _STOP_WORDS]
    if len(tokens) >= 2 and all(t in haystack for t in tokens):
        return True
    return False


def _matches(
    key: str,
    requirement: str,
    haystack: str,
    years: float,
    education_rank: int,
) -> tuple[bool, str, EvidenceStatus]:
    """Return match, display text, and an explainable evidence label."""
    normalized = normalize(requirement)
    if not normalized:
        return False, requirement, "not_shown"
    if key == "education":
        rank = _education_rank(normalized)
        if rank:
            met = education_rank >= rank
            return (
                met,
                requirement,
                "direct" if met else "does_not_meet_minimum",
            )
    if key == "experience":
        needed = _years_required(requirement)
        if needed is not None:
            found = f"{years:.1f}".rstrip("0").rstrip(".")
            met = years >= needed
            return (
                met,
                f"{requirement} ({found} years on CV)",
                "direct" if met else "does_not_meet_minimum",
            )
    matched = _matches_synonym_or_definition(normalized, haystack)
    if not matched:
        return False, requirement, "not_shown"
    return (
        True,
        requirement,
        "direct"
        if f" {normalized} " in f" {haystack} "
        else "transferable",
    )


def calculate_match(
    cv: CVOut, job: JobListingOut, current_year: int | None = None
) -> MatchResult:
    haystacks = _haystacks(cv)
    years = experience_years(cv, current_year)
    education_rank = _education_rank(haystacks["education"])

    # A listing's `skills` field carries hard and soft skills together; split it
    # so hard skills are scored where they belong, inside Work experience.
    # Duty keywords also represent concrete work duties scored in Work experience.
    soft = [item for item in job.requirements.skills if is_soft_skill(item)]
    hard = [item for item in job.requirements.skills if not is_soft_skill(item)]
    duty_kws = list(getattr(job.requirements, "duty_keywords", []) or [])
    exp_items: list[str] = []
    seen_exp: set[str] = set()
    for item in [*job.requirements.experience, *hard, *duty_kws]:
        norm = normalize(item)
        if norm and norm not in seen_exp:
            seen_exp.add(norm)
            exp_items.append(item)

    requirements = {
        "experience": exp_items,
        "languages": job.requirements.languages,
        "education": job.requirements.education,
        "skills": soft,
    }
    priority_by_key = {
        (item.category, item.value.strip().casefold()): item.priority
        for item in job.requirements.priorities
    }

    matched: list[str] = []
    missing: list[str] = []
    categories: list[CategoryScore] = []
    score = 0.0
    available_weight = 0

    for key, label, weight in CATEGORY_ORDER:
        haystack = haystacks[key]
        matched_items: list[str] = []
        missing_items: list[str] = []
        scored_items: list[RequirementScore] = []
        for requirement in requirements[key]:
            ok, shown, evidence = _matches(
                key, requirement, haystack, years, education_rank
            )
            priority_categories = (
                ("experience", "skills", "duty_keywords")
                if key == "experience"
                else (key,)
            )
            priority = cast(
                RequirementPriorityValue,
                next(
                    (
                        priority_by_key[(source, requirement.strip().casefold())]
                        for source in priority_categories
                        if (source, requirement.strip().casefold()) in priority_by_key
                    ),
                    "preferred",
                ),
            )
            scored_items.append(
                RequirementScore(
                    requirement=shown,
                    matched=ok,
                    priority=priority,
                    evidence=evidence,
                )
            )
            if ok:
                matched_items.append(shown)
                matched.append(f"{label}: {shown}")
            else:
                missing_items.append(shown)
                missing.append(f"{label}: {shown}")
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
                items=scored_items,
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
