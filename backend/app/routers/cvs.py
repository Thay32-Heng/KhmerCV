"""CV draft, completion, archive, print and duplicate routes."""

from __future__ import annotations

import base64
import logging
from datetime import datetime, timedelta, timezone
from pathlib import PurePosixPath
from typing import cast
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, Query, Request, Response, UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool

from ..auth import current_principal
from ..config import ALLOWED_IMAGE_TYPES, UPLOAD_LIMITS, settings
from ..cv_file_import import (
    CVFileRejected,
    CV_UPLOAD_CHUNK_BYTES,
    CV_UPLOAD_TTL_SECONDS,
    MAX_OPEN_CV_UPLOADS_PER_ACCOUNT,
    MAX_CV_DIRECT_FILE_BYTES,
    MAX_CV_FILE_BYTES,
    MAX_CV_FILE_MB,
    SUPPORTED_SUFFIXES,
    ExtractedDocument,
    read_cv_upload,
)
from ..cv_file_import import extract_cv_document as extract_cv_file_document
from ..cv_ocr import read_cv_text

logger = logging.getLogger("khmercv.cvs")
from ..db import get_session
from ..errors import ApiError
from ..import_cv import (
    ImportRequest,
    build_update,
    extract_cv_document,
    extract_person,
    message_for,
)
from ..models import (
    CV,
    CVImportChunk,
    CVImportUpload,
    FileAsset,
    ReferenceRow,
    Skill,
    TranslationReview,
)
from ..models import (
    Certificate as CertificateRow,
)
from ..models import (
    Education as EducationRow,
)
from ..models import (
    Experience as ExperienceRow,
)
from ..models import (
    Language as LanguageRow,
)
from ..pptx_view import build_cv_pptx, pptx_filename
from ..print_view import render_cv_html
from ..schemas import (
    BulkIds,
    BulkResult,
    CVCreate,
    CVOut,
    CVUpdate,
    CVImportUploadCreated,
    CVImportUploadStart,
    ImportResult,
    SaveDraftResult,
    Template,
)
from ..service import (
    apply_update,
    certificate_assets,
    content_signature,
    finalize_asset_deletes,
)
from ..storage import (
    UploadRejected,
    discard_asset,
    keeps_bytes,
    read_asset_bytes,
    safe_download_name,
    sniff_mime,
    store_asset,
)
from ..util import new_id, utcnow_iso
from ..validation import get_completion_issues
from .common import CV_LOAD_OPTIONS, check_version, cv_out, get_cv_or_404

router = APIRouter(prefix="/api/cvs", tags=["cvs"])


@router.get("", response_model=list[CVOut])
def list_cvs(
    include_archived: bool = False,
    session: Session = Depends(get_session),
) -> list[CVOut]:
    statement = select(CV).options(*CV_LOAD_OPTIONS).order_by(CV.updated_at.desc())
    if not include_archived:
        statement = statement.where(CV.archived_at.is_(None))
    # A released CV belongs to a deleted account: administrators keep it as a
    # record, everyone else must not see a row that 404s the moment they open it.
    principal = current_principal() if settings.auth_enabled else None
    if principal is not None and not principal.is_admin:
        statement = statement.where(CV.released_at.is_(None))
    return [cv_out(cv) for cv in session.scalars(statement)]


@router.post("", response_model=CVOut, status_code=201)
def create_cv(
    payload: CVCreate,
    session: Session = Depends(get_session),
) -> CVOut:
    now = utcnow_iso()
    principal = current_principal() if settings.auth_enabled else None
    cv = CV(
        id=new_id(),
        owner_id=principal.id if principal else None,
        status="Draft",
        template=payload.template,
        is_demo=payload.is_demo,
        wizard_step=0,
        version=1,
        created_at=now,
        updated_at=now,
    )
    session.add(cv)
    session.commit()
    session.refresh(cv)
    return cv_out(cv)


@router.post("/import", response_model=ImportResult, status_code=201)
def import_cv_draft(
    payload: ImportRequest,
    session: Session = Depends(get_session),
) -> ImportResult:
    """Create a draft CV from one pasted spreadsheet row.

    The provider reads the row; every field it produces stays "needs review", so
    nothing reaches a printed CV until the volunteer confirms it.
    """
    person, code = extract_person(payload.row)
    if person is None:
        status = 422
        provider_code = code.split("-", 1)[0].split(":", 1)[0]
        if provider_code.startswith("provider_http_4"):
            try:
                status = int(provider_code.split("_")[2])
            except (IndexError, ValueError):
                status = 502
        elif provider_code.startswith("provider_http_5"):
            status = 503
        elif provider_code in {"provider_timeout", "provider_unreachable"}:
            status = 503
        elif provider_code in {"auth_error", "provider_key_required"}:
            status = 401
        raise ApiError(status, provider_code or "import_failed", message_for(code))

    now = utcnow_iso()
    principal = current_principal() if settings.auth_enabled else None
    template: Template = cast(
        Template,
        payload.template
        if payload.template
        in {
            "modern",
            "classic",
            "purple",
            "slate",
            "navy",
            "reference",
            "sheet",
            "ribbon",
            "muth",
            "mono",
            "charcoal",
        }
        else "modern",
    )
    cv = CV(
        id=new_id(),
        owner_id=principal.id if principal else None,
        status="Draft",
        template=template,
        is_demo=False,
        wizard_step=0,
        version=1,
        created_at=now,
        updated_at=now,
    )
    # One transaction: a failure anywhere leaves no empty draft behind.
    session.add(cv)
    session.flush()

    default_reference = (
        payload.default_reference.model_dump() if payload.default_reference else None
    )
    apply_update(cv, build_update(person, default_reference, template), now)
    cv.detail_level = payload.detail
    session.commit()
    session.refresh(cv)
    return ImportResult(cv=cv_out(cv), dropped_jobs=person.truncated_jobs)


