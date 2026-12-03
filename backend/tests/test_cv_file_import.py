"""CV document uploads, temporary matching, and safe text extraction tests."""

from __future__ import annotations

import asyncio
from io import BytesIO
from typing import Any
from zipfile import ZIP_STORED, ZipFile

from docx import Document
from fastapi.testclient import TestClient
from pptx import Presentation
from pptx.util import Inches
from sqlalchemy import delete, func, select

from app.ai.provider import ProviderResult
from app.cv_file_import import (
    CV_UPLOAD_CHUNK_BYTES,
    MAX_CV_FILE_BYTES,
    MAX_CV_REQUEST_BYTES,
    CVFileRejected,
    CVUploadBodyLimitMiddleware,
    extract_cv_document,
    extract_cv_text,
)
from app.db import SessionLocal
from app.import_cv import extract_cv_document as extract_document_facts
from app.import_cv import name_from_filename
from app.models import CV, CVImportChunk, CVImportUpload

PERSON = {
    "name_km": "សុខ ដារ៉ា",
    "name_en": "Sok Dara",
    "gender": "",
    "birth_date": "",
    "phone": "012 345 678",
    "phone_is_telegram": False,
    "email": "",
    "address_km": "",
    "address_en": "",
    "position_km": "",
    "position_en": "Volunteer Coordinator",
    "recommendation": "",
    "experiences": [],
    "education": [],
    "certificates": [],
    "skills": ["Teamwork"],
    "languages": [{"name": "English", "proficiency": "Intermediate"}],
    "reference": {"name": "", "occupation": "", "phone": ""},
}


def docx_bytes(
    text: str = "Sok Dara\nVolunteer Coordinator\nPhone: 012 345 678",
) -> bytes:
    document = Document()
    document.add_paragraph(text)
    document.sections[0].header.paragraphs[0].text = "Header Contact"
    document.sections[0].footer.paragraphs[0].text = "Footer Contact"
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def padded_docx_bytes(target_size: int) -> bytes:
    stream = BytesIO(docx_bytes())
    padding_size = target_size - len(stream.getvalue()) - 160
    assert padding_size > 0
    with ZipFile(stream, "a") as archive:
        archive.writestr(
            "word/media/upload-size-test.bin",
            b"x" * padding_size,
            compress_type=ZIP_STORED,
        )
    data = stream.getvalue()
    assert target_size - 256 <= len(data) <= target_size
    return data


def pptx_bytes(text: str = "Sok Dara\nVolunteer Coordinator") -> bytes:
    presentation = Presentation()
    slide = presentation.slides.add_slide(presentation.slide_layouts[6])
    group = slide.shapes.add_group_shape()
    box = group.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
    box.text_frame.text = text
    stream = BytesIO()
    presentation.save(stream)
    return stream.getvalue()


class JsonProvider:
    name = "fake"

    def __init__(self, payload: dict[str, Any] = PERSON) -> None:
        self.payload = payload

    def translate(self, field_key: str, source: str, mode: str) -> ProviderResult:
        raise AssertionError("the importer only uses complete_json")

    def complete_json(self, _system: str, _prompt: str, **_kwargs):
        return self.payload, ""


def test_extract_text_from_docx_and_reject_unsupported_file() -> None:
    extracted = extract_cv_text("volunteer.docx", docx_bytes())
    assert "Sok Dara" in extracted
    assert "Header Contact" in extracted
    assert "Footer Contact" in extracted
    assert "Volunteer Coordinator" in extract_cv_text("volunteer.pptx", pptx_bytes())

    try:
        extract_cv_text("volunteer.txt", b"Sok Dara")
    except CVFileRejected as error:
        assert "PDF" in str(error)
    else:
        raise AssertionError("unsupported file was accepted")


def test_upload_body_limit_rejects_oversized_chunked_requests_before_parsing() -> None:
    async def downstream(_scope, _receive, _send):
        raise AssertionError("oversized body reached the multipart parser")

    async def receive():
        return {
            "type": "http.request",
            "body": b"x" * (MAX_CV_REQUEST_BYTES + 1),
            "more_body": False,
        }

    messages = []

    async def send(message):
        messages.append(message)

    scope = {
        "type": "http",
        "method": "POST",
        "path": "/api/matching/temporary-cv",
        "headers": [],
    }
    asyncio.run(CVUploadBodyLimitMiddleware(downstream)(scope, receive, send))

    assert messages[0]["status"] == 413


