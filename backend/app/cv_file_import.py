"""Safe text extraction for CV document uploads."""

from __future__ import annotations

from dataclasses import dataclass, field
from io import BytesIO
from pathlib import PurePosixPath
import re
import unicodedata
from zipfile import BadZipFile, ZipFile

from docx import Document
from fastapi import UploadFile
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pypdf import PdfReader
from starlette.responses import JSONResponse

from .job_pdf_vision import VisionExtractionError, pdf_bytes_to_jpg_pages
from .khmer_detector import detect_garbled_khmer

# Vercel Functions cap each request body at 4.5 MiB. Large browser uploads use
# 2 MiB raw chunks; the direct multipart endpoints retain a 4 MiB file limit.
# 50 MB is a safety ceiling, not a product rule: it exists because uploaded
# bytes are stored inside Postgres, and one runaway upload must not exhaust the
# deployment's database. No real CV comes close.
MAX_CV_FILE_BYTES = 50 * 1024 * 1024
MAX_CV_FILE_MB = MAX_CV_FILE_BYTES // (1024 * 1024)
MAX_CV_DIRECT_FILE_BYTES = 4 * 1024 * 1024
CV_UPLOAD_CHUNK_BYTES = 2 * 1024 * 1024
MAX_CV_REQUEST_BYTES = MAX_CV_DIRECT_FILE_BYTES + 128 * 1024
MAX_CV_CHUNK_REQUEST_BYTES = CV_UPLOAD_CHUNK_BYTES + 32 * 1024
CV_UPLOAD_TTL_SECONDS = 30 * 60
MAX_OPEN_CV_UPLOADS_PER_ACCOUNT = 3
MAX_CV_TEXT_CHARS = 12_000
SUPPORTED_SUFFIXES = {".pdf", ".docx", ".pptx"}


class CVFileRejected(ValueError):
    """An uploaded file is unsupported, oversized, or has no readable text."""


class CVUploadBodyLimitMiddleware:
    """Bound the multipart request before FastAPI parses/spools its file body."""

    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        method = scope["method"]
        is_direct_upload = method == "POST" and path in {
            "/api/matching/temporary-cv",
            "/api/cvs/import-file",
        }
        is_upload_chunk = (
            method == "PUT"
            and path.startswith("/api/cvs/import-file/uploads/")
            and "/chunks/" in path
        )
        if not is_direct_upload and not is_upload_chunk:
            await self.app(scope, receive, send)
            return
        max_request_bytes = (
            MAX_CV_CHUNK_REQUEST_BYTES if is_upload_chunk else MAX_CV_REQUEST_BYTES
        )

        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        declared_length = headers.get(b"content-length", b"")
        if declared_length.isdigit() and int(declared_length) > max_request_bytes:
            await self._too_large(scope, receive, send, is_upload_chunk)
            return

        messages = []
        total = 0
        while True:
            message = await receive()
            messages.append(message)
            if message["type"] == "http.request":
                total += len(message.get("body", b""))
                if total > max_request_bytes:
                    await self._too_large(scope, receive, send, is_upload_chunk)
                    return
                if not message.get("more_body", False):
                    break
            elif message["type"] == "http.disconnect":
                break

        cursor = 0

        async def replay_receive():
            nonlocal cursor
            if cursor < len(messages):
                message = messages[cursor]
                cursor += 1
                return message
            return await receive()

        await self.app(scope, replay_receive, send)

    @staticmethod
    async def _too_large(scope, receive, send, is_upload_chunk: bool = False) -> None:
        message = (
            "CV upload chunks must be 2 MB or smaller."
            if is_upload_chunk
            else "CV files uploaded directly must be 4 MB or smaller."
        )
        response = JSONResponse(
            status_code=413,
            content={
                "error": {
                    "code": "cv_file_too_large",
                    "message": message,
                    "details": None,
                }
            },
        )
        await response(scope, receive, send)


def _pptx_shape_text(shapes) -> list[str]:
    """Read text recursively; PowerPoint commonly groups a CV's text boxes."""
    parts = []
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            nested_shapes = getattr(shape, "shapes", None)
            if nested_shapes is not None:
                parts.extend(_pptx_shape_text(nested_shapes))
            continue
        if shape.has_text_frame:
            text_frame = getattr(shape, "text_frame", None)
            if text_frame is not None:
                parts.append(text_frame.text)
        if shape.has_table:
            table = getattr(shape, "table", None)
            if table is not None:
                parts.extend(
                    " | ".join(cell.text for cell in row.cells) for row in table.rows
                )
    return parts