def _upload_owner_id() -> str | None:
    principal = current_principal() if settings.auth_enabled else None
    if settings.auth_enabled and principal is None:
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    return principal.id if principal else None


def _get_owned_import_upload(
    session: Session, upload_id: str, owner_id: str | None
) -> CVImportUpload:
    upload = session.get(CVImportUpload, upload_id)
    if upload is None or upload.owner_id != owner_id:
        raise ApiError(404, "upload_not_found", "That CV upload is no longer available.")
    try:
        created_at = datetime.fromisoformat(upload.created_at.replace("Z", "+00:00"))
        if created_at.tzinfo is None:
            created_at = created_at.replace(tzinfo=timezone.utc)
        expired = created_at < datetime.now(timezone.utc) - timedelta(
            seconds=CV_UPLOAD_TTL_SECONDS
        )
    except ValueError:
        # Invalid persisted timestamps must fail closed rather than keep chunks
        # indefinitely or allow a stale session to be imported.
        expired = True
    if expired:
        _delete_import_upload(session, upload)
        raise ApiError(410, "upload_expired", "That CV upload expired. Start again.")
    return upload


def _delete_import_upload(session: Session, upload: CVImportUpload) -> None:
    session.execute(
        delete(CVImportChunk).where(CVImportChunk.upload_id == upload.id)
    )
    session.delete(upload)
    session.commit()


#: Stored in ``cv_import_uploads.result_json`` while the import is running.
#: It is replaced by the real result JSON on success.
_CLAIM_PREFIX = "claimed:"
#: A claim older than this belongs to a function the platform killed, not to a
#: running import, so a retry is allowed through instead of being refused for
#: the whole upload TTL.
_CLAIM_TTL_SECONDS = 120


def _claim_is_live(value: str) -> bool:
    if not value.startswith(_CLAIM_PREFIX):
        return False
    try:
        claimed = datetime.fromisoformat(
            value[len(_CLAIM_PREFIX) :].replace("Z", "+00:00")
        )
    except ValueError:
        return False
    if claimed.tzinfo is None:
        claimed = claimed.replace(tzinfo=timezone.utc)
    return datetime.now(timezone.utc) - claimed < timedelta(seconds=_CLAIM_TTL_SECONDS)


def _purge_expired_import_uploads(session: Session) -> None:
    cutoff = (
        datetime.now(timezone.utc) - timedelta(seconds=CV_UPLOAD_TTL_SECONDS)
    ).isoformat()
    expired = session.scalars(
        select(CVImportUpload).where(CVImportUpload.created_at < cutoff).limit(100)
    ).all()
    if not expired:
        return
    ids = [upload.id for upload in expired]
    session.execute(delete(CVImportChunk).where(CVImportChunk.upload_id.in_(ids)))
    for upload in expired:
        session.delete(upload)
    session.commit()


