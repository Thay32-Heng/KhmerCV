"""Turn the employer job-description folders into KhmerCV company listings.

Reads every PDF/DOCX under the source folder, pulls the readable text, and
writes:

    out/listings.json        every listing, with level, requirements and provenance
    out/review.md            what was extracted, what was skipped, what needs a human

The script never writes to the database and never calls the API; importing is a
separate, explicit step.

    python scripts/extract_company_jds.py "/path/to/Job Description"
"""

from __future__ import annotations

import argparse
import html
import json
import re
import subprocess
import unicodedata
import zipfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".heic"}

SKILL_ALIASES = {
    "Microsoft Excel": ("excel",),
    "Microsoft Word": ("ms word", "microsoft word"),
    "Microsoft Office": ("ms office", "microsoft office", "office suite"),
    "Data Entry": ("data entry", "typing"),
    "Customer Service": ("customer service", "customer support"),
    "Communication": ("communication", "communicate"),
    "Teamwork": ("teamwork", "team player", "team work"),
    "Sales": ("sales",),
    "Negotiation": ("negotiat",),
    "Market Research": ("market research", "market survey"),
    "Social Media": ("social media", "facebook page", "tiktok"),
    "Content Creation": ("content creat", "content writ"),
    "Graphic Design": ("graphic design", "photoshop", "illustrator", "canva"),
    "AutoCAD": ("autocad", "auto cad"),
    "Accounting": ("accounting", "account payable", "account receivable"),
    "Bookkeeping": ("bookkeep", "quickbooks"),
    "Payroll": ("payroll",),
    "Recruitment": ("recruit", "talent acquisition"),
    "Human Resources": ("human resource", "hr "),
    "Warehouse": ("warehouse",),
    "Inventory": ("inventory", "stock control", "stock accuracy"),
    "Logistics": ("logistic", "freight", "forwarding"),
    "Shipping": ("shipping", "customs", "clearance"),
    "Procurement": ("procurement", "purchasing", "sourcing"),
    "Quality Control": ("quality control", "quality assurance", "qc "),
    "Production Planning": ("production plan", "production line"),
    "Maintenance": ("maintenance", "repair"),
    "Electrical": ("electrical", "electrician"),
    "Mechanical": ("mechanical", "mep"),
    "Plumbing": ("plumbing", "fire fighting"),
    "HVAC": ("hvac", "air conditioning", "aircon"),
    "Civil Engineering": ("civil engineer", "structural"),
    "Site Supervision": ("site supervision", "site supervisor", "site engineer"),
    "Project Management": ("project management", "project manager"),
    "Report Writing": ("report writing", "reporting"),
    "Problem-Solving": ("problem solving", "problem-solving", "troubleshoot"),
    "Time Management": ("time management", "deadline"),
    "Attention to Detail": (
        "attention to detail",
        "detail-oriented",
        "detail oriented",
    ),
    "Leadership": ("leadership", "supervise", "manage a team"),
    "Cash Handling": ("cash handling", "cashier", "point of sale", "pos system"),
    "Driving License": ("driving license", "driver license", "driving licence"),
}

LANGUAGE_ALIASES = {
    "Khmer": ("khmer",),
    "English": ("english",),
    "Chinese": ("chinese", "mandarin", "chinese speaking"),
    "Korean": ("korean",),
    "Japanese": ("japanese",),
    "Thai": ("thai",),
    "Vietnamese": ("vietnamese",),
}

EDUCATION_ALIASES = (
    ("Master's Degree", ("master degree", "master's degree", "mba")),
    ("Bachelor's Degree", ("bachelor", "degree in", "university degree")),
    ("Associate Degree", ("associate degree", "diploma")),
    ("Vocational Training", ("vocational", "certificate in", "short course")),
    ("High School", ("high school", "grade 12", "secondary school")),
)

SENIOR_TITLE = re.compile(
    r"\b(manager|director|head of|head|chief|senior|supervisor|lead|gm|vice president)\b",
    re.IGNORECASE,
)
YEARS = re.compile(r"(\d{1,2})\s*(?:\+|to|-|–)?\s*(\d{1,2})?\s*year", re.IGNORECASE)
YEARS_CONTEXT = re.compile(
    r"\b(experience|experienced|working|work history|industry|relevant|related|"
    r"minimum|at least|preferably|professional)\b",
    re.IGNORECASE,
)

