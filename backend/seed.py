"""Create the local SQLite schema and seed the fictional demo CV.

Run from the backend/ folder:

    .venv/bin/python seed.py

Job listings are not seeded: every listing in the app is real data.
Safe to re-run: an existing demo CV is never duplicated or overwritten.
"""

from __future__ import annotations

from app.db import SessionLocal, init_db
from app.seed import seed_demo_cv


def main() -> None:
    init_db()
    with SessionLocal() as session:
        demo_cv_id = seed_demo_cv(session)
    print(f"demo CV available: {demo_cv_id}")
    print("Only fictional demo data was written.")


if __name__ == "__main__":
    main()
