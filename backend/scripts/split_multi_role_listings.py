"""Split multi-position employer documents into one catalog listing per role.

Run once to repair the bundled catalog, and again after editing
``backend/app/job_role_splits.py``. The split itself is curated there; this
script only applies it to ``src/data/datasheetJobs.json`` and reports any other
listing whose summary still looks like several positions on one sheet.

    python backend/scripts/split_multi_role_listings.py
    python backend/scripts/split_multi_role_listings.py --check
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.job_role_splits import (  # noqa: E402
    EXTRA_LISTINGS,
    LISTING_OVERRIDES,
    ROLE_SPLITS,
    STALE_LISTINGS,
    curate_catalog,
    multi_role_sheets,
    stale_listing_ids,
)

CATALOG_PATH = REPO_ROOT / "src" / "data" / "datasheetJobs.json"
# The API is deployed as a single Python package, so the catalog has to travel
# with it: the boot seed reads this mirror, and a deploy without it silently
# seeds nothing at all.
MIRROR_PATH = BACKEND_ROOT / "app" / "datasheet_catalog.json"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Report what would change without writing the catalog.",
    )
    args = parser.parse_args()

    records = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    before = len(records)
    present = {str(record.get("id") or "") for record in records}
    split_parents = [parent for parent in ROLE_SPLITS if parent in present]

    split = curate_catalog(records)
    children = [record for record in split if record.get("split_from")]
    new_children = [record for record in children if record["id"] not in present]
    new_extras = [record for record in EXTRA_LISTINGS if record["id"] not in present]
    was_titled = {record["id"]: record.get("title") for record in records}
    retitled = [
        listing_id
        for listing_id, patch in LISTING_OVERRIDES.items()
        if "title" in patch
        and listing_id in present
        and was_titled.get(listing_id) != patch["title"]
    ]
    dropped = [record["id"] for record in records if record["id"] not in {r["id"] for r in split}]
    curated_ids = {record["id"] for record in split}
    retired = [
        listing_id
        for listing_id, replacements in STALE_LISTINGS.items()
        if listing_id not in curated_ids
        and replacements
        and all(item in curated_ids for item in replacements)
    ]
    after = len(split)

    print(f"Catalog listings  : {before} -> {after}")
    print(f"Documents split   : {len(split_parents)} ({', '.join(split_parents) or 'none'})")
    print(f"Child listings    : {len(new_children)} new, {len(children)} total")
    for record in new_children:
        print(f"  {record['id']:<52} {record['title']}")
    print(f"Missing roles     : {len(new_extras)} added")
    for record in new_extras:
        print(f"  {record['id']:<52} {record['title']}")
    print(f"Retitled          : {len(retitled)} ({', '.join(retitled) or 'none'})")
    print(f"Rows leaving file : {len(dropped)}")
    for listing_id in dropped:
        print(f"  {listing_id:<52} leaves the catalog")
    print(f"Stale rows to hide: {len(retired)}")
    for listing_id in retired:
        print(f"  {listing_id:<52} hidden on boot")

    seen: set[str] = set()
    for record in split:
        if record["id"] in seen:
            print(f"Duplicate id: {record['id']}")
            return 1
        seen.add(record["id"])

    unsplit = [
        item for item in multi_role_sheets(split) if item[0] not in split_parents
    ]
    if unsplit:
        print("\nLooks like one sheet with several positions, not curated yet:")
        for listing_id, title, count in unsplit:
            print(f"  {listing_id}  {title}  ({count} headings)")

    if args.check:
        print("\nCheck only: catalog left unchanged.")
        return 0

    rendered = json.dumps(split, ensure_ascii=False, indent=2) + "\n"
    mirror_current = (
        MIRROR_PATH.read_text(encoding="utf-8") if MIRROR_PATH.exists() else ""
    )
    if rendered == CATALOG_PATH.read_text(encoding="utf-8") and rendered == mirror_current:
        print("\nNothing to change: the catalog is already curated.")
        return 0

    CATALOG_PATH.write_text(rendered, encoding="utf-8")
    MIRROR_PATH.parent.mkdir(parents=True, exist_ok=True)
    MIRROR_PATH.write_text(rendered, encoding="utf-8")
    print(f"\nWrote {CATALOG_PATH.relative_to(REPO_ROOT)}")
    print(f"Wrote {MIRROR_PATH.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
