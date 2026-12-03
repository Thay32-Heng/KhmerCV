"""Idempotently import the checked-in datasheet catalog into the configured DB.

Dry-run is the default. Pass --apply to write rows. --env-file can load a
DATABASE_URL from a dotenv-style file before the backend settings are imported.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
CATALOG_PATH = REPO_ROOT / "src" / "data" / "datasheetJobs.json"


def read_env_file(path: Path) -> dict[str, str]:
    values: dict[str, str] = {}
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def title_for(row: dict) -> str:
    title = str(row.get("title") or "").strip()
    if title:
        return title
    filename = Path(str(row.get("source_file") or "")).name
    return re.sub(r"[_-]+", " ", Path(filename).stem).strip() or "Untitled position"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true", help="write changes (otherwise dry-run)")
    parser.add_argument("--env-file", type=Path, help="optional dotenv file for DATABASE_URL")
    args = parser.parse_args()

    if args.env_file:
        env_values = read_env_file(args.env_file)
        direct_url = env_values.get("DATABASE_URL_UNPOOLED")
        if direct_url:
            os.environ.setdefault("DATABASE_URL", direct_url)
        for key, value in env_values.items():
            os.environ.setdefault(key, value)

    sys.path.insert(0, str(BACKEND_ROOT))
    from app.db import SessionLocal, init_db
    from app.models import JobListing
    from app.schemas import JobRequirements
    from app.service import replace_requirements
    from app.util import utcnow_iso

    rows = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    # Default dry-run must not create tables or apply schema changes.
    if args.apply:
        init_db()
    added = updated = unchanged = skipped = 0
    now = utcnow_iso()

    with SessionLocal() as session:
        for row in rows:
            job_id = str(row.get("id") or "").strip()
            company = str(row.get("company") or "").strip()
            if not job_id or not company:
                skipped += 1
                continue

            listing = session.get(JobListing, job_id)
            source_file = str(row.get("source_file") or "").strip()
            if listing is not None and listing.source_file != source_file:
                print(f"SKIP id collision: {job_id} ({company})")
                skipped += 1
                continue

            values = {
                "owner_id": None,
                "source": "company",
                "is_demo": False,
                "is_shared": True,
                "source_file": source_file,
                "level": "unclassified",
                "company": company,
                "title": title_for(row),
                "headcount": None,
                "location": str(row.get("location") or "").strip(),
                "work_type": str(row.get("work_type") or "").strip(),
                "summary": str(row.get("summary") or row.get("responsibilities") or "").strip(),
                "category": str(row.get("category") or "").strip(),
                "salary": str(row.get("salary") or "").strip(),
                "benefits": str(row.get("benefits") or "").strip(),
                "responsibilities": str(row.get("responsibilities") or "").strip(),
                "active": True,
            }
            requirements = JobRequirements.model_validate(row.get("requirements") or {})
            expected_requirements = [
                (category, value.strip())
                for category in ("skills", "experience", "languages", "education")
                for value in getattr(requirements, category)
                if value.strip()
            ]
            existing_requirements = (
                [(item.category, item.value) for item in listing.requirements]
                if listing is not None
                else []
            )
            if listing is not None and (
                all(getattr(listing, key) == value for key, value in values.items())
                and listing.archived_at is None
                and existing_requirements == expected_requirements
            ):
                unchanged += 1
                continue

            if not args.apply:
                if listing is None:
                    added += 1
                else:
                    updated += 1
                continue

            if listing is None:
                listing = JobListing(id=job_id, created_at=now, updated_at=now, **values)
                session.add(listing)
                added += 1
            else:
                for key, value in values.items():
                    setattr(listing, key, value)
                listing.updated_at = now
                listing.archived_at = None
                # The row is visible again, so the marker goes with archived_at:
                # the flag only means "a human hid this", and the script is the
                # catalog re-asserting itself, not a human's per-row decision.
                listing.admin_archived = False
                updated += 1
            replace_requirements(listing, requirements)

        if args.apply:
            session.commit()

    mode = "APPLIED" if args.apply else "DRY RUN"
    print(
        f"{mode}: {len(rows)} catalog rows; added={added}, updated={updated}, "
        f"unchanged={unchanged}, skipped={skipped}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