def test_chunked_cv_import_accepts_files_above_vercel_request_limit(
    client: TestClient, monkeypatch
) -> None:
    data = padded_docx_bytes(5 * 1024 * 1024)
    assert 4 * 1024 * 1024 < len(data) <= MAX_CV_FILE_BYTES
    monkeypatch.setattr("app.import_cv._build_translator", lambda _settings: JsonProvider())

    started = client.post(
        "/api/cvs/import-file/uploads",
        json={
            "filename": "large-volunteer.docx",
            "size_bytes": len(data),
            "permission_confirmed": True,
            "template_name": "mono",
        },
    )
    assert started.status_code == 201, started.text
    upload = started.json()
    assert upload["chunk_size"] == CV_UPLOAD_CHUNK_BYTES

    for index, offset in enumerate(range(0, len(data), upload["chunk_size"])):
        chunk = data[offset : offset + upload["chunk_size"]]
        response = client.put(
            f"/api/cvs/import-file/uploads/{upload['upload_id']}/chunks/{index}",
            content=chunk,
            headers={"Content-Type": "application/octet-stream"},
        )
        assert response.status_code == 200, response.text

    completed = client.post(
        f"/api/cvs/import-file/uploads/{upload['upload_id']}/complete"
    )
    assert completed.status_code == 201, completed.text
    body = completed.json()
    assert body["cv"]["source_file_name"] == "large-volunteer.docx"
    assert body["cv"]["template"] == "mono"
    assert client.get(f"/api/cvs/{body['cv']['id']}/source").content == data
    with SessionLocal() as session:
        # The upload row is kept for its TTL with the finished result, so a
        # retried /complete can answer from it instead of importing twice. Its
        # chunks are gone: the bytes now live on the CV.
        kept = session.scalars(select(CVImportUpload)).all()
        assert len(kept) == 1
        assert kept[0].result_json
        assert session.scalar(select(func.count()).select_from(CVImportChunk)) == 0


def test_completing_the_same_upload_twice_returns_one_cv(
    client: TestClient, monkeypatch
) -> None:
    """A timed-out browser retries /complete; that must not create a second CV."""
    monkeypatch.setattr("app.import_cv._build_translator", lambda _settings: JsonProvider())
    data = docx_bytes()
    started = client.post(
        "/api/cvs/import-file/uploads",
        json={
            "filename": "retry-me.docx",
            "size_bytes": len(data),
            "permission_confirmed": True,
            "client_token": "token-retry-once",
        },
    )
    assert started.status_code == 201, started.text
    upload_id = started.json()["upload_id"]
    assert (
        client.put(
            f"/api/cvs/import-file/uploads/{upload_id}/chunks/0",
            content=data,
            headers={"Content-Type": "application/octet-stream"},
        ).status_code
        == 200
    )

    first = client.post(
        f"/api/cvs/import-file/uploads/{upload_id}/complete?client_token=token-retry-once"
    )
    assert first.status_code == 201, first.text

    # The browser lost the response and retried the whole upload from scratch:
    # a new start with the same token reuses the row, so /complete is idempotent.
    second_start = client.post(
        "/api/cvs/import-file/uploads",
        json={
            "filename": "retry-me.docx",
            "size_bytes": len(data),
            "permission_confirmed": True,
            "client_token": "token-retry-once",
        },
    )
    assert second_start.status_code == 201, second_start.text
    assert second_start.json()["upload_id"] == upload_id

    second = client.post(
        f"/api/cvs/import-file/uploads/{upload_id}/complete?client_token=token-retry-once"
    )
    assert second.status_code == 201, second.text
    assert second.json()["cv"]["id"] == first.json()["cv"]["id"]


