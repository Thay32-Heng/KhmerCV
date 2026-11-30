"""Convert Khmer job-description PDFs to JPG pages and extract structured JSON via Gemini Vision."""

from __future__ import annotations

import base64
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .config import settings

VISION_JD_PROMPT = """Read all page images of this job description in order and return ONE JSON object only (no markdown fences, no commentary) with this exact shape:
{
  "company": "",
  "job_title": "",
  "job_title_km": "",
  "department_or_category": "",
  "employment_type": "",
  "location": "",
  "salary": "Negotiable if not written",
  "working_hours": "",
  "benefits": "",
  "duties_and_responsibilities": ["bullet 1", "bullet 2"],
  "qualifications": ["bullet 1", "bullet 2"],
  "other_requirements": [],
  "contact_or_apply_info": "",
  "deadline": ""
}

Rules:
- Text may be Khmer, English, or bilingual. Output proper Unicode Khmer, never legacy fonts (Limon/ABC).
- Copy the text exactly as written. Do NOT translate, summarize, or invent.
- Keep English words and numbers as they appear.
- Leave a field empty ("") if it is not in the document (except "salary": use "Negotiable" if not written).
- Ignore empty form fields (blank name, signature, date lines)."""

_VALID_CATEGORIES = (
    "Logistics, Warehouse & Driver",
    "IT, CSE & Finance",
    "Sales, Business & Customer Service",
    "Marketing, Media & Design",
    "HR & Administration",
    "Engineering, Construction & Technical",
    "Hospitality, F&B & Services",
)

_CATEGORY_KEYWORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("Logistics, Warehouse & Driver", ("driver", "delivery", "forklift", "logistic", "warehouse", "supply", "import", "export", "procurement", "operation")),
    ("IT, CSE & Finance", ("it ", "software", "developer", "network", "data", "finance", "account", "audit", "tax", "cashier", "bank", "credit")),
    ("Marketing, Media & Design", ("marketing", "digital", "graphic", "design", "content", "media", "creative", "brand", "ទីផ្សារ")),
    ("Sales, Business & Customer Service", ("sale", "business development", "customer service", "promoter", "retail", "លក់")),
    ("HR & Administration", ("hr", "human resource", "recruit", "admin", "secretary", "coordinator", "រដ្ឋបាល")),
    ("Engineering, Construction & Technical", ("engineer", "mep", "construction", "architect", "technician", "maintenance", "qc", "qa", "សំណង់")),
    ("Hospitality, F&B & Services", ("hotel", "restaurant", "chef", "cook", "barista", "waiter", "catering", "teacher", "manager")),
)


class VisionExtractionError(RuntimeError):
    """Raised when PDF rendering or Gemini Vision extraction fails."""


def resolve_gemini_api_key(explicit_key: str | None = None) -> str:
    """Return the configured Gemini API key or raise a clear error."""
    if explicit_key and explicit_key.strip():
        return explicit_key.strip()
    for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
        val = os.environ.get(env_name, "").strip()
        if val:
            return val
    try:
        from dotenv import dotenv_values

        backend_dir = Path(__file__).resolve().parents[1]
        for env_file in (backend_dir / ".env.local", backend_dir / ".env"):
            if env_file.exists():
                values = dotenv_values(env_file)
                for env_name in ("GEMINI_API_KEY", "GOOGLE_API_KEY"):
                    val = str(values.get(env_name) or "").strip()
                    if val:
                        return val
    except ImportError:
        pass
    if settings.ai_provider == "gemini" and settings.ai_api_key.strip():
        return settings.ai_api_key.strip()
    raise VisionExtractionError(
        "Gemini Vision API key is not configured. Set GEMINI_API_KEY (or GOOGLE_API_KEY) in the environment."
    )


def pdf_bytes_to_jpg_pages(
    data: bytes,
    *,
    dpi: int = 250,
    max_pages: int = 12,
    save_dir: Path | None = None,
) -> list[bytes]:
    """Render PDF pages to JPEG bytes without touching the PDF text layer."""
    if not data.startswith(b"%PDF-"):
        raise VisionExtractionError("The selected file is not a valid PDF.")
    try:
        import pymupdf
    except ImportError as exc:
        raise VisionExtractionError("PyMuPDF is required to render PDF pages to JPG.") from exc

    doc = pymupdf.open(stream=data, filetype="pdf")
    try:
        if len(doc) == 0:
            raise VisionExtractionError("The PDF has no pages.")
        if len(doc) > max_pages:
            raise VisionExtractionError(f"PDF has {len(doc)} pages (max {max_pages} allowed).")
        if save_dir is not None:
            save_dir.mkdir(parents=True, exist_ok=True)
        pages: list[bytes] = []
        for idx, page in enumerate(doc, start=1):
            pix = page.get_pixmap(dpi=dpi)
            jpg_bytes = pix.tobytes("jpeg")
            if save_dir is not None:
                (save_dir / f"page-{idx}.jpg").write_bytes(jpg_bytes)
            pages.append(jpg_bytes)
        return pages
    finally:
        doc.close()


