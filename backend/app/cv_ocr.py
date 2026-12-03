"""Read an image-only CV with the configured vision model.

Before this module there was no text-recognition path at all: a scanned or
photographed CV reached ``_extract``, produced no selectable text, and was
rejected with "No selectable text was found" — which the volunteer saw as a
failed upload. The pages were already being rendered into ``ScannedPage``
images for the Certificates step, so the same images can be read.

The model is the app's configured chat provider (OpenAI-compatible), not a
separate OCR service: one credential, one timeout budget, one failure shape.
"""

from __future__ import annotations

import io
import json
import logging
from pathlib import PurePosixPath
from typing import cast

from PIL import Image, UnidentifiedImageError

from .ai.provider import OpenAICompatTranslator, build_translator
from .config import Settings
from .cv_file_import import MAX_CV_TEXT_CHARS, ScannedPage
from .job_pdf_vision import VisionExtractionError, pdf_bytes_to_jpg_pages

logger = logging.getLogger("khmercv.cv_ocr")

# Three pages is a CV. Six was tried and spent most of a 60-second serverless
# request on images the model did not need; the extra pages were also the
# largest ones in the payload.
MAX_OCR_PAGES = 3
MAX_EDGE_PIXELS = 1280
JPEG_QUALITY = 70
# The function has 60 s. Reading the pages is the first of two provider calls in
# a scan import (the second turns the text into CV fields), so this one gets a
# fixed 25 s rather than the 45 s the general provider default allows.
OCR_TIMEOUT_SECONDS = 25.0
# Enough for a three-page CV in Khmer plus the JSON envelope. 4000 cut the
# reply off mid-object, which is what surfaced as "ocr_malformed": the file was
# fine, the JSON just never closed.
OCR_MAX_TOKENS = 8000
# Below this the "text" is a title or a stray label, not a CV.
MIN_USEFUL_CHARS = 20

CV_OCR_SYSTEM = (
    "You read scanned CVs and return the text exactly as printed. "
    "Never invent a name, employer, date, phone number or address that is not "
    "visible in the image."
)

CV_OCR_PROMPT = """Read this CV, page by page, in the order the pages are given.
Return ONE JSON object only, no markdown fences and no commentary:
{"text": "<the full text, one line per visual line, headings kept>",
 "language": "km|en|mixed",
 "pages_read": <number>}

Rules:
- Transcribe exactly what is printed, in the language it is printed in.
- Keep Khmer text as Khmer. Do not translate anything.
- Put a blank line between pages.
- Leave out logos, borders, decorative rules and page numbers.
- If a word is unreadable, write [unreadable] instead of guessing it.
"""


def _vision_reader(settings: Settings) -> OpenAICompatTranslator | None:
    """The provider when it can read images, else ``None``.

    Duck-typed rather than ``isinstance``: the inert translator has no
    ``read_images``, and a test double should not have to subclass the real
    provider just to stand in for it.
    """
    translator = build_translator(settings)
    if not hasattr(translator, "read_images"):
        return None
    return cast(OpenAICompatTranslator, translator)


def vision_configured(settings: Settings) -> bool:
    """True when a chat provider is configured well enough to read an image."""
    return _vision_reader(settings) is not None


def _shrink(image: bytes) -> bytes | None:
    """Bound one page before it leaves the process.

    A phone photo of an A4 page is 3-6 MB; six of those is a request no provider
    accepts inside a 60-second function. 1600 px on the long edge still reads
    body text cleanly.
    """
    try:
        with Image.open(io.BytesIO(image)) as opened:
            rgb = opened.convert("RGB")
            rgb.thumbnail((MAX_EDGE_PIXELS, MAX_EDGE_PIXELS))
            out = io.BytesIO()
            rgb.save(out, format="JPEG", quality=JPEG_QUALITY, optimize=True)
            return out.getvalue()
    except (UnidentifiedImageError, OSError, ValueError):
        # JBIG2, CMYK JPEG and friends: the importer simply tries the next page.
        return None


def _render_pdf_pages(data: bytes) -> list[bytes]:
    """Render the first pages of a PDF to JPEG.

    Rendering beats re-using the embedded photos: it keeps the page as printed
    (rotation, layered content) and always produces a format Pillow can read.
    """
    try:
        return pdf_bytes_to_jpg_pages(data, dpi=200, max_pages=MAX_OCR_PAGES)
    except VisionExtractionError as error:
        logger.warning("CV OCR could not render the PDF pages: %s", error)
        return []


