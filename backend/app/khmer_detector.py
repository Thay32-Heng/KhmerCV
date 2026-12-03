"""Garbled-Khmer detector for job descriptions and PDF extraction outputs."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Iterable

# Dependent vowels and signs (U+17B6-U+17D3, plus U+17DD) cannot start a Khmer word or follow whitespace.
_MARK_AT_WORD_START = re.compile(r"(?:^|[\s•\-\(\[\{\"'/,.;:!?])([\u17b6-\u17d3\u17dd])")
# Coeng (U+17D2) must be followed by a Khmer consonant (U+1780-U+17A2), never whitespace, punctuation, or end of string.
_BROKEN_COENG = re.compile(r"\u17d2(?![\u1780-\u17a2])")
# Thai characters appearing alongside Khmer text indicate OCR/font confusion.
_THAI_CHAR = re.compile(r"[\u0e00-\u0e7f]")
_KHMER_CHAR = re.compile(r"[\u1780-\u17ff]")
_LATIN_CHAR = re.compile(r"[A-Za-z]")


def detect_garbled_khmer(
    text: str,
    *,
    expect_khmer: bool = False,
    pdf_has_khmer: bool = False,
) -> list[str]:
    """Return a list of reasons why *text* looks like garbled Khmer; empty list means clean."""
    reasons: list[str] = []
    if not text or not text.strip():
        return reasons

    bad_starts = _MARK_AT_WORD_START.findall(text)
    if bad_starts:
        sample = ", ".join(repr(c) for c in bad_starts[:5])
        reasons.append(
            f"Khmer combining mark/vowel sign (U+17B6-U+17D3) at word start or after space ({len(bad_starts)}x: {sample})"
        )

    broken_coengs = _BROKEN_COENG.findall(text)
    if broken_coengs:
        reasons.append(
            f"Orphaned Khmer coeng (U+17D2) not followed by a consonant ({len(broken_coengs)}x)"
        )

    khmer_count = len(_KHMER_CHAR.findall(text))
    latin_count = len(_LATIN_CHAR.findall(text))
    if khmer_count > 0 and _THAI_CHAR.search(text):
        reasons.append("Thai characters mixed into Khmer text")

    if (expect_khmer or pdf_has_khmer) and khmer_count < 15 and latin_count > 40:
        reasons.append(
            f"PDF/source expects Khmer but output is mostly English ({khmer_count} Khmer chars vs {latin_count} Latin chars)"
        )

    return reasons


_KHMER_FONT_HINT = re.compile(
    r"khmer|battambang|siemreap|hanuman|moul|koulen|dangrek|daunpenh|limon|abc|kantumruy|chenla|bokor|bayon|suwannaphum|taprom|kdam|metal|odorm|freehand|content|preahvihear|angkor|khmerm|kh-?os",
    re.I,
)


def pdf_contains_khmer_hint(pdf_path: Path | None = None, pdf_bytes: bytes | None = None) -> bool:
    """Detect if a PDF uses Khmer fonts without calling page.get_text()."""
    try:
        import pymupdf
    except ImportError:
        return False
    try:
        if pdf_bytes is not None:
            doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
        elif pdf_path is not None and pdf_path.exists():
            doc = pymupdf.open(str(pdf_path))
        else:
            return False
        try:
            for i in range(len(doc)):
                for font in doc.get_page_fonts(i):
                    font_name = str(font[3] if len(font) > 3 else "")
                    if _KHMER_FONT_HINT.search(font_name):
                        return True
            return False
        finally:
            doc.close()
    except Exception:
        return False


def source_names_khmer(source_file: str) -> bool:
    """True when the document's own name is written in Khmer script.

    The ASCII word "khmer" is not evidence: a company can be called "Khmer
    Alldrim" and still publish an English job description. Treating that as a
    Khmer document drops the listing entirely, because the guard then demands
    Khmer characters the document never had.
    """
    return any("\u1780" <= character <= "\u17ff" for character in source_file)


def check_job_record(
    *,
    company: str,
    title: str,
    summary: str = "",
    responsibilities: str = "",
    benefits: str = "",
    source_file: str = "",
    pdf_path: Path | None = None,
) -> list[str]:
    """Run garbled-Khmer checks across a job record's text fields."""
    combined = "\n".join(x for x in (title, responsibilities, summary, benefits) if x)
    expect_khmer = "khmer" in source_file.lower() or "khmer" in title.lower()
    pdf_khmer = pdf_contains_khmer_hint(pdf_path=pdf_path) if pdf_path else False
    return detect_garbled_khmer(combined, expect_khmer=expect_khmer, pdf_has_khmer=pdf_khmer)


def collect_text_fields(parts: Iterable[str]) -> str:
    return "\n".join(str(p) for p in parts if p)