_KHMER_SPACE_BEFORE_MARK = re.compile(r"[ \t]+([\u17b6-\u17d3\u17dd])")
_KHMER_SPACE_AFTER_COENG = re.compile(r"\u17d2[ \t]+([\u1780-\u17a2])")
_KHMER_SPACE_BEFORE_KHAN = re.compile(r"[ \t]+(\u17d4)")
_THAI_PAI_YAN_NOI = re.compile(r"(?<=[\u1780-\u17ff])\s*\u0e2f|\u0e2f(?=\s|$)")
_THAI_MAI_YA_MOK = re.compile(r"(?<=[\u1780-\u17ff])\s*\u0e46")
_THAI_LOOKALIKES_NEAR_KHMER = (
    (re.compile(r"(?<=[\u1780-\u17ff])\u0e39|\u0e39(?=[\u1780-\u17ff])"), "\u17bc"),  # ู -> ូ
    (re.compile(r"(?<=[\u1780-\u17ff])\u0e38|\u0e38(?=[\u1780-\u17ff])"), "\u17bb"),  # ุ -> ុ
    (re.compile(r"(?<=[\u1780-\u17ff])\u0e34|\u0e34(?=[\u1780-\u17ff])"), "\u17b7"),  # ิ -> ិ
    (re.compile(r"(?<=[\u1780-\u17ff])\u0e35|\u0e35(?=[\u1780-\u17ff])"), "\u17b8"),  # ี -> ី
    (re.compile(r"(?<=[\u1780-\u17ff])\u0e36|\u0e36(?=[\u1780-\u17ff])"), "\u17b9"),  # ึ -> ឹ
    (re.compile(r"(?<=[\u1780-\u17ff])\u0e37|\u0e37(?=[\u1780-\u17ff])"), "\u17ba"),  # ื -> ឺ
    (re.compile(r"(?<=[\u1780-\u17ff])\u0e4d|\u0e4d(?=[\u1780-\u17ff])"), "\u17c6"),  # ํ -> ំ
    (re.compile(r"(?<=[\u1780-\u17ff])\u0e1b(?=[\u1780-\u17ff])"), "\u1794"),  # ป -> ប
)


def clean_khmer_text(text: str) -> str:
    """Normalize Khmer Unicode (NFC), replace stray Thai punctuation, and strip cluster spaces."""
    if not text:
        return text
    cleaned = unicodedata.normalize("NFC", text)
    cleaned = _THAI_PAI_YAN_NOI.sub("។", cleaned)
    cleaned = _THAI_MAI_YA_MOK.sub("ៗ", cleaned)
    for pat, repl in _THAI_LOOKALIKES_NEAR_KHMER:
        cleaned = pat.sub(repl, cleaned)
    cleaned = _KHMER_SPACE_BEFORE_MARK.sub(r"\1", cleaned)
    cleaned = _KHMER_SPACE_AFTER_COENG.sub("\u17d2\\1", cleaned)
    cleaned = _KHMER_SPACE_BEFORE_KHAN.sub(r"\1", cleaned)
    cleaned = re.sub(r"\(\s+", "(", cleaned)
    cleaned = re.sub(r"\s+\)", ")", cleaned)
    return cleaned.strip()


def clean_khmer_vision_json(value: Any) -> Any:
    """Recursively apply Khmer text cleanup to all string values in extracted JSON."""
    if isinstance(value, str):
        return clean_khmer_text(value)
    if isinstance(value, list):
        return [clean_khmer_vision_json(item) for item in value]
    if isinstance(value, dict):
        return {k: clean_khmer_vision_json(v) for k, v in value.items()}
    return value


