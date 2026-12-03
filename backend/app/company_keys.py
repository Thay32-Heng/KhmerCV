"""Company identity from a name, matching ``src/companies.ts``.

The same employer arrives as ``Gubic and Partners``, ``Gubic and Partners Co.,
Ltd`` or ``VINH & CO`` / ``VINH and CO``. Both sides of the app must agree on the
normalised key, otherwise a listing created in the browser would not join the
company the server already knows.
"""

from __future__ import annotations

import re

# Legal forms and country words that do not identify an employer.
GENERIC_TOKENS = frozenset(
    {
        "co",
        "ltd",
        "limited",
        "plc",
        "inc",
        "corp",
        "corporation",
        "company",
        "companies",
        "fictional",
        "cambodia",
        "kh",
        "khmer",
    }
)

# A key shorter than this would merge unrelated employers ("kh", "co ltd").
MIN_KEY_LENGTH = 3

_ZERO_WIDTH = re.compile(r"[\u200B-\u200D\uFEFF]")
_SEPARATORS = re.compile(r"[^a-z0-9\u1780-\u17ff]+")
_BRACKETS = re.compile(r"\(([^)]+)\)")


def company_key(name: str) -> str:
    """The canonical key for a company name."""
    cleaned = _ZERO_WIDTH.sub("", name or "")
    text = cleaned.lower().replace("&", " and ")
    words = [
        word
        for word in _SEPARATORS.split(text)
        if word and word not in GENERIC_TOKENS
    ]
    return " ".join(words)


def company_keys(
    name: str, known_keys: set[str] | None = None
) -> list[str]:
    """Every key a name may be filed under, including a bracketed trading name."""
    cleaned = _ZERO_WIDTH.sub("", name or "").strip()
    keys: list[str] = []
    own = company_key(cleaned)
    if len(own) >= MIN_KEY_LENGTH:
        keys.append(own)
    for group in _BRACKETS.findall(cleaned):
        alias = company_key(group)
        # "Cambodia" alone is already stripped, so this only fires on real names.
        known = known_keys is None or alias in known_keys
        if len(alias) >= MIN_KEY_LENGTH and alias != own and known and alias not in keys:
            keys.append(alias)
    if not keys:
        fallback = re.sub(r"\s+", " ", cleaned.lower()).strip()
        if fallback:
            keys.append(fallback)
    return keys


def company_identity(name: str) -> str:
    """The key used to file a new company row."""
    keys = company_keys(name)
    return keys[0] if keys else ""