@router.post(
    "/import-file/uploads",
    response_model=CVImportUploadCreated,
    status_code=201,
)
def start_cv_import_upload(
    payload: CVImportUploadStart,
    session: Session = Depends(get_session),
) -> CVImportUploadCreated:
    """Create a short-lived upload session before sending bounded file chunks."""
    if not payload.permission_confirmed:
        raise ApiError(
            400,
            "permission_required",
            "Confirm that you have permission to upload and process this CV.",
        )
    suffix = PurePosixPath(payload.filename).suffix.lower()
    if suffix not in SUPPORTED_SUFFIXES:
        raise ApiError(
            422, "invalid_cv_file", "Upload a PDF, Word (.docx), or PowerPoint (.pptx) CV."
        )

    owner_id = _upload_owner_id()
    _purge_expired_import_uploads(session)
    cutoff = (
        datetime.now(timezone.utc) - timedelta(seconds=CV_UPLOAD_TTL_SECONDS)
    ).isoformat()
    owner_filter = (
        CVImportUpload.owner_id.is_(None)
        if owner_id is None
        else CVImportUpload.owner_id == owner_id
    )

    token = payload.client_token.strip()
    if token:
        # A retry of the same file reuses one upload row. That is what makes the
        # retry safe: both attempts share an id, so a /complete that already
        # built a CV is answered from ``result_json`` instead of importing the
        # document a second time.
        previous = session.scalars(
            select(CVImportUpload)
            .where(CVImportUpload.client_token == token, owner_filter)
            .order_by(CVImportUpload.created_at.desc())
        ).first()
        if previous is not None:
            session.execute(
                delete(CVImportChunk).where(CVImportChunk.upload_id == previous.id)
            )
            previous.size_bytes = payload.size_bytes
            previous.original_name = payload.filename
            previous.template = payload.template_name
            # A retry restarts the clock: keeping the original timestamp made a
            # slow upload expire mid-retry and answer 410 instead of importing.
            previous.created_at = utcnow_iso()
            session.commit()
            return CVImportUploadCreated(
                upload_id=previous.id, chunk_size=CV_UPLOAD_CHUNK_BYTES
            )

    active = session.scalars(
        select(CVImportUpload)
        .where(
            owner_filter,
            CVImportUpload.created_at >= cutoff,
            # A completed upload is kept only so a retry can return its result.
            # Counting it would lock the volunteer out after three imports.
            CVImportUpload.result_json.is_(None),
        )
        .order_by(CVImportUpload.created_at)
    ).all()
    if len(active) >= MAX_OPEN_CV_UPLOADS_PER_ACCOUNT:
        # Evict the oldest *stale* attempt instead of refusing the import. The
        # browser no longer deletes an upload whose request was cut off — it
        # cannot know whether the server is still reading it — so an abandoned
        # import used to hold a slot for the full 30-minute TTL. A row started
        # moments ago may be another tab's upload in progress, so it is left
        # alone and the caller is told to wait instead.
        stale_cutoff = (
            datetime.now(timezone.utc)
            - timedelta(seconds=MAX_OPEN_CV_UPLOADS_PER_ACCOUNT * 60)
        ).isoformat()
        abandoned = next(
            (upload for upload in active if upload.created_at < stale_cutoff), None
        )
        if abandoned is None:
            raise ApiError(
                429,
                "too_many_uploads",
                "Finish or retry one of your current CV uploads before starting another.",
            )
        logger.info("Evicting abandoned CV import upload %s for %s", abandoned.id, owner_id)
        session.execute(
            delete(CVImportChunk).where(CVImportChunk.upload_id == abandoned.id)
        )
        session.delete(abandoned)
        session.commit()

    upload = CVImportUpload(
        id=new_id(),
        owner_id=owner_id,
        original_name=payload.filename,
        size_bytes=payload.size_bytes,
        template=payload.template_name,
        created_at=utcnow_iso(),
        client_token=payload.client_token or None,
    )
    session.add(upload)
    session.commit()
    return CVImportUploadCreated(upload_id=upload.id, chunk_size=CV_UPLOAD_CHUNK_BYTES)


@router.put("/import-file/uploads/{upload_id}/chunks/{chunk_index}")
async def store_cv_import_chunk(
    upload_id: str,
    chunk_index: int,
    request: Request,
    session: Session = Depends(get_session),
) -> dict[str, int]:
    """Persist a single raw chunk; each request stays below Vercel's body limit."""
    upload = _get_owned_import_upload(session, upload_id, _upload_owner_id())
    chunk_count = (upload.size_bytes + CV_UPLOAD_CHUNK_BYTES - 1) // CV_UPLOAD_CHUNK_BYTES
    if chunk_index < 0 or chunk_index >= chunk_count:
        raise ApiError(400, "invalid_upload_chunk", "That CV upload chunk number is invalid.")
    expected_size = min(
        CV_UPLOAD_CHUNK_BYTES,
        upload.size_bytes - chunk_index * CV_UPLOAD_CHUNK_BYTES,
    )
    data = await request.body()
    if len(data) != expected_size:
        raise ApiError(
            400,
            "invalid_upload_chunk",
            "The uploaded chunk was incomplete. Retry the CV upload.",
        )

    existing = session.get(CVImportChunk, (upload.id, chunk_index))
    if existing is not None:
        if existing.data != data:
            raise ApiError(
                409,
                "upload_chunk_conflict",
                "That upload chunk already exists with different data.",
            )
        return {"chunk_index": chunk_index, "bytes_received": len(data)}

    session.add(CVImportChunk(upload_id=upload.id, chunk_index=chunk_index, data=data))
    session.commit()
    return {"chunk_index": chunk_index, "bytes_received": len(data)}


async def _read_scanned_cv(
    filename: str, data: bytes, document: ExtractedDocument
) -> tuple[str, bool]:
    """Read an image-only CV, or explain in plain words why it cannot be read.

    A scan is not a server error and not a dead end: the deployment has a chat
    provider that can read page images, which is the only way a photographed CV
    ever becomes a draft.
    """
    text, code = await run_in_threadpool(
        read_cv_text, filename, data, document.scanned_pages, settings=settings
    )
    if not code:
        return text, True
    if code == "ocr_not_configured":
        raise ApiError(
            422,
            "ocr_not_configured",
            "This CV is a scan or a photo, and automatic reading is turned off on "
            "this deployment. Upload a PDF with selectable text, or ask an "
            "administrator to enable the AI provider.",
        )
    if code.startswith("provider_") or code in {
        "provider_timeout",
        "provider_unreachable",
        "malformed_response",
    }:
        logger.warning("CV scan import failed at the provider: %s", code)
        raise ApiError(
            503,
            "ocr_failed",
            "The AI reader is busy right now. Try that file again in a moment.",
        )
    logger.warning("CV scan import could not be read: %s", code)
    raise ApiError(
        422,
        "ocr_failed",
        "That CV is a scan, and the AI could not read it clearly enough to "
        "build a draft. Try a clearer scan, or upload a PDF with selectable text.",
    )