def _strip_json_fences(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def extract_jd_from_images(
    images: list[bytes],
    *,
    api_key: str | None = None,
    model: str | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Send ordered page JPEGs to Gemini Vision and parse the JSON job description."""
    if not images:
        raise VisionExtractionError("No page images were provided.")
    key = resolve_gemini_api_key(api_key)
    explicit_model = (model or os.environ.get("GEMINI_VISION_MODEL", "")).strip()
    candidate_models = (
        (explicit_model,)
        if explicit_model
        else ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite", "gemini-flash-lite-latest")
    )

    parts: list[dict[str, Any]] = [{"text": VISION_JD_PROMPT}]
    for img in images:
        parts.append(
            {
                "inline_data": {
                    "mime_type": "image/jpeg",
                    "data": base64.b64encode(img).decode("ascii"),
                }
            }
        )

    payload = {
        "contents": [{"role": "user", "parts": parts}],
        "generationConfig": {
            "temperature": 0.1,
            "responseMimeType": "application/json",
        },
    }
    raw_payload = json.dumps(payload).encode("utf-8")
    body: dict[str, Any] | None = None
    last_error: Exception | None = None
    for model_name in candidate_models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key={key}"
        for attempt, delay in enumerate((0, 2, 5), start=1):
            if delay:
                time.sleep(delay)
            request = urllib.request.Request(
                url,
                data=raw_payload,
                headers={"Content-Type": "application/json"},
                method="POST",
            )
            try:
                with urllib.request.urlopen(request, timeout=timeout) as response:
                    body = json.loads(response.read().decode("utf-8"))
                break
            except urllib.error.HTTPError as exc:
                detail = exc.read().decode("utf-8", errors="replace")[:400]
                last_error = VisionExtractionError(f"Gemini Vision API error ({exc.code}): {detail}")
                if exc.code in (404, 429, 500, 502, 503, 504):
                    if exc.code == 404:
                        break
                    if attempt < 3:
                        continue
                    break
                raise last_error from exc
            except Exception as exc:
                last_error = VisionExtractionError(f"Gemini Vision request failed: {exc}")
                if attempt < 3:
                    continue
                break
        if body is not None:
            break
    if body is None:
        raise last_error or VisionExtractionError("Gemini Vision request failed.")

    candidates = body.get("candidates") or []
    if not candidates:
        raise VisionExtractionError("Gemini Vision returned no candidates.")
    text_parts = [
        p.get("text", "")
        for p in candidates[0].get("content", {}).get("parts", [])
        if isinstance(p, dict) and p.get("text")
    ]
    raw_text = _strip_json_fences("\n".join(text_parts))
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise VisionExtractionError(f"Gemini Vision returned invalid JSON: {exc}") from exc
    if not isinstance(parsed, dict):
        raise VisionExtractionError("Gemini Vision response was not a JSON object.")
    return clean_khmer_vision_json(parsed)


def _classify_category(parsed: dict[str, Any]) -> str:
    raw_cat = str(parsed.get("department_or_category") or "").strip()
    for valid in _VALID_CATEGORIES:
        if raw_cat.lower() == valid.lower():
            return valid
    haystack = " ".join(
        str(parsed.get(k) or "") for k in ("department_or_category", "job_title", "job_title_km")
    ).lower()
    for category, keywords in _CATEGORY_KEYWORDS:
        if any(kw in haystack for kw in keywords):
            return category
    return "HR & Administration"


def _as_bullets(items: Any) -> str:
    if not isinstance(items, list):
        return ""
    lines = [f"• {str(item).strip()}" for item in items if str(item).strip()]
    return "\n".join(lines)


def map_vision_jd_to_listing(parsed: dict[str, Any], *, source_file: str = "") -> dict[str, Any]:
    """Map Step 3 JSON into the website's JobListing fields."""
    title_en = str(parsed.get("job_title") or "").strip()
    title_km = str(parsed.get("job_title_km") or "").strip()
    if title_en and title_km and title_km.lower() not in title_en.lower():
        title = f"{title_en} ({title_km})"
    else:
        title = title_en or title_km

    work_type = str(parsed.get("employment_type") or "").strip()
    hours = str(parsed.get("working_hours") or "").strip()
    if hours and hours.lower() not in work_type.lower():
        work_type = f"{work_type} · {hours}".strip(" ·")

    return {
        "company": str(parsed.get("company") or "").strip(),
        "title": title,
        "location": str(parsed.get("location") or "").strip(),
        "work_type": work_type,
        "salary": str(parsed.get("salary") or "").strip() or "Negotiable",
        "benefits": str(parsed.get("benefits") or "").strip(),
        "category": _classify_category(parsed),
        "responsibilities": _as_bullets(parsed.get("duties_and_responsibilities")),
        "summary": _as_bullets(parsed.get("qualifications")),
        "source_file": source_file,
    }
