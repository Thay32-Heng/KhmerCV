"""Import one volunteer's row from the HRCC intake sheet into a CV draft.

One call to the configured provider turns a pasted spreadsheet row into the same
shape the wizard edits. Nothing is approved: every generated field lands as
"needs review", exactly like a per-field translation.

The sheet (as used by HRCC) has these columns, in this order — note that 10, 11
and 13 sit at the end after 12, and that columns 7.1 / 7.2 are usually empty
because every job is written inside column 7:

  1 full name · 2 gender · 3 date of birth · 4 phone/telegram · 5 address ·
  6 education history · 7 work experience · 7.1 second job · 7.2 third job ·
  8 certifications · 9 languages · 12 reference · 13 recommendation ·
  11 preferred position · 10 soft skills
"""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError

from .ai.provider import NoopTranslator, Translator
from .ai.provider import build_translator as _build_translator
from .config import settings
from .translation import AI_PROVIDER_MESSAGES
from .schemas import (
    Certificate,
    CVUpdate,
    Education,
    Experience,
    Language,
    Reference,
    Template,
    TranslationBinding,
)
from .util import new_id

IMPORT_SYSTEM = """You turn one row of a Cambodian NGO volunteer spreadsheet into CV data.

The current HRCC sheet has 16 columns in this exact left-to-right order:
1 Khmer full name; 2 gender; 3 date of birth; 4 contact/Telegram number;
5 current address; 6 education; 7 first work experience; 8 second work
experience; 9 third work experience; 10 certifications and skills; 11 language
proficiency; 12 reference; 13 recommendation/suggestion; 14 preferred position;
15 soft skills; 16 English full name. The printed numbering in the headings is
not column order: headings 8, 9, 12, 13, 11, 10 appear in that sequence near
the end. The headers may be bilingual Khmer/English and copied as Markdown with
pipe separators and a separator row. Use the English words in parentheses and
the Khmer header text to identify each column. A headerless Google Sheets data
row uses the same left-to-right order. Preserve tabs and empty cells; do not
shift columns just because a value is blank. Columns 7, 8, and 9 are separate
jobs and must all be included. Column 10 can contain both certificates and
skills; classify its contents into the matching fields. If the paste is a
vertical list or otherwise has no reliable tabular positions, infer fields
from recognizable content. Never treat a heading or skill/education value as
the person's name when another cell looks like the name; if the name is
unclear, leave it empty rather than inventing one.

RULES (all mandatory):
1. Return ONE JSON object and nothing else. No markdown, no explanation.
2. Copy facts. Never invent an employer, school, course, phone number, date,
   year, or duration that is not in the input.
3. Keep the Khmer wording in the `*_km` fields and the raw job text in
   `description_km`. Every other field is English: translate or transliterate.
4. Romanise every personal name into the Latin spelling a Cambodian CV uses:
   the volunteer's name and the reference's name. Never substitute a different
   name.
5. Split multi-line cells into one entry per item. A job line starts with a year
   range ("2009-2010", "2019-2025", "2026 until present"). An education line
   starts with a year range followed by the school.
   `education[i].institution` is the school name in Latin letters: transliterate
   a Khmer name ("វិទ្យាល័យបាកាន" -> "Bakan High School") and never substitute a
   different school. `education[i].field` (subject or level) is English too. The
   education `description` only adds the grade or result and must not repeat the
   school name.
6. Job titles are short CV labels ("Garment Factory Worker"), not sentences.
   Put the detail into description_en, one duty per line.
7. Dates become `D Month YYYY` (08.07.1987 -> 8 July 1987). A year alone stays a
   year. Never guess a missing month or day.
8. `current` is true when the line says present (or the Khmer equivalent).
9. Certificates: `provider` is the school, institute or company named in the
   text (a driving school, ITI, ISAC...). Leave it empty only when the text
   names none.
10. Soft skills: if the row lists them, use exactly those, split into items. If
    that cell is empty, propose 5-7 short professional skills supported by the
    work described in the row.
11. `languages`: only what the row states. "a little" -> Basic, "fluent" ->
    Fluent, "native" -> Native. Do not add Khmer; the application does that.
12. `position_en` is the preferred position, translated. Empty when absent.
13. `reference` is one person: romanised name, occupation, phone. Empty strings
    when the row has no reference.
14. `phone_is_telegram` is true when the row labels the number as Telegram.
15. Education holds schools and study programmes only; a short course, driving
    licence or training certificate belongs in `certificates`, never in both.
16. Empty input means an empty string or an empty list. Never use null.

JSON shape (every key always present):
{
  "name_km": "", "name_en": "", "gender": "", "birth_date": "",
  "phone": "", "phone_is_telegram": false, "email": "", "address_km": "", "address_en": "",
  "position_km": "", "position_en": "", "recommendation": "",
  "experiences": [
    {"start": "", "end": "", "current": false, "title_en": "", "company": "",
     "location": "", "description_km": "", "description_en": ""}
  ],
  "education": [
    {"start": "", "end": "", "level": "", "institution": "", "field": "",
     "description": ""}
  ],
  "certificates": [{"date": "", "name": "", "provider": ""}],
  "skills": [""],
  "languages": [{"name": "", "proficiency": ""}],
  "reference": {"name": "", "occupation": "", "phone": ""}
}
"""

