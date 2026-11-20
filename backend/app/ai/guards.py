"""Post-checks applied to every provider result before it can reach a CV.

A provider can be wrong, truncated, or manipulated by text inside the Khmer
source. These checks are cheap, deterministic, and fail closed: when in doubt the
result is rejected and the volunteer writes the English by hand.

They are NOT a quality judgement. They only catch the failure modes that would
put a false claim on a real CV: leftover Khmer, invented numbers, dropped
numbers, markdown noise, or a rambling rewrite.
"""

from __future__ import annotations

import re

KHMER = re.compile(r"[\u1780-\u17FF\u19E0-\u19FF]")
MARKDOWN = re.compile(r"(\*\*|__|^#{1,6}\s|^\s*[-*•]\s|```)", re.MULTILINE)
LETTERS = re.compile(r"[A-Za-z]")
NUMBER = re.compile(r"\d+(?:\.\d+)?")
WORDS = re.compile(r"[A-Za-z]+")
# Only a comma between a digit and exactly three digits is a thousands separator.
# Stripping every comma turned "3,5" into "35" and merged list separators.
THOUSANDS = re.compile(r"(?<=\d),(?=\d{3}(?!\d))")
SCALES = {"hundred": 100, "thousand": 1000, "million": 1_000_000}
MAX_TOKEN_DIGITS = 40

# Khmer digits are a different code block; a provider may echo them.
_KHMER_DIGITS = {ord("០") + i: ord("0") + i for i in range(10)}

# Spoken forms up to ninety-nine, because "two years" is a correct translation of
# "២ឆ្នាំ". Values are compared as numbers, never as substrings.
_WORD_VALUES = {
    "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
    "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10,
    "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15,
    "sixteen": 16, "seventeen": 17, "eighteen": 18, "nineteen": 19,
    "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
    "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
}

MAX_SOURCE_CHARS = 4000


def normalize_digits(value: str) -> str:
    return value.translate(_KHMER_DIGITS)


def _canonical_token(token: str) -> str:
    """One number as a comparable value; absurd lengths stay as text, never int()."""
    if "." in token:
        whole, _, fraction = token.partition(".")
        fraction = fraction.rstrip("0")
        if len(whole) > MAX_TOKEN_DIGITS or len(fraction) > MAX_TOKEN_DIGITS:
            return f"{whole}.{fraction}" if fraction else (whole.lstrip("0") or "0")
        return f"{int(whole)}.{fraction}" if fraction else str(int(whole))
    if len(token) > MAX_TOKEN_DIGITS:
        # Python refuses int() beyond ~4300 digits; comparing the trimmed text is
        # enough to make any invented number mismatch.
        return token.lstrip("0") or "0"
    return str(int(token))


def _canonical_numbers(value: str) -> list[str]:
    """Digits as comparable values: ``1,000`` -> ``1000``, ``05`` -> ``5``."""
    text = normalize_digits(value).replace("_", "")
    text = THOUSANDS.sub("", text)
    return [_canonical_token(token) for token in NUMBER.findall(text)]


def _spoken_numbers(english: str) -> set[int]:
    """Values written as words: ``two``, ``twenty-one``, ``five hundred thousand``."""
    tokens = [token.lower() for token in WORDS.findall(english)]
    values: set[int] = set()
    index = 0
    while index < len(tokens):
        value = _WORD_VALUES.get(tokens[index])
        if value is None:
            index += 1
            continue
        # tens + unit: twenty-one / twenty one
        if value >= 20 and value % 10 == 0 and index + 1 < len(tokens):
            unit = _WORD_VALUES.get(tokens[index + 1])
            if unit is not None and 1 <= unit <= 9:
                value += unit
                index += 1
        index += 1
        # scale words multiply: five hundred (500), five hundred thousand (500000)
        while index < len(tokens) and tokens[index] in SCALES:
            value *= SCALES[tokens[index]]
            index += 1
        values.add(value)
    return values


def _missing_numbers(source: str, english: str) -> list[str]:
    wanted = _canonical_numbers(source)
    if not wanted:
        return []
    found = set(_canonical_numbers(english))
    spoken = _spoken_numbers(english)
    missing: list[str] = []
    for token in wanted:
        if token in found:
            continue
        if "." not in token and int(token) in spoken:
            continue
        missing.append(token)
    return missing


def validate_english(text: str, source: str, field_key: str) -> tuple[bool, str]:
    """Return ``(ok, code)``. ``code`` is empty when the result is acceptable."""
    if field_key == "contact-name":
        # A name may be romanised, but only as a name: letters, no digits, no
        # formatting, and short enough that it cannot be a rewritten CV line.
        english = (text or "").strip()
        if not english:
            return False, "empty_result"
        if KHMER.search(english):
            return False, "khmer_left_in_result"
        if MARKDOWN.search(english) or NUMBER.search(english):
            return False, "name_not_a_name"
        if len(WORDS.findall(english)) > 6 or len(LETTERS.findall(english)) < 2:
            return False, "name_not_a_name"
        return True, ""

    english = (text or "").strip()
    if not english:
        return False, "empty_result"
    if KHMER.search(english):
        return False, "khmer_left_in_result"
    if MARKDOWN.search(english):
        return False, "markdown_in_result"
    if len(LETTERS.findall(english)) < 2:
        return False, "not_english"
    if len(english) > max(400, len(source) * 8):
        return False, "result_too_long"

    missing = _missing_numbers(source, english)
    if missing:
        return False, f"numbers_missing:{','.join(missing[:4])}"

    return True, ""
