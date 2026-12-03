"""Import the 49-company datasheet folder into KhmerCV SQLite and JSON catalog."""

from __future__ import annotations

import csv
import hashlib
import json
import re
import sys
import xml.etree.ElementTree as ET
import zipfile
from difflib import SequenceMatcher
from pathlib import Path

from docx import Document
from docx.table import Table
from docx.text.paragraph import Paragraph
from sqlalchemy import text

BACKEND_ROOT = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_ROOT.parent
sys.path.insert(0, str(BACKEND_ROOT))

from app.db import SessionLocal, init_db  # noqa: E402
from app.job_pdf_vision import (  # noqa: E402
    VisionExtractionError,
    extract_jd_from_images,
    map_vision_jd_to_listing,
    pdf_bytes_to_jpg_pages,
)
from app.khmer_detector import detect_garbled_khmer, source_names_khmer  # noqa: E402
from app.keyword_extractor import extract_job_keywords  # noqa: E402
from app.models import JobListing  # noqa: E402
from app.schemas import JobRequirements  # noqa: E402
from app.service import replace_requirements  # noqa: E402
from app.job_role_splits import curate_catalog, multi_role_sheets  # noqa: E402
from app.util import utcnow_iso  # noqa: E402

VISION_OUTPUT_DIR = REPO_ROOT / "datasheet_output"
VISION_JPG_DIR = REPO_ROOT / "datasheet_jpg"

DATASHEET_DIR = Path(r"C:\Users\ASUS\Downloads\datasheet")
COMPANY_INFO_CSV = DATASHEET_DIR / "company_info.csv"
IMAGE_JOBS_JSON = Path(__file__).with_name("image_jobs.json")
FRONTEND_JSON = REPO_ROOT / "src" / "data" / "datasheetJobs.json"
COMPANY_PROFILES_JSON = REPO_ROOT / "src" / "data" / "companyProfiles.json"

CATEGORY_RULES: list[tuple[str, list[str]]] = [
    ("Logistics, Warehouse & Driver", [r"\bdriver\b", r"\bdeliverer\b", r"\bdelivery\b", r"\bchauffeur\b", r"អ្នកបើកបរ", r"\bforklift\b", r"\blogistic", r"\bwarehouse\b", r"\bsupply chain\b", r"\bimport\b", r"\bexport\b", r"\bcustoms\b", r"\bdispatch", r"\bstock\b", r"\binventory\b", r"\bstorekeeper\b", r"\bprocurement\b", r"\bpurchasing\b", r"\boperation"]),
    ("IT, CSE & Finance", [r"\bit\b", r"\bcse\b", r"\bsoftware\b", r"\bdeveloper\b", r"\bprogrammer\b", r"\bnetwork\b", r"\bsystem admin", r"\bhelpdesk\b", r"\btech support\b", r"\bdata\b", r"\bcyber", r"\berp\b", r"\bweb\b", r"\bmobile\b", r"\bbank", r"\bfinance\b", r"\bfinancial\b", r"\bcredit\b", r"\bloan\b", r"\bmicrofinance\b", r"\bteller\b", r"\btreasury\b", r"\binvestment\b", r"\baccountant\b", r"\baccounting\b", r"\baudit", r"\btax\b", r"\bcashier\b", r"\bbilling\b", r"\bpayroll\b"]),
    ("Sales, Business & Customer Service", [r"\bsale", r"\bbusiness development\b", r"\baccount manager\b", r"\bkey account\b", r"\bmerchandis", r"\bpromoter\b", r"\bretail\b", r"\bshowroom\b", r"ទីផ្សារ", r"លក់", r"\bcustomer service\b", r"\bcustomer support\b", r"\bcall center\b", r"\breceptionist\b", r"\bfront desk\b", r"\bclient service\b", r"\bguest relation"]),
    ("Marketing, Media & Design", [r"\bmarketing\b", r"\bdigital\b", r"\bgraphic\b", r"\bdesigner\b", r"\bcontent\b", r"\bvideo\b", r"\bphoto", r"\bmedia\b", r"\bcreative\b", r"\bbrand\b", r"\bsocial\b"]),
    ("HR & Administration", [r"\bhr\b", r"\bhuman resource", r"\brecruit", r"\badmin", r"\bga\b", r"\bcompensation\b", r"\btraining\b", r"\boffice\b", r"\bsecretary\b", r"\bassistant\b", r"\bcoordinator\b"]),
    ("Engineering, Construction & Technical", [r"\bengineer", r"\bmep\b", r"\bconstruction\b", r"\barchitect", r"\bsite\b", r"\btechnician\b", r"\bmaintenance\b", r"\belectrical\b", r"\bmechanical\b", r"\bmvac\b", r"\bhvac\b", r"\bsolar\b", r"\bproduction\b", r"\bquality\b", r"\bqc\b", r"\bqa\b", r"សំណង់", r"រៀបការ៉ូ"]),
    ("Hospitality, F&B & Services", [r"\bhotel\b", r"\brestaurant\b", r"\bchef\b", r"\bcook\b", r"\bfood\b", r"\bcoffee\b", r"\bbarista\b", r"\bwaiter\b", r"\bsteward\b", r"\bhousekeeping\b", r"\bcatering\b", r"\bevent\b", r"លាងចាន", r"ចុងភៅ", r"\bteacher\b", r"\beducation\b", r"\bmanager\b", r"\bsupervisor\b"]),
]