def _validate_office_archive(data: bytes, required_member: str) -> None:
    """Reject malformed OOXML files and archives with excessive expanded size."""
    try:
        with ZipFile(BytesIO(data)) as archive:
            members = archive.infolist()
            if (
                len(members) > 2_000
                or sum(member.file_size for member in members) > 50 * 1024 * 1024
            ):
                raise CVFileRejected(
                    "This Office document expands beyond the allowed size."
                )
            if required_member not in archive.namelist():
                raise CVFileRejected(
                    "The selected file is not a valid Office document."
                )
    except BadZipFile as error:
        raise CVFileRejected(
            "The selected file is not a valid Office document."
        ) from error


@dataclass
class ScannedPage:
    """One image-only page, with the 1-based page number it came from."""

    page_number: int
    data: bytes


@dataclass
class ExtractedDocument:
    """Selectable text, plus the scan images of pages that have no text layer.

    A CV PDF often appends photographed certificates as image-only pages. Those
    pages carry no selectable text, so the model can never see them; keeping the
    page images lets the import attach the scans to the Certificates step.
    """

    text: str
    scanned_pages: list[ScannedPage] = field(default_factory=list)


def _pdf_page_image(page) -> bytes | None:
    """Return the largest embedded image on a page (a scan is one big image)."""
    try:
        images = list(page.images)
    except Exception:  # noqa: BLE001 - an unreadable scan is simply skipped
        return None
    best: bytes | None = None
    for image in images:
        raw = getattr(image, "data", b"") or b""
        if best is None or len(raw) > len(best):
            best = raw
    return best


_KHMER_SPACE_BEFORE_MARK = re.compile(r"[ \t]+([\u17b6-\u17d3\u17dd])")
_KHMER_SPACE_AFTER_COENG = re.compile(r"\u17d2[ \t]+([\u1780-\u17a2])")
# A broken text layer also detaches a syllable-final consonant ("ដ្ឋា ន"). Only a
# lone consonant — followed by whitespace, Khmer punctuation, the end of a line or
# of the text — is joined, because that one closes the previous syllable. A
# consonant that starts a new syllable carries its own vowel or coeng, so real
# phrase spaces survive: "សុភា ដារា", "ទៅ ធ្វើការ", "ភាសា អង់គ្លេស".
# Known limit: a one-letter label ("ថ្នាក់ ក", "ពិន្ទុ ក") is the same shape and
# would be joined. Nothing in the JD corpus does this, and the alternative —
# keeping every detached final consonant — loses the word instead.
_KHMER_TERMINATOR = r"[ \t\r\n\u17d4\u17d5.,;:)\]\"'…]"
_KHMER_SPACE_BEFORE_FINAL = re.compile(
    r"([\u17b6-\u17d3\u17dd])[ \t]+(?=[\u1780-\u17a2](?:" + _KHMER_TERMINATOR + r"|$))"
)


def _normalize_khmer_pdf_text(text: str) -> str:
    """Repair spurious spaces inside Khmer clusters from PDF text extraction."""
    normalized = unicodedata.normalize("NFC", text)
    normalized = _KHMER_SPACE_BEFORE_MARK.sub(r"\1", normalized)
    normalized = _KHMER_SPACE_AFTER_COENG.sub("\u17d2\\1", normalized)
    return _KHMER_SPACE_BEFORE_FINAL.sub(r"\1", normalized)


