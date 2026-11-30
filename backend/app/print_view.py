"""A4 print view for a CV, matching the frontend `modern` template.

Served by the API so a browser can print (or save as PDF) the same document the
volunteer sees in the preview. Everything is inline: no external fonts, scripts,
or images.

The layout follows the HRCC reference CVs: a rounded tinted card on the left
holding the photo, contact details, languages and references, and a navy-ruled
header with "Position applied for" above the main column of labelled sections.
"""

from __future__ import annotations

import re
from html import escape

from .schemas import CVOut, Education, Experience
from .util import long_date

# Provenance values that mean "a machine wrote this": exactly what a printed page
# must disclose until a volunteer approves it.
GENERATED_RESULT_TYPES = ("ai", "prototype")


def _text(value: str | None) -> str:
    return escape((value or "").strip())




def _long_date(value: str | None) -> str:
    return long_date(value)


def _paragraphs(value: str) -> str:
    lines = [line.strip(" -•\t") for line in value.splitlines() if line.strip()]
    if not lines:
        return ""
    if len(lines) == 1:
        return f"<p>{escape(lines[0])}</p>"
    items = "".join(f"<li>{escape(line)}</li>" for line in lines)
    return f"<ul>{items}</ul>"


def _linked_english(item: Experience) -> str:
    """English only when it is bound to this exact Khmer text.

    Mirrors the preview rule. An unlinked or stale result is dropped rather than
    printed: an English CV must never fall back to showing the Khmer paragraph,
    and must never show English written for a different source.
    """
    khmer = (item.description_km or "").strip()
    english = (item.description_en or "").strip()
    if not khmer:
        return english
    return english if (item.source_snapshot or "").strip() == khmer else ""


def _experience_block(item: Experience) -> str:
    # English only: a Khmer job title in an English CV is not a translation, it is
    # an unfinished field. The company name is a proper noun and stays as written.
    title = _text(item.title_en)
    company = _text(item.company)
    end = "Present" if item.current else _text(item.end)
    dates = f"{_text(item.start)}{' – ' + end if (item.start or end) else ''}"
    # Modern Blue prints the employer on its own line so the role line stays one
    # line even with a long company name; without a role the employer leads.
    location = _text(item.location)
    role = ", ".join(part for part in (title, "" if title else company, location) if part)
    heading = " | ".join(part for part in (dates.strip(), role.strip()) if part)
    if not heading and not _linked_english(item):
        return ""
    org = (
        f"<p class='org'><b>Company:</b> {escape(company)}</p>"
        if title and company
        else ""
    )
    return (
        "<div class='item'>"
        f"<h4>{heading}</h4>"
        + org
        + _paragraphs(_linked_english(item))
        + "</div>"
    )


def _education_block(item: Education) -> str:
    dates = "–".join(part for part in (_text(item.start), _text(item.end)) if part)
    institution = _text(item.institution)
    program = _text(item.field) or _text(item.level)
    detail = _text(item.description)
    head = " — ".join(part for part in (institution, program) if part)
    # Same rule as the app and the PPTX: never lose the school name when the
    # note does not repeat it.
    if detail:
        sentence = detail if institution and institution.lower() in detail.lower() else (
            ". ".join(part for part in (head, detail) if part)
        )
    else:
        sentence = head or "School"
    prefix = f"<b>{dates}:</b> " if dates else ""
    return f"<p class='inline bullet'>{prefix}{sentence}</p>"


def _course_line(item) -> str:
    """One short course: "Name — Provider". The year is a separate line below."""
    name = _text(item.name)
    provider = _text(item.organization)
    if not name:
        return provider
    if not provider or provider == name:
        return name
    return f"{name} — {provider}"


def _sentence_list(items: list[str]) -> str:
    """Join items as "A, B and C." — the rule the preview and PPTX share."""
    if not items:
        return ""
    if len(items) == 1:
        return f"{items[0]}."
    return f"{', '.join(items[:-1])} and {items[-1]}."


def _section(title: str, body: str) -> str:
    return f"<section><h3><span>{title}</span></h3>{body}</section>"


