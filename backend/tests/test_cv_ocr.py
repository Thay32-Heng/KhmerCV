"""A scanned CV must either import or explain itself in plain words.

Before this, an image-only CV reached the extractor, produced no text, and the
exception escaped ``/import-file/uploads/<id>/complete`` as an unhandled 500.
The browser reported "the server could not be reached" and the assembled upload
was deleted, so a retry could not work either.
"""

from __future__ import annotations

import io
import json
from typing import Any

from fastapi.testclient import TestClient
from PIL import Image

from app.cv_file_import import ScannedPage, extract_cv_document, extract_cv_text
from app.cv_ocr import _shrink, read_cv_text


def jpeg_bytes(width: int = 64, height: int = 64) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (width, height), (245, 245, 240)).save(out, format="JPEG")
    return out.getvalue()


class _FakeTranslator:
    """Stands in for a configured provider: records what it was sent."""

    def __init__(self, answer: str, code: str = "") -> None:
        self.answer = answer
        self.code = code
        self.calls: list[Any] = []

    def read_images(self, system, user, images, **_kwargs):
        self.calls.append(images)
        return self.answer, self.code


def test_scan_without_a_provider_says_so_instead_of_crashing(monkeypatch) -> None:
    # conftest sets KHMERCV_AI_PROVIDER=none for the whole suite.
    text, code = read_cv_text(
        "scan.pdf",
        b"not really a pdf",
        [ScannedPage(1, jpeg_bytes())],
        settings=__import__("app.config", fromlist=["settings"]).settings,
    )

    assert text == ""
    assert code == "ocr_not_configured"


def test_provider_text_is_used_and_bounded_to_the_page_cap(monkeypatch) -> None:
    from app import cv_ocr
    from app.config import settings

    answer = json.dumps(
        {
            "text": "SOK DARA\nWelder\n012 345 678\nPhnom Penh",
            "language": "en",
            "pages_read": 1,
        }
    )
    fake = _FakeTranslator(answer)
    monkeypatch.setattr(cv_ocr, "build_translator", lambda _settings: fake)

    pages = [ScannedPage(number, jpeg_bytes()) for number in range(1, 9)]
    text, code = read_cv_text("scan.pdf", b"not really a pdf", pages, settings=settings)

    assert code == ""
    assert "SOK DARA" in text
    assert len(fake.calls) == 1
    assert len(fake.calls[0]) == cv_ocr.MAX_OCR_PAGES


def test_an_empty_ocr_answer_is_a_failure_not_a_blank_cv(monkeypatch) -> None:
    from app import cv_ocr
    from app.config import settings

    fake = _FakeTranslator(json.dumps({"text": "CV", "language": "en"}))
    monkeypatch.setattr(cv_ocr, "build_translator", lambda _settings: fake)

    text, code = read_cv_text(
        "scan.pdf", b"not really a pdf", [ScannedPage(1, jpeg_bytes())], settings=settings
    )

    assert text == ""
    assert code == "ocr_empty"


def test_a_plain_text_answer_is_a_read_not_a_malformed_reply(monkeypatch) -> None:
    """The model occasionally ignores the JSON envelope and returns the
    transcript. That is a successful read — treating it as ``ocr_malformed``
    lost a CV the app had already read, and told the volunteer nothing."""
    from app import cv_ocr
    from app.config import settings

    fake = _FakeTranslator(
        "MEAS SOKHA\nSite Engineer\n012 998 877\nPhnom Penh, Cambodia"
    )
    monkeypatch.setattr(cv_ocr, "build_translator", lambda _settings: fake)

    text, code = read_cv_text(
        "scan.pdf", b"not really a pdf", [ScannedPage(1, jpeg_bytes())], settings=settings
    )

    assert code == ""
    assert "MEAS SOKHA" in text


def test_a_truncated_json_answer_is_logged_and_reported(monkeypatch, caplog) -> None:
    from app import cv_ocr
    from app.config import settings

    fake = _FakeTranslator('{"text": "SOK DARA\\nWelder", "language": "en"')
    monkeypatch.setattr(cv_ocr, "build_translator", lambda _settings: fake)

    with caplog.at_level("WARNING", logger="khmercv.cv_ocr"):
        text, code = read_cv_text(
            "scan.pdf", b"not really a pdf", [ScannedPage(1, jpeg_bytes())], settings=settings
        )

    assert code == "ocr_malformed"
    assert text == ""
    assert "not valid JSON" in caplog.text