def _extract(
    filename: str | None, data: bytes, *, keep_scanned: bool
) -> ExtractedDocument:
    suffix = PurePosixPath(filename or "").suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise CVFileRejected("Upload a PDF, Word (.docx), or PowerPoint (.pptx) CV.")
    if not data:
        raise CVFileRejected("The selected file is empty.")
    if len(data) > MAX_CV_FILE_BYTES:
        raise CVFileRejected(f"CV files must be {MAX_CV_FILE_MB} MB or smaller.")

    scanned: list[ScannedPage] = []
    try:
        if suffix == ".pdf":
            if not data.startswith(b"%PDF-"):
                raise CVFileRejected("The selected file is not a valid PDF.")
            reader = PdfReader(BytesIO(data), strict=False)
            if len(reader.pages) > 20:
                raise CVFileRejected("CV files must have 20 pages or fewer.")
            # A Khmer font is only a hint that the text layer may be unreliable.
            # The layer is still read: discarding it outright made every Khmer
            # CV unimportable, including ones with a perfect text layer. A layer
            # that really is broken is caught by detect_garbled_khmer below and
            # handed to the vision reader instead.
            extracted_chars = 0
            parts: list[str] = []
            for number, page in enumerate(reader.pages, start=1):

                def guard_text(text_chunk: str, *_args) -> None:
                    nonlocal extracted_chars
                    extracted_chars += len(text_chunk)
                    if extracted_chars > MAX_CV_TEXT_CHARS:
                        raise CVFileRejected(
                            "This CV contains more than 12,000 characters. "
                            "Shorten it before importing."
                        )

                page_text = page.extract_text(visitor_text=guard_text) or ""
                normalized = _normalize_khmer_pdf_text(page_text)
                if detect_garbled_khmer(normalized):
                    parts = []
                    break
                parts.append(normalized)
                if keep_scanned and not page_text.strip():
                    image = _pdf_page_image(page)
                    if image is not None:
                        scanned.append(ScannedPage(number, image))
            text = "\n".join(parts)
            if keep_scanned and not text.strip() and not scanned:
                # No text layer and no embedded photo either (a vector-only
                # scan). Render the pages so the vision reader still has
                # something to read instead of dead-ending on "no text".
                try:
                    for number, jpg_bytes in enumerate(
                        pdf_bytes_to_jpg_pages(data, dpi=200, max_pages=20), start=1
                    ):
                        scanned.append(ScannedPage(number, jpg_bytes))
                except VisionExtractionError:
                    pass
        elif suffix == ".docx":
            _validate_office_archive(data, "word/document.xml")
            document = Document(BytesIO(data))
            parts = [paragraph.text for paragraph in document.paragraphs]
            for table in document.tables:
                parts.extend(
                    " | ".join(cell.text for cell in row.cells) for row in table.rows
                )
            for section in document.sections:
                for region in (section.header, section.footer):
                    parts.extend(paragraph.text for paragraph in region.paragraphs)
                    for table in region.tables:
                        parts.extend(
                            " | ".join(cell.text for cell in row.cells)
                            for row in table.rows
                        )
            text = "\n".join(parts)
        else:
            _validate_office_archive(data, "ppt/presentation.xml")
            presentation = Presentation(BytesIO(data))
            if len(presentation.slides) > 30:
                raise CVFileRejected("CV files must have 30 slides or fewer.")
            parts = [
                text
                for slide in presentation.slides
                for text in _pptx_shape_text(slide.shapes)
            ]
            text = "\n".join(parts)
    except CVFileRejected:
        raise
    except Exception as error:
        raise CVFileRejected(
            "This file could not be read. Check that it is a valid, "
            "unprotected document."
        ) from error

    cleaned = "\n".join(line.strip() for line in text.splitlines() if line.strip())
    if not cleaned and not (keep_scanned and scanned):
        # ``extract_cv_document`` keeps the page images so the import can read a
        # scan with the vision model; here there is nothing to read at all.
        raise CVFileRejected(
            "No selectable text was found in this document. Scanned or "
            "image-only files need text recognition, which this step does not use."
        )
    if len(cleaned) > MAX_CV_TEXT_CHARS:
        raise CVFileRejected(
            "This CV contains more than 12,000 characters. Shorten it before importing."
        )
    return ExtractedDocument(text=cleaned, scanned_pages=scanned)


def extract_cv_text(filename: str | None, data: bytes) -> str:
    """Selectable text only — used where the upload is not stored (job matching)."""
    return _extract(filename, data, keep_scanned=False).text


def extract_cv_document(filename: str | None, data: bytes) -> ExtractedDocument:
    """Selectable text plus scanned page images — used by the CV import."""
    return _extract(filename, data, keep_scanned=True)


async def read_cv_upload(
    upload: UploadFile, max_bytes: int = MAX_CV_DIRECT_FILE_BYTES
) -> tuple[str, bytes]:
    """Read a bounded upload; parsing happens separately in a worker thread."""
    filename = upload.filename or ""
    data = await upload.read(max_bytes + 1)
    if len(data) > max_bytes:
        limit_mb = max_bytes // (1024 * 1024)
        raise CVFileRejected(f"CV files uploaded directly must be {limit_mb} MB or smaller.")
    return filename, data
