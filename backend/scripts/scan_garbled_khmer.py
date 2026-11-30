"""Scan all jobs in SQLite DB, src/data/datasheetJobs.json, and datasheet_output/ for garbled Khmer."""

from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.khmer_detector import check_job_record, detect_garbled_khmer  # noqa: E402

DATASHEET_DIR = Path(r"C:\Users\ASUS\Downloads\datasheet")


def main() -> None:
    print("=== 1. SCANNING src/data/datasheetJobs.json ===")
    seed_path = REPO_ROOT / "src" / "data" / "datasheetJobs.json"
    jobs = json.loads(seed_path.read_text(encoding="utf-8"))
    flagged_seed = []
    for j in jobs:
        sf = j.get("source_file", "") or ""
        pdf_p = (DATASHEET_DIR / sf) if sf.lower().endswith(".pdf") else None
        reasons = check_job_record(
            company=j.get("company", ""),
            title=j.get("title", ""),
            summary=j.get("summary", ""),
            responsibilities=j.get("responsibilities", ""),
            benefits=j.get("benefits", ""),
            source_file=sf,
            pdf_path=pdf_p,
        )
        if reasons:
            flagged_seed.append((j["id"], j["company"], j["title"], sf, reasons))
            print(f"  FLAGGED [seed]: {j['company']} | {j['title']} | {sf}")
            for r in reasons:
                print(f"    -> {r}")
    print(f"Total flagged in datasheetJobs.json: {len(flagged_seed)} / {len(jobs)}\n")

    print("=== 2. SCANNING backend/data/khmercv.sqlite3 ===")
    db_path = BACKEND_ROOT / "data" / "khmercv.sqlite3"
    conn = sqlite3.connect(str(db_path))
    rows = conn.execute(
        "SELECT id, company, title, summary, responsibilities, benefits, source_file FROM job_listings"
    ).fetchall()
    flagged_db = []
    for jid, comp, title, summ, resp, ben, sf in rows:
        sf = sf or ""
        pdf_p = (DATASHEET_DIR / sf) if sf.lower().endswith(".pdf") else None
        reasons = check_job_record(
            company=comp or "",
            title=title or "",
            summary=summ or "",
            responsibilities=resp or "",
            benefits=ben or "",
            source_file=sf,
            pdf_path=pdf_p,
        )
        if reasons:
            flagged_db.append((jid, comp, title, sf, reasons))
            print(f"  FLAGGED [db]: {comp} | {title} | {sf}")
            for r in reasons:
                print(f"    -> {r}")
    print(f"Total flagged in SQLite DB: {len(flagged_db)} / {len(rows)}\n")

    print("=== 3. SCANNING datasheet_output/**/*.json ===")
    out_dir = REPO_ROOT / "datasheet_output"
    vis_files = [
        p
        for p in sorted(out_dir.rglob("*.json"))
        if not p.name.startswith("_") and p.parent != out_dir
    ]
    flagged_vis = []
    for p in vis_files:
        data = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            continue
        combined = "\n".join(
            [
                str(data.get("job_title_km", "") or ""),
                str(data.get("job_title", "") or ""),
                "\n".join(str(x) for x in (data.get("duties_and_responsibilities") or [])),
                "\n".join(str(x) for x in (data.get("qualifications") or [])),
                str(data.get("benefits", "") or ""),
            ]
        )
        reasons = detect_garbled_khmer(combined, expect_khmer=("khmer" in p.stem.lower()))
        if reasons:
            flagged_vis.append((str(p), data.get("company", ""), data.get("job_title", ""), reasons))
            print(f"  FLAGGED [vision]: {p.relative_to(out_dir)}")
            for r in reasons:
                print(f"    -> {r}")
    print(f"Total flagged in datasheet_output: {len(flagged_vis)} / {len(vis_files)}")


if __name__ == "__main__":
    main()