def test_a_chatty_json_answer_is_unwrapped_not_taken_literally(monkeypatch) -> None:
    """Some models prefix the envelope with a sentence. The transcript is in
    there, and returning the whole string would feed JSON to the field reader."""
    from app import cv_ocr
    from app.config import settings

    fake = _FakeTranslator(
        'Here is the OCR result: {"text": "SOK DARA\\nWelder\\nPhnom Penh", "language": "en"}'
    )
    monkeypatch.setattr(cv_ocr, "build_translator", lambda _settings: fake)

    text, code = read_cv_text(
        "scan.pdf", b"not really a pdf", [ScannedPage(1, jpeg_bytes())], settings=settings
    )

    assert code == ""
    assert text == "SOK DARA\nWelder\nPhnom Penh"


def test_a_refusal_is_not_a_transcript(monkeypatch) -> None:
    """A refusal is longer than the useful-text minimum, so without an explicit
    check it produced a junk draft instead of the clean failure it really is."""
    from app import cv_ocr
    from app.config import settings

    fake = _FakeTranslator(
        "I'm sorry, but I cannot read this image. Please upload a clearer scan."
    )
    monkeypatch.setattr(cv_ocr, "build_translator", lambda _settings: fake)

    text, code = read_cv_text(
        "scan.pdf", b"not really a pdf", [ScannedPage(1, jpeg_bytes())], settings=settings
    )

    assert code == "ocr_malformed"
    assert text == ""


def test_page_images_are_shrunk_to_a_sendable_size() -> None:
    huge = io.BytesIO()
    Image.new("RGB", (2600, 3400), (250, 250, 250)).save(huge, format="PNG")

    shrunk = _shrink(huge.getvalue())

    assert shrunk is not None
    assert shrunk.startswith(b"\xff\xd8")  # JPEG
    with Image.open(io.BytesIO(shrunk)) as opened:
        assert max(opened.size) <= 1280
    assert len(shrunk) < 300_000


def test_a_scan_keeps_its_page_images_for_the_import(monkeypatch) -> None:
    """The extractor no longer throws the pages away; the route reads them."""

    class Page:
        images = [type("Embedded", (), {"data": jpeg_bytes()})()]

        def extract_text(self, visitor_text) -> str:
            return ""

    class Reader:
        pages = [Page()]

    monkeypatch.setattr("app.cv_file_import.PdfReader", lambda *_a, **_k: Reader())

    document = extract_cv_document("scan.pdf", b"%PDF-test")

    assert document.text == ""
    assert len(document.scanned_pages) == 1
    # The text-only path (job matching) still refuses: it has no vision step.
    try:
        extract_cv_text("scan.pdf", b"%PDF-test")
    except Exception as error:  # noqa: BLE001 - asserting the rejection shape
        assert "Scanned" in str(error)
    else:
        raise AssertionError("a scan must not become job-matching text")


def test_a_khmer_text_layer_is_kept(monkeypatch) -> None:
    """A Khmer font is not a reason to throw away readable text."""

    class Page:
        images: list[Any] = []

        def extract_text(self, visitor_text) -> str:
            return "សុខ ដារា\nជាងដែក\n012 345 678"

    class Reader:
        pages = [Page()]

    monkeypatch.setattr("app.cv_file_import.PdfReader", lambda *_a, **_k: Reader())

    document = extract_cv_document("cv.pdf", b"%PDF-test")

    assert "សុខ ដារា" in document.text


def test_uploading_a_scan_answers_422_with_a_readable_reason(client: TestClient) -> None:
    from pypdf import PdfWriter

    stream = io.BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=200, height=200)
    writer.write(stream)

    response = client.post(
        "/api/cvs/import-file",
        data={"permission_confirmed": "true"},
        files={"file": ("scan.pdf", stream.getvalue(), "application/pdf")},
    )

    assert response.status_code == 422, response.text
    error = response.json()["error"]
    assert error["code"] == "ocr_not_configured"
    assert "scan" in error["message"].lower()