# Lines that carry protected or non-job criteria are dropped from the summary.
PROTECTED = re.compile(
    r"\b(sex|gender|male|female|age|aged|single|married|marital|nationality|"
    r"religion|height|weight|appearance|good[- ]looking|photo attached|"
    r"salary|salary range|\$ ?\d{2,4}|usd ?\d{2,4})\b",
    re.IGNORECASE,
)

POSTER_SUFFIX = re.compile(r"\s+-\s+[^-]{2,40}$")
NOISE_PREFIX = re.compile(
    r"^(?:job[_\s-]*description[_\s-]*of[_\s-]*|job[_\s-]*description[_\s-]*|"
    r"jdra[\s_-]*|jda[\s_-]*|jd[\s_-]+of[\s_-]+|jd[\s_-]*|ja[\s_-]+|"
    r"\d{4,8}[\s_-]+)",
    re.IGNORECASE,
)
FILE_SUFFIX = re.compile(r"\.(?:pdf|docx|doc)$", re.IGNORECASE)
NOT_A_ROLE = re.compile(
    r"(career fair|job vacancy|template|announcement|combined|job description$|"
    r"basic requirements$|requirements only$)",
    re.IGNORECASE,
)
LANGUAGE_CONTEXT = re.compile(
    r"(fluent|proficien|speak|speaking|language|command of|communicat|"
    r"written|spoken|bilingual|native)",
    re.IGNORECASE,
)
VERSION_SUFFIX = re.compile(
    r"(?:[_\s-]*(?:v\d+(?:\.\d+)?|new update|revised|updated?|final|"
    r"\d{6,8}|\d{1,2}[./]\d{1,2}[./]\d{2,4}))+$",
    re.IGNORECASE,
)
DUTY_START = re.compile(
    r"(job description|responsibilit|duties|duty|tasks|scope of work|"
    r"key accountabilit|role and responsibilit)",
    re.IGNORECASE,
)
REQUIREMENT_START = re.compile(
    r"(requirement|qualification|who you are|what we look for|"
    r"candidate profile|skills and experience|specification)",
    re.IGNORECASE,
)


@dataclass
class Listing:
    company: str
    title: str
    location: str = ""
    work_type: str = ""
    summary: str = ""
    level: str = "entry"
    years_required: int = 0
    requirements: dict[str, list[str]] = field(
        default_factory=lambda: {
            "skills": [],
            "experience": [],
            "education": [],
            "languages": [],
        }
    )
    suggested_requirements: dict[str, list[str]] = field(
        default_factory=lambda: {
            "skills": [],
            "experience": [],
            "education": [],
            "languages": [],
        }
    )
    source_file: str = ""
    warnings: list[str] = field(default_factory=list)