def _certificate_sheet(images: list[str], page: int, pages: int, name: str) -> str:
    """One A4 sheet holding four certificate images, 2 across and 2 down."""
    cells = "".join(
        f"<figure><img src='{uri}' alt='Certificate {index}' /></figure>"
        for index, uri in enumerate(images)
    )
    return f"""<main class="sheet cert-sheet">
  <header class="cert-head">
    <h1>{name or 'Certificates'}</h1>
    <span>Certificates · page {page} of {pages}</span>
  </header>
  <div class="cert-grid">{cells}</div>
</main>"""


def render_cv_html(
    cv: CVOut,
    photo_data_uri: str | None = None,
    certificate_data_uris: list[str] | None = None,
) -> str:
    name = _text(cv.name_en) or _text(cv.name_km)
    position = _text(cv.position_en) or _text(cv.position_km)

    # ---------------------------------------------------------------- sidebar
    contact_rows = [
        part
        for part in (
            _text(cv.phone) + (" (Telegram)" if cv.phone_telegram else ""),
            _text(cv.email),
            _long_date(cv.birth_date),
            _text(cv.address_en),
        )
        if part
    ]
    aside_parts: list[str] = []
    if contact_rows:
        aside_parts.append(
            _section(
                "Contact",
                "<div class='contact'>"
                + "".join(f"<p>{row}</p>" for row in contact_rows)
                + "</div>",
            )
        )

    languages = "".join(
        f"<p><span class='lang-name'>{_text(item.name)}</span>"
        f"<span>{_text(item.proficiency)}</span></p>"
        for item in cv.languages
        if item.name.strip()
    )
    if languages:
        aside_parts.append(_section("Languages", f"<div class='languages'>{languages}</div>"))

    def _reference_line(item: object) -> str:
        """Same rule as the app: one line, legacy organisation only if absent."""
        relationship = _text(getattr(item, "relationship", ""))
        organization = _text(getattr(item, "organization", ""))
        if not organization:
            return relationship
        if not relationship:
            return organization
        # Unicode-aware, like the app: a Khmer organisation must still dedupe.
        normalized_relationship = re.sub(
            r"[\W_]+", " ", relationship.lower(), flags=re.UNICODE
        ).strip()
        normalized_organization = re.sub(
            r"[\W_]+", " ", organization.lower(), flags=re.UNICODE
        ).strip()
        if (
            normalized_organization
            and f" {normalized_organization} " in f" {normalized_relationship} "
        ):
            return relationship
        return f"{relationship} · {organization}"

    references = "".join(
        f"<div class='ref'><b>{index}- "
        + " - ".join(
            part
            for part in (
                _text(item.name),
                _reference_line(item),
            )
            if part
        )
        + "</b>"
        + (
            f"<span>{' · '.join(part for part in (_text(item.phone), _text(item.email)) if part)}</span>"
            if (item.phone or item.email).strip()
            else ""
        )
        + "</div>"
        for index, item in enumerate(cv.references, start=1)
        if (item.name or item.relationship or item.organization or item.phone or item.email).strip()
    )
    if references:
        aside_parts.append(_section("References", references))

    photo = (
        f"<div class='photo'><img src='{photo_data_uri}' alt='Candidate photo' /></div>"
        if photo_data_uri
        else "<div class='photo placeholder'></div>"
    )
    aside = (
        f"<aside>{photo}{''.join(aside_parts)}</aside>"
        if aside_parts or photo_data_uri
        else ""
    )

    # ------------------------------------------------------------------- main
    main_parts: list[str] = []

    profile = (
        (_text(cv.profile_en) or _text(cv.profile_km)) if cv.profile_enabled else ""
    )
    if profile:
        main_parts.append(_section("About me", f"<p class='inline'>{profile}</p>"))

    experiences = "".join(_experience_block(item) for item in cv.experiences)
    if experiences:
        main_parts.append(_section("Work experience", experiences))

    education = "".join(_education_block(item) for item in cv.education)
    if education:
        main_parts.append(_section("Education", education))

    courses = "".join(
        "<div class='course'>"
        + f"<b>{_course_line(item)}</b>"
        + (f"<span>{_text(item.date)}</span>" if item.date.strip() else "")
        + "</div>"
        for item in cv.certificates
        if (item.name or item.organization).strip()
    )
    if courses:
        main_parts.append(_section("Short courses", courses))

    # The certificate images follow as their own sheets, six per page, exactly
    # like the app. The "Short courses" text above stays: it is the readable
    # half of a photographed certificate.

    # English only: the preview shows skills_en, and Khmer skill chips are not
    # something an employer can read.
    skills = [skill.strip() for skill in cv.skills_en if skill.strip()]
    if skills:
        main_parts.append(
            _section(
                "Soft skills",
                f"<p class='skills'>{escape(_sentence_list(skills))}</p>"
                + (
                    f"<p class='skills-note'>{escape(_text(cv.skills_note_en))}</p>"
                    if _text(cv.skills_note_en)
                    else ""
                ),
            )
        )

    demo_banner = (
        "<div class='demo'>DEMO · FICTIONAL DATA · NOT A REAL CANDIDATE</div>" if cv.is_demo else ""
    )
    def _contact_unapproved(key: str, field: str) -> bool:
        # Generated position, address, or romanised name: an unapproved result has
        # to be disclosed just like an unapproved experience paragraph. Text the
        # volunteer typed is not flagged: typing it was the review.
        binding = cv.translations.get(key)
        return bool(
            binding
            and binding.result_type in GENERATED_RESULT_TYPES
            and binding.source_snapshot
            and not cv.review_approvals.get(key)
            and (getattr(cv, field) or "").strip()
        )

    pending_review = (
        any(
            (item.description_km or "").strip()
            and item.result_type in GENERATED_RESULT_TYPES
            and not item.approved
            and _linked_english(item)
            for item in cv.experiences
        )
        or _contact_unapproved("contact-position", "position_en")
        or _contact_unapproved("contact-address", "address_en")
        or _contact_unapproved("contact-name", "name_en")
        or _contact_unapproved("contact-profile", "profile_en")
    )
    review_banner = (
        "<div class='review'>DRAFT · some English still needs volunteer review</div>"
        if pending_review
        else ""
    )

    certificate_pages = [
        (certificate_data_uris or [])[start : start + 4]
        for start in range(0, len(certificate_data_uris or []), 4)
    ]
    certificate_sheets = "".join(
        _certificate_sheet(page_images, index + 1, len(certificate_pages), name)
        for index, page_images in enumerate(certificate_pages)
    )

    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{name or 'CV'} — KhmerCV</title>