#: Added first to every imported CV. The volunteer's own reference follows it.
DEFAULT_REFERENCE = {
    "name": "Seang Mengsang",
    "relationship": "HRCC",
    "phone": "092 499 747",
}

#: The provider is asked for soft skills on every import, but a combo model
#: sometimes returns an empty list. These are the product's floor, not a claim
#: about the volunteer: the review step shows them and they are editable.
FALLBACK_SKILLS = [
    "Responsibility",
    "Adaptability",
    "Time management",
    "Teamwork",
    "Attention to detail",
]

MAX_IMPORT_CHARS = 12_000

#: A reasoning model charges wall-clock time for every job it has to copy, and the
#: whole chain (provider 45s, function 60s) fails long before a 30-job row is
#: done. Measured against the real gateway: 5 jobs 13.7s, 16 jobs 34.6s, 70 jobs
#: 121.8s. So the prompt keeps the most recent jobs and the response says how many
#: were left out — a visible gap the volunteer fills in the wizard, never a
#: silent loss. The lever is the number of job entries, not the character count:
#: the time goes on generating them, not on reading the row.
MAX_JOBS_IN_PROMPT = 3

#: "2009-2010 …", "2019 …", "2026 until present …" — a work line starts with a year.
_YEAR_START = re.compile(r"^\s*((?:19|20)\d{2})\b")
#: A line with a year that names a school is education, not a job: keep it.
_SCHOOL_WORDS = re.compile(
    r"school|university|college|institute|academy|lyc[ée]e|primary|secondary|grade"
    r"|សាលា|វិទ្យាល័យ|សកលវិទ្យាល័យ|បឋម|មធ្យម|បណ្ឌិត",
    re.IGNORECASE,
)


def trim_row(text: str) -> tuple[str, int]:
    """Shorten a long paste before it reaches the provider.

    Returns ``(text_to_send, jobs_left_out)``. Only lines that look like a job are
    candidates: the newest ones (highest start year) stay and the older ones are
    dropped and counted. A row with no more than the cap is returned untouched,
    so an ordinary import behaves exactly as before.
    """
    # Google Sheets copies multiline cell values as physical lines. Those job
    # lines no longer line up with tab-delimited columns, so find year-prefixed
    # jobs in the full paste and trim only when the work-history column is
    # present (or when this is a headerless row with enough tabbed columns).
    lines = text.splitlines()
    has_work_column = any(
        "work" in cell.lower() and ("experience" in cell.lower() or "history" in cell.lower())
        for line in lines
        for cell in line.split("\t")
    ) or max((len(line.split("\t")) for line in lines), default=0) > 6
    jobs: list[tuple[int, int, int]] = []
    for line_index, line in enumerate(lines):
        for cell_index, cell in enumerate(line.split("\t")):
            match = _YEAR_START.match(cell)
            if match is None or _SCHOOL_WORDS.search(cell) or not has_work_column:
                continue
            jobs.append((int(match.group(1)), line_index, cell_index))

    if len(jobs) <= MAX_JOBS_IN_PROMPT:
        return text, 0

    keep = {
        (line_index, cell_index)
        for _year, line_index, cell_index in sorted(jobs, reverse=True)[:MAX_JOBS_IN_PROMPT]
    }
    job_cells = {(line_index, cell_index) for _year, line_index, cell_index in jobs}
    shortened_lines = []
    for line_index, line in enumerate(lines):
        cells = line.split("\t")
        for cell_index in range(len(cells)):
            if (line_index, cell_index) in job_cells and (line_index, cell_index) not in keep:
                cells[cell_index] = ""
        shortened_lines.append("\t".join(cells))
    return "\n".join(shortened_lines), len(jobs) - MAX_JOBS_IN_PROMPT

