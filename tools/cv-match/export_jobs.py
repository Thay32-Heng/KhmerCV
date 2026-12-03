"""Export the app's job catalogue for the CV matcher.

One source of truth: ``src/data/datasheetJobs.json`` is the catalog the app
bundles and seeds, so the matcher must read the same positions. Editing either
file by hand is how the two drifted apart - the matcher kept 18 rows the app
never had, and the app was missing 10 positions the employers really advertise.

    python tools/cv-match/export_jobs.py
    python tools/cv-match/export_jobs.py --check
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
CATALOG = REPO_ROOT / "src" / "data" / "datasheetJobs.json"
JOBS = HERE / "jobs.json"


def build(catalog: list[dict]) -> list[dict]:
    jobs: list[dict] = []
    for record in catalog:
        requirements = record.get("requirements") or {}
        jobs.append(
            {
                "id": str(record.get("id") or ""),
                "title": str(record.get("title") or ""),
                "company": str(record.get("company") or ""),
                "summary": str(record.get("summary") or ""),
                "responsibilities": str(record.get("responsibilities") or ""),
                "languages": [
                    str(item)
                    for item in (requirements.get("languages") or [])
                    if str(item).strip()
                ],
                "skills": [
                    str(item)
                    for item in [
                        *(requirements.get("skills") or []),
                        *(requirements.get("duty_keywords") or []),
                    ]
                    if str(item).strip()
                ],
            }
        )
    return [job for job in jobs if job["title"].strip()]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="Report drift, write nothing.")
    args = parser.parse_args(argv)

    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    jobs = build(catalog)

    old_ids: set[str] = set()
    if JOBS.exists():
        old_ids = {str(item.get("id")) for item in json.loads(JOBS.read_text(encoding="utf-8"))}
    new_ids = {job["id"] for job in jobs}

    print(f"Catalog listings : {len(catalog)}")
    print(f"Matcher jobs     : {len(jobs)}")
    print(f"Only in matcher  : {len(old_ids - new_ids)}")
    for missing in sorted(old_ids - new_ids):
        print(f"  {missing} removed")
    print(f"Only in catalog  : {len(new_ids - old_ids)}")
    for added in sorted(new_ids - old_ids):
        print(f"  {added} added")

    if args.check:
        print("Check only: jobs.json left unchanged.")
        return 0

    JOBS.write_text(json.dumps(jobs, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Wrote {JOBS.relative_to(REPO_ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