def test_an_abandoned_upload_does_not_lock_the_volunteer_out(client: TestClient) -> None:
    """An import cut off by the network leaves its row behind for the TTL. It used
    to hold one of the three open slots and answer 429 to everything after."""
    for index in range(3):
        started = client.post(
            "/api/cvs/import-file/uploads",
            json={
                "filename": f"abandoned-{index}.docx",
                "size_bytes": 1024,
                "permission_confirmed": True,
                "client_token": f"abandoned-{index}",
            },
        )
        assert started.status_code == 201, started.text

    # Age the first attempt, as an abandoned import would be after a few minutes.
    from datetime import datetime, timedelta, timezone

    from app.models import CVImportUpload as Upload

    with SessionLocal() as session:
        oldest = session.scalars(
            select(Upload).where(Upload.client_token == "abandoned-0")
        ).first()
        assert oldest is not None
        oldest.created_at = (
            datetime.now(timezone.utc) - timedelta(minutes=10)
        ).isoformat()
        session.commit()

    fresh = client.post(
        "/api/cvs/import-file/uploads",
        json={
            "filename": "new-attempt.docx",
            "size_bytes": 1024,
            "permission_confirmed": True,
            "client_token": "brand-new-attempt",
        },
    )
    assert fresh.status_code == 201, fresh.text

    with SessionLocal() as session:
        names = {
            upload.original_name
            for upload in session.scalars(select(CVImportUpload)).all()
        }
    # The oldest abandoned attempt was evicted, not the newcomer.
    assert "abandoned-0.docx" not in names
    assert "new-attempt.docx" in names

    # Leave no open uploads behind: they count against the per-account cap and
    # would make every later test in this shared database answer 429.
    with SessionLocal() as session:
        leftovers = list(
            session.scalars(
                select(Upload).where(Upload.client_token.like("abandoned-%"))
            ).all()
        ) + list(
            session.scalars(
                select(Upload).where(Upload.client_token == "brand-new-attempt")
            ).all()
        )
        for upload in leftovers:
            session.execute(
                delete(CVImportChunk).where(CVImportChunk.upload_id == upload.id)
            )
            session.delete(upload)
        session.commit()


def test_a_retry_while_the_import_is_running_is_refused_not_duplicated(
    client: TestClient, monkeypatch
) -> None:
    """The retry cannot tell "finished" from "still running". A live claim must
    answer 409 rather than import the same document a second time."""
    from app.models import CVImportUpload as Upload

    monkeypatch.setattr("app.import_cv._build_translator", lambda _settings: JsonProvider())
    data = docx_bytes()
    started = client.post(
        "/api/cvs/import-file/uploads",
        json={
            "filename": "running.docx",
            "size_bytes": len(data),
            "permission_confirmed": True,
            "client_token": "token-still-running",
        },
    )
    upload_id = started.json()["upload_id"]
    client.put(
        f"/api/cvs/import-file/uploads/{upload_id}/chunks/0",
        content=data,
        headers={"Content-Type": "application/octet-stream"},
    )
    done = client.post(
        f"/api/cvs/import-file/uploads/{upload_id}/complete?client_token=token-still-running"
    )
    assert done.status_code == 201, done.text

    # Pretend the first attempt is still inside the function.
    from app.util import utcnow_iso

    with SessionLocal() as session:
        upload = session.get(Upload, upload_id)
        assert upload is not None
        upload.result_json = f"claimed:{utcnow_iso()}"
        session.commit()

    retried = client.post(
        f"/api/cvs/import-file/uploads/{upload_id}/complete?client_token=token-still-running"
    )
    assert retried.status_code == 409
    assert retried.json()["error"]["code"] == "upload_in_progress"


def test_chunked_cv_import_enforces_the_file_ceiling(client: TestClient) -> None:
    accepted = client.post(
        "/api/cvs/import-file/uploads",
        json={
            "filename": "maximum.docx",
            "size_bytes": MAX_CV_FILE_BYTES,
            "permission_confirmed": True,
        },
    )
    assert accepted.status_code == 201, accepted.text
    upload_id = accepted.json()["upload_id"]
    assert client.delete(f"/api/cvs/import-file/uploads/{upload_id}").status_code == 204

    rejected = client.post(
        "/api/cvs/import-file/uploads",
        json={
            "filename": "too-large.docx",
            "size_bytes": MAX_CV_FILE_BYTES + 1,
            "permission_confirmed": True,
        },
    )
    assert rejected.status_code == 422


