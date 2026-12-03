#!/usr/bin/env python3
"""CV → job matches, one Excel sheet per volunteer.

    python model_all.py "path/to/parent-folder"
    python model_all.py "path/to/parent-folder" --out reports --top 5
    python model_all.py "path/to/parent-folder" --per-cv

    ┌──────────────────┐        ┌──────────────────┐
    │  folder of PDFs  │        │  jobs.json       │
    └────────┬─────────┘        └────────┬─────────┘
             │  1. read text (pypdf)     │
             ▼                           │
    ┌──────────────────┐                 │
    │ 2. parse profile │                 │
    └────────┬─────────┘                 │
             ▼                           ▼
    ┌────────────────────────────────────────────┐
    │ 3. score: role 60 · training 20 ·          │
    │           years 10 · language 10           │
    └────────┬───────────────────────────────────┘
             ▼
    ┌──────────────────┐
    │ 4. top 5 per CV  │
    └────────┬─────────┘
             ▼
      one .xlsx workbook

Nothing is written to any database, no login, no internet.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

try:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
except ImportError:  # pragma: no cover - a clear message beats a traceback
    sys.exit("openpyxl is missing. Run: pip install -r requirements.txt")

try:
    from pypdf import PdfReader
except ImportError:  # pragma: no cover
    PdfReader = None  # type: ignore[assignment]

MAX_POSITIONS_PER_CV = 5
TODAY = date.today().year

# --------------------------------------------------------------------------- #
# Trade families — the vocabulary a job title and a CV job title share.
# --------------------------------------------------------------------------- #

FAMILIES: dict[str, tuple[str, tuple[str, ...]]] = {
    "welding": ("Welding", ("weld", "welder", "fcaw", "co2", "mig", "tig", "brazing", "iso 9606")),
    "metalwork": (
        "Metalwork & machining",
        ("metal", "sheet metal", "steel", "fabrication", "lathe", "machining",
         "press machine", "metal cutting", "cutting machine", "grinding"),
    ),
    "electrical": (
        "Electrical",
        ("electrical", "electric", "wiring", "cable", "mep", "electrician",
         "voltage", "circuit", "power supply"),
    ),
    "hvac": (
        "Air-conditioning",
        (
            "air-condition", "air condition", "air conditioner", "air conditioning",
            "aircon", "hvac", "refrigerant", "copper pipe", "cooling",
        ),
    ),
    "production": (
        "Production & assembly",
        ("production", "manufactur", "assembly", "assemble", "factory", "operator",
         "production line", "output", "packing", "packaging", "workshop",
         "die casting", "casting", "molding", "moulding"),
    ),
    "qc": ("Quality control", ("quality control", "quality inspection", "inspection", "defect")),
    "driving": (
        "Driving & transport",
        ("driver", "driving", "transport", "truck", "tuk tuk", "lorry",
         "passenger", "route", "gps"),
    ),
    "automotive": (
        "Automotive",
        ("automotive", "vehicle", "engine", "auto parts", "auto body", "hyundai", "car repair"),
    ),
    "food_processing": (
        "Food processing",
        ("food processing", "food factory", "food production", "meat", "pâté", "pate",
         "seasoning", "cake production", "bakery production", "beverage production"),
    ),
    "food_service": (
        "Food service",
        ("barista", "chef", "commis", "kitchen", "waiter", "waitress", "restaurant",
         "food court", "service crew"),
    ),
    "garment": ("Garment & textile", ("garment", "sewing", "textile", "apparel", "yarn")),
    "teaching": (
        "Teaching & training",
        ("teacher", "teaching", "trainer", "instructor", "tutor", "classroom",
         "vocational education", "student"),
    ),
    "admin": (
        "Administration & office",
        ("administration", "admin", "office", "officer", "document", "secretary",
         "receptionist", "microsoft office", "excel"),
    ),
    "customer_service": (
        "Customer service",
        ("customer service", "customer support", "call center", "complaint",
         "guest service", "front desk", "reception"),
    ),
    "sales": (
        "Sales & marketing",
        ("sales", "marketing", "business development", "merchandis", "promotion"),
    ),
    "warehouse": (
        "Warehouse & logistics",
        ("warehouse", "inventory", "stock", "forklift", "logistics", "supply chain"),
    ),
    "construction": (
        "Construction & site",
        ("construction", "civil", "road", "scaffold", "concrete", "site engineer", "site supervisor"),
    ),
    "cleaning": ("Cleaning & housekeeping", ("cleaner", "cleaning", "housekeeping", "janitor", "laundry")),
    "security": ("Security & safety", ("security guard", "security officer", "patrol", "safety officer")),
}

TRAINING_TERMS: dict[str, tuple[str, tuple[str, ...]]] = {
    "welding": ("Welding", ("weld", "fcaw", "co2", "iso 9606")),
    "electrical": ("Electrical wiring", ("electrical", "wiring", "electrician")),
    "automotive": ("Automotive repair", ("automotive", "vehicle repair", "auto repair", "mechanic")),
    "korean": ("Korean language", ("korean",)),
    "japanese": ("Japanese (JLPT)", ("japanese", "jlpt")),
    "english": ("English", ("english",)),
    "computer": (
        "Computer / MS Office",
        ("microsoft office", "ms office", "excel", "computer skill", "computer literacy"),
    ),
    "leadership": ("Leadership / supervision", ("leadership", "supervis", "team leader")),
    "license": (
        "Driving licence",
        ("driver's license", "driver’s license", "driving license", "driving licence"),
    ),
}

# A certificate that names a trade is as good as a job title that names it.
CERTIFICATE_TRADES = {
    "welding": "welding",
    "metalwork": "welding",
    "electrical": "electrical",
    "automotive": "automotive",
    "driving": "license",
}

SENIOR_JOB = re.compile(
    r"\b(manager|management|head|chief|director|supervisor|engineer|engineering|senior|lead)\b",
    re.IGNORECASE,
)
SENIOR_CV = re.compile(
    r"\b(manager|head|chief|director|supervisor|leader|lead|senior)\b", re.IGNORECASE
)

LANGUAGES = ("khmer", "english", "korean", "japanese", "chinese", "thai", "vietnamese", "french")
LEVELS = (
    "native", "fluent", "advanced", "upper intermediate", "intermediate", "basic",
    "beginner", "elementary", "n1", "n2", "n3", "n4", "n5", "jlpt",
)

FIT_RANK = {"Strong": 5, "Good": 4, "Stretch": 3, "Partial": 2, "No evidence": 1}

# --------------------------------------------------------------------------- #
# Reading a CV
# --------------------------------------------------------------------------- #

# "2010–2018 | Production Leader" and "2012–2015 | Factory Worker" start a block.
DATE_RANGE = re.compile(
    r"(?P<start>(?:19|20)\d{2})\s*(?:[–—\-~]|to)\s*(?P<end>(?:19|20)\d{2}|present|current|now)",
    re.IGNORECASE,
)
DATE_AT_START = re.compile(
    r"^[\s•·*\-–—\d.)|]*?(?P<start>(?:19|20)\d{2})\s*(?:[–—\-~]|to)\s*"
    r"(?P<end>(?:19|20)\d{2}|present|current|now)",
    re.IGNORECASE,
)
SCHOOL_WORDS = re.compile(
    r"school|university|college|institute|polytechnic|primary|secondary|high school|"
    r"grade\s*\d|bac\b|bacii|bachelor|master|phd|degree|diploma|academic",
    re.IGNORECASE,
)
POSITION_LINE = re.compile(
    r"^[\s•·*\-–—]*(?:position applied for|apply position|position applied|applied for)"
    r"\s*[:\-–]?\s*(.*)$",
    re.IGNORECASE,
)
ROLE_LINE = re.compile(r"^(?:role|position|job title)\s*[:\-–]\s*(.+)$", re.IGNORECASE)
COMPANY_LINE = re.compile(r"^(?:company|employer)\s*[:\-–]\s*(.+)$", re.IGNORECASE)
CERT_WORDS = re.compile(
    r"certificate|course|training|diploma|licen[cs]e|communication skill|skill level|jlpt",
    re.IGNORECASE,
)
PLACES = re.compile(
    r"^(?:south korea|korea|cambodia|thailand|vietnam|japan|china|laos|myanmar|malaysia|"
    r"singapore|taiwan|phnom penh|siem reap|battambang|kampong cham|kandal|kampot)$",
    re.IGNORECASE,
)
HEADING = re.compile(
    r"^(?:contact|about me|profile|summary|work experiences?|experiences?|employment|"
    r"employment history|education|"
    r"academic|skills|soft skills|skills and soft skills|languages?|certificates?|"
    r"certificates? ?& ?training|training|short courses|courses|qualifications|references?|"
    r"personal details|personal information|position applied for|apply position|"
    r"position applied|applied for)$",
    re.IGNORECASE,
)


@dataclass
class Experience:
    title: str = ""
    company: str = ""
    start: str = ""
    end: str = ""
    current: bool = False
    duties: str = ""

    @property
    def years(self) -> int:
        start = _year(self.start)
        if not start:
            return 0
        end = TODAY if self.current else _year(self.end)
        if not end or end <= start:
            return 0
        return end - start

    @property
    def label(self) -> str:
        if self.start and self.end:
            return f"{self.start}–{'Present' if self.current else self.end}"
        return "dates not stated"


@dataclass
class Certificate:
    name: str = ""
    year: str = ""


@dataclass
class Profile:
    source: str = ""
    name: str = ""
    position: str = ""
    experiences: list[Experience] = field(default_factory=list)
    education: list[str] = field(default_factory=list)
    languages: list[tuple[str, str]] = field(default_factory=list)
    certificates: list[Certificate] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    text: str = ""

    @property
    def years_total(self) -> int:
        spans = []
        for item in self.experiences:
            start = _year(item.start)
            if not start:
                continue
            end = TODAY if item.current else _year(item.end)
            if end and end > start:
                spans.append((start, end))
        if not spans:
            return 0
        spans.sort()
        total = 0
        cur_start, cur_end = spans[0]
        for start, end in spans[1:]:
            if start <= cur_end:
                cur_end = max(cur_end, end)
            else:
                total += cur_end - cur_start
                cur_start, cur_end = start, end
        return total + cur_end - cur_start

    def title_families(self) -> dict[str, int]:
        found: dict[str, int] = {}
        for item in self.experiences:
            for key in families_in(item.title):
                found[key] = found.get(key, 0) + item.years
        return found

    def duty_families(self) -> dict[str, int]:
        found: dict[str, int] = {}
        for item in self.experiences:
            for key in families_in(item.duties):
                found[key] = found.get(key, 0) + item.years
        return found


def _year(text: str) -> int:
    match = re.search(r"(?:19|20)\d{2}", text or "")
    return int(match.group(0)) if match else 0


STEMS = frozenset({"weld", "manufactur", "admin", "electric", "transport", "merchandis", "supervis"})


def _term_in(haystack: str, term: str) -> bool:
    """Whole-word match, except for the few stems that must match a longer word.

    'mechanic' must not find 'mechanical', 'excel' must not find 'excellence';
    'weld' must still find 'welding'.
    """
    needle = re.sub(r"[^a-z0-9\u1780-\u17ff]+", " ", term.lower()).strip()
    if not needle:
        return False
    if needle in STEMS:
        return f" {needle}" in haystack
    inflections = r"(?:s|es|ed|d|ing)?"
    return bool(
        re.search(rf"(?<![a-z0-9]){re.escape(needle)}{inflections}(?![a-z0-9])", haystack)
    )


def _prepare(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9\u1780-\u17ff]+", " ", text.lower()).strip() + " "


def families_in(text: str) -> list[str]:
    haystack = _prepare(text or "")
    return [key for key, (_, terms) in FAMILIES.items() if any(_term_in(haystack, t) for t in terms)]


def training_in(text: str) -> list[str]:
    haystack = _prepare(text or "")
    return [
        key for key, (_, terms) in TRAINING_TERMS.items() if any(_term_in(haystack, t) for t in terms)
    ]


def read_pdf(path: Path) -> tuple[str, list[str]]:
    """Return (text, warnings). A PDF with almost no text is reported, never skipped."""
    if PdfReader is None:
        raise SystemExit("pypdf is missing. Run: pip install -r requirements.txt")
    warnings: list[str] = []
    try:
        reader = PdfReader(str(path))
        pages = []
        for number, page in enumerate(reader.pages, start=1):
            try:
                pages.append(page.extract_text() or "")
            except Exception as error:  # noqa: BLE001 - one bad page must not kill the run
                warnings.append(f"page {number} could not be read: {error}")
        text = "\n".join(pages)
    except Exception as error:  # noqa: BLE001
        return "", [f"could not open the file: {error}"]

    if len(re.sub(r"\s", "", text)) < 40:
        warnings.append("no usable text (scanned image?)")
    return text, warnings


def clean_lines(text: str) -> list[str]:
    lines = []
    for raw in text.splitlines():
        line = re.sub(r"[ \t]+", " ", raw).strip(" \t•·|")
        if not line:
            continue
        if re.fullmatch(r"page\s*\d+(\s*(of|/)\s*\d+)?", line, re.IGNORECASE):
            continue
        lines.append(line)
    return lines


# --------------------------------------------------------------------------- #
# Parsing
# --------------------------------------------------------------------------- #

def parse_profile(text: str, source: str, warnings: list[str] | None = None) -> Profile:
    """Turn CV text into a profile.

    Two-column CVs come out of a PDF with their headings bunched at the top, so
    the parser deliberately ignores section order: it anchors on date ranges,
    then reads names, courses and languages by keyword from the whole document.
    """
    profile = Profile(source=source, text=text, warnings=list(warnings or []))
    lines = clean_lines(text)
    if not lines:
        return profile

    profile.name = find_name(lines, source)
    profile.position = find_position(lines)
    # '' not profile.position: "Position applied for" is a target, not work history.
    profile.experiences = parse_experience(lines, "")
    profile.certificates = parse_certificates(lines)
    profile.education = parse_education(lines)
    profile.languages = parse_languages(text)

    if not profile.experiences:
        profile.warnings.append("no work history found")
    elif not any(item.start for item in profile.experiences):
        profile.warnings.append("no employment dates found")
    if not profile.certificates:
        profile.warnings.append("no certificates found")
    if not profile.education:
        profile.warnings.append("no education found")
    if not profile.languages:
        profile.warnings.append("no languages found")
    if not profile.position and profile.experiences:
        first = profile.experiences[0].title
        if first and first != "Role not stated":
            profile.position = first
    return profile


def find_name(lines: list[str], source: str) -> str:
    """The file name is the most reliable identity: two-column CVs scramble the heading."""
    stem = re.sub(r"^\d+[.\s]*", "", Path(source).stem)
    stem = re.sub(r"[_\-–]+", " ", stem).strip()
    stem = re.sub(r"\b(?:cv|resume|curriculum vitae)\b", " ", stem, flags=re.IGNORECASE)
    stem = re.sub(r"\s+", " ", stem).strip()
    stem_words = [word for word in stem.split() if len(word) > 1 and word.isalpha()]
    if len(stem_words) >= 2:
        return " ".join(stem_words).title()

    for line in lines[:40]:
        if len(line) > 40 or any(ch.isdigit() for ch in line) or HEADING.match(line):
            continue
        words = line.split()
        if not 2 <= len(words) <= 5:
            continue
        if SCHOOL_WORDS.search(line) or CERT_WORDS.search(line):
            continue
        letters = [ch for ch in line if ch.isalpha()]
        if len(letters) >= 4 and sum(ch.isupper() for ch in letters) >= len(letters) * 0.7:
            return line.title() if line.isupper() else line
    return stem.title() or Path(source).stem or "Unknown"


ROLE_WORDS = re.compile(
    r"\b(manager|officer|assistant|technician|driver|operator|worker|supervisor|"
    r"engineer|coordinator|specialist|teacher|trainer|chef|cook|cleaner|guard|cashier|"
    r"clerk|mechanic|welder|secretary|receptionist|staff|leader|head|director|"
    r"manufacturer|assembler|inspector|cashier|accountant|nurse|farmer|tailor|"
    r"carpenter|plumber|electrician|painter|baker|barber|security|salesperson|"
    r"supervisor|foreman|fixer|installer|mason|tiler|layer|scaffolder|plasterer|"
    r"roofer|glazier|fitter|machinist|turner|barista|waiter|waitress|guard)\b",
    re.IGNORECASE,
)


def find_position(lines: list[str]) -> str:
    heading_at = -1
    for index, line in enumerate(lines):
        match = POSITION_LINE.match(line)
        if not match:
            continue
        heading_at = max(heading_at, index)
        value = match.group(1).strip(" :–-")
        if value and usable_position(value):
            return value
        # "Apply position :" with the value a few lines below; headings are not values.
        for follower in lines[index + 1: index + 5]:
            if not follower or DATE_RANGE.search(follower) or HEADING.match(follower):
                continue
            if usable_position(follower) and ROLE_WORDS.search(follower):
                return follower.strip(" :–-")

    # Two-column CVs put the value far from its label: take the first real job title.
    search_from = heading_at + 1 if heading_at >= 0 else 0
    for line in lines[search_from:]:
        if not 8 <= len(line) <= 60:
            continue
        if not usable_position(line) or HEADING.match(line):
            continue
        if re.match(r"^(?:role|position|company|employer)\b", line, re.IGNORECASE):
            continue
        if line.endswith(".") or re.search(r"\bI\b", line):
            continue
        if len(line.split()) < 2:
            continue
        if ROLE_WORDS.search(line):
            return line.strip(" :–-")
    return ""


def usable_position(text: str) -> bool:
    """A phone number, an address line or a label is not a position."""
    if len([ch for ch in text if ch.isalpha()]) < 3:
        return False
    if re.match(
        r"^(?:company|employer|address|contact|phone|tel|email|e-mail|date of birth|"
        r"street|st\.|village|sangkat|khan|phum|house|#)\b",
        text,
        re.IGNORECASE,
    ):
        return False
    if re.search(
        r"\b(?:village|sangkat|khan|phum|commune|district|province|street|road|house)\b",
        text,
        re.IGNORECASE,
    ):
        return False
    # Addresses carry house numbers and street digits.
    return len(re.findall(r"\d", text)) < 4


def is_education_line(line: str) -> bool:
    return bool(SCHOOL_WORDS.search(line))


WORK_HEADING = re.compile(
    r"^(?:work|professional|employment|job|career)\b.*\b(?:experience|history)\b|^experience$",
    re.IGNORECASE,
)
STUDY_HEADING = re.compile(
    r"^(?:education|academic|qualifications?|training|training courses?|courses?|"
    r"short courses?|certificates?|certificates?\s*&\s*training|study)\b",
    re.IGNORECASE,
)


def looks_like_heading(line: str) -> bool:
    """Short, no trailing period, no 'Label: value' shape — a section title."""
    words = line.split()
    if not words or len(words) > 4:
        return False
    if line.rstrip().endswith((".", ",", ";")):
        return False
    return ":" not in line


def is_education_anchor(lines: list[str], index: int, line: str) -> bool:
    """A date range belongs to education/training when it sits under a study heading.

    Prose that merely mentions a school ("...primary education at Kok Pouy
    Primary School...") is not an education block, so long sentences are ignored.
    """
    if SCHOOL_WORDS.search(line):
        return True
    # The nearest heading above labels the date range; a heading below is the next section.
    # Two-column CVs bunch headings, so look a few lines up — but a content line stops the
    # walk, or a school name three rows away would mark a real job as study.
    for step in range(1, 5):
        if index - step < 0:
            break
        line_above = lines[index - step]
        if not line_above:
            continue
        if SCHOOL_WORDS.search(line_above) or STUDY_HEADING.search(line_above):
            return True
        if WORK_HEADING.match(line_above):
            break
        if not looks_like_heading(line_above):
            break
    after = lines[index + 1] if index + 1 < len(lines) else ""
    if after and len(after.split()) <= 8 and SCHOOL_WORDS.search(after):
        return True
    return False


def parse_experience(lines: list[str], fallback_title: str) -> list[Experience]:
    anchors: list[int] = []
    for index, line in enumerate(lines):
        match = DATE_AT_START.match(line) or (
            DATE_RANGE.search(line) if len(line) <= 45 else None
        )
        if not match:
            continue
        if is_education_anchor(lines, index, line):
            continue
        # A block that starts a certificate list ("2025–2026 Certificate in ...") is training.
        following = " ".join(lines[index + 1: index + 3])
        if re.match(r"^certificates?\b", following.strip(), re.IGNORECASE):
            continue
        anchors.append(index)

    if not anchors:
        return fallback_experience(lines, fallback_title)

    blocks: list[Experience] = []
    for position, start_index in enumerate(anchors):
        end_index = anchors[position + 1] if position + 1 < len(anchors) else len(lines)
        block = lines[start_index:end_index]
        previous = lines[start_index - 1] if start_index else ""
        blocks.append(build_experience(block, fallback_title, previous))
    usable = [
        item
        for item in blocks
        if item.duties or (item.title and item.title != "Role not stated")
    ]
    if not usable:
        return fallback_experience(lines, fallback_title)
    return usable


BLOCK_END = re.compile(
    r"^(?:certificates?|certificates?\s*&\s*training|training|courses?|short courses|"
    r"education|academic|skills|soft skills|languages?|references?)\b",
    re.IGNORECASE,
)
ADDRESS_WORDS = re.compile(
    r"\b(?:phnom penh|sangkat|khan|village|commune|province|district|street|road|house)\b",
    re.IGNORECASE,
)


def role_candidate(line: str, max_len: int = 55) -> bool:
    """Short, English, capitalised, not a label, a place or a duty sentence."""
    if not line or len(line) > max_len or line.endswith("."):
        return False
    if not line[0].isupper():
        return False
    if HEADING.match(line) or PLACES.match(line.strip(" .,()–-")):
        return False
    if ADDRESS_WORDS.search(line):
        return False
    if re.search(r"\bI\b", line) or re.match(r"^In \d{4}", line):
        return False
    if LABEL_LINE.match(line):
        return False
    if is_education_line(line) or DATE_RANGE.search(line):
        return False
    first_word = line.split()[0].lower()
    if first_word.endswith(("ing", "ed")):
        return False  # "Assembling...", "Assembled...": a duty, not a title
    if re.search(r",\s+[a-z]", line):
        return False  # prose list
    return True


def build_experience(
    block: list[str], fallback_title: str = "", previous: str = ""
) -> Experience:
    head = block[0]
    match = DATE_RANGE.search(head)
    assert match is not None  # guaranteed by the anchor
    start = match.group("start")
    raw_end = match.group("end")
    current = raw_end.lower() in {"present", "current", "now"}

    before = head[: match.start()].strip(" .,-–|:")
    after = head[match.end():].strip(" .,-–|:")

    item = Experience(start=start, end="" if current else raw_end, current=current)
    inline = after or before

    # The job block ends at the next heading, so certificates or education below it
    # are never mistaken for duties or for a job title.
    body: list[str] = []
    for line in block[1:]:
        if (
            HEADING.match(line) or BLOCK_END.match(line)
        ) and not ROLE_LINE.match(line) and not COMPANY_LINE.match(line):
            break
        body.append(line)

    for line in body:
        role = ROLE_LINE.match(line)
        company = COMPANY_LINE.match(line)
        if role and not item.title:
            item.title = role.group(1).strip()
        elif company and not item.company:
            item.company = company.group(1).strip()
        else:
            item.duties = f"{item.duties} {line}".strip()

    if inline and not re.search(r"[A-Za-z]{2}", inline):
        # A company name in Khmer/Korean script: keep it as the employer, not the role.
        item.company = item.company or inline.strip(" ()")
        inline = ""
    if not item.title and inline and ROLE_WORDS.search(inline) and not re.match(
        r"^(?:in|at|from|for|worked|work)\b", inline, re.IGNORECASE
    ):
        item.title = split_title(inline)
    if (
        not item.title
        and role_candidate(previous, max_len=70)
        and ROLE_WORDS.search(previous)
    ):
        # Title-above-date layout (the company or role line sits before its dates).
        item.title = previous.strip(" .,")
    if not item.title:
        item.title = next((line for line in body if role_candidate(line)), "")
    if not item.title or len(re.sub(r"[^A-Za-z]", "", item.title)) < 3:
        item.title = fallback_role(block, item) or fallback_title or "Role not stated"
    return item


def fallback_role(block: list[str], item: Experience) -> str:
    """No usable title: only a line that reads like a job, never a country or an address."""
    for line in block[1:]:
        if looks_like_role(line) and ROLE_WORDS.search(line) and usable_position(line):
            return line.strip(" .,")
    return ""


def _unused_fallback_role(block: list[str], item: Experience) -> str:
    for line in block[1:]:
        if looks_like_role(line):
            return line.strip(" .,")
    return item.company or ""


def split_title(text: str) -> str:
    first = re.split(r"[|·]", text)[0].strip(" .,-–")
    first = re.split(r"\s+(?:at|@)\s+", first, maxsplit=1, flags=re.IGNORECASE)[0]
    return re.sub(r"^(?:worked?|work)\s+(?:as\s+)?(?:an?\s+)?", "", first, flags=re.IGNORECASE).strip(" .,")


LABEL_LINE = re.compile(
    r"^(?:company|employer|address|sector|email|e-mail|phone|tel|position|role|job title|"
    r"apply|applied|curriculum vitae|resume|certificate|certificates|course|courses|"
    r"training|key responsibilities|responsibilities|duties|worked|work|assisted|handled|"
    r"oversaw|managed|led|coordinated|supported|performed|operated|responsible|"
    r"provided|maintained|supervised|assigned|monitored)\b",
    re.IGNORECASE,
)


def looks_like_role(line: str) -> bool:
    if len(line) > 70 or DATE_RANGE.search(line):
        return False
    if LABEL_LINE.match(line):
        return False
    if is_education_line(line):
        return False
    return bool(re.search(r"[A-Za-z]{3}", line))


DUTY_VERB = re.compile(
    r"\b(?:worked|working|operat|handled|manag|led|lead|assist|responsib|repair|"
    r"produc|assembl|weld|drov|driv|clean|taught|teach|sold|sell|maintain|supervis|"
    r"install|pack|quality|inspect|prepar|cook|serv|deliver)",
    re.IGNORECASE,
)


def fallback_experience(lines: list[str], fallback_title: str = "") -> list[Experience]:
    """No dates anywhere: keep job titles and duty sentences only.

    Never the whole page — that made "Position applied for" and every other line
    look like work history, and every advert family "match".
    """
    roles = [
        line for line in lines if role_candidate(line) and ROLE_WORDS.search(line)
    ]
    duties = [
        line
        for line in lines
        if len(line) > 30 and DUTY_VERB.search(line) and not CERT_WORDS.search(line)
    ]
    experiences = [Experience(title=title.strip(" .,")) for title in roles[:6]]
    if duties:
        if experiences:
            experiences[0].duties = " ".join(duties[:8])
        else:
            experiences.append(Experience(title="Role not stated", duties=" ".join(duties[:8])))
    return experiences


def parse_certificates(lines: list[str]) -> list[Certificate]:
    found: list[Certificate] = []
    seen: set[str] = set()
    for line in lines:
        if is_education_line(line):
            continue
        for part in re.split(r"[•·;]", line):
            text = part.strip(" .,")
            if len(text) < 8 or HEADING.match(text) or not CERT_WORDS.search(text):
                continue
            if len(text) > 90 or len(text.split()) > 12:
                continue  # a duty or a bio sentence, not a course name
            if re.search(r"\b(?:his|her|their|he|she|also|is|was)\b", text, re.IGNORECASE):
                continue
            year = re.search(r"(?:19|20)\d{2}", text)
            name = re.sub(r"\s+(?:19|20)\d{2}.*$", "", text).strip(" .,-–")
            name = re.sub(r"^\W+", "", name)
            key = name.lower()
            if key in seen or len(name) < 5:
                continue
            seen.add(key)
            found.append(Certificate(name=name, year=year.group(0) if year else ""))
    return found[:20]


def parse_education(lines: list[str]) -> list[str]:
    found: list[str] = []
    seen: set[str] = set()
    for line in lines:
        if not is_education_line(line):
            continue
        if len(line) > 160:
            continue
        key = line.lower()
        if key in seen:
            continue
        seen.add(key)
        found.append(line)
    return found[:10]


def parse_languages(text: str) -> list[tuple[str, str]]:
    found: list[tuple[str, str]] = []
    seen: set[str] = set()
    for line in clean_lines(text):
        lowered = line.lower()
        for language in LANGUAGES:
            if language in seen or not re.search(rf"\b{language}\b", lowered):
                continue
            level = ""
            match = re.search(rf"{language}\s*[\(\-–:]?\s*({'|'.join(LEVELS)})\b", lowered)
            if match:
                level = match.group(1).title()
            seen.add(language)
            found.append((language.title(), level))
    return found


# --------------------------------------------------------------------------- #
# Scoring
# --------------------------------------------------------------------------- #

@dataclass
class Match:
    job: dict
    percentage: int
    fit: str
    role_points: int
    training_points: int
    role_label: str
    role_years: int
    training_held: list[str]
    training_wanted: list[str]
    family: str
    evidence_tier: int


WILLING = re.compile(
    r"\b(?:willing|able|eager|ready|motivated)\s+to\s+(?:learn|study)[^.]*", re.IGNORECASE
)
AGE_RANGE = re.compile(
    r"\b(?:age|aged)\s*[:\-–]?\s*\d{1,2}\s*(?:[-–—]|to)\s*\d{1,2}\b", re.IGNORECASE
)
AGE_OLD = re.compile(
    r"\b\d{1,2}\s*(?:[-–—]|to)\s*\d{1,2}\s*(?:years?|yrs?)\s*old\b", re.IGNORECASE
)
YEARS_OLD = re.compile(r"\b(?:years?|yrs?)\s*old\b", re.IGNORECASE)
NUMBER_WORDS = {
    "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
}
YEARS_ASKED = re.compile(
    r"(?:(?P<lead>minimum|min\.?|at least|over|more than)\s+)?"
    r"(?:(?P<low>\d{1,2})|(?P<word>one|two|three|four|five|six|seven|eight|nine|ten))"
    r"\s*(?:[-–—]\s*(?:\d{1,2})\s*)?(?P<plus>\+)?\s*-?\s*(?:years?|yrs?)\b",
    re.IGNORECASE,
)


def required_years(job: dict) -> int:
    """Years the advert asks for. An age limit ("18-45 years old") is not a requirement.

    A range ("3-5 years") asks for its lower bound, so a CV that meets the stated
    minimum is not punished.
    """
    text = f"{job.get('summary', '')} {job.get('responsibilities', '')}"
    text = AGE_RANGE.sub(" ", text)
    text = AGE_OLD.sub(" ", text)
    text = YEARS_OLD.sub(" ", text)
    for match in YEARS_ASKED.finditer(text):
        after = text[match.end(): match.end() + 30].strip().lower().lstrip("’'\"“” ,.:;")
        before = text[max(0, match.start() - 25): match.start()].lower().rstrip()
        lead = (match.group("lead") or "").lower()
        asks_for_experience = after.startswith(
            ("experience", "exp ", "exp.", "working", "work", "in ", "of ")
        ) or before.endswith(("experience", "experience:", "experience -", "experience –"))
        if lead or match.group("plus") or asks_for_experience:
            value = match.group("low") or NUMBER_WORDS.get((match.group("word") or "").lower())
            if value:
                return min(int(value), 30)
    return 0


def _role_score(
    profile: Profile, job: dict, family: str, in_title: bool
) -> tuple[int, int, str, str, int] | None:
    """Role points for one trade family, or None when the CV shows nothing for it."""
    carriers = [item for item in profile.experiences if family in families_in(item.title)]
    duty_carriers = [item for item in profile.experiences if family in families_in(item.duties)]
    ranked = sorted(carriers + duty_carriers, key=lambda item: item.years, reverse=True)

    cert_trade = CERTIFICATE_TRADES.get(family)
    cert_names = [
        item.name
        for item in profile.certificates
        if cert_trade and cert_trade in training_in(item.name)
    ]
    named_by_certificate = bool(cert_names)

    if ranked:
        evidence = ranked[0]
        if evidence.title and evidence.title != "Role not stated":
            role_label = f"{evidence.title} ({evidence.label})"
        else:
            role_label = "Duties only — no job title or dates on the CV"
        role_years = evidence.years
    elif named_by_certificate:
        evidence = None
        role_label = f"No job title — certificate: {cert_names[0][:60]}"
        role_years = 0
    else:
        return None

    if carriers:
        points, tier = 60, 2
    elif named_by_certificate:
        points, tier = 55, 3
    elif evidence is not None and evidence.years >= 2:
        points, tier = 50, 1
    else:
        points, tier = 35, 1

    if not in_title:
        # The advert's own title does not name this trade: only its summary does.
        points, tier = min(points, 35), 0

    senior_job = bool(SENIOR_JOB.search(job.get("title", "")))
    senior_cv = any(
        SENIOR_CV.search(item.title) and item.years > 0 for item in profile.experiences
    )
    if senior_job and not senior_cv:
        points = min(points, 40)

    if tier == 0:
        fit = "Partial"
    elif points >= 60:
        fit = "Strong"
    elif points >= 50:
        fit = "Good"
    elif points >= 40:
        fit = "Stretch"
    else:
        fit = "Partial"
    return points, tier, fit, role_label, role_years


def score_pair(profile: Profile, job: dict) -> Match:
    certificates_text = " ".join(item.name for item in profile.certificates)
    certified = set(training_in(certificates_text))

    title_hits = families_in(job.get("title", ""))
    summary_hits = families_in(job.get("summary", ""))
    # A title can name two trades ("Workshop & Warehouse Manager"): try both.
    candidates = list(dict.fromkeys(title_hits + summary_hits))

    wanted_text = WILLING.sub(" ", f"{job.get('title', '')} {job.get('summary', '')}")
    wanted = training_in(wanted_text)
    held = [key for key in wanted if key in certified]
    training_points = round(len(held) / min(len(wanted), 2) * 20) if wanted else 0

    needed = required_years(job)
    if not needed:
        years_points = 5
    elif profile.years_total >= needed:
        years_points = 10
    elif profile.years_total >= needed / 2:
        years_points = 5
    else:
        years_points = 0

    wanted_languages = [item.lower() for item in job.get("languages", [])]
    held_languages = [name.lower() for name, _ in profile.languages]
    if not wanted_languages:
        language_points = 5
    elif "english" in wanted_languages and "english" in held_languages:
        language_points = 10
    elif any(item in held_languages for item in wanted_languages):
        language_points = 6
    else:
        language_points = 0

    best: Match | None = None
    for family in candidates:
        scored = _role_score(profile, job, family, family in title_hits)
        if scored is None:
            continue
        role_points, tier, fit, role_label, role_years = scored
        item = Match(
            job=job,
            percentage=min(
                100, role_points + min(20, training_points) + years_points + language_points
            ),
            fit=fit,
            role_points=role_points,
            training_points=training_points,
            role_label=role_label,
            role_years=role_years,
            training_held=[TRAINING_TERMS[key][0] for key in held],
            training_wanted=[TRAINING_TERMS[key][0] for key in wanted],
            family=FAMILIES[family][0],
            evidence_tier=tier,
        )
        if best is None or _order(item) < _order(best):
            best = item

    if best is not None:
        return best
    return Match(job, 0, "No evidence", 0, 0, "", 0, [], [], "", 0)


def rank_matches(profile: Profile, jobs: list[dict], top: int = MAX_POSITIONS_PER_CV) -> list[Match]:
    scored = [item for item in (score_pair(profile, job) for job in jobs) if item.role_points > 0]

    best: dict[str, Match] = {}
    for item in scored:
        key = re.sub(
            r"[^a-z0-9]+", " ", f"{item.job.get('title','')} {item.job.get('company','')}".lower()
        ).strip()
        current = best.get(key)
        if current is None or _order(item) < _order(current):
            best[key] = item

    limit = max(0, min(top, 50))
    return sorted(best.values(), key=_order)[:limit]


def _order(item: Match) -> tuple:
    """Fit first, then the printed percentage: a 70% Partial never outranks a 60% Strong."""
    return (-FIT_RANK.get(item.fit, 0), -item.percentage, -item.role_years)


# --------------------------------------------------------------------------- #
# Workbook — one sheet per volunteer
# --------------------------------------------------------------------------- #

FIT_FILL = {"Strong": "DCFCE7", "Good": "DBEAFE", "Stretch": "FEF3C7", "Partial": "F1F5F9"}
HEADER_FILL = "1F2937"

ILLEGAL_CELL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
SHEET_BAD = re.compile(r"[\[\]:*?/\\]")

MATCH_HEADERS = ["CV", "ROLE ON CV", "JOB", "COMPANY", "TRAINING ON CV", "FIT", "Match"]
MATCH_WIDTHS = [26, 38, 46, 30, 38, 11, 9]


@dataclass
class Group:
    """One volunteer: a folder (or one PDF with --per-cv)."""

    label: str
    pdfs: list[Path] = field(default_factory=list)
    profiles: list[Profile] = field(default_factory=list)
    matches: list[tuple[Profile, list[Match]]] = field(default_factory=list)
    unreadable: list[Profile] = field(default_factory=list)


def safe_cell(value: object) -> str:
    """Excel-safe text: no control characters, no live formula from a stranger's PDF."""
    if value is None:
        return ""
    text = ILLEGAL_CELL.sub(" ", str(value))[:32000]
    if text[:1] in ("=", "+", "@"):
        text = "'" + text
    return text


def cell_value(value: object) -> object:
    """Numbers stay numbers; text is sanitised."""
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return value
    return safe_cell(value)


def safe_title(name: str, used: set[str]) -> str:
    """Excel sheet name: <= 31 chars, no []:*?/\\, unique (case-insensitive)."""
    cleaned = ILLEGAL_CELL.sub(" ", name or "")
    text = re.sub(r"\s+", " ", SHEET_BAD.sub(" ", cleaned)).strip(" '") or "Volunteer"
    text = text[:31]
    candidate, number = text, 2
    while candidate.casefold() in used:
        suffix = f" ({number})"
        candidate = text[: 31 - len(suffix)] + suffix
        number += 1
        if number > 99:
            candidate = f"Volunteer {number}"
    used.add(candidate.casefold())
    return candidate


def _style(
    sheet, columns: int, widths: list[int], header_row: int = 1, last_row: int = 0
) -> None:
    if last_row <= 0:
        last_row = sheet.max_row
    sheet.freeze_panes = f"A{header_row + 1}"
    if last_row > header_row:
        sheet.auto_filter.ref = f"A{header_row}:{get_column_letter(columns)}{last_row}"
    for index in range(1, columns + 1):
        if index - 1 < len(widths):
            sheet.column_dimensions[get_column_letter(index)].width = widths[index - 1]
        cell = sheet.cell(row=header_row, column=index)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
        cell.alignment = Alignment(vertical="center")
    if last_row > header_row:
        for row in sheet.iter_rows(min_row=header_row + 1, max_row=last_row):
            for cell in row:
                cell.alignment = Alignment(vertical="top", wrap_text=True)


def write_volunteer_sheet(sheet, group: Group) -> int:
    """The volunteer's name, what their CV says, then their positions."""
    columns = len(MATCH_HEADERS)
    sheet.cell(row=1, column=1, value=safe_cell(group.label)).font = Font(bold=True, size=14)
    sheet.merge_cells(start_row=1, start_column=1, end_row=1, end_column=columns)

    profiles = group.profiles
    if not profiles:
        count = len(group.pdfs)
        facts = [
            f"{count} CV{'s' if count != 1 else ''} in this folder",
            "no readable text — see the Unreadable sheet",
        ]
    elif len(profiles) == 1:
        profile = profiles[0]
        facts = [
            f"{profile.years_total} year{'s' if profile.years_total != 1 else ''} of work",
            f"{len(profile.certificates)} course{'s' if len(profile.certificates) != 1 else ''}",
            ", ".join(name for name, _ in profile.languages) or "no language listed",
        ]
        if profile.position:
            facts.insert(0, f"Position applied for: {profile.position}")
    else:
        facts = [
            f"{len(profiles)} CVs in this folder",
            f"{sum(item.years_total for item in profiles)} years of work in total",
            f"{sum(len(item.certificates) for item in profiles)} courses",
        ]
    sheet.cell(row=2, column=1, value=safe_cell(" · ".join(facts))).font = Font(italic=True)
    sheet.merge_cells(start_row=2, start_column=1, end_row=2, end_column=columns)

    warnings = sorted({warning for profile in profiles for warning in profile.warnings})
    if group.unreadable:
        files = ", ".join(Path(item.source).name for item in group.unreadable)
        warnings.insert(0, f"unreadable: {files}")
    sheet.cell(
        row=3, column=1, value=safe_cell("Warnings: " + "; ".join(warnings)) if warnings else ""
    )
    sheet.merge_cells(start_row=3, start_column=1, end_row=3, end_column=columns)

    header_row = 5
    for column, name in enumerate(MATCH_HEADERS, start=1):
        sheet.cell(row=header_row, column=column, value=name)

    row = header_row + 1
    for profile, ranked in group.matches:
        rows = ranked or [None]
        for item in rows:
            if item is None:
                values: list[object] = [
                    profile.name,
                    profile.position or "—",
                    "— no matching position in the catalogue —",
                    "",
                    "; ".join(cert.name for cert in profile.certificates[:2]) or "—",
                    "No evidence",
                    0,
                ]
            else:
                values = [
                    profile.name,
                    item.role_label,
                    item.job.get("title", ""),
                    item.job.get("company", ""),
                    "; ".join(item.training_held) or "—",
                    item.fit,
                    item.percentage / 100,
                ]
            for column, value in enumerate(values, start=1):
                sheet.cell(row=row, column=column, value=cell_value(value))
            row += 1

    last_row = max(row - 1, header_row)
    _style(sheet, columns, MATCH_WIDTHS, header_row=header_row, last_row=last_row)
    if last_row > header_row:
        for cells in sheet.iter_rows(
            min_row=header_row + 1, max_row=last_row, min_col=6, max_col=6
        ):
            for cell in cells:
                fit = cell.value if isinstance(cell.value, str) else ""
                cell.fill = PatternFill("solid", fgColor=FIT_FILL.get(fit, "FFFFFF"))
        for cells in sheet.iter_rows(
            min_row=header_row + 1, max_row=last_row, min_col=7, max_col=7
        ):
            for cell in cells:
                cell.number_format = "0%"
    return last_row


def write_summary_sheet(sheet, groups: list[Group]) -> None:
    headers = ["VOLUNTEER", "CVS", "YEARS", "TOP POSITION", "FIT", "MATCH", "UNREADABLE"]
    sheet.append(headers)
    for group in groups:
        top = next(
            (ranked[0] for _, ranked in group.matches if ranked),
            None,
        )
        sheet.append([
            safe_cell(group.label),
            len(group.pdfs),
            sum(profile.years_total for profile in group.profiles),
            safe_cell(top.job.get("title", "")) if top else "— no match —",
            top.fit if top else "No evidence",
            top.percentage / 100 if top else 0,
            len(group.unreadable),
        ])
    last_row = sheet.max_row
    _style(sheet, len(headers), [30, 7, 8, 52, 12, 9, 12], last_row=last_row)
    for cells in sheet.iter_rows(min_row=2, max_row=last_row, min_col=6, max_col=6):
        for cell in cells:
            cell.number_format = "0%"


def build_workbook_all(
    groups: list[Group], unreadable: list[Profile], path: Path, summary: bool = False
) -> list[str]:
    book = Workbook()
    used: set[str] = {"profiles", "unreadable", "how it scores", "summary"}
    titles: list[str] = []
    first = True

    if summary:
        sheet = book.active
        assert sheet is not None
        sheet.title = "Summary"
        write_summary_sheet(sheet, groups)
        last_row = sheet.max_row
        for cells in sheet.iter_rows(min_row=2, max_row=last_row, min_col=5, max_col=5):
            for cell in cells:
                fit = cell.value if isinstance(cell.value, str) else ""
                cell.fill = PatternFill("solid", fgColor=FIT_FILL.get(fit, "FFFFFF"))
        first = False
        titles.append("Summary")

    for group in groups:
        title = safe_title(group.label, used)
        sheet = book.active if first else book.create_sheet()
        assert sheet is not None
        sheet.title = title
        first = False
        write_volunteer_sheet(sheet, group)
        titles.append(title)

    profiles = book.create_sheet("Profiles")
    profiles.append(
        ["CV", "POSITION", "ROLES", "YEARS", "CERTIFICATES", "LANGUAGES", "EDUCATION", "WARNINGS"]
    )
    for group in groups:
        for profile in group.profiles:
            profiles.append([
                safe_cell(profile.name),
                safe_cell(profile.position),
                safe_cell("\n".join(f"{item.title} ({item.label})" for item in profile.experiences)),
                profile.years_total,
                safe_cell("\n".join(item.name for item in profile.certificates)),
                safe_cell(
                    ", ".join(
                        f"{name}{f' ({level})' if level else ''}" for name, level in profile.languages
                    )
                ),
                safe_cell(" | ".join(profile.education)[:400]),
                safe_cell("; ".join(profile.warnings)),
            ])
    _style(profiles, 8, [26, 34, 46, 8, 42, 30, 44, 34])

    bad = book.create_sheet("Unreadable")
    bad.append(["FILE", "REASON"])
    if unreadable:
        for profile in unreadable:
            bad.append([safe_cell(Path(profile.source).name), safe_cell("; ".join(profile.warnings))])
    else:
        bad.append(["— none —", "every PDF had readable text"])
    _style(bad, 2, [42, 70])

    rules = book.create_sheet("How it scores")
    for line in [
        ["Signal", "Points", "Rule"],
        ["Role", 60, "the advert's title names a trade the CV worked in (job title on the CV)"],
        ["", 55, "the CV holds a trade certificate but never had that job title"],
        ["", 50, "the trade appears in the CV's duties for 2 years or more"],
        ["", 40, "same trade, but the advert is engineer/manager level and the CV never was"],
        ["", 35, "the trade is only implied by the advert's summary, or under 2 years of duties"],
        ["Training", 20, "courses the CV holds that the advert asks for (max 2 counted)"],
        ["Years", 10, "CV years against the years the advert asks for (an age limit is ignored)"],
        ["Language", 10, "the language the advert requires vs the CV's languages"],
        ["", "", ""],
        ["FIT", "", "Strong = the trade is in the CV's job title"],
        ["", "", "Good = duties for 2+ years, or a trade certificate with no job title"],
        ["", "", "Stretch = same trade, but the advert is a level above the CV"],
        ["", "", "Partial = the advert's own title does not name the trade"],
        ["", "", "No evidence = no shared trade (still listed as a row, never dropped)"],
        ["", "", ""],
        ["Limit", "", f"{MAX_POSITIONS_PER_CV} positions per CV; duplicates by title+company collapse"],
        ["Sheets", "", "one sheet per volunteer folder, named after the folder"],
        ["Unreadable", "", "a PDF with no usable text is listed, never silently dropped"],
    ]:
        rules.append(line)
    _style(rules, 3, [16, 8, 90])

    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)
    return titles


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def discover(folder: Path, per_cv: bool = False) -> list[Group]:
    """One group per volunteer folder; with per_cv, one group per PDF."""
    groups: list[Group] = []
    children = sorted(folder.iterdir())
    loose = [item for item in children if item.is_file() and item.suffix.lower() == ".pdf"]

    for child in children:
        if not child.is_dir() or child.name.startswith("."):
            continue
        pdfs = sorted(
            item for item in child.iterdir() if item.is_file() and item.suffix.lower() == ".pdf"
        )
        if not pdfs:
            continue
        if per_cv:
            groups.extend(Group(label=pdf.stem, pdfs=[pdf]) for pdf in pdfs)
        else:
            groups.append(Group(label=child.name, pdfs=pdfs))

    if loose:
        if per_cv:
            groups.extend(Group(label=pdf.stem, pdfs=[pdf]) for pdf in loose)
        elif groups:
            groups.append(Group(label=f"{folder.name} (loose files)", pdfs=loose))
        else:
            groups.append(Group(label=folder.name, pdfs=loose))
    return groups