async def _create_imported_cv(
    session: Session,
    filename: str,
    data: bytes,
    template_name: str,
    upload_session: CVImportUpload | None = None,
    owner_id: str | None = None,
) -> ImportResult:
    """Build one draft CV from an uploaded document.

    ``owner_id`` lets a maintenance script import on behalf of an account that
    is not the caller; the HTTP routes leave it unset so the signed-in account
    stays the owner.
    """
    try:
        document = await run_in_threadpool(extract_cv_file_document, filename, data)
    except CVFileRejected as error:
        # Both upload routes end here. A rejected document is the volunteer's to
        # fix (a scan, an oversized file), not a server fault: without this it
        # escaped as an unhandled 500, the client reported "the server could not
        # be reached", and the assembled upload was thrown away.
        raise ApiError(422, "invalid_cv_file", str(error)) from error

    source_text = document.text
    ocr_used = False
    if not source_text.strip():
        source_text, ocr_used = await _read_scanned_cv(filename, data, document)

    person, code = await run_in_threadpool(
        extract_cv_document, source_text, None, filename
    )
    if person is None:
        raise ApiError(422, code or "import_failed", message_for(code))

    now = utcnow_iso()
    principal = current_principal() if settings.auth_enabled else None
    template: Template = cast(
        Template,
        template_name
        if template_name
        in {
            "modern",
            "classic",
            "purple",
            "slate",
            "navy",
            "reference",
            "sheet",
            "ribbon",
            "muth",
            "mono",
            "charcoal",
        }
        else "modern",
    )
    cv = CV(
        id=new_id(),
        owner_id=owner_id if owner_id is not None else (principal.id if principal else None),
        status="Draft",
        template=template,
        is_demo=False,
        wizard_step=0,
        version=1,
        created_at=now,
        updated_at=now,
    )
    session.add(cv)
    session.flush()
    apply_update(
        cv,
        build_update(
            person,
            default_reference={},
            use_fallback_skills=False,
            use_default_khmer=False,
            use_default_reference=False,
        ),
        now,
    )
    cv.template = template
    suffix = PurePosixPath(filename).suffix.lower()
    source_types = {
        ".pdf": "application/pdf",
        ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ".pptx": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
    }
    mime_type = source_types[suffix]
    scanned_assets: list[FileAsset] = []
    scanned_count = 0
    source_asset: FileAsset | None = None
    try:
        stored_name, digest = store_asset("cv_source", data, suffix)
        source_asset = FileAsset(
            id=new_id(),
            cv_id=cv.id,
            kind="cv_source",
            original_name=filename,
            stored_name=stored_name,
            data=data if keeps_bytes() else None,
            mime_type=mime_type,
            size_bytes=len(data),
            sha256=digest,
            created_at=now,
        )
        cv.files.append(source_asset)

        # Image-only pages (usually photographed certificates) have no selectable
        # text, so preserve manageable scans for the volunteer to name.
        for scan in document.scanned_pages:
            image = scan.data
            mime = sniff_mime(image)
            if (
                mime not in ALLOWED_IMAGE_TYPES
                or len(image) > UPLOAD_LIMITS["certificate"]
            ):
                continue
            extension = ALLOWED_IMAGE_TYPES[mime]
            stored_name, digest = store_asset("certificate", image, extension)
            asset = FileAsset(
                id=new_id(),
                cv_id=cv.id,
                kind="certificate",
                original_name=f"scanned-page-{scan.page_number}{extension}",
                stored_name=stored_name,
                data=image if keeps_bytes() else None,
                mime_type=mime,
                size_bytes=len(image),
                sha256=digest,
                created_at=now,
            )
            session.add(asset)
            session.flush()
            scanned_assets.append(asset)
            cv.certificates.append(
                CertificateRow(
                    id=new_id(),
                    cv_id=cv.id,
                    position=len(cv.certificates),
                    name="",
                    organization="",
                    date="",
                    description="",
                    confirmed=False,
                    file_id=asset.id,
                )
            )
            scanned_count += 1

        if upload_session is not None:
            session.execute(
                delete(CVImportChunk).where(
                    CVImportChunk.upload_id == upload_session.id
                )
            )
        # The finished payload is written in the *same* commit as the CV. Two
        # commits left a window where the CV existed but its idempotency record
        # did not, and a retry in that window re-imported the document.
        session.flush()
        session.refresh(cv)
        result = ImportResult(
            cv=cv_out(cv), scanned_certificates=scanned_count, ocr_used=ocr_used
        )
        if upload_session is not None:
            upload_session.result_json = result.model_dump_json()
        session.commit()
    except Exception:
        session.rollback()
        discard_asset(source_asset)
        for asset in scanned_assets:
            discard_asset(asset)
        raise
    return result


