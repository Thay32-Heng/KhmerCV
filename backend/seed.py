"""Create the local SQLite schema and seed the fictional demo data.

Run from the backend/ folder:

    .venv/bin/python seed.py

Safe to re-run: existing demo rows are never duplicated or overwritten.
"""

from __future__ import annotations

from app.db import SessionLocal, init_db
from app.seed import seed_demo_cv, seed_demo_jobs


def main() -> None:
    init_db()
    with SessionLocal() as session:
        added_jobs = seed_demo_jobs(session)
        demo_cv_id = seed_demo_cv(session)
    print(f"demo jobs added: {added_jobs}")
    print(f"demo CV available: {demo_cv_id}")
    print("Only fictional demo data was written.")


if __name__ == "__main__":
    main()