KNOWN_SKILLS = [
    "Communication", "Teamwork", "Time Management", "Leadership", "Problem-Solving",
    "Customer Service", "Microsoft Office", "Excel", "Word", "PowerPoint",
    "Sales", "Negotiation", "Marketing", "Digital Marketing", "Social Media",
    "Graphic Design", "Photoshop", "Illustrator", "Video Editing",
    "Accounting", "QuickBooks", "Tax", "Financial Analysis",
    "Logistics", "Inventory Management", "Supply Chain", "Warehouse",
    "Driving", "Valid Driver License", "AutoCAD", "Electrical", "Mechanical",
    "IT Support", "Networking", "Project Management", "Procurement",
    "Attention to Detail", "Report Writing", "Data Entry", "Organization",
]

KNOWN_LANGUAGES = ["Khmer", "English", "Chinese", "Korean", "Japanese", "Thai", "Vietnamese", "French"]


def _load_or_extract_vision_pdf(company: str, file_path: Path) -> list[dict]:
    """Load clean Vision JSON from datasheet_output/ or run Gemini Vision (never text-layer)."""
    multi_map = {
        "Job_Descriptions_Robor HR.pdf": VISION_OUTPUT_DIR / "robor_multi.json",
        "Job Description Sales.pdf": VISION_OUTPUT_DIR / "senghout_sales_multi.json",
    }
    if file_path.name in multi_map and multi_map[file_path.name].exists():
        items = json.loads(multi_map[file_path.name].read_text(encoding="utf-8"))
        if isinstance(items, list):
            return items

    candidates = [
        VISION_OUTPUT_DIR / company / f"{file_path.stem}.json",
        VISION_OUTPUT_DIR / "Unknown" / f"{file_path.stem}.json",
    ]
    parsed: dict | None = None
    out_file = candidates[0]
    for cand in candidates:
        if cand.exists():
            data = json.loads(cand.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                combined = "\n".join([
                    str(data.get("job_title_km", "") or ""),
                    str(data.get("job_title", "") or ""),
                    "\n".join(str(x) for x in (data.get("duties_and_responsibilities") or [])),
                    "\n".join(str(x) for x in (data.get("qualifications") or [])),
                ])
                if not detect_garbled_khmer(combined, expect_khmer=source_names_khmer(str(file_path))):
                    parsed = data
                    break

    if parsed is None:
        try:
            images = pdf_bytes_to_jpg_pages(
                file_path.read_bytes(),
                dpi=280,
                save_dir=VISION_JPG_DIR / company / file_path.stem,
            )
            parsed = extract_jd_from_images(images, timeout=90.0)
            if not parsed.get("company"):
                parsed["company"] = company
            combined = "\n".join([
                str(parsed.get("job_title_km", "") or ""),
                str(parsed.get("job_title", "") or ""),
                "\n".join(str(x) for x in (parsed.get("duties_and_responsibilities") or [])),
                "\n".join(str(x) for x in (parsed.get("qualifications") or [])),
            ])
            if detect_garbled_khmer(combined, expect_khmer=source_names_khmer(str(file_path))):
                print(f"NEEDS REVIEW (garbled after Vision): {company}/{file_path.name}")
                return []
            out_file.parent.mkdir(parents=True, exist_ok=True)
            out_file.write_text(json.dumps(parsed, ensure_ascii=False, indent=2), encoding="utf-8")
        except VisionExtractionError as exc:
            print(f"NEEDS REVIEW (Vision failed): {company}/{file_path.name} -> {exc}")
            return []

    return [parsed]


def extract_docx_text(path: Path) -> str:
    try:
        doc = Document(str(path))
        parts: list[str] = []
        for child in doc.element.body.iterchildren():
            tag = child.tag.rsplit("}", 1)[-1]
            if tag == "p":
                text = Paragraph(child, doc).text.strip()
                if text:
                    parts.append(text)
            elif tag == "tbl":
                table = Table(child, doc)
                for row in table.rows:
                    seen_cells: list[str] = []
                    for cell in row.cells:
                        cell_text = cell.text.strip()
                        if cell_text and (not seen_cells or seen_cells[-1] != cell_text):
                            seen_cells.append(cell_text)
                    if seen_cells:
                        parts.append(" | ".join(seen_cells))
        return "\n".join(parts)
    except Exception:
        return ""


def extract_xlsx_text(path: Path) -> str:
    try:
        with zipfile.ZipFile(path) as zf:
            strings: list[str] = []
            if "xl/sharedStrings.xml" in zf.namelist():
                root = ET.fromstring(zf.read("xl/sharedStrings.xml"))
                for elem in root.iter():
                    if elem.tag.endswith("}t") and elem.text:
                        strings.append(elem.text.strip())
            return "\n".join(strings)
    except Exception:
        return ""


def extract_text(path: Path) -> str:
    ext = path.suffix.lower()
    if ext == ".docx":
        return extract_docx_text(path)
    if ext == ".xlsx":
        return extract_xlsx_text(path)
    if ext == "":
        head = path.read_bytes()[:8]
        if head.startswith(b"PK"):
            return extract_docx_text(path)
    return ""


def clean_title_from_filename(filename: str, company: str) -> str:
    stem = Path(filename).stem
    # Strip trailing author tags like " - Try Solaykim" or " - Pech Sophavin"
    stem = re.sub(r"\s+-\s+[A-Z][A-Za-z\s.()]+$", "", stem)
    # Strip common prefixes
    stem = re.sub(r"^(?:JD|JP|Job[_\s-]*Description|Job[_\s-]*Requirement)[_\s:-]*", "", stem, flags=re.I)
    stem = re.sub(r"^(?:FDCM|CHS|DAG|DCC|FCFA|FPRM|JYPARK|VERYWORDS)[_\s-]+", "", stem, flags=re.I)
    stem = re.sub(r"^\d{3}\.\s*", "", stem)
    # Strip dates like _05102026 or _17092026
    stem = re.sub(r"[_\s-]*\d{6,8}$", "", stem)
    stem = re.sub(r"[_\s-]+(?:JD|Job Description|Revised|New Update|V\d+|final|\(\d+\))$", "", stem, flags=re.I)
    stem = stem.replace("_", " ").strip(" -_.")
    # Remove company name prefix if duplicated
    comp_short = company.split("(")[0].strip()
    if comp_short and stem.lower().startswith(comp_short.lower()):
        stem = stem[len(comp_short):].strip(" -_.")
    return stem or Path(filename).stem


def split_multi_titles(title: str) -> list[str]:
    if "," in title and len(title) > 35:
        parts = [p.strip() for p in title.split(",") if len(p.strip()) >= 3]
        if len(parts) > 1:
            return parts
    return [title]


def classify_category(title: str, text_body: str, company: str) -> str:
    haystack = f"{title} {company} {text_body[:800]}".lower()
    for category, patterns in CATEGORY_RULES:
        for pat in patterns:
            if re.search(pat, haystack, re.I):
                return category
    return "Hospitality, F&B & Services"


def extract_section(text_body: str, headings: list[str], stop_headings: list[str], max_chars: int = 5000) -> str:
    lines = [line.strip() for line in text_body.splitlines() if line.strip()]
    capture = False
    collected: list[str] = []
    total_len = 0
    for line in lines:
        low = line.lower().rstrip(":")
        is_heading_candidate = len(line) < 60 and not line.endswith(".")
        if not capture:
            if is_heading_candidate and any(h in low for h in headings):
                capture = True
                continue
        else:
            if is_heading_candidate and any(s in low for s in stop_headings):
                break
            if total_len + len(line) + 1 > max_chars:
                break
            collected.append(line)
            total_len += len(line) + 1
    return "\n".join(collected).strip()


def extract_location(text_body: str) -> str:
    for city in ["Phnom Penh", "Siem Reap", "Sihanoukville", "Preah Sihanouk", "Kandal", "Battambang", "Kampong Cham", "Poipet", "Bavet", "Kampot", "Takeo"]:
        if re.search(rf"\b{re.escape(city)}\b", text_body, re.I):
            return city
    return "Phnom Penh, Cambodia"


def extract_work_type(text_body: str) -> str:
    if re.search(r"\bpart[\s-]*time\b", text_body, re.I):
        return "Part-time"
    if re.search(r"\bintern(ship)?\b", text_body, re.I):
        return "Internship"
    if re.search(r"\bcontract\b", text_body, re.I):
        return "Contract"
    return "Full-time"


def extract_salary(text_body: str) -> str:
    m = re.search(r"(\$\s?\d[\d,]*(?:\s*[-–to]+\s*\$?\s?\d[\d,]*)?|\bNegotiable\b|\bCompetitive\b)", text_body, re.I)
    return m.group(1).strip() if m else "Negotiable"


def extract_requirements(title: str, text_body: str, category: str) -> JobRequirements:
    skills = [s for s in KNOWN_SKILLS if re.search(rf"\b{re.escape(s)}\b", text_body, re.I)]
    if not skills:
        # Sensible defaults from title/category so Job Matching has structured terms
        defaults = {
            "Sale": ["Communication", "Sales", "Negotiation", "Customer Service"],
            "Driver & Delivery": ["Driving", "Valid Driver License", "Time Management"],
            "Logistics & Warehouse": ["Logistics", "Inventory Management", "Attention to Detail"],
            "IT & CSE": ["IT Support", "Problem-Solving", "Teamwork"],
            "Finance & Banking": ["Financial Analysis", "Communication", "Attention to Detail"],
            "Accounting & Audit": ["Accounting", "Excel", "Attention to Detail"],
            "Customer Service": ["Customer Service", "Communication", "Teamwork"],
            "Marketing & Design": ["Marketing", "Social Media", "Communication"],
            "HR & Admin": ["Microsoft Office", "Communication", "Organization"],
            "Engineering & Construction": ["Problem-Solving", "Teamwork", "Project Management"],
            "Hospitality & F&B": ["Customer Service", "Teamwork", "Time Management"],
            "Operations & Procurement": ["Project Management", "Procurement", "Communication"],
        }
        skills = defaults.get(category, ["Communication", "Teamwork", "Responsibility"])

    languages = [lang for lang in KNOWN_LANGUAGES if re.search(rf"\b{re.escape(lang)}\b", text_body, re.I)]
    if not languages:
        languages = ["Khmer", "English"]

    education: list[str] = []
    if re.search(r"\bmaster\b", text_body, re.I):
        education.append("Master's Degree")
    elif re.search(r"\bbachelor\b|\buniversity\b|\bdegree\b", text_body, re.I):
        education.append("Bachelor's Degree")
    elif re.search(r"\bdiploma\b|\bassociate\b", text_body, re.I):
        education.append("Associate Degree / Diploma")
    else:
        education.append("High School / Vocational")

    experience: list[str] = []
    exp_match = re.search(r"(\d+\+?\s*years?[^.\n]{0,40}experience)", text_body, re.I)
    if exp_match:
        experience.append(exp_match.group(1).strip())
    elif category != "Other":
        experience.append(category)

    return JobRequirements(
        skills=skills[:8],
        experience=experience[:4],
        education=education[:3],
        languages=languages[:4],
    )


def build_records() -> list[dict]:
    image_jobs: dict[str, list[dict]] = {}
    if IMAGE_JOBS_JSON.exists():
        image_jobs = json.loads(IMAGE_JOBS_JSON.read_text(encoding="utf-8"))

    records: list[dict] = []
    for company_dir in sorted(DATASHEET_DIR.iterdir()):
        if not company_dir.is_dir():
            continue
        company = company_dir.name.strip()
        for file_path in sorted(company_dir.iterdir()):
            if not file_path.is_file():
                continue
            source_key = f"{company}/{file_path.name}"
            if source_key in image_jobs:
                for idx, item in enumerate(image_jobs[source_key]):
                    key = f"{source_key}#{idx}".encode("utf-8")
                    job_id = "ds-" + hashlib.sha1(key).hexdigest()[:12]
                    reqs = JobRequirements(
                        skills=item.get("skills", ["Communication", "Teamwork"])[:8],
                        experience=[item["category"]][:4],
                        education=["High School / Vocational"],
                        languages=item.get("languages", ["Khmer", "English"])[:4],
                    )
                    records.append(
                        {
                            "id": job_id,
                            "company": company,
                            "title": item["title"][:160],
                            "location": item.get("location", "Phnom Penh, Cambodia"),
                            "work_type": item.get("work_type", "Full-time"),
                            "salary": item.get("salary", "Negotiable"),
                            "benefits": item.get("benefits", "")[:600],
                            "category": item["category"],
                            "summary": item.get("summary", "")[:1200],
                            "responsibilities": item.get("responsibilities", "")[:1200],
                            "source_file": source_key,
                            "requirements": reqs.model_dump(),
                        }
                    )
                continue

            is_pdf = file_path.suffix.lower() == ".pdf" or (
                file_path.suffix == "" and file_path.read_bytes()[:4] == b"%PDF"
            )
            if is_pdf:
                vision_items = _load_or_extract_vision_pdf(company, file_path)
                email_rx = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
                for idx, parsed in enumerate(vision_items):
                    mapped = map_vision_jd_to_listing(parsed, source_file=source_key)
                    title = mapped["title"] or clean_title_from_filename(file_path.name, company)
                    full_text = "\n".join([title, mapped["responsibilities"], mapped["summary"], mapped["benefits"]])
                    category = mapped["category"] or classify_category(title, full_text, company)
                    kw = extract_job_keywords(
                        title=title,
                        qualifications=mapped["summary"],
                        responsibilities=mapped["responsibilities"],
                        benefits=mapped["benefits"],
                        category=category,
                    )
                    key = f"{company}/{file_path.name}#{idx}".encode("utf-8")
                    job_id = "ds-" + hashlib.sha1(key).hexdigest()[:12]
                    records.append(
                        {
                            "id": job_id,
                            "company": company,
                            "title": title[:160],
                            "location": mapped["location"] or "Phnom Penh, Cambodia",
                            "work_type": mapped["work_type"] or "Full-time",
                            "salary": mapped["salary"] or "Negotiable",
                            "benefits": email_rx.sub("[redacted]", mapped["benefits"][:1200]),
                            "category": category,
                            "summary": email_rx.sub("[redacted]", mapped["summary"][:3500]),
                            "responsibilities": email_rx.sub("[redacted]", mapped["responsibilities"][:5000]),
                            "source_file": source_key,
                            "requirements": kw.as_requirements_dict(),
                        }
                    )
                continue

            body = extract_text(file_path)
            raw_title = clean_title_from_filename(file_path.name, company)
            titles = split_multi_titles(raw_title)

            location = extract_location(body)
            work_type = extract_work_type(body)
            salary = extract_salary(body)
            job_purpose = extract_section(
                body,
                ["job purpose", "position summary", "role overview", "job summary"],
                ["key responsibilit", "responsibilit", "duties", "key duties", "qualification", "requirement"],
                max_chars=1200,
            )
            responsibilities = extract_section(
                body,
                ["responsibilit", "key duties", "job duties", "what you will do", "tasks"],
                ["requirement", "qualification", "key performance", "decision authority", "working condition", "benefit", "how to apply", "acknowledgement"],
                max_chars=5000,
            )
            if job_purpose and responsibilities and job_purpose not in responsibilities:
                responsibilities = f"{job_purpose}\n\n{responsibilities}"
            elif job_purpose and not responsibilities:
                responsibilities = job_purpose
            benefits = extract_section(
                body,
                ["benefit", "what we offer", "compensation", "allowance", "perks"],
                ["how to apply", "contact", "requirement", "qualification", "responsibilit", "preferred skill", "preferred qualification", "key performance"],
                max_chars=1200,
            )
            req_section = extract_section(
                body,
                ["qualification", "requirement", "experience needed", "core competenc"],
                ["working condition", "benefit", "salary", "how to apply", "contact", "responsibilit", "acknowledgement"],
                max_chars=3500,
            )
            clean_lines = [ln.strip() for ln in body.splitlines() if len(ln.strip()) > 20]
            summary = req_section or "\n".join(clean_lines[:12])[:1500]
            if not summary:
                summary = f"Position at {company}. See attached document: {file_path.name}"

            email_rx = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
            for idx, title in enumerate(titles):
                category = classify_category(title, body, company)
                kw = extract_job_keywords(
                    title=title,
                    qualifications=summary,
                    responsibilities=responsibilities,
                    benefits=benefits,
                    category=category,
                )
                key = f"{company}/{file_path.name}#{idx}".encode("utf-8")
                job_id = "ds-" + hashlib.sha1(key).hexdigest()[:12]
                records.append(
                    {
                        "id": job_id,
                        "company": company,
                        "title": title[:160],
                        "location": location,
                        "work_type": work_type,
                        "salary": salary,
                        "benefits": email_rx.sub("[redacted]", benefits[:1200]),
                        "category": category,
                        "summary": email_rx.sub("[redacted]", summary[:3500]),
                        "responsibilities": email_rx.sub("[redacted]", responsibilities[:5000]),
                        "source_file": f"{company}/{file_path.name}",
                        "requirements": kw.as_requirements_dict(),
                    }
                )
    return records


def _norm_company(name: str) -> str:
    s = name.lower()
    s = re.sub(r"\b(co\.?,?\s*ltd\.?|plc\.?|inc\.?|company|limited|group|cambodia)\b", " ", s)
    s = re.sub(r"[^a-z0-9\u1780-\u17ff]+", " ", s)
    return " ".join(s.split())


def match_company_profiles(company_names: set[str]) -> dict[str, dict]:
    if not COMPANY_INFO_CSV.exists():
        return {}
    with COMPANY_INFO_CSV.open(encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))

    def col(row: dict, prefix: str) -> str:
        for k, v in row.items():
            if prefix in k:
                return (v or "").strip()
        return ""

    sheet_entries = []
    for row in rows:
        name = col(row, "Company Name")
        if not name:
            continue
        sheet_entries.append(
            {
                "raw_name": name,
                "norm": _norm_company(name),
                "introduction": col(row, "Company Introduction"),
                "address": col(row, "Address"),
                "contact": col(row, "Recruitment Contact"),
                "workingConditions": col(row, "Working Conditions"),
            }
        )

    profiles: dict[str, dict] = {}
    for comp in sorted(company_names):
        comp_norm = _norm_company(comp)
        best = None
        best_score = 0.0
        for entry in sheet_entries:
            if comp.lower() == entry["raw_name"].lower() or (comp_norm and comp_norm == entry["norm"]):
                best = entry
                best_score = 1.0
                break
            score = SequenceMatcher(None, comp_norm, entry["norm"]).ratio()
            if comp_norm and entry["norm"] and (comp_norm in entry["norm"] or entry["norm"] in comp_norm):
                score = max(score, 0.88)
            if score > best_score:
                best_score = score
                best = entry
        if best and best_score >= 0.72:
            profiles[comp] = {
                "company": comp,
                "sheetName": best["raw_name"],
                "introduction": best["introduction"],
                "address": best["address"],
                "contact": best["contact"],
                "workingConditions": best["workingConditions"],
            }
    return profiles