@router.post("/import-file", response_model=ImportResult, status_code=201)
async def import_cv_file(
    file: UploadFile = File(...),
    permission_confirmed: bool = Form(False),
    template_name: str = Form("modern"),
    session: Session = Depends(get_session),
) -> ImportResult:
    """Compatibility route for direct uploads up to the safe 4 MB limit."""
    if not permission_confirmed:
        raise ApiError(
            400,
            "permission_required",
            "Confirm that you have permission to upload and process this CV.",
        )
    try:
        filename, data = await read_cv_upload(file, MAX_CV_DIRECT_FILE_BYTES)
    except CVFileRejected as error:
        raise ApiError(422, "invalid_cv_file", str(error)) from error
    return await _create_imported_cv(session, filename, data, template_name)


@router.post(
    "/import-file/uploads/{upload_id}/complete",
    response_model=ImportResult,
    status_code=201,
)
async def complete_cv_import_upload(
    upload_id: str,
    client_token: str = Query(default="", max_length=64),
    session: Session = Depends(get_session),
) -> ImportResult:
    """Validate and import the fully assembled, account-owned source document.

    Idempotent per ``client_token``: a browser that timed out has no way to know
    whether the server finished, so its retry must return the CV that already
    exists rather than import the same document twice.
    """
    owner_id = _upload_owner_id()
    token = client_token.strip()
    if token:
        recent = session.scalars(
            select(CVImportUpload)
            .where(
                CVImportUpload.client_token == token,
                CVImportUpload.result_json.is_not(None),
                CVImportUpload.owner_id.is_(None)
                if owner_id is None
                else CVImportUpload.owner_id == owner_id,
            )
            .order_by(CVImportUpload.created_at.desc())
        ).first()
        if recent is not None and recent.result_json:
            if _claim_is_live(recent.result_json):
                # The first attempt is still inside this function. Answering
                # "wait" keeps the retry from importing the same file twice
                # while the original is still running.
                raise ApiError(
                    409,
                    "upload_in_progress",
                    "That CV is still being imported. Wait a moment, then check My CVs.",
                )
            if not recent.result_json.startswith(_CLAIM_PREFIX):
                return ImportResult.model_validate_json(recent.result_json)

    upload = _get_owned_import_upload(session, upload_id, owner_id)
    chunks = session.scalars(
        select(CVImportChunk)
        .where(CVImportChunk.upload_id == upload.id)
        .order_by(CVImportChunk.chunk_index)
    ).all()
    expected_count = (
        upload.size_bytes + CV_UPLOAD_CHUNK_BYTES - 1
    ) // CV_UPLOAD_CHUNK_BYTES
    if len(chunks) != expected_count or [
        chunk.chunk_index for chunk in chunks
    ] != list(range(expected_count)):
        raise ApiError(
            409,
            "upload_incomplete",
            "The CV upload is incomplete. Retry the upload before importing it.",
        )
    data = b"".join(chunk.data for chunk in chunks)
    if len(data) != upload.size_bytes or len(data) > MAX_CV_FILE_BYTES:
        _delete_import_upload(session, upload)
        raise ApiError(
            413,
            "cv_file_too_large",
            f"CV files must be {MAX_CV_FILE_MB} MB or smaller.",
        )

    # Claim it before the slow part: OCR plus field extraction can run for most
    # of a minute, and without this marker a retried /complete could import the
    # same document again during that window.
    upload.result_json = f"{_CLAIM_PREFIX}{utcnow_iso()}"
    session.commit()

    try:
        return await _create_imported_cv(
            session, upload.original_name, data, upload.template, upload
        )
    except Exception:
        session.rollback()
        leftover = session.get(CVImportUpload, upload_id)
        if leftover is not None:
            _delete_import_upload(session, leftover)
        raise


@router.delete("/import-file/uploads/{upload_id}", status_code=204)
def cancel_cv_import_upload(
    upload_id: str, session: Session = Depends(get_session)
) -> Response:
    upload = _get_owned_import_upload(session, upload_id, _upload_owner_id())
    _delete_import_upload(session, upload)
    return Response(status_code=204)


@router.get("/{cv_id}", response_model=CVOut)
def read_cv(cv_id: str, session: Session = Depends(get_session)) -> CVOut:
    return cv_out(get_cv_or_404(session, cv_id))