GENDER_MAP = {
    "male": "Male",
    "m": "Male",
    "female": "Female",
    "f": "Female",
}


class _Experience(BaseModel):
    start: str = ""
    end: str = ""
    current: bool = False
    title_en: str = ""
    company: str = ""
    location: str = ""
    description_km: str = ""
    description_en: str = ""


class _Education(BaseModel):
    start: str = ""
    end: str = ""
    level: str = ""
    institution: str = ""
    field: str = ""
    description: str = ""


class _Certificate(BaseModel):
    date: str = ""
    name: str = ""
    provider: str = ""


class _Language(BaseModel):
    name: str = ""
    proficiency: str = ""


class _Reference(BaseModel):
    name: str = ""
    occupation: str = ""
    phone: str = ""


class ImportPerson(BaseModel):
    name_km: str = ""
    name_en: str = ""
    gender: str = ""
    birth_date: str = ""
    phone: str = ""
    phone_is_telegram: bool = False
    email: str = ""
    address_km: str = ""
    address_en: str = ""
    position_km: str = ""
    position_en: str = ""
    recommendation: str = ""
    # Caps are a safety rail: a prompt-injected row must not dictate list sizes.
    experiences: list[_Experience] = Field(default_factory=list, max_length=20)
    education: list[_Education] = Field(default_factory=list, max_length=20)
    certificates: list[_Certificate] = Field(default_factory=list, max_length=20)
    skills: list[str] = Field(default_factory=list, max_length=20)
    languages: list[_Language] = Field(default_factory=list, max_length=20)
    reference: _Reference = Field(default_factory=_Reference)
    # Set by `extract_person`, never by the model: how many older job lines were
    # left out of the prompt to keep the call inside its time budget.
    truncated_jobs: int = 0


class ReferenceInput(BaseModel):
    """The Settings → Default reference values, validated before they reach a CV."""

    name: str = Field(default="", max_length=120)
    relationship: str = Field(default="", max_length=120)
    organization: str = Field(default="", max_length=120)
    phone: str = Field(default="", max_length=60)


class ImportRequest(BaseModel):
    """What the Create page sends: the pasted sheet text and the app settings."""

    row: str = Field(default="", max_length=MAX_IMPORT_CHARS)
    default_reference: ReferenceInput | None = None
    template: str = Field(default="modern", max_length=12)
    # Stored on the CV; the wizard can then call /enrich for Medium or High.
    detail: Literal["low", "medium", "high"] = "low"


_STRING_FIELDS = {
    "name_km",
    "name_en",
    "gender",
    "birth_date",
    "phone",
    "email",
    "address_km",
    "address_en",
    "position_km",
    "position_en",
    "recommendation",
}
_LIST_FIELDS = {"experiences", "education", "certificates", "skills", "languages"}


def _normalise(payload: dict[str, Any]) -> dict[str, Any]:
    """Turn a model's nulls into the empty values the schema documents.

    ``"experiences": null`` is the single most likely deviation from the prompt's
    rule about nulls, and without this one null throws away a 20-second call.
    """
    cleaned: dict[str, Any] = {}
    for key, value in payload.items():
        if key in _STRING_FIELDS:
            cleaned[key] = value if isinstance(value, str) else ""
        elif key in _LIST_FIELDS:
            cleaned[key] = value if isinstance(value, list) else []
        elif key == "reference":
            cleaned[key] = value if isinstance(value, dict) else {}
        else:
            cleaned[key] = value

    for key in _LIST_FIELDS & payload.keys():
        cleaned[key] = [
            {inner: "" if item_value is None else item_value for inner, item_value in item.items()}
            if isinstance(item, dict)
            else ""
            for item in cleaned[key]
        ]
    if isinstance(cleaned.get("reference"), dict):
        cleaned["reference"] = {
            inner: "" if item_value is None else item_value
            for inner, item_value in cleaned["reference"].items()
        }
    return cleaned


def build_prompt(text: str) -> str:
    return (
        "Spreadsheet paste between the markers. It may be a bilingual Markdown "
        "header table, a tab-separated data row with no headers, or a single "
        "Google Sheets row whose cells contain line breaks. Use the exact HRCC "
        "16-column map in the system instructions. Keep columns 7, 8, and 9 as "
        "separate work experiences; split certificates and skills from column 10. "
        "Preserve tabs, empty cells, pipes, and line breaks as boundaries.\n"
        "<<<SHEET\n"
        f"{text.strip()}\n"
        "SHEET>>>\n"
        "Return the JSON object now."
    )