#: Replies that are the model refusing, not reading. They are long enough to
#: clear MIN_USEFUL_CHARS, so without this they became a junk draft.
_REFUSAL_MARKERS = (
    "i'm sorry",
    "i am sorry",
    "i can't",
    "i cannot",
    "i can not",
    "unable to read",
    "as an ai",
    "no readable text",
    "there is no text",
)


def _looks_like_refusal(text: str) -> bool:
    lowered = text[:200].lower()
    return any(marker in lowered for marker in _REFUSAL_MARKERS)


def _embedded_json_text(text: str) -> str | None:
    """The ``text`` field of a JSON object a chatty model wrapped in prose."""
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        payload = json.loads(text[start : end + 1])
    except json.JSONDecodeError:
        return None
    if not isinstance(payload, dict):
        return None
    value = payload.get("text")
    return value if isinstance(value, str) else None


def _parse_text(content: str) -> str | None:
    text = content.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
        text = text.strip()
    if text.startswith("{"):
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            # Never silent: the next report of "could not be read" needs to say
            # what the model actually answered.
            logger.warning("CV OCR reply was not valid JSON: %r", text[:300])
            return None
        if not isinstance(payload, dict):
            return None
        value = payload.get("text")
        if not isinstance(value, str):
            return None
        # The refusal check applies here too: a model that answers with the
        # envelope but no transcript ("I cannot read this image") is a failure,
        # not a CV.
        if _looks_like_refusal(value):
            logger.warning("CV OCR reply was a refusal, not a transcript: %r", value[:300])
            return None
        return value
    if not text:
        return None
    # A model that ignored the JSON instruction and returned the transcript
    # itself has still read the CV. Rejecting it turned a readable scan into
    # "ocr_malformed", which told the volunteer nothing and lost the import.
    embedded = _embedded_json_text(text)
    if embedded is not None:
        if _looks_like_refusal(embedded):
            logger.warning("CV OCR reply was a refusal, not a transcript: %r", embedded[:300])
            return None
        return embedded
    if _looks_like_refusal(text):
        logger.warning("CV OCR reply was a refusal, not a transcript: %r", text[:300])
        return None
    return text


def _pdf_page_count(data: bytes) -> int:
    """Total pages in the document, so a skipped page can at least be logged."""
    try:
        from pypdf import PdfReader

        return len(PdfReader(io.BytesIO(data), strict=False).pages)
    except Exception:
        return 0


def read_cv_text(
    filename: str | None,
    data: bytes,
    scanned: list[ScannedPage],
    *,
    settings: Settings,
) -> tuple[str, str]:
    """Return ``(text, code)``. ``code == ""`` means the CV was read.

    Codes are returned, never raised: the route decides whether a missing
    provider is a 422 (nothing can be done) or a 503 (try again later).
    """
    suffix = PurePosixPath(filename or "").suffix.lower()
    translator = _vision_reader(settings)
    if translator is None:
        # Check before rendering: an unconfigured deployment should not spend a
        # second rasterising pages it can never send anywhere.
        return "", "ocr_not_configured"
    pages: list[bytes] = _render_pdf_pages(data) if suffix == ".pdf" else []
    if suffix == ".pdf":
        total_pages = _pdf_page_count(data)
        if total_pages > MAX_OCR_PAGES:
            # The first pages are read; the rest are not. Logged because the
            # reply carries no page count, and a silently shortened CV is the
            # kind of thing only a support report finds.
            logger.warning(
                "CV OCR read the first %d of %d pages: %s",
                MAX_OCR_PAGES,
                total_pages,
                filename,
            )
    if not pages:
        pages = [page.data for page in scanned]
    prepared = [
        jpeg for jpeg in (_shrink(page) for page in pages[:MAX_OCR_PAGES]) if jpeg
    ]
    if not prepared:
        return "", "ocr_no_pages"

    content, code = translator.read_images(
        CV_OCR_SYSTEM,
        CV_OCR_PROMPT,
        prepared,
        # A CV is at most a few thousand words; a reasoning budget is wasted here.
        max_tokens=OCR_MAX_TOKENS,
        timeout=OCR_TIMEOUT_SECONDS,
    )
    if code:
        logger.warning("CV OCR provider failed: %s", code)
        return "", code

    text = _parse_text(content)
    if text is None:
        return "", "ocr_malformed"
    text = text.strip()
    if len(text) < MIN_USEFUL_CHARS:
        return "", "ocr_empty"
    if len(text) > MAX_CV_TEXT_CHARS:
        return "", "ocr_too_long"
    return text, ""
