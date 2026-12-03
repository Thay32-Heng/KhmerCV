"""The catalog must fit the columns that store it.

SQLite ignores VARCHAR lengths, so a too-long id only fails on the hosted
Postgres — at boot, inside the seed, taking the API down with it. That is how a
53-character split role id met ``VARCHAR(40)`` and broke the deploy while every
local test stayed green.
"""

from __future__ import annotations

import json
from pathlib import Path


def _catalog_ids() -> list[str]:
    here = Path(__file__).resolve().parents[1]
    catalog = here / "app" / "datasheet_catalog.json"
    if not catalog.exists():
        catalog = here.parent / "src" / "data" / "datasheetJobs.json"
    records = json.loads(catalog.read_text(encoding="utf-8"))
    return [str(record.get("id") or "") for record in records if record.get("id")]


def _declared_length(model: type, column: str) -> int:
    """VARCHAR width of a mapped column, as the database sees it."""
    length = getattr(model.__table__.c[column].type, "length", None)  # type: ignore[attr-defined]
    assert isinstance(length, int), f"{model.__name__}.{column} is not length-limited"
    return length


def test_every_catalog_id_fits_the_listing_column() -> None:
    from app.models import JobListing

    ids = _catalog_ids()
    assert ids, "the catalog is empty; this guard would prove nothing"
    limit = _declared_length(JobListing, "id")
    longest = max(ids, key=len)
    assert len(longest) <= limit, (
        f"{longest} is {len(longest)} characters and job_listings.id allows {limit}; "
        "Postgres will reject the seed at boot."
    )


def test_the_child_tables_can_hold_the_same_ids() -> None:
    from app.models import JobListing, JobRequirement, JobSuggestion

    parent = _declared_length(JobListing, "id")
    for model in (JobRequirement, JobSuggestion):
        assert _declared_length(model, "listing_id") >= parent