def extract_person(text: str, translator: Translator | None = None) -> tuple[ImportPerson | None, str]:
    """Run the provider and validate its JSON. Returns ``(person, error_code)``."""
    if not text.strip():
        return None, "empty_row"
    if len(text) > MAX_IMPORT_CHARS:
        return None, "row_too_long"

    provider: Translator = translator if translator is not None else _build_translator(settings)
    if isinstance(provider, NoopTranslator):
        return None, provider.code
    complete = getattr(provider, "complete_json", None)
    if complete is None:
        return None, "provider_not_configured"

    prompt_row, left_out = trim_row(text)
    # Return a clear provider timeout before the browser's 150-second request
    # budget expires, leaving time to serialize and commit the draft.
    try:
        payload, code = complete(
            IMPORT_SYSTEM,
            build_prompt(prompt_row),
            timeout=90.0,
        )
    except TypeError:
        payload, code = complete(
            IMPORT_SYSTEM,
            build_prompt(prompt_row),
        )
    if code or payload is None:
        return None, code or "malformed_response"
    try:
        person = ImportPerson.model_validate(_normalise(payload))
    except ValidationError:
        return None, "malformed_response"
    person.truncated_jobs = left_out
    if not (person.name_km.strip() or person.name_en.strip()):
        # A header row pasted alone, or a truncated answer: never create a CV.
        return None, "row_unreadable"
    # The HRCC sheet's contact column is "Contact Number or telegram", so a row
    # that mentions Telegram anywhere is a Telegram number. The checkbox in the
    # wizard can still override it.
    if not person.phone_is_telegram and "telegram" in text.lower():
        person.phone_is_telegram = True
    return person, ""


def _clean_name(person: ImportPerson) -> tuple[str, str]:
    """Never let a name be dropped: the Khmer text falls back to the English."""
    name_km = person.name_km.strip()
    name_en = person.name_en.strip()
    return name_km or name_en, name_en or name_km


def _languages(person: ImportPerson) -> list[Language]:
    result: list[Language] = [Language(id=new_id(), name="Khmer", proficiency="Native")]
    seen = {"khmer"}
    for item in person.languages:
        name = item.name.strip()
        if not name or name.lower() in seen:
            continue
        seen.add(name.lower())
        result.append(Language(id=new_id(), name=name, proficiency=item.proficiency.strip()))
    return result


def _references(person: ImportPerson, override: dict[str, str] | None) -> list[Reference]:
    default = {**DEFAULT_REFERENCE, **(override or {})}
    result: list[Reference] = []
    if default["name"].strip():
        result.append(
            Reference(
                id=new_id(),
                name=default["name"].strip(),
                relationship=default["relationship"].strip(),
                organization=default.get("organization", "").strip(),
                phone=default["phone"].strip(),
            )
        )

    own = person.reference
    own_name = own.name.strip()
    if own_name and all(own_name.lower() != item.name.lower() for item in result):
        occupation = own.occupation.strip()
        result.append(
            Reference(
                id=new_id(),
                name=own_name,
                relationship=occupation,
                organization="",
                phone=own.phone.strip(),
            )
        )
    return result