<link rel="preconnect" href="https://fonts.googleapis.com" />
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin />
<link
  href="https://fonts.googleapis.com/css2?family=Battambang:wght@400;700&family=Inter:wght@400;500;600;700;800&family=Kantumruy+Pro:wght@300;400;500;600;700&family=Noto+Sans+Khmer:wght@400;500;600;700&family=Siemreap&display=swap"
  rel="stylesheet"
/>
<style>
  :root {{ color-scheme: light; --navy: #102b50; --ink: #172033; }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    background: #eef1f6;
    font-family: "Noto Sans Khmer", "Kantumruy Pro", "Khmer OS Battambang", "Battambang", "Khmer OS Siemreap", "Siemreap", "Khmer OS", "Segoe UI", system-ui, -apple-system, sans-serif;
    color: var(--ink);
  }}
  .toolbar {{
    position: sticky; top: 0; z-index: 2;
    display: flex; align-items: center; justify-content: space-between; gap: 12px;
    padding: 10px 18px; background: #12203c; color: #fff; font-size: 13px;
  }}
  .toolbar button {{
    border: 0; border-radius: 7px; padding: 8px 14px; font: inherit; font-weight: 600;
    background: #2f6fed; color: #fff; cursor: pointer;
  }}
  .banners {{ width: 210mm; margin: 18px auto -8px; }}
  .demo {{
    border: 1px dashed #d97706; border-radius: 6px; padding: 6px 10px; margin-bottom: 10px;
    color: #92400e; font-size: 9px; font-weight: 700; letter-spacing: .08em;
  }}
  .review {{
    border: 1px dashed #b91c1c; border-radius: 6px; padding: 6px 10px; margin-bottom: 10px;
    color: #991b1b; font-size: 9px; font-weight: 700; letter-spacing: .08em;
  }}

  /*
   * Two columns, no spanning grid areas: a spanning item forces the tracks to
   * grow, which pushed the header rule down on short CVs.
   */
  .sheet {{
    width: 210mm; min-height: 297mm; margin: 18px auto; padding: 3mm 8mm 10mm 3mm;
    background: #fff; box-shadow: 0 10px 40px rgba(10, 25, 55, .18);
    display: grid; grid-template-columns: 62mm minmax(0, 1fr);
    grid-template-areas: "aside head" "aside main";
    grid-template-rows: auto minmax(min-content, 1fr);
    column-gap: 6.5mm; align-items: stretch;
  }}
  .sheet.no-aside {{ grid-template-columns: minmax(0, 1fr); }}

  aside {{
    grid-area: aside;
    position: relative; align-self: stretch; padding: 3.7mm 3.7mm 5mm;
    /* Fill the sheet even when the main column is short: the reference card
       runs to the bottom margin. A taller CV grows past this. */
    min-height: 280mm; border-radius: 5.8mm; background: #e9f1f8;
  }}
  /* A hairline runs the full height just right of the card, as in the
     reference CV. */
  aside::after {{
    content: ""; position: absolute; top: -1.6mm; bottom: -1.6mm; right: -2mm;
    width: 1px; background: #b9cde0;
  }}
  aside section {{
    margin-top: 0; margin-bottom: 4.2mm; padding-bottom: 4.2mm;
    border-bottom: 1px solid #b9cde0;
  }}
  aside section:last-child {{ margin-bottom: 0; padding-bottom: 0; border-bottom: 0; }}
  .photo {{
    width: 100%; height: 53mm; margin-bottom: 4.5mm; padding: 1.2mm; overflow: hidden;
    border: 0; border-radius: 3.4mm; background: var(--navy);
  }}
  .photo img {{
    width: 100%; height: 100%; object-fit: cover; border: 0.8mm solid #fff;
    border-radius: 2.4mm; background: #fff;
  }}
  .photo.placeholder {{ background: #dbe7f3; }}

  /* The head and main are separate grid rows so the first section can sit on
     the same line as Contact when a portrait fills the card's top. */
  .content {{ display: contents; }}
  .head {{
    grid-area: head; position: relative; padding: 4mm 0 6mm;
    border-bottom: 1px solid var(--navy); align-self: start;
  }}
  .sheet.has-photo {{ grid-template-rows: minmax(61.2mm, auto) minmax(min-content, 1fr); }}
  .sheet.has-photo .main-column {{ padding-top: 0; }}
  /* Two-tone rule: a short heavy stroke continuing as a hairline. */
  .head::after {{
    content: ""; position: absolute; left: 0; bottom: -0.8mm;
    width: 17mm; height: 1.1mm; background: var(--navy);
  }}
  h1 {{
    margin: 0; font-size: 40px; letter-spacing: .06em; text-transform: uppercase;
    color: var(--navy); line-height: 1.1;
  }}
  .position {{ margin: 3mm 0 0; font-size: 13px; font-weight: 400; color: #4c5f78; }}
  .position b {{ font-weight: 800; color: var(--navy); }}

  .main-column {{ grid-area: main; padding: 4.8mm 0 0; }}

  section {{ margin-top: 4.8mm; }}
  /* The column's own padding already separates the header; a first-section
     margin on top of it pushed the bar below the Contact line. */
  .main-column > section:first-child {{ margin-top: 0; }}
  h3 {{
    display: flex; align-items: stretch; margin: 0 0 2.4mm; padding: 0; height: 7mm;
    background: #dbe7f4; font-size: 12px; letter-spacing: .02em;
    text-transform: none;
  }}
  h3 span {{
    flex: 0 0 42%; display: flex; align-items: center; padding: 0 2.9mm;
    background: var(--navy); color: #fff; font-weight: 700;
  }}

  aside h3 span {{ flex-basis: 85%; }}
  .item {{ margin-bottom: 3.4mm; }}
  .item h4 {{ margin: 0 0 1.3mm; font-size: 13px; font-weight: 800; line-height: 1.35;
    color: var(--navy); }}
  .item p, .item ul {{ margin: 0; font-size: 11.3px; line-height: 1.6; color: #2d3d52; }}
  .item ul {{ padding-left: 4.5mm; margin-top: 1.3mm; }}
  .item li {{ margin-top: 1mm; }}
  /* Education, short courses and About me are bare <p> lines inside a
     section, so they need the body size explicitly: the browser default is
     16 px and printed it twice the size of every other line. */
  .main-column .inline {{
    margin: 0 0 1.6mm; font-size: 11.3px; line-height: 1.6; color: #2d3d52;
  }}
  .main-column .inline b {{ color: var(--navy); }}
  .org {{ margin-top: 1.3mm !important; color: #465a72; }}
  .org b {{ color: var(--navy); }}
  .loc {{ color: #607087; font-style: italic; }}
  .skills {{ font-size: 11.3px; line-height: 1.6; color: #2d3d52; }}
  .skills-note {{
    margin: 1.6mm 0 0; font-size: 11px; line-height: 1.55; color: #3d5068;
  }}
  .bullet {{ position: relative; padding-left: 3.6mm; }}
  .bullet::before {{
    content: ""; position: absolute; left: .5mm; top: 1.5mm;
    width: 1.1mm; height: 1.1mm; border-radius: 50%; background: var(--navy);
  }}
  /* Short courses: name, then the year on its own line under it. */
  .course {{ margin: 0 0 1.8mm; line-height: 1.4; }}
  .course:last-child {{ margin-bottom: 0; }}
  .course b {{
    display: block; font-size: 11.3px; font-weight: 700; color: var(--navy);
  }}
  .course span {{
    display: block; margin-top: .3mm; font-size: 10px; color: #5a6b80;
  }}

  .contact p {{ margin: 0 0 2.6mm; font-size: 11.8px; line-height: 1.55; color: #2d3d52; }}
  .contact p:last-child {{ margin-bottom: 0; }}
  .languages p {{
    display: flex; justify-content: space-between; gap: 2mm;
    margin: 0; padding: 1.3mm 0; font-size: 11.8px; color: #2d3d52;
  }}
  .languages .lang-name {{ color: #2d3d52; }}
  .languages span {{ color: #5a6b80; }}
  .ref {{ margin: 2.6mm 0; font-size: 11.2px; line-height: 1.5; color: #2d3d52; }}
  .ref b {{ color: var(--navy); }}
  .ref span {{ display: block; color: #5a6b80; }}

  .cert-sheet {{
    display: block; padding: 12mm 10mm;
  }}
  .cert-head {{
    display: flex; align-items: baseline; justify-content: space-between;
    gap: 6mm; margin-bottom: 6mm; padding-bottom: 3mm;
    border-bottom: 3px solid var(--navy);
  }}
  .cert-head h1 {{ font-size: 15px; }}
  .cert-head span {{ color: #536176; font-size: 9px; }}
  .cert-grid {{
    display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 6mm;
    grid-auto-rows: 122mm;
  }}
  .cert-grid figure {{
    margin: 0; padding: 3mm; overflow: hidden;
    border: 1px solid #dbe4ef; border-radius: 3mm; background: #f7fafd;
  }}
  .cert-grid img {{
    width: 100%; height: 100%; object-fit: contain; background: #fff;
  }}

  @page {{ size: A4; margin: 0; }}
  @media print {{
    body {{ background: #fff; }}
    .toolbar {{ display: none; }}
    /* The sheet's own padding is what keeps content off the paper edge once the
       screen margins are removed. */
    .banners {{ width: 210mm; margin: 8mm auto 0; }}
    .sheet {{
      margin: 0 auto; box-shadow: none; width: 210mm; min-height: auto;
      break-after: page; page-break-after: always;
    }}
    .sheet:last-of-type {{ break-after: auto; page-break-after: auto; }}
  }}
</style>
</head>
<body>
  <div class="toolbar">
    <div>KhmerCV · print preview</div>
    <button onclick="window.print()">Print / Save as PDF</button>
  </div>
  {f'<div class="banners">{demo_banner}{review_banner}</div>' if demo_banner or review_banner else ''}
  <main class="sheet{' has-photo' if photo_data_uri else ''}{' no-aside' if not aside else ''}">
    {aside}
    <div class="content">
      <header class="head">
        <h1>{name or 'Candidate'}</h1>
        {f'<p class="position">Position applied for: <b>{position}</b></p>' if position else ''}
      </header>
      <div class="main-column">
        {''.join(main_parts) or '<p style="margin-top:6mm;color:#6b7590;font-size:10px;">This CV has no sections yet.</p>'}
      </div>
    </div>
  </main>
  {certificate_sheets}
</body>
</html>"""
