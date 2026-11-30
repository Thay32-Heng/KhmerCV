"""Scan datasheet PDFs, render pages to JPG, and extract Khmer/English JDs via Gemini Vision."""

from __future__ import annotations

import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import re
import sys
from pathlib import Path

from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.db import SessionLocal, init_db  # noqa: E402
from app.job_pdf_vision import (  # noqa: E402
    extract_jd_from_images,
    map_vision_jd_to_listing,
    pdf_bytes_to_jpg_pages,
)
from app.models import JobListing  # noqa: E402
from app.schemas import JobRequirements  # noqa: E402
from app.service import replace_requirements  # noqa: E402
from app.util import utcnow_iso  # noqa: E402

FRONTEND_JSON = REPO_ROOT / "src" / "data" / "datasheetJobs.json"

_KNOWN_SKILLS = (
    "Communication", "Teamwork", "Time Management", "Leadership", "Problem-Solving",
    "Customer Service", "Microsoft Office", "Excel", "Word", "PowerPoint",
    "Sales", "Negotiation", "Marketing", "Digital Marketing", "Social Media",
    "Graphic Design", "Photoshop", "Illustrator", "Video Editing",
    "Accounting", "QuickBooks", "Tax", "Financial Analysis",
    "Logistics", "Inventory Management", "Supply Chain", "Warehouse",
    "Driving", "Valid Driver License", "AutoCAD", "Electrical", "Mechanical",
    "IT Support", "Networking", "Project Management", "Procurement",
    "Attention to Detail", "Report Writing", "Data Entry", "Organization",
)
_KNOWN_LANGUAGES = ("Khmer", "English", "Chinese", "Korean", "Japanese", "Thai", "Vietnamese", "French")

DEFAULT_DATASHEET_DIR = Path(r"C:\Users\ASUS\Downloads\datasheet")
DEFAULT_JPG_DIR = REPO_ROOT / "datasheet_jpg"
DEFAULT_OUTPUT_DIR = REPO_ROOT / "datasheet_output"


def scan_pdfs(root: Path) -> list[tuple[str, Path]]:
    """Return sorted (company_folder, pdf_path) pairs under root."""
    results: list[tuple[str, Path]] = []
    for pdf_path in sorted(root.rglob("*.pdf")):
        rel = pdf_path.relative_to(root)
        company = rel.parts[0] if len(rel.parts) > 1 else "Unknown"
        results.append((company, pdf_path))
    return results


def process_pdf(
    company_folder: str,
    pdf_path: Path,
    *,
    jpg_root: Path,
    output_root: Path,
    dpi: int = 250,
) -> dict:
    """Render PDF to JPGs, run Gemini Vision, and write JSON to datasheet_output."""
    stem = pdf_path.stem
    jpg_dir = jpg_root / company_folder / stem
    out_file = output_root / company_folder / f"{stem}.json"
    out_file.parent.mkdir(parents=True, exist_ok=True)

    images = pdf_bytes_to_jpg_pages(pdf_path.read_bytes(), dpi=dpi, save_dir=jpg_dir)
    parsed = extract_jd_from_images(images)
    if not parsed.get("company"):
        parsed["company"] = company_folder
    out_file.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "company": parsed.get("company") or company_folder,
        "job_title": parsed.get("job_title_km") or parsed.get("job_title") or stem,
        "duties_count": len(parsed.get("duties_and_responsibilities") or []),
        "qualifications_count": len(parsed.get("qualifications") or []),
        "output_file": str(out_file),
        "listing": map_vision_jd_to_listing(parsed, source_file=f"{company_folder}/{pdf_path.name}"),
    }


def _extract_reqs(parsed: dict, mapped: dict) -> dict:
    haystack = "\n".join(
        [
            mapped.get("title", ""),
            mapped.get("responsibilities", ""),
            mapped.get("summary", ""),
            " ".join(str(x) for x in (parsed.get("other_requirements") or [])),
        ]
    )
    low = haystack.lower()
    skills = [s for s in _KNOWN_SKILLS if s.lower() in low][:8]
    langs = [lg for lg in _KNOWN_LANGUAGES if lg.lower() in low]
    if re.search(r"[\u1780-\u17ff]", haystack) and "Khmer" not in langs:
        langs.insert(0, "Khmer")
    exp = re.findall(r"\b\d+\s*(?:\+\s*)?(?:years?|yrs?)\b[^.\n]{0,30}", haystack, flags=re.I)[:3]
    edu = []
    if any(k in low for k in ("bachelor", "degree", "បរិញ្ញាបត្រ")):
        edu.append("Bachelor's Degree")
    elif any(k in low for k in ("associate", "បរិញ្ញាបត្ររង")):
        edu.append("Associate Degree")
    return {
        "skills": skills,
        "experience": exp,
        "education": edu,
        "languages": langs,
    }


