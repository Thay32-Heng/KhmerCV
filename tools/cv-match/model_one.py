#!/usr/bin/env python3
"""CV → job matches, straight from a folder of PDFs.

    python model.py "path/to/folder"
    python model.py "path/to/folder" --out reports --top 5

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
except ImportError:  # pragma: no cover - reported in main()
    Workbook = None  # type: ignore[assignment]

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
        ("air-condition", "air condition", "aircon", "hvac", "refrigerant", "copper pipe", "cooling"),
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
        ("administration", "admin", "office", "document", "secretary", "receptionist",
         "microsoft office", "excel"),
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
    "electrical": ("Electrical wiring", ("electrical wiring", "electrical installation", "electrician")),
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
    r"^(?:contact|about me|profile|summary|work experience|experience|employment|education|"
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


def _term_in(haystack: str, term: str) -> bool:
    """Left-boundary match: 'weld' finds 'welding', 'car' does not find 'carpet'."""
    needle = re.sub(r"[^a-z0-9\u1780-\u17ff]+", " ", term.lower()).strip()
    return bool(needle) and f" {needle}" in haystack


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
    profile.experiences = parse_experience(lines, profile.position)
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
        profile.position = profile.experiences[0].title
    return profile


def find_name(lines: list[str], source: str) -> str:
    """The file name is the most reliable identity: two-column CVs scramble the heading."""
    stem = re.sub(r"^\d+[.\s]*", "", Path(source).stem)
    stem = re.sub(r"[_\-–]+", " ", stem).strip()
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
    return stem.title()


ROLE_WORDS = re.compile(
    r"\b(manager|officer|assistant|technician|driver|operator|worker|supervisor|"
    r"engineer|coordinator|specialist|teacher|trainer|chef|cook|cleaner|guard|cashier|"
    r"clerk|mechanic|welder|secretary|receptionist|staff|leader|head|director|"
    r"manufacturer|assembler|inspector|cashier)\b",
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


def is_education_anchor(lines: list[str], index: int, line: str) -> bool:
    """A date range belongs to education when it sits next to a school heading.

    Prose that merely mentions a school ("...primary education at Kok Pouy
    Primary School...") is not an education block, so long sentences are ignored.
    """
    if SCHOOL_WORDS.search(line):
        return True
    for neighbour in (lines[index - 1] if index else "", *lines[index + 1: index + 2]):
        if not neighbour or len(neighbour.split()) > 6:
            continue
        if SCHOOL_WORDS.search(neighbour):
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
    return [item for item in blocks if item.duties or item.title]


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
    if re.match(
        r"^(?:company|employer|address|sector|email|e-mail|phone|tel|position|role|"
        r"certificate|certificates|course|courses|training|"
        r"key responsibilities|responsibilities|duties|worked|work|assisted|handled|"
        r"oversaw|managed|managed|led|coordinated|supported|performed|operated|responsible|"
        r"provided|maintained|supervised|assigned|monitored)\b",
        line,
        re.IGNORECASE,
    ):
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
    if not item.title and role_candidate(previous, max_len=70):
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


def looks_like_role(line: str) -> bool:
    if len(line) > 70 or DATE_RANGE.search(line):
        return False
    if re.match(
        r"^(?:company|employer|address|sector|email|e-mail|phone|tel|responsibilities|"
        r"worked|work|assisted|handled)\b",
        line,
        re.IGNORECASE,
    ):
        return False
    if is_education_line(line):
        return False
    return bool(re.search(r"[A-Za-z]{3}", line))


def fallback_experience(lines: list[str], fallback_title: str) -> list[Experience]:
    """A CV with no dates still has duties worth reading."""
    prose = [line for line in lines if len(line) > 30 and not CERT_WORDS.search(line)]
    if not prose:
        return []
    title = fallback_title or "Role not stated"
    return [Experience(title=title, duties=" ".join(prose))]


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


def score_pair(profile: Profile, job: dict) -> Match:
    certificates_text = " ".join(item.name for item in profile.certificates)
    certified = set(training_in(certificates_text))

    title_hits = families_in(job.get("title", ""))
    primary = title_hits[0] if title_hits else (families_in(job.get("summary", "")) or [None])[0]
    empty = Match(job, 0, "No evidence", 0, 0, "", 0, [], [], primary or "", 0)
    if not primary:
        return empty

    carriers = [item for item in profile.experiences if primary in families_in(item.title)]
    duty_carriers = [item for item in profile.experiences if primary in families_in(item.duties)]
    ranked_carriers = sorted(carriers + duty_carriers, key=lambda item: item.years, reverse=True)
    if not ranked_carriers:
        return empty

    evidence = ranked_carriers[0]
    named_by_certificate = CERTIFICATE_TRADES.get(primary) in certified
    named_by_title = bool(carriers)

    if named_by_title or named_by_certificate:
        role_points = 60
    elif evidence.years >= 2:
        role_points = 50
    else:
        role_points = 35

    summary_only = not title_hits
    level_gap = bool(SENIOR_JOB.search(job.get("title", ""))) and not any(
        SENIOR_CV.search(item.title) and item.years > 0 for item in profile.experiences
    )
    if summary_only:
        role_points = min(role_points, 35)
    elif level_gap:
        role_points = min(role_points, 40)

    wanted = training_in(f"{job.get('title', '')} {job.get('summary', '')}")
    held = [key for key in wanted if key in certified]
    training_points = round(len(held) / min(len(wanted), 2) * 20) if wanted else 0

    needed = 0
    years_match = re.search(
        r"\b(\d{1,2})\s*(?:\+|to|-|–)?\s*\d{0,2}\s*\+?\s*years?",
        f"{job.get('summary', '')} {job.get('responsibilities', '')}",
        re.IGNORECASE,
    )
    if years_match:
        needed = int(years_match.group(1))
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

    percentage = min(100, role_points + min(20, training_points) + years_points + language_points)

    if summary_only:
        fit = "Partial"
    elif role_points >= 60:
        fit = "Strong"
    elif role_points == 50:
        fit = "Good"
    elif role_points == 40:
        fit = "Stretch"
    else:
        fit = "Partial"

    tier = 0 if summary_only else 3 if named_by_certificate else 2 if named_by_title else 1

    return Match(
        job=job,
        percentage=percentage,
        fit=fit,
        role_points=role_points,
        training_points=training_points,
        role_label=f"{evidence.title} ({evidence.label})",
        role_years=evidence.years,
        training_held=[TRAINING_TERMS[key][0] for key in held],
        training_wanted=[TRAINING_TERMS[key][0] for key in wanted],
        family=FAMILIES[primary][0],
        evidence_tier=tier,
    )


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
    return sorted(best.values(), key=_order)[:top]


def _order(item: Match) -> tuple:
    return (-item.evidence_tier, -FIT_RANK.get(item.fit, 0), -item.role_years, -item.percentage)


# --------------------------------------------------------------------------- #
# Workbook
# --------------------------------------------------------------------------- #

FIT_FILL = {"Strong": "DCFCE7", "Good": "DBEAFE", "Stretch": "FEF3C7", "Partial": "F1F5F9"}
HEADER_FILL = "1F2937"


def build_workbook(
    results: list[tuple[Profile, list[Match]]], unreadable: list[Profile], path: Path
) -> None:
    if Workbook is None:
        raise SystemExit("openpyxl is missing. Run: pip install -r requirements.txt")

    book = Workbook()
    matches = book.active
    matches.title = "Matches"
    headers = ["CV", "ROLE ON CV", "JOB", "COMPANY", "TRAINING ON CV", "FIT", "Match"]
    matches.append(headers)
    for profile, ranked in results:
        for item in ranked:
            matches.append([
                profile.name,
                item.role_label,
                item.job.get("title", ""),
                item.job.get("company", ""),
                "; ".join(item.training_held) or "—",
                item.fit,
                item.percentage / 100,
            ])
    _style(matches, len(headers), [26, 38, 46, 30, 38, 11, 9])
    for row in matches.iter_rows(min_row=2, min_col=6, max_col=6):
        for cell in row:
            cell.fill = PatternFill("solid", fgColor=FIT_FILL.get(cell.value, "FFFFFF"))
    for row in matches.iter_rows(min_row=2, min_col=7, max_col=7):
        for cell in row:
            cell.number_format = "0%"

    profiles = book.create_sheet("Profiles")
    profiles.append(
        ["CV", "POSITION", "ROLES", "YEARS", "CERTIFICATES", "LANGUAGES", "EDUCATION", "WARNINGS"]
    )
    for profile, _ in results:
        profiles.append([
            profile.name,
            profile.position,
            "\n".join(f"{item.title} ({item.label})" for item in profile.experiences),
            profile.years_total,
            "\n".join(item.name for item in profile.certificates),
            ", ".join(f"{name}{f' ({level})' if level else ''}" for name, level in profile.languages),
            " | ".join(profile.education)[:400],
            "; ".join(profile.warnings),
        ])
    _style(profiles, 8, [26, 34, 46, 8, 42, 30, 44, 34])

    if unreadable:
        bad = book.create_sheet("Unreadable")
        bad.append(["FILE", "REASON"])
        for profile in unreadable:
            bad.append([Path(profile.source).name, "; ".join(profile.warnings) or "no text"])
        _style(bad, 2, [42, 70])

    rules = book.create_sheet("How it scores")
    for line in [
        ["Signal", "Points", "Rule"],
        ["Role", 60, "the advert's title names a trade the CV worked in; a trade certificate counts"],
        ["Training", 20, "courses the CV holds that the advert asks for"],
        ["Years", 10, "CV years against the years the advert asks for"],
        ["Language", 10, "language the advert requires vs the CV's languages"],
        ["", "", ""],
        ["FIT", "", "Strong = same trade, same level"],
        ["", "", "Good = trade named only in the CV's duties"],
        ["", "", "Stretch = same trade, but the advert is engineer/manager level"],
        ["", "", "Partial = the advert's own title does not name the trade"],
        ["", "", ""],
        ["Limit", "", f"{MAX_POSITIONS_PER_CV} positions per CV; duplicates by title+company collapse"],
        ["Unreadable", "", "a PDF with no usable text is listed, never silently dropped"],
    ]:
        rules.append(line)
    _style(rules, 3, [16, 8, 90])

    path.parent.mkdir(parents=True, exist_ok=True)
    book.save(path)


def _style(sheet, columns: int, widths: list[int]) -> None:
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = f"A1:{get_column_letter(columns)}{sheet.max_row}"
    for index in range(1, columns + 1):
        sheet.column_dimensions[get_column_letter(index)].width = widths[index - 1]
        cell = sheet.cell(row=1, column=index)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=HEADER_FILL)
        cell.alignment = Alignment(vertical="center")
    for row in sheet.iter_rows(min_row=2):
        for cell in row:
            cell.alignment = Alignment(vertical="top", wrap_text=True)


# --------------------------------------------------------------------------- #
# CLI
# --------------------------------------------------------------------------- #

def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "cv-report"


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(
        description="Match every CV in a folder against a job catalogue and write one Excel workbook."
    )
    parser.add_argument("folder", help="folder containing the CV PDFs")
    parser.add_argument("--jobs", default=str(here / "jobs.json"), help="job catalogue JSON")
    parser.add_argument("--out", default="reports", help="folder for the .xlsx (default: reports)")
    parser.add_argument("--top", type=int, default=MAX_POSITIONS_PER_CV, help="positions per CV")
    parser.add_argument("--sheet-name", default="", help="workbook name shown in the Save dialog")
    args = parser.parse_args(argv)

    folder = Path(args.folder).expanduser()
    if not folder.is_dir():
        print(f"Not a folder: {folder}")
        return 2

    seen: set[Path] = set()
    pdfs: list[Path] = []
    for candidate in sorted(folder.iterdir()):
        if candidate.suffix.lower() == ".pdf" and candidate not in seen:
            seen.add(candidate)
            pdfs.append(candidate)
    if not pdfs:
        print(f"No PDF files in {folder}")
        return 2

    jobs_path = Path(args.jobs).expanduser()
    if not jobs_path.exists():
        print(f"Job catalogue not found: {jobs_path}")
        return 2
    jobs = json.loads(jobs_path.read_text(encoding="utf-8"))
    if not isinstance(jobs, list) or not jobs:
        print(f"Job catalogue is empty: {jobs_path}")
        return 2

    print(f"Reading {len(pdfs)} PDFs from {folder.name}")
    results: list[tuple[Profile, list[Match]]] = []
    unreadable: list[Profile] = []
    for pdf in pdfs:
        text, warnings = read_pdf(pdf)
        if any("no usable text" in warning or "could not open" in warning for warning in warnings):
            unreadable.append(Profile(source=str(pdf), name=pdf.stem, warnings=warnings))
            print(f"  {pdf.name:<26} unreadable — {'; '.join(warnings)}")
            continue
        profile = parse_profile(text, str(pdf), warnings)
        results.append((profile, rank_matches(profile, jobs, args.top)))
        print(
            f"  {pdf.name:<26} ok   {len(profile.experiences)} roles · "
            f"{len(profile.certificates)} courses · {len(profile.languages)} languages"
            + (f"  ({'; '.join(profile.warnings)})" if profile.warnings else "")
        )

    print(
        f"Scoring {len(results)} CVs x {len(jobs)} jobs "
        "(role 60 · training 20 · years 10 · language 10)"
    )
    out_path = Path(args.out).expanduser() / f"{slug(args.sheet_name or folder.name)}-role-training.xlsx"
    build_workbook(results, unreadable, out_path)

    rows = sum(len(ranked) for _, ranked in results)
    print(f"Wrote {out_path}  ({rows} rows, {len(unreadable)} unreadable)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