def main() -> None:
    init_db()
    records = build_records()
    # A document that advertises several positions must become several listings,
    # or every role collapses into one row titled after the document heading.
    records = curate_catalog(records)
    for listing_id, title, headings in multi_role_sheets(records):
        print(
            f"Multi-position sheet not curated: {listing_id} {title} "
            f"({headings} role headings)"
        )
    now = utcnow_iso()

    with SessionLocal() as session:
        admin_id = session.execute(
            text("SELECT id FROM users WHERE role = 'admin' ORDER BY created_at LIMIT 1")
        ).scalar()

        inserted = 0
        updated = 0
        for rec in records:
            existing = session.get(JobListing, rec["id"])
            if existing is None:
                listing = JobListing(
                    id=rec["id"],
                    owner_id=admin_id,
                    source="volunteer",
                    is_demo=False,
                    company=rec["company"],
                    title=rec["title"],
                    headcount=1,
                    location=rec["location"],
                    work_type=rec["work_type"],
                    summary=rec["summary"],
                    category=rec["category"],
                    salary=rec["salary"],
                    benefits=rec["benefits"],
                    responsibilities=rec["responsibilities"],
                    source_file=rec["source_file"],
                    active=True,
                    created_at=now,
                    updated_at=now,
                )
                session.add(listing)
                session.flush()
                replace_requirements(listing, JobRequirements.model_validate(rec["requirements"]))
                inserted += 1
            else:
                existing.company = rec["company"]
                existing.title = rec["title"]
                existing.location = rec["location"]
                existing.work_type = rec["work_type"]
                existing.summary = rec["summary"]
                existing.category = rec["category"]
                existing.salary = rec["salary"]
                existing.benefits = rec["benefits"]
                existing.responsibilities = rec["responsibilities"]
                existing.source_file = rec["source_file"]
                existing.updated_at = now
                replace_requirements(existing, JobRequirements.model_validate(rec["requirements"]))
                updated += 1

        # A row the new records no longer contain is hidden, never deleted:
        # job_suggestions cascade off job_listings, so deleting a listing takes
        # every volunteer match that pointed at it with it.
        valid_ids = {rec["id"] for rec in records}
        stale = session.query(JobListing).filter(JobListing.id.like("ds-%")).all()
        archived = 0
        for row in stale:
            if row.id not in valid_ids and row.archived_at is None:
                row.archived_at = now
                row.active = False
                row.updated_at = now
                archived += 1

        session.commit()

    FRONTEND_JSON.parent.mkdir(parents=True, exist_ok=True)
    FRONTEND_JSON.write_text(json.dumps(records, ensure_ascii=False, indent=2), encoding="utf-8")
    companies = {r["company"] for r in records}
    profiles = match_company_profiles(companies)
    COMPANY_PROFILES_JSON.write_text(json.dumps(profiles, ensure_ascii=False, indent=2), encoding="utf-8")
    cats = {}
    for r in records:
        cats[r["category"]] = cats.get(r["category"], 0) + 1
    print(f"Companies: {len(companies)}, Matched Sheet Profiles: {len(profiles)}, Jobs: {len(records)}, Inserted: {inserted}, Updated: {updated}, Archived: {archived}")
    print("Categories:", dict(sorted(cats.items(), key=lambda x: -x[1])))


if __name__ == "__main__":
    main()