@router.get("/{cv_id}/source", response_class=Response)
def read_cv_source(cv_id: str, session: Session = Depends(get_session)) -> Response:
    """Serve the retained original only after the CV ownership check."""
    cv = get_cv_or_404(session, cv_id)
    source = next(
        (asset for asset in cv.files if asset.kind == "cv_source"),
        None,
    )
    if source is None:
        raise ApiError(
            404, "cv_source_not_found", "The original CV file is unavailable."
        )
    try:
        data = read_asset_bytes(source)
    except (OSError, ValueError, UploadRejected) as error:
        raise ApiError(
            404, "cv_source_not_found", "The original CV file is unavailable."
        ) from error
    filename = safe_download_name(
        source.original_name, source.stored_name or "cv-source"
    )
    encoded_name = quote(filename, safe="")
    return Response(
        content=data,
        media_type=source.mime_type,
        headers={
            "Content-Disposition": f"inline; filename*=UTF-8''{encoded_name}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.put("/{cv_id}", response_model=CVOut)
def update_cv(
    cv_id: str,
    payload: CVUpdate,
    request: Request,
    session: Session = Depends(get_session),
) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    if cv.archived_at:
        raise ApiError(
            409,
            "cv_archived",
            "This CV is archived. Restore it before editing.",
        )
    check_version(request, cv)

    before = content_signature(cv_out(cv))
    apply_update(cv, payload, utcnow_iso(), provided=payload.model_fields_set)
    after_out = cv_out(cv)

    # A step change alone never edits the CV, so a Completed CV stays Completed.
    if cv.status == "Completed" and content_signature(after_out) != before:
        cv.status = "Draft"
        cv.completed_at = None

    session.commit()
    finalize_asset_deletes(session)
    session.refresh(cv)
    return cv_out(cv)


def _bulk_targets(
    session: Session,
    ids: list[str],
    *,
    want_archived: bool,
) -> tuple[list[CV], list[str]]:
    """Resolve ids to writable CVs in the requested archive state.

    One query with the standard load options: resolving each id on its own cost
    ten statements per CV, which is the shape this codebase already documents as
    fatal on the hosted database.
    """
    unique = list(dict.fromkeys(ids))
    rows = session.scalars(
        select(CV).where(CV.id.in_(unique)).options(*CV_LOAD_OPTIONS)
    ).all()
    by_id = {cv.id: cv for cv in rows}
    principal = current_principal() if settings.auth_enabled else None

    found: list[CV] = []
    skipped: list[str] = []
    for cv_id in unique:
        cv = by_id.get(cv_id)
        if cv is None:
            skipped.append(cv_id)
            continue
        if principal is not None:
            # Same write rules as get_cv_or_404(write=True), without raising.
            owned = principal.is_admin or cv.owner_id == principal.id
            shared_demo = cv.owner_id is None and cv.is_demo and principal.is_admin
            if not owned and not shared_demo:
                skipped.append(cv_id)
                continue
        if bool(cv.archived_at) != want_archived:
            skipped.append(cv_id)
            continue
        found.append(cv)
    return found, skipped


@router.post("/bulk/archive", response_model=BulkResult)
def bulk_archive(
    payload: BulkIds, session: Session = Depends(get_session)
) -> BulkResult:
    """Move a selection of CVs out of the library in one transaction."""
    found, skipped = _bulk_targets(session, payload.ids, want_archived=False)
    now = utcnow_iso()
    for cv in found:
        cv.archived_at = now
        cv.updated_at = now
        cv.version += 1
    session.commit()
    return BulkResult(updated=[cv.id for cv in found], skipped=skipped)


@router.post("/bulk/restore", response_model=BulkResult)
def bulk_restore(
    payload: BulkIds, session: Session = Depends(get_session)
) -> BulkResult:
    found, skipped = _bulk_targets(session, payload.ids, want_archived=True)
    now = utcnow_iso()
    for cv in found:
        cv.archived_at = None
        cv.updated_at = now
        cv.version += 1
    session.commit()
    return BulkResult(updated=[cv.id for cv in found], skipped=skipped)


@router.delete("/bulk/delete", response_model=BulkResult)
def bulk_delete(
    payload: BulkIds, session: Session = Depends(get_session)
) -> BulkResult:
    """Permanently delete archived CVs. Live CVs are skipped, never touched."""
    found, skipped = _bulk_targets(session, payload.ids, want_archived=True)
    assets = [asset for cv in found for asset in cv.files]
    for cv in found:
        session.delete(cv)
    session.commit()
    # Row deletion cascades, but the bytes on disk are ours to remove.
    for asset in assets:
        discard_asset(asset)
    return BulkResult(updated=[cv.id for cv in found], skipped=skipped)


@router.post("/{cv_id}/save-draft", response_model=SaveDraftResult)
def save_draft(
    cv_id: str,
    request: Request,
    payload: CVUpdate | None = None,
    session: Session = Depends(get_session),
) -> SaveDraftResult:
    cv = get_cv_or_404(session, cv_id, write=True)
    if cv.archived_at:
        raise ApiError(
            409, "cv_archived", "This CV is archived. Restore it before saving."
        )
    check_version(request, cv)

    now = utcnow_iso()
    if payload is not None:
        apply_update(cv, payload, now, provided=payload.model_fields_set)
    else:
        cv.version += 1

    # Explicit draft saves always store Draft status with an absolute timestamp.
    cv.status = "Draft"
    cv.completed_at = None
    cv.updated_at = now
    session.commit()
    finalize_asset_deletes(session)
    session.refresh(cv)
    return SaveDraftResult(cv=cv_out(cv), saved_at=now, status="Draft")


@router.post("/{cv_id}/finish", response_model=CVOut)
def finish_cv(
    cv_id: str,
    request: Request,
    payload: CVUpdate | None = None,
    session: Session = Depends(get_session),
) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    if cv.archived_at:
        raise ApiError(
            409, "cv_archived", "This CV is archived. Restore it before finishing."
        )
    check_version(request, cv)

    now = utcnow_iso()
    if payload is not None:
        apply_update(cv, payload, now, provided=payload.model_fields_set)

    issues = get_completion_issues(cv_out(cv))
    if issues:
        session.rollback()
        raise ApiError(
            422,
            "validation_failed",
            "This CV cannot be marked Completed yet. Nothing was changed.",
            {"issues": [issue.model_dump() for issue in issues]},
        )

    cv.status = "Completed"
    cv.completed_at = now
    cv.updated_at = now
    cv.version += 1
    session.commit()
    finalize_asset_deletes(session)
    session.refresh(cv)
    return cv_out(cv)


@router.get("/{cv_id}/validation")
def validate_cv(cv_id: str, session: Session = Depends(get_session)) -> dict:
    cv = get_cv_or_404(session, cv_id)
    issues = get_completion_issues(cv_out(cv))
    return {
        "complete": not issues,
        "issues": [issue.model_dump() for issue in issues],
    }


@router.post("/{cv_id}/archive", response_model=CVOut)
def archive_cv(cv_id: str, session: Session = Depends(get_session)) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    if not cv.archived_at:
        now = utcnow_iso()
        cv.archived_at = now
        cv.updated_at = now
        cv.version += 1
        session.commit()
        session.refresh(cv)
    return cv_out(cv)


@router.post("/{cv_id}/restore", response_model=CVOut)
def restore_cv(cv_id: str, session: Session = Depends(get_session)) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    if cv.archived_at:
        cv.archived_at = None
        cv.updated_at = utcnow_iso()
        cv.version += 1
        session.commit()
        session.refresh(cv)
    return cv_out(cv)


@router.post("/{cv_id}/duplicate", response_model=CVOut, status_code=201)
def duplicate_cv(cv_id: str, session: Session = Depends(get_session)) -> CVOut:
    # Duplicating another account's CV is an operation on that CV, not a read.
    source = get_cv_or_404(session, cv_id, write=True)
    now = utcnow_iso()
    principal = current_principal() if settings.auth_enabled else None
    copy = CV(
        id=new_id(),
        owner_id=principal.id if principal else source.owner_id,
        status="Draft",
        template=source.template,
        is_demo=source.is_demo,
        wizard_step=source.wizard_step,
        version=1,
        created_at=now,
        updated_at=now,
        name_km=source.name_km,
        name_en=source.name_en,
        position_km=source.position_km,
        position_en=source.position_en,
        phone=source.phone,
        phone_telegram=source.phone_telegram,
        email=source.email,
        birth_date=source.birth_date,
        gender=source.gender,
        address_km=source.address_km,
        address_en=source.address_en,
        profile_km=source.profile_km,
        profile_en=source.profile_en,
        photo_position_y=source.photo_position_y,
        photo_position_x=source.photo_position_x,
        photo_zoom=source.photo_zoom,
        photo_crop_confirmed=source.photo_crop_confirmed,
        photo_consent_given=source.photo_consent_given,
        photo_consent_at=source.photo_consent_at,
    )
    session.add(copy)
    session.flush()

    for item in source.experiences:
        copy.experiences.append(
            ExperienceRow(
                id=new_id(),
                cv_id=copy.id,
                position=item.position,
                title_km=item.title_km,
                title_en=item.title_en,
                company=item.company,
                location=item.location,
                start=item.start,
                end=item.end,
                current=item.current,
                description_km=item.description_km,
                description_en=item.description_en,
            )
        )
    education_map: dict[str, str] = {}
    for item in source.education:
        new_education_id = new_id()
        education_map[item.id] = new_education_id
        copy.education.append(
            EducationRow(
                id=new_education_id,
                cv_id=copy.id,
                position=item.position,
                institution=item.institution,
                level=item.level,
                field=item.field,
                start=item.start,
                end=item.end,
                description=item.description,
            )
        )
    for item in source.skills:
        copy.skills.append(
            Skill(
                id=new_id(),
                cv_id=copy.id,
                position=item.position,
                lang=item.lang,
                name=item.name,
            )
        )
    for item in source.languages:
        copy.languages.append(
            LanguageRow(
                id=new_id(),
                cv_id=copy.id,
                position=item.position,
                name=item.name,
                proficiency=item.proficiency,
            )
        )
    for item in source.references:
        copy.references.append(
            ReferenceRow(
                id=new_id(),
                cv_id=copy.id,
                position=item.position,
                name=item.name,
                relation=item.relation,
                organization=item.organization,
                phone=item.phone,
                email=item.email,
            )
        )
    for item in source.certificates:
        copy.certificates.append(
            CertificateRow(
                id=new_id(),
                cv_id=copy.id,
                position=item.position,
                name=item.name,
                organization=item.organization,
                date=item.date,
                description=item.description,
                confirmed=item.confirmed,
            )
        )

    # Copy translation bindings, remapping experience keys to the new row ids.
    experience_map = {
        old.id: new.id
        for old, new in zip(
            sorted(source.experiences, key=lambda item: item.position),
            sorted(copy.experiences, key=lambda item: item.position),
            strict=False,
        )
    }
    for row in source.translations:
        key = row.field_key
        if key.startswith("experience:"):
            mapped = experience_map.get(key.split(":", 1)[1])
            if not mapped:
                continue
            key = f"experience:{mapped}"
        elif key.startswith("education:"):
            parts = key.split(":", 2)
            mapped = education_map.get(parts[1]) if len(parts) == 3 else None
            if not mapped:
                continue
            key = f"education:{mapped}:{parts[2]}"
        copy.translations.append(
            TranslationReview(
                id=new_id(),
                cv_id=copy.id,
                field_key=key,
                source_snapshot=row.source_snapshot,
                english_result=row.english_result,
                result_type=row.result_type,
                state=row.state,
                is_demo_output=row.is_demo_output,
                approved_at=row.approved_at,
                created_at=now,
                updated_at=now,
            )
        )

    # Copy the private files so later edits stay independent.
    if source.photo_file_id:
        copied = _copy_asset(session, source, source.photo_file_id, copy.id)
        if copied:
            copy.photo_file_id = copied.id
    for certificate in source.certificates:
        if not certificate.file_id:
            continue
        copied = _copy_asset(session, source, certificate.file_id, copy.id)
        if copied:
            target = next(
                item
                for item in copy.certificates
                if item.position == certificate.position
            )
            target.file_id = copied.id

    session.commit()
    session.refresh(copy)
    return cv_out(copy)


def _copy_asset(
    session: Session, source_cv: CV, file_id: str, new_cv_id: str
) -> FileAsset | None:
    asset = session.get(FileAsset, file_id)
    if asset is None or asset.cv_id != source_cv.id:
        return None
    try:
        data = read_asset_bytes(asset)
    except (OSError, ValueError, UploadRejected):
        return None
    from ..config import ALLOWED_CERTIFICATE_TYPES, ALLOWED_IMAGE_TYPES

    extension = (ALLOWED_CERTIFICATE_TYPES | ALLOWED_IMAGE_TYPES).get(
        asset.mime_type, ""
    )
    if not extension:
        return None
    stored_name, digest = store_asset(asset.kind, data, extension)
    copied = FileAsset(
        id=new_id(),
        cv_id=new_cv_id,
        kind=asset.kind,
        original_name=asset.original_name,
        stored_name=stored_name,
        data=data if keeps_bytes() else None,
        mime_type=asset.mime_type,
        size_bytes=len(data),
        sha256=digest,
        created_at=utcnow_iso(),
    )
    session.add(copied)
    session.flush()
    return copied


@router.get("/{cv_id}/print", response_class=Response)
def print_cv(cv_id: str, session: Session = Depends(get_session)) -> Response:
    cv = get_cv_or_404(session, cv_id)
    photo_uri = None
    if cv.photo_file_id and cv.photo_crop_confirmed:
        asset = session.get(FileAsset, cv.photo_file_id)
        if asset and asset.cv_id == cv.id:
            try:
                raw = read_asset_bytes(asset)
                photo_uri = (
                    f"data:{asset.mime_type};base64,{base64.b64encode(raw).decode()}"
                )
            except (OSError, ValueError, UploadRejected):
                photo_uri = None

    # Certificate photographs print as their own sheets, six per page, so the
    # HTML fallback matches the app instead of dropping the appendix.
    certificate_uris = [
        f"data:{mime};base64,{base64.b64encode(raw).decode()}"
        for raw, mime in certificate_assets(session, cv)
    ]

    html = render_cv_html(cv_out(cv), photo_uri, certificate_uris)
    return Response(content=html, media_type="text/html; charset=utf-8")


@router.get("/{cv_id}/pptx")
def export_pptx(cv_id: str, session: Session = Depends(get_session)) -> Response:
    """The CV as an editable PowerPoint, which Canva can import as a design."""
    cv = get_cv_or_404(session, cv_id)
    photo_bytes: bytes | None = None
    if cv.photo_file_id and cv.photo_crop_confirmed:
        asset = session.get(FileAsset, cv.photo_file_id)
        if asset and asset.cv_id == cv.id:
            try:
                photo_bytes = read_asset_bytes(asset)
            except (OSError, ValueError, UploadRejected):
                photo_bytes = None

    appendix = [raw for raw, _mime in certificate_assets(session, cv)]
    data = build_cv_pptx(cv_out(cv), photo_bytes, appendix, template=cv.template)
    filename = pptx_filename(cv.name_en or cv.name_km)
    return Response(
        content=data,
        media_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