def read_pdf(path: Path) -> str:
    try:
        result = subprocess.run(
            ["pdftotext", "-layout", str(path), "-"],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return result.stdout


def read_docx(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as archive:
            raw = archive.read("word/document.xml").decode("utf-8", "ignore")
    except (KeyError, OSError, zipfile.BadZipFile):
        return ""
    raw = re.sub(r"</w:p>", "\n", raw)
    raw = re.sub(r"<w:tab[^>]*/>", "\t", raw)
    return re.sub(r"<[^>]+>", "", raw)


def read_text(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return read_pdf(path)
    if suffix == ".docx":
        return read_docx(path)
    return ""


def tidy(text: str) -> str:
    text = html.unescape(text)
    text = unicodedata.normalize("NFKC", text).replace("\u00a0", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return "\n".join(line.strip() for line in text.splitlines()).strip()


def clean_title(stem: str, company: str) -> str:
    title = FILE_SUFFIX.sub("", stem)
    # " - Ning" / " - Lao Veasna" is the person who sent the file, but a real
    # title can also contain " - ", so only strip short trailing names.
    match = POSTER_SUFFIX.search(title)
    if (
        match
        and len(title[: match.start()].strip()) >= 4
        and len(match.group(0).split()) <= 4
    ):
        title = title[: match.start()].strip()
    title = re.sub(r"[_]+", " ", title)
    # Filler words that are never part of a job title.
    title = re.sub(
        r"\b(?:job\s*descriptions?|jdra|jda|jd|ja|smr|en|combined|"
        r"job\s*vacanc(?:y|ies)|career\s*fair|template(?:\s*update)?)\b",
        " ",
        title,
        flags=re.IGNORECASE,
    )
    title = re.sub(
        r"^\s*(?:core\s*responsibilities\s*of|basic\s*requirements\s*from|"
        r"recruitment\s*brief\s*|of\s+)",
        "",
        title,
        flags=re.IGNORECASE,
    )
    title = re.sub(r"\s*(?:recruitment\s*brief|brief)$", "", title, flags=re.IGNORECASE)
    title = VERSION_SUFFIX.sub("", title)
    title = re.sub(r"^[\s\d.)\-–—_]+", "", title)
    title = re.sub(r"\s{2,}", " ", title).strip(" -–—.,")

    for candidate in (company, company.split(" Co.")[0], company.rstrip(".,")):
        if candidate and title.lower().startswith(candidate.lower()):
            title = title[len(candidate) :].strip(" -–—.,")
            break
    if company and title.lower().endswith(company.lower().rstrip(".,")):
        title = title[: len(title) - len(company.rstrip(".,"))].strip(" -–—.,")
    # A leftover legal suffix is not a title.
    title = re.sub(
        r"^\s*(?:co\.?,?\s*ltd\.?|ltd\.?)\s*", "", title, flags=re.IGNORECASE
    )
    return title.strip(" -–—.,")


def title_from_text(text: str) -> str:
    match = re.search(
        r"(?im)^\s*(?:job\s*title|position|title)\s*[:\-]\s*(.{3,80})$", text
    )
    return match.group(1).strip(" :-–—.,") if match else ""


def clean_company(folder: str) -> str:
    name = re.sub(r"\s+", " ", folder).strip()
    name = re.sub(r"\s*[-–—]\s*$", "", name)
    return name


def split_roles(text: str) -> list[str]:
    """Split a document that describes several positions into role sections."""
    markers = list(
        re.finditer(r"(?im)^\s*(?:\d{1,2}[.)]\s*)?position\s*[:\-]\s*(.+)$", text)
    )
    if len(markers) < 2:
        return [text]
    sections: list[str] = []
    for index, marker in enumerate(markers):
        start = marker.start()
        end = markers[index + 1].start() if index + 1 < len(markers) else len(text)
        sections.append(text[start:end])
    return sections


def role_title_from_section(section: str) -> str:
    match = re.match(r"(?im)^\s*(?:\d{1,2}[.)]\s*)?position\s*[:\-]\s*(.+)$", section)
    if not match:
        return ""
    title = match.group(1)
    title = re.split(r"\s{2,}|\t|quantity|qty|salary|sex", title, flags=re.IGNORECASE)[
        0
    ]
    return title.strip(" :-–—.,")


def years_mentioned(text: str) -> int:
    """Highest experience requirement, ignoring age ranges ("20-25 years old")."""
    values: list[int] = []
    for match in YEARS.finditer(text):
        window = text[max(0, match.start() - 30) : match.end() + 30].lower()
        local = text[max(0, match.start() - 12) : match.end() + 12].lower()
        if re.search(r"\b(?:age|aged|old|years old|birth)\b", local):
            continue
        if not YEARS_CONTEXT.search(window):
            continue
        values.append(int(match.group(2) or match.group(1)))
    return min(max(values, default=0), 20)


def level_for(title: str, years: int) -> str:
    if years >= 3 or SENIOR_TITLE.search(title):
        return "senior"
    if years >= 1:
        return "mid"
    return "entry"


def detect_languages(text: str) -> list[str]:
    """Only count a language that appears near a fluency-style word."""
    found: list[str] = []
    for name, needles in LANGUAGE_ALIASES.items():
        for needle in needles:
            for match in re.finditer(re.escape(needle), text, re.IGNORECASE):
                window = text[max(0, match.start() - 90) : match.end() + 90]
                if LANGUAGE_CONTEXT.search(window):
                    found.append(name)
                    break
            if name in found:
                break
    return found


def detect_education(text: str) -> list[str]:
    """Pick the lowest level mentioned, so a listing is not over-gated."""
    lowered = text.lower()
    found = [
        name
        for name, needles in EDUCATION_ALIASES
        if any(n in lowered for n in needles)
    ]
    return found[-1:] if found else []


def summary_from(text: str, limit: int = 900) -> str:
    lines = [line for line in text.splitlines() if line.strip()]
    start = 0
    for index, line in enumerate(lines):
        if DUTY_START.search(line) or REQUIREMENT_START.search(line):
            start = index
            break
    kept: list[str] = []
    for line in lines[start:]:
        if PROTECTED.search(line):
            continue
        if re.fullmatch(r"[\s\-–—•·|_=]+", line):
            continue
        kept.append(re.sub(r"^[-–—•·*]\s*", "", line))
        if sum(len(item) for item in kept) > limit:
            break
    return " ".join(kept)[:limit].strip()


def location_from(text: str) -> str:
    for city in (
        "Phnom Penh",
        "Siem Reap",
        "Sihanoukville",
        "Battambang",
        "Kampong Cham",
        "Poipet",
        "Kandal",
        "Takeo",
        "Kampot",
        "Kampong Speu",
    ):
        if re.search(re.escape(city), text, re.IGNORECASE):
            return city
    return ""


def work_type_from(text: str) -> str:
    """Return a work arrangement only when it is actually stated."""
    for label, pattern in (
        ("Full-time", r"\bfull[\s-]?time\b"),
        ("Part-time", r"\bpart[\s-]?time\b"),
        ("Contract", r"\bcontract(?:ual)?\b"),
        ("Internship", r"\bintern(?:ship)?\b"),
        ("Temporary", r"\btemporary\b"),
    ):
        if re.search(pattern, text, re.IGNORECASE):
            return label
    return ""


def build_listing(
    company: str, path: Path, root: Path, text: str, title_hint: str = ""
) -> Listing:
    text = tidy(text)
    generic_filename = re.search(
        r"(?:basic[_\s-]*requirements|job[_\s-]*vacanc(?:y|ies)|"
        r"career[_\s-]*fair|combined)",
        path.stem,
        re.IGNORECASE,
    )
    title = title_hint or (
        "Role to review" if generic_filename else clean_title(path.stem, company)
    )
    company_key = company.casefold().rstrip("., ")
    if not title_hint and (
        len(title) < 4
        or NOT_A_ROLE.search(title)
        or title.casefold() == company_key
        or (len(title) < 8 and company_key.startswith(title.casefold()))
    ):
        title = title_from_text(text) or title
    if len(title) < 3:
        title = "Role to review"
    years = years_mentioned(text)
    listing = Listing(
        company=company,
        title=title,
        location=location_from(text),
        work_type=work_type_from(text),
        summary=summary_from(text),
        level=level_for(title, years),
        years_required=years,
        source_file=str(path.relative_to(root)),
    )
    # Keep extraction hints separate. No auto-extracted text enters scoring
    # until a person reviews it in the Job Matching editor.
    listing.suggested_requirements["languages"] = detect_languages(text)
    listing.suggested_requirements["education"] = detect_education(text)
    listing.suggested_requirements["skills"] = [
        name
        for name, needles in SKILL_ALIASES.items()
        if any(n in text.lower() for n in needles)
    ]
    if not listing.suggested_requirements["languages"]:
        listing.warnings.append("No language requirement found; confirm Khmer/English.")
    if not listing.suggested_requirements["skills"]:
        listing.warnings.append(
            "No skill requirement matched the vocabulary; review by hand."
        )
    if listing.years_required:
        listing.suggested_requirements["experience"] = [
            f"{listing.years_required}+ years experience"
        ]
    if not listing.summary:
        listing.warnings.append("No readable description text; summary is empty.")
    if len(title) < 4 or NOT_A_ROLE.search(title) or title == "Role to review":
        listing.warnings.append("Title needs a human read; it came from the filename.")
    if listing.suggested_requirements["education"] == ["Master's Degree"]:
        listing.warnings.append("Education read as Master's; confirm the real level.")
    return listing


def collect(root: Path) -> tuple[list[Listing], list[str]]:
    listings: list[Listing] = []
    skipped: list[str] = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir()):
        company = clean_company(folder.name)
        for path in sorted(folder.rglob("*")):
            if not path.is_file():
                continue
            suffix = path.suffix.lower()
            if suffix in IMAGE_SUFFIXES:
                skipped.append(str(path.relative_to(root)))
                continue
            text = read_text(path)
            if not text.strip():
                if suffix in {".pdf", ".docx"}:
                    skipped.append(str(path.relative_to(root)))
                continue
            sections = split_roles(text)
            if len(sections) > 1:
                for section in sections:
                    hint = role_title_from_section(section)
                    if not hint:
                        continue
                    listings.append(build_listing(company, path, root, section, hint))
            else:
                listings.append(build_listing(company, path, root, text))
    return listings, skipped


def dedupe(listings: list[Listing]) -> tuple[list[Listing], int]:
    seen: set[tuple[str, str]] = set()
    unique: list[Listing] = []
    dropped = 0
    for listing in listings:
        key = (listing.company.casefold(), listing.title.casefold())
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        unique.append(listing)
    return unique, dropped


def write_review(
    listings: list[Listing], skipped: list[str], dropped: int, path: Path
) -> None:
    by_level: dict[str, int] = {}
    for listing in listings:
        by_level[listing.level] = by_level.get(listing.level, 0) + 1
    companies = {listing.company for listing in listings}
    lines = [
        "# Company JD extraction",
        "",
        f"- listings: **{len(listings)}**",
        f"- companies: **{len(companies)}**",
        f"- duplicates dropped: {dropped}",
        (
            f"- entry: {by_level.get('entry', 0)} · mid: {by_level.get('mid', 0)}"
            f" · senior: {by_level.get('senior', 0)}"
        ),
        f"- files needing OCR or a manual read: {len(skipped)}",
        "",
        "Unreviewed requirement hints are stored separately and do not affect match scores.",
        "",
        "## Needs a human",
        "",
    ]
    for listing in listings:
        if listing.level != "entry":
            continue
        gaps = [w for w in listing.warnings]
        if gaps:
            lines.append(
                f"- **{listing.company}** — {listing.title}: {'; '.join(gaps)}"
            )
    lines += ["", "## Skipped files (images or unreadable)", ""]
    lines += [f"- `{item}`" for item in skipped]
    lines += ["", "## Entry-level shortlist", ""]
    for listing in listings:
        if listing.level == "entry" and listing.title != "Role to review":
            langs = ", ".join(listing.suggested_requirements["languages"]) or "—"
            lines.append(
                f"- {listing.company} — {listing.title} ({langs}) `{listing.source_file}`"
            )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source", type=Path, help="Folder holding the company JD folders"
    )
    parser.add_argument("--out", type=Path, default=None, help="Output folder")
    args = parser.parse_args()

    root: Path = args.source
    if not root.is_dir():
        raise SystemExit(f"Not a folder: {root}")
    out = args.out or (root / "_import")
    out.mkdir(parents=True, exist_ok=True)

    listings, skipped = collect(root)
    listings, dropped = dedupe(listings)
    listings.sort(
        key=lambda item: (item.level != "entry", item.company.casefold(), item.title)
    )

    (out / "listings.json").write_text(
        json.dumps([asdict(item) for item in listings], ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    write_review(listings, skipped, dropped, out / "review.md")

    entry = sum(1 for item in listings if item.level == "entry")
    print(f"listings: {len(listings)} ({entry} entry-level)")
    print(f"companies: {len({item.company for item in listings})}")
    print(f"skipped files: {len(skipped)}")
    print(f"written to: {out}")


if __name__ == "__main__":
    main()