def import_to_db_and_catalog(out_dir: Path) -> None:
    """Upsert Vision-extracted jobs from datasheet_output into SQLite and datasheetJobs.json."""
    summary_path = out_dir / "_summary.json"
    if not summary_path.exists():
        raise FileNotFoundError(f"Missing {summary_path}; run extraction first.")
    rows = json.loads(summary_path.read_text(encoding="utf-8"))

    init_db()
    now = utcnow_iso()
    catalog: list[dict] = (
        json.loads(FRONTEND_JSON.read_text(encoding="utf-8")) if FRONTEND_JSON.exists() else []
    )
    by_source: dict[str, dict] = {item.get("source_file", ""): item for item in catalog if item.get("source_file")}

    inserted = 0
    updated = 0
    skipped = 0
    with SessionLocal() as session:
        admin_id = session.execute(
            text("SELECT id FROM users WHERE role = 'admin' ORDER BY created_at LIMIT 1")
        ).scalar()

        for row in rows:
            if row.get("status") == "fail":
                skipped += 1
                continue
            if row.get("duties_count", 0) == 0 and row.get("qualifications_count", 0) == 0:
                skipped += 1
                continue
            folder = row["folder"]
            pdf_name = row["pdf"]
            json_path = out_dir / folder / f"{Path(pdf_name).stem}.json"
            if not json_path.exists():
                skipped += 1
                continue
            parsed = json.loads(json_path.read_text(encoding="utf-8"))
            source_file = f"{folder}/{pdf_name}"
            mapped = map_vision_jd_to_listing(parsed, source_file=source_file)
            if not mapped["company"] or folder != "Unknown":
                mapped["company"] = mapped["company"] or folder
            reqs = _extract_reqs(parsed, mapped)

            existing = (
                session.query(JobListing).filter(JobListing.source_file == source_file).first()
            )
            if existing is None:
                job_id = "ds-" + hashlib.sha1(f"{mapped['company']}::{source_file}".encode("utf-8")).hexdigest()[:12]
                existing = session.get(JobListing, job_id)
            else:
                job_id = existing.id

            if existing is None:
                listing = JobListing(
                    id=job_id,
                    owner_id=admin_id,
                    source="volunteer",
                    is_demo=False,
                    company=mapped["company"],
                    title=mapped["title"],
                    headcount=1,
                    location=mapped["location"] or "Phnom Penh, Cambodia",
                    work_type=mapped["work_type"] or "Full-time",
                    summary=mapped["summary"],
                    category=mapped["category"],
                    salary=mapped["salary"],
                    benefits=mapped["benefits"],
                    responsibilities=mapped["responsibilities"],
                    source_file=source_file,
                    active=True,
                    created_at=now,
                    updated_at=now,
                )
                session.add(listing)
                session.flush()
                replace_requirements(listing, JobRequirements.model_validate(reqs))
                inserted += 1
            else:
                existing.title = mapped["title"] or existing.title
                if mapped["location"]:
                    existing.location = mapped["location"]
                if mapped["work_type"]:
                    existing.work_type = mapped["work_type"]
                if mapped["summary"]:
                    existing.summary = mapped["summary"]
                if mapped["responsibilities"]:
                    existing.responsibilities = mapped["responsibilities"]
                if mapped["salary"]:
                    existing.salary = mapped["salary"]
                if mapped["benefits"]:
                    existing.benefits = mapped["benefits"]
                if mapped["category"]:
                    existing.category = mapped["category"]
                existing.updated_at = now
                replace_requirements(existing, JobRequirements.model_validate(reqs))
                updated += 1

            catalog_entry = {
                "id": job_id,
                "company": mapped["company"],
                "title": mapped["title"],
                "location": mapped["location"] or "Phnom Penh, Cambodia",
                "work_type": mapped["work_type"] or "Full-time",
                "salary": mapped["salary"],
                "benefits": mapped["benefits"],
                "category": mapped["category"],
                "summary": mapped["summary"],
                "responsibilities": mapped["responsibilities"],
                "source_file": source_file,
                "requirements": reqs,
            }
            if source_file in by_source:
                by_source[source_file].update(catalog_entry)
            else:
                catalog.append(catalog_entry)
                by_source[source_file] = catalog_entry

        session.commit()

    FRONTEND_JSON.parent.mkdir(parents=True, exist_ok=True)
    FRONTEND_JSON.write_text(json.dumps(catalog, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"DB import complete: inserted={inserted}, updated={updated}, skipped={skipped}, catalog_total={len(catalog)}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=DEFAULT_DATASHEET_DIR)
    parser.add_argument("--jpg-dir", type=Path, default=DEFAULT_JPG_DIR)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUTPUT_DIR)
    parser.add_argument("--filter", default="", help="Only process PDFs whose path contains this text")
    parser.add_argument("--workers", type=int, default=4, help="Parallel worker threads")
    parser.add_argument("--skip-existing", action="store_true", help="Skip PDFs with existing JSON")
    parser.add_argument("--list-only", action="store_true", help="List PDFs and exit")
    parser.add_argument("--import-db", action="store_true", help="Import extracted JSONs into DB and catalog")
    args = parser.parse_args()

    if args.import_db:
        import_to_db_and_catalog(args.out_dir)
        return

    pdfs = scan_pdfs(args.root)
    if args.filter:
        needle = args.filter.lower()
        pdfs = [(c, p) for c, p in pdfs if needle in str(p).lower()]

    print(f"Found {len(pdfs)} PDF(s) in {args.root}")
    if args.list_only:
        for company, pdf_path in pdfs:
            print(f"  - [{company}] {pdf_path.name}")
        return

    args.out_dir.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []

    def _run_one(company: str, pdf_path: Path) -> dict:
        out_file = args.out_dir / company / f"{pdf_path.stem}.json"
        if args.skip_existing and out_file.exists():
            parsed = json.loads(out_file.read_text(encoding="utf-8"))
            return {
                "company": parsed.get("company") or company,
                "folder": company,
                "pdf": pdf_path.name,
                "job_title": parsed.get("job_title_km") or parsed.get("job_title") or pdf_path.stem,
                "duties_count": len(parsed.get("duties_and_responsibilities") or []),
                "qualifications_count": len(parsed.get("qualifications") or []),
                "status": "cached",
                "error": "",
            }
        try:
            summary = process_pdf(
                company,
                pdf_path,
                jpg_root=args.jpg_dir,
                output_root=args.out_dir,
            )
            return {
                "company": summary["company"],
                "folder": company,
                "pdf": pdf_path.name,
                "job_title": summary["job_title"],
                "duties_count": summary["duties_count"],
                "qualifications_count": summary["qualifications_count"],
                "status": "ok",
                "error": "",
            }
        except Exception as exc:
            return {
                "company": company,
                "folder": company,
                "pdf": pdf_path.name,
                "job_title": pdf_path.stem,
                "duties_count": 0,
                "qualifications_count": 0,
                "status": "fail",
                "error": str(exc),
            }

    with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
        futures = {pool.submit(_run_one, c, p): (c, p) for c, p in pdfs}
        for done_count, future in enumerate(as_completed(futures), start=1):
            row = future.result()
            results.append(row)
            status_tag = row["status"].upper()
            print(
                f"[{done_count}/{len(pdfs)}] {status_tag}: {row['folder']}/{row['pdf']} -> "
                f"{row['job_title']} (duties={row['duties_count']}, quals={row['qualifications_count']})"
                + (f" | {row['error']}" if row["error"] else ""),
                flush=True,
            )

    results.sort(key=lambda r: (r["folder"].lower(), r["pdf"].lower()))
    (args.out_dir / "_summary.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    ok_count = sum(1 for r in results if r["status"] in ("ok", "cached"))
    fail_count = sum(1 for r in results if r["status"] == "fail")
    print(f"Done: {ok_count} succeeded, {fail_count} failed. Summary saved to {args.out_dir / '_summary.json'}")


if __name__ == "__main__":
    main()
