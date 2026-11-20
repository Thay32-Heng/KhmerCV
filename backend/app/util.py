"""Small shared helpers: IDs, UTC timestamps, content signatures."""

from __future__ import annotations

import json
import re
import secrets
import string
from datetime import date, datetime, timezone
from typing import Any

_ALPHABET = string.ascii_lowercase + string.digits


def new_id(prefix: str = "") -> str:
    """Short, URL-safe, opaque ID (no personal meaning, no enumeration)."""
    token = "".join(secrets.choice(_ALPHABET) for _ in range(10))
    return f"{prefix}{token}" if prefix else token


def utcnow_iso() -> str:
    """ISO-8601 UTC with milliseconds and a trailing Z, matching the frontend."""
    return (
        datetime.now(timezone.utc)
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def clean(value: str | None) -> str:
    return (value or "").strip()


def stable_json(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


_NUMERIC_DATE = re.compile(r"^(\d{1,4})[./-](\d{1,2})[./-](\d{1,4})$")


def long_date(value: str | None) -> str:
    """`08.07.1987` and `1987-07-08` both print as `8 July 1987`.

    The sheet is day-first, so a numeric date is read that way; a written month
    ("8 July 1987") is passed through untouched. This matches `safeBirthDate`
    in the app, so the browser and server exports never disagree.
    """
    raw = (value or "").strip()
    match = _NUMERIC_DATE.match(raw)
    if not match:
        return raw
    first, second, third = (int(part) for part in match.groups())
    year_first = first > 31
    year, month, day = (first, second, third) if year_first else (third, second, first)
    # A year is four digits; "1.2.3" is not a date and must survive untouched.
    if year < 1000:
        return raw
    try:
        return date(year, month, day).strftime("%-d %B %Y")
    except ValueError:
        return raw