def build_update(
    person: ImportPerson,
    default_reference: dict[str, str] | None = None,
    template: Template = "modern",
) -> CVUpdate:
    """Turn the parsed row into the exact payload the wizard would have sent."""
    name_km, name_en = _clean_name(person)
    gender = GENDER_MAP.get(person.gender.strip().lower(), person.gender.strip())

    experiences = [
        Experience(
            id=new_id(),
            title_km="",
            title_en=item.title_en.strip(),
            company=item.company.strip(),
            location=item.location.strip(),
            start=item.start.strip(),
            end=item.end.strip(),
            current=bool(item.current),
            description_km=item.description_km.strip(),
            description_en=item.description_en.strip(),
            approved=False,
            source_snapshot=item.description_km.strip(),
            result_type="ai" if item.description_en.strip() else "manual",
        )
        for item in person.experiences
    ]

    education = [
        Education(
            id=new_id(),
            institution=item.institution.strip(),
            level=item.level.strip(),
            field=item.field.strip(),
            start=item.start.strip(),
            end=item.end.strip(),
            description=item.description.strip(),
        )
        for item in person.education
    ]

    certificates = [
        Certificate(
            id=new_id(),
            name=item.name.strip(),
            organization=item.provider.strip(),
            date=item.date.strip(),
            description="",
            confirmed=False,
        )
        for item in person.certificates
        if any(value.strip() for value in (item.name, item.provider, item.date))
    ]

    translations: dict[str, TranslationBinding] = {}
    for key, source, english in (
        ("contact-name", name_km, name_en),
        ("contact-position", person.position_km.strip(), person.position_en.strip()),
        ("contact-address", person.address_km.strip(), person.address_en.strip()),
    ):
        if source and english:
            translations[key] = TranslationBinding(
                source_snapshot=source,
                generated_sample="",
                state="success",
                error="",
                is_demo_output=False,
                result_type="ai",
            )

    cleaned_skills = [skill.strip() for skill in person.skills if skill and skill.strip()]

    return CVUpdate(
        template=template,
        name_km=name_km,
        name_en=name_en,
        position_km=person.position_km.strip(),
        position_en=person.position_en.strip(),
        phone=person.phone.strip(),
        phone_telegram=bool(person.phone_is_telegram),
        email=person.email.strip(),
        birth_date=person.birth_date.strip(),
        gender=gender,
        address_km=person.address_km.strip(),
        address_en=person.address_en.strip(),
        experiences=experiences,
        education=education,
        certificates=certificates,
        skills_en=cleaned_skills or FALLBACK_SKILLS,
        languages=_languages(person),
        references=_references(person, default_reference),
        translations=translations,
        wizard_step=0,
    )


def summarise(person: ImportPerson) -> dict[str, Any]:
    """Counts for the success message; never carries personal data."""
    return {
        "experiences": len(person.experiences),
        "education": len(person.education),
        "certificates": len(person.certificates),
        "skills": len([skill for skill in person.skills if skill.strip()]),
        "languages": len(person.languages),
        "has_reference": bool(person.reference.name.strip()),
        "has_position": bool(person.position_en.strip() or person.position_km.strip()),
    }


IMPORT_MESSAGES = {
    "empty_row": "Paste the spreadsheet row first. Nothing was created.",
    "row_too_long": "That paste is too long for one request. Paste a single person's row.",
    "row_unreadable": (
        "That paste did not contain a person's name, so no CV was created. Paste the "
        "header row and one volunteer's row."
    ),
}


def message_for(code: str) -> str:
    if code.startswith("provider_http_401"):
        detail = ""
        for sep in ("-", ":"):
            if sep in code:
                detail = code.split(sep, 1)[1].strip()
                break
        detail_msg = f" ({detail})" if detail else ""
        return (
            f"The AI provider returned HTTP 401{detail_msg}. Its API key was not accepted. "
            "Check that the key belongs to the selected provider, then restart the backend."
        )
    if code.startswith("provider_http_403"):
        detail = ""
        for sep in ("-", ":"):
            if sep in code:
                detail = code.split(sep, 1)[1].strip()
                break
        detail_msg = f" ({detail})" if detail else ""
        return (
            f"The AI provider returned HTTP 403{detail_msg}. The provider denied access. "
            "Check whether the key is active and whether your Groq organization allows "
            "this model (the key may be valid but lack access to this model)."
        )
    if code.startswith("provider_http_"):
        raw = code.removeprefix("provider_http_")
        status = raw
        detail = ""
        for sep in ("-", ":"):
            if sep in raw:
                status, detail = raw.split(sep, 1)
                detail = detail.strip()
                break
        detail_msg = f" ({detail})" if detail else ""
        if status == "400":
            return (
                f"The AI provider rejected the request (HTTP 400{detail_msg}). Check the "
                "configured Gemini model and retry; nothing was created."
            )
        if status == "503":
            return (
                f"The AI provider is temporarily unavailable (HTTP 503{detail_msg}). "
                "The request was retried once; this is a provider capacity issue, "
                "not a problem with the CV text. Try again shortly."
            )
        return (
            f"The AI provider rejected the request (HTTP {status}{detail_msg}), so nothing was "
            "created. Try again in a moment."
        )
    return (
        IMPORT_MESSAGES.get(code)
        or AI_PROVIDER_MESSAGES.get(code)
        or (
            "The AI could not read this row, so nothing was created. "
            "Check the paste and try again."
        )
    )
