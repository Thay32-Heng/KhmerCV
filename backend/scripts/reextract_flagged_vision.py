"""Re-extract flagged Khmer PDFs at 280 DPI using Gemini Vision (gemini-3.5-flash -> fallback) and validate."""

from __future__ import annotations

import json
import sys
from pathlib import Path

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.job_pdf_vision import (  # noqa: E402
    VisionExtractionError,
    extract_jd_from_images,
    pdf_bytes_to_jpg_pages,
)
from app.khmer_detector import detect_garbled_khmer  # noqa: E402

DATASHEET_DIR = Path(r"C:\Users\ASUS\Downloads\datasheet")
JPG_ROOT = REPO_ROOT / "datasheet_jpg"
OUT_ROOT = REPO_ROOT / "datasheet_output"

TARGETS = [
    ("KB PRASAC Bank", "KB PRASAC Bank/មន្រ្តីដៃគូអាជីវកម្ម_ (Sales-Merchant Specialist) - KB PRASAC Bank Plc_ - Ratana Soeng.pdf"),
    ("VET Express Co.,Ltd", "VET Express Co.,Ltd/JD_QC Officer - Khmer.pdf"),
    ("Crowne Plaza Phnom Penh Hotel", "Crowne Plaza Phnom Penh Hotel/JD -   អ្នកលាងចាន - Mao Makara.pdf"),
    ("OCIC Malls", "OCIC Malls/JD - Food Court Manager at TOM - Senghouy Son.pdf"),
    ("OCIC Malls", "OCIC Malls/JD - Leasing Executive - Senghouy Son.pdf"),
    ("OCIC Malls", "OCIC Malls/JD - Tenant Relation Executive (Tenant Leasing) - Senghouy Son.pdf"),
    ("AXEL ASIA Human Resources Co., Ltd", "AXEL ASIA Human Resources Co., Ltd/JD_AXEL ASIA Human Resources Co., Ltd.docx.pdf"),
    ("VET Express Co.,Ltd", "VET Express Co.,Ltd/Regional Admin Manager_New Update.pdf"),
    ("VET Express Co.,Ltd", "VET Express Co.,Ltd/Regional HR Manager_New Update.pdf"),
    ("VET Express Co.,Ltd", "VET Express Co.,Ltd/មន្ត្រីទីផ្សារ ខេត្ត.pdf"),
    ("អ៊ឹង រិទ្ធី គ្រុប ឯ.ក (UNG RITHY GROUP CO., LTD.)", "JD_ផ្នែកសំណង់ និងកសិកម្ម,សំណង់រៀបការ៉ូ និងបូកជញ្ជាំង_អ៊ឹង រិទ្ធី គ្រុប ឯ.ក (UNG RITHY GROUP CO., LTD.).pdf"),
]


def main() -> None:
    fixed = 0
    needs_review: list[tuple[str, str]] = []
    for company, rel_path in TARGETS:
        pdf_path = DATASHEET_DIR / rel_path
        if not pdf_path.exists():
            print(f"MISSING PDF: {pdf_path}")
            needs_review.append((rel_path, "PDF file not found"))
            continue

        stem = pdf_path.stem
        jpg_dir = JPG_ROOT / company / stem
        out_file = OUT_ROOT / company / f"{stem}.json"
        out_file.parent.mkdir(parents=True, exist_ok=True)

        print(f"Rendering 280 DPI JPGs: {rel_path}")
        try:
            images = pdf_bytes_to_jpg_pages(pdf_path.read_bytes(), dpi=280, save_dir=jpg_dir)
            parsed = extract_jd_from_images(images, timeout=90.0)
        except VisionExtractionError as exc:
            print(f"  FAILED Vision: {exc}")
            needs_review.append((rel_path, str(exc)))
            continue

        if not parsed.get("company"):
            parsed["company"] = company

        combined = "\n".join(
            [
                str(parsed.get("job_title_km", "") or ""),
                str(parsed.get("job_title", "") or ""),
                "\n".join(str(x) for x in (parsed.get("duties_and_responsibilities") or [])),
                "\n".join(str(x) for x in (parsed.get("qualifications") or [])),
                str(parsed.get("benefits", "") or ""),
            ]
        )
        reasons = detect_garbled_khmer(combined, expect_khmer=("khmer" in stem.lower()))
        if reasons:
            print(f"  STILL FLAGGED (needs review): {reasons}")
            needs_review.append((rel_path, "; ".join(reasons)))
            continue

        out_file.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
        fixed += 1
        print(f"  OK CLEAN -> {out_file.relative_to(REPO_ROOT)} (duties={len(parsed.get('duties_and_responsibilities') or [])}, quals={len(parsed.get('qualifications') or [])})")

    print(f"\nDone: {fixed} fixed, {len(needs_review)} need manual review")
    for p, why in needs_review:
        print(f"  NEEDS REVIEW: {p} -> {why}")


if __name__ == "__main__":
    main()