def test_expired_chunked_upload_is_deleted_and_cannot_be_completed(
    client: TestClient,
) -> None:
    started = client.post(
        "/api/cvs/import-file/uploads",
        json={
            "filename": "expired.docx",
            "size_bytes": 1,
            "permission_confirmed": True,
        },
    )
    assert started.status_code == 201, started.text
    upload_id = started.json()["upload_id"]
    chunk = client.put(
        f"/api/cvs/import-file/uploads/{upload_id}/chunks/0",
        content=b"x",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert chunk.status_code == 200, chunk.text

    with SessionLocal() as session:
        upload = session.get(CVImportUpload, upload_id)
        assert upload is not None
        # Legacy or manually persisted naive timestamps are interpreted as UTC.
        upload.created_at = "2000-01-01T00:00:00.000"
        session.commit()

    completed = client.post(f"/api/cvs/import-file/uploads/{upload_id}/complete")
    assert completed.status_code == 410, completed.text
    assert completed.json()["error"]["code"] == "upload_expired"
    with SessionLocal() as session:
        assert session.get(CVImportUpload, upload_id) is None
        assert session.scalar(
            select(func.count()).select_from(CVImportChunk)
        ) == 0


def test_temporary_cv_match_returns_only_qualifications_and_creates_no_cv(
    client: TestClient, monkeypatch
) -> None:
    monkeypatch.setattr(
        "app.import_cv._build_translator",
        lambda _settings: JsonProvider(),
    )
    with SessionLocal() as session:
        before = session.scalar(select(func.count()).select_from(CV))
    assert before is not None

    response = client.post(
        "/api/matching/temporary-cv",
        data={"permission_confirmed": "true"},
        files={"file": ("volunteer.docx", docx_bytes(), "application/octet-stream")},
    )

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["skills"] == ["Teamwork"]
    assert body["languages"] == [{"name": "English", "proficiency": "Intermediate"}]
    assert set(body) == {"skills", "experiences", "education", "languages"}
    assert "name_en" not in body
    assert "phone" not in body
    with SessionLocal() as session:
        after = session.scalar(select(func.count()).select_from(CV))
    assert after == before


def test_temporary_match_requires_permission_confirmation(client, monkeypatch) -> None:
    def unexpected_provider(_settings):
        raise AssertionError("the AI provider must not run without permission")

    monkeypatch.setattr("app.import_cv._build_translator", unexpected_provider)
    response = client.post(
        "/api/matching/temporary-cv",
        files={"file": ("volunteer.docx", docx_bytes(), "application/octet-stream")},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "permission_required"


def test_file_import_creates_editable_cv_draft(client, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.import_cv._build_translator",
        lambda _settings: JsonProvider(),
    )
    with SessionLocal() as session:
        before = session.scalar(select(func.count()).select_from(CV))
    assert before is not None
    upload_data = docx_bytes()

    response = client.post(
        "/api/cvs/import-file",
        data={"permission_confirmed": "true"},
        files={"file": ("volunteer.docx", upload_data, "application/octet-stream")},
    )

    assert response.status_code == 201, response.text
    body = response.json()["cv"]
    assert body["name_en"] == "Sok Dara"
    assert body["phone"] == "012 345 678"
    assert body["skills_en"] == ["Teamwork"]
    assert body["languages"] == [
        {
            "id": body["languages"][0]["id"],
            "name": "English",
            "proficiency": "Intermediate",
        }
    ]
    assert body["references"] == []
    assert body["status"] == "Draft"
    assert body["is_demo"] is False
    assert body["source_file_name"] == "volunteer.docx"
    source_response = client.get(f"/api/cvs/{body['id']}/source")
    assert source_response.status_code == 200
    assert source_response.content == upload_data
    assert source_response.headers["content-type"].startswith(
        "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    )
    assert source_response.headers["cache-control"] == "private, no-store"
    with SessionLocal() as session:
        after = session.scalar(select(func.count()).select_from(CV))
    assert after == before + 1


def test_file_import_requires_permission_confirmation(client, monkeypatch) -> None:
    def unexpected_provider(_settings):
        raise AssertionError("the AI provider must not run without permission")

    monkeypatch.setattr("app.import_cv._build_translator", unexpected_provider)
    response = client.post(
        "/api/cvs/import-file",
        files={"file": ("volunteer.docx", docx_bytes(), "application/octet-stream")},
    )
    assert response.status_code == 400
    assert response.json()["error"]["code"] == "permission_required"


def test_file_import_saves_other_extracted_facts_when_name_is_missing(
    client: TestClient, monkeypatch
) -> None:
    nameless = {
        **PERSON,
        "name_km": "",
        "name_en": "",
        "experiences": [
            {
                "title_km": "អ្នកស្ម័គ្រចិត្ត",
                "title_en": "Community Volunteer",
                "company": "Local NGO",
                "description_en": "Supported community training.",
            }
        ],
    }
    monkeypatch.setattr(
        "app.import_cv._build_translator",
        lambda _settings: JsonProvider(nameless),
    )

    response = client.post(
        "/api/cvs/import-file",
        data={"permission_confirmed": "true"},
        files={"file": ("volunteer.docx", docx_bytes(), "application/octet-stream")},
    )

    assert response.status_code == 201, response.text
    body = response.json()["cv"]
    assert body["name_en"] == ""
    assert body["experiences"][0]["title_km"] == "អ្នកស្ម័គ្រចិត្ត"
    assert body["experiences"][0]["title_en"] == "Community Volunteer"


def test_file_import_rejects_an_extraction_with_no_cv_details(
    client: TestClient, monkeypatch
) -> None:
    empty: dict[str, Any] = {
        key: [] if isinstance(value, list) else "" for key, value in PERSON.items()
    }
    empty["experiences"] = [{}]
    empty["education"] = [{}]
    empty["certificates"] = [{}]
    empty["phone_is_telegram"] = False
    empty["reference"] = {"name": "", "occupation": "", "phone": ""}
    monkeypatch.setattr(
        "app.import_cv._build_translator",
        lambda _settings: JsonProvider(empty),
    )

    response = client.post(
        "/api/cvs/import-file",
        data={"permission_confirmed": "true"},
        files={"file": ("volunteer.docx", docx_bytes(), "application/octet-stream")},
    )

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "document_unreadable"


def test_image_only_pdf_is_rejected_without_creating_a_draft() -> None:
    from pypdf import PdfWriter

    stream = BytesIO()
    writer = PdfWriter()
    writer.add_blank_page(width=100, height=100)
    writer.write(stream)

    try:
        extract_cv_text("scan.pdf", stream.getvalue())
    except CVFileRejected as error:
        assert "Scanned" in str(error)
    else:
        raise AssertionError("image-only PDF was accepted")


def test_pdf_text_extraction_stops_at_the_text_budget(monkeypatch) -> None:
    class Page:
        def extract_text(self, visitor_text):
            visitor_text("x" * 12_001, None, None, None, None)
            raise AssertionError("text guard did not stop PDF extraction")

    class Reader:
        pages = [Page()]

    monkeypatch.setattr(
        "app.cv_file_import.PdfReader",
        lambda *_args, **_kwargs: Reader(),
    )
    try:
        extract_cv_text("large-text.pdf", b"%PDF-test")
    except CVFileRejected as error:
        assert "12,000 characters" in str(error)
    else:
        raise AssertionError("oversized extracted PDF text was accepted")


# A one-page CV followed by a photographed certificate has selectable text on the
# first page and an image-only page after it. The scan must survive the import.
SCAN_PNG = b"\x89PNG\r\n\x1a\n" + b"scanned-certificate"


class _FakePage:
    def __init__(self, text: str) -> None:
        self.text = text

    def extract_text(self, visitor_text=None):
        if visitor_text is not None:
            visitor_text(self.text, None, None, None, None)
        return self.text


def _fake_pdf(monkeypatch, pages: list[_FakePage]) -> None:
    class Reader:
        pass

    Reader.pages = pages  # type: ignore[attr-defined]
    monkeypatch.setattr(
        "app.cv_file_import.PdfReader",
        lambda *_args, **_kwargs: Reader(),
    )


def test_scanned_pdf_pages_are_kept_as_certificate_images(monkeypatch) -> None:
    _fake_pdf(
        monkeypatch,
        [_FakePage("Contact\nReferences\nTHUCH BUNTHIP"), _FakePage("")],
    )
    monkeypatch.setattr(
        "app.cv_file_import._pdf_page_image",
        lambda _page: SCAN_PNG,
    )

    document = extract_cv_document("CV_THUCH BUNTHIP.pdf", b"%PDF-test")

    assert "THUCH BUNTHIP" in document.text
    assert [scan.data for scan in document.scanned_pages] == [SCAN_PNG]
    assert document.scanned_pages[0].page_number == 2
    # The temporary job-matching path must not pay for page images.
    assert extract_cv_text("CV_THUCH BUNTHIP.pdf", b"%PDF-test") == document.text


def test_file_import_attaches_scanned_certificate_pages(client, monkeypatch) -> None:
    monkeypatch.setattr(
        "app.import_cv._build_translator",
        lambda _settings: JsonProvider(),
    )
    _fake_pdf(
        monkeypatch,
        [_FakePage("Contact\nReferences\nTHUCH BUNTHIP"), _FakePage("")],
    )
    monkeypatch.setattr(
        "app.cv_file_import._pdf_page_image",
        lambda _page: SCAN_PNG,
    )

    response = client.post(
        "/api/cvs/import-file",
        data={"permission_confirmed": "true"},
        files={
            "file": ("CV_THUCH BUNTHIP.pdf", b"%PDF-test", "application/pdf"),
        },
    )

    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["scanned_certificates"] == 1
    body = payload["cv"]
    assert body["source_file_name"] == "CV_THUCH BUNTHIP.pdf"
    scans = [item for item in body["certificates"] if item["file_id"]]
    assert len(scans) == 1
    assert scans[0]["name"] == ""
    assert scans[0]["file_name"] == "scanned-page-2.png"
    download = client.get(f"/api/cvs/{body['id']}/files/{scans[0]['file_id']}")
    assert download.status_code == 200
    assert download.content == SCAN_PNG


def test_extraction_prompt_carries_the_file_name_only_as_a_hint() -> None:
    class RecordingProvider(JsonProvider):
        def __init__(self) -> None:
            super().__init__()
            self.prompts: list[str] = []

        def complete_json(self, _system: str, prompt: str, **_kwargs):
            self.prompts.append(prompt)
            return self.payload, ""

    provider = RecordingProvider()
    person, code = extract_document_facts(
        "References\nTHUCH BUNTHIP\nApply for any position",
        provider,
        "CV_THUCH BUNTHIP.pdf",
    )
    assert code == ""
    assert person is not None
    assert "CV_THUCH BUNTHIP.pdf" in provider.prompts[0]
    assert "hint" in provider.prompts[0].lower()

    anonymous = RecordingProvider()
    extract_document_facts("Some CV text", anonymous)
    assert "Uploaded file name" not in anonymous.prompts[0]


def test_name_is_recovered_from_the_file_name_only_when_the_text_has_it() -> None:
    # The real failing PDF: the name extracts after the "References" heading.
    page_one = (
        "Contact\n097 544 3792\n18-May-2001\nKandal Province\n"
        "Languages\nKhmer Native\nReferences\nTHUCH BUNTHIP\n"
        "Apply for any position\nWork experience\n2026 | Gate Motor Technician"
    )

    assert name_from_filename("CV_THUCH BUNTHIP.pdf", page_one) == "THUCH BUNTHIP"
    assert name_from_filename("Sok_Dara_CV.docx", "Sok Dara\nVolunteer") == "Sok Dara"
    # Generic file names must never become a name.
    assert name_from_filename("Resume final.pdf", page_one) == ""
    assert name_from_filename("My CV 2024.pdf", page_one) == ""
    # A place from the file name is not a person, even when the text repeats it.
    assert name_from_filename("Kandal Province.pdf", page_one) == ""
    # A name in the file name but not in the text is not evidence.
    assert name_from_filename("CV_Sok_Dara.pdf", page_one) == ""

    nameless = {**PERSON, "name_km": "", "name_en": ""}
    provider = JsonProvider(nameless)
    person, code = extract_document_facts(page_one, provider, "CV_THUCH BUNTHIP.pdf")
    assert code == ""
    assert person is not None
    assert person.name_en == "THUCH BUNTHIP"


def test_pdf_extraction_repairs_khmer_cluster_spacing(monkeypatch) -> None:
    _fake_pdf(
        monkeypatch,
        [_FakePage("ឈ្ ម ោះ  បុគ្គលិក\nនាយកដ្ឋ ា ន និង រកុមហ ុន")],
    )

    text = extract_cv_text("khmer.pdf", b"%PDF-test")

    assert "ឈ្មោះ" in text
    assert "នាយកដ្ឋាន" in text
    assert "រកុមហុន" in text


def test_clean_khmer_page_keeps_its_phrase_spaces(monkeypatch) -> None:
    """Only a lone final consonant is joined; real phrase spaces survive."""
    _fake_pdf(
        monkeypatch,
        [
            _FakePage(
                "សុភា ដារា\nទៅ ធ្វើការ\nភាសា អង់គ្លេស\nគ្រូ បង្រៀន\nនាយកដ្ឋាន និង ក្រុមហ៊ុន"
            )
        ],
    )

    text = extract_cv_text("khmer.pdf", b"%PDF-test")

    assert "សុភា ដារា" in text
    assert "ទៅ ធ្វើការ" in text
    assert "ភាសា អង់គ្លេស" in text
    assert "គ្រូ បង្រៀន" in text
    assert "នាយកដ្ឋាន និង ក្រុមហ៊ុន" in text


def test_a_detached_final_consonant_is_repaired_on_its_own(monkeypatch) -> None:
    """The vowel-split repair must not depend on another defect being present."""
    _fake_pdf(
        monkeypatch,
        [_FakePage("នាយកដ្ឋា ន និង ក្រុមហ៊ុន\nនាយកដ្ឋា ន។\nនាយកដ្ឋា ន, ភ្នំពេញ")],
    )

    text = extract_cv_text("khmer.pdf", b"%PDF-test")

    assert "នាយកដ្ឋាន និង ក្រុមហ៊ុន" in text
    # Khmer prose ends in ។, so the line-end case must cover Khmer punctuation too.
    assert "នាយកដ្ឋាន។" in text
    assert "នាយកដ្ឋាន, ភ្នំពេញ" in text



def test_a_scanned_pdf_imports_through_the_vision_reader(
    client: TestClient, monkeypatch
) -> None:
    """The whole point of the OCR path: a photographed CV becomes a draft.

    The file is a real PDF whose only content is an image, so pypdf finds no text
    at all — the exact shape that used to end as an unhandled 500.
    """
    import json

    import pymupdf

    pixmap = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 320, 320))
    pixmap.clear_with(230)
    document = pymupdf.open()
    page = document.new_page(width=595, height=842)
    page.insert_image(pymupdf.Rect(20, 20, 575, 820), stream=pixmap.tobytes("jpeg"))
    data = document.tobytes()
    document.close()

    class VisionReader:
        name = "fake-vision"

        def read_images(self, _system, _user, images, **_kwargs):
            assert images and images[0].startswith(b"\xff\xd8")
            return (
                json.dumps(
                    {
                        "text": (
                            "SOK DARA\nWelder\n012 345 678\nPhnom Penh\n"
                            "WELDING EXPERIENCE\nR&S Steel, 2019-2024"
                        ),
                        "language": "en",
                    }
                ),
                "",
            )

    monkeypatch.setattr("app.cv_ocr.build_translator", lambda _settings: VisionReader())
    monkeypatch.setattr(
        "app.import_cv._build_translator", lambda _settings: JsonProvider(PERSON)
    )

    response = client.post(
        "/api/cvs/import-file",
        data={"permission_confirmed": "true"},
        files={"file": ("scan.pdf", data, "application/pdf")},
    )

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["ocr_used"] is True