def clean_jobs(raw: list) -> list[dict]:
    """Keep the fields the scorer reads, and force them to the expected types."""
    jobs: list[dict] = []
    for entry in raw:
        if not isinstance(entry, dict) or not str(entry.get("title") or "").strip():
            continue
        item = dict(entry)
        for key in ("title", "company", "summary", "responsibilities"):
            item[key] = str(item.get(key) or "")
        languages = item.get("languages")
        item["languages"] = (
            [str(value) for value in languages if value] if isinstance(languages, list) else []
        )
        jobs.append(item)
    return jobs


def slug(text: str) -> str:
    text = re.sub(r"[^\w]+", "-", (text or "").lower(), flags=re.UNICODE).strip("-_")
    return text or "volunteers"


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Match every volunteer's CV against a job catalogue: one Excel sheet per volunteer."
    )
    parser.add_argument("folder", help="parent folder holding one sub-folder per volunteer")
    parser.add_argument("--jobs", default=str(here / "jobs.json"), help="job catalogue JSON")
    parser.add_argument("--out", default="reports", help="folder for the .xlsx (default: reports)")
    parser.add_argument(
        "--top", type=int, default=MAX_POSITIONS_PER_CV, help="positions per CV (1-50)"
    )
    parser.add_argument(
        "--per-cv", action="store_true", help="one sheet per PDF instead of one per folder"
    )
    parser.add_argument(
        "--summary", action="store_true", help="add an index sheet listing every volunteer first"
    )
    parser.add_argument("--name", default="", help="output file name (default: <folder>-all-volunteers)")
    args = parser.parse_args(argv)

    reconfigure = getattr(sys.stdout, "reconfigure", None)
    if reconfigure is not None:  # Windows: a redirected stdout defaults to the locale code page
        try:
            reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):
            pass

    if not 1 <= args.top <= 50:
        print(f"--top must be between 1 and 50, not {args.top}")
        return 2

    folder = Path(args.folder).expanduser()
    if not folder.is_dir():
        print(f"Not a folder: {folder}")
        return 2

    if Workbook is None:
        print("openpyxl is missing. Run: pip install -r requirements.txt")
        return 2
    if PdfReader is None:
        print("pypdf is missing. Run: pip install -r requirements.txt")
        return 2

    jobs_path = Path(args.jobs).expanduser()
    if not jobs_path.is_file():
        print(f"Job catalogue not found: {jobs_path}")
        return 2
    try:
        jobs = json.loads(jobs_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        print(f"Could not read the job catalogue {jobs_path}: {error}")
        return 2
    if not isinstance(jobs, list) or not jobs:
        print(f"Job catalogue is empty: {jobs_path}")
        return 2
    jobs = clean_jobs(jobs)
    if not jobs:
        print(f"No usable listings in {jobs_path} (each needs a \"title\")")
        return 2

    out_dir = Path(args.out).expanduser()
    if out_dir.exists() and not out_dir.is_dir():
        print(f"--out must be a folder, but {out_dir} is a file")
        return 2

    groups = discover(folder, args.per_cv)
    if not groups:
        print(
            f"No CV PDFs in {folder}\n"
            "Expected: <folder>/<volunteer name>/<cv>.pdf"
        )
        return 2

    found = sum(len(group.pdfs) for group in groups)
    total = sum(
        1 for path in folder.rglob("*") if path.is_file() and path.suffix.lower() == ".pdf"
    )
    if total > found:
        print(
            f"Note: {total - found} PDF(s) sit more than one folder deep and were skipped "
            "(expected: <folder>/<volunteer name>/<cv>.pdf)"
        )

    print(
        f"Reading {len(groups)} {'CV files' if args.per_cv else 'volunteer folders'} "
        f"from {folder.name}"
    )
    unreadable: list[Profile] = []
    for group in groups:
        for pdf in group.pdfs:
            text, warnings = read_pdf(pdf)
            if any("no usable text" in warning or "could not open" in warning for warning in warnings):
                profile = Profile(source=str(pdf), name=pdf.stem, warnings=warnings)
                group.unreadable.append(profile)
                unreadable.append(profile)
                continue
            profile = parse_profile(text, str(pdf), warnings)
            group.profiles.append(profile)
            group.matches.append((profile, rank_matches(profile, jobs, args.top)))
        if args.per_cv and group.profiles:
            group.label = group.profiles[0].name or group.label
        count = len(group.pdfs)
        print(
            f"  {group.label[:30]:<30} {count} CV{'s' if count != 1 else ''} · "
            f"{len(group.profiles)} ok"
            + (f" · {len(group.unreadable)} unreadable" if group.unreadable else "")
        )
        for profile in group.unreadable:
            print(f"      {Path(profile.source).name:<24} — {'; '.join(profile.warnings)}")

    out_path = Path(args.out).expanduser() / f"{slug(args.name or folder.name)}-all-volunteers.xlsx"
    if out_path.exists():
        print(f"Overwriting {out_path}")
    try:
        titles = build_workbook_all(groups, unreadable, out_path, summary=args.summary)
    except OSError as error:
        print(f"Could not write {out_path}: {error}")
        print("Close the file if it is open in Excel, then run again.")
        return 2

    rows = sum(len(ranked) for group in groups for _, ranked in group.matches)
    readable = sum(len(group.profiles) for group in groups)
    print(f"Wrote {out_path}")
    plural = "" if len(groups) == 1 else "s"
    print(
        f"  {len(groups)} volunteer sheet{plural} · {readable} CVs · "
        f"{rows} rows · {len(unreadable)} unreadable"
    )
    preview = ", ".join(titles[:6]) + ("…" if len(titles) > 6 else "")
    print(f"  Sheets: {preview}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
