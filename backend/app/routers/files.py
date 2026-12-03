"""Private file routes. Every request is scoped to one CV."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Request, UploadFile
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..images import dimensions
from ..config import ALLOWED_IMAGE_TYPES, UPLOAD_LIMITS, settings
from ..auth import current_principal
from ..db import get_session
from ..errors import ApiError
from ..models import Certificate as CertificateRow, CV, FileAsset
from ..schemas import CVOut
from ..service import _touch
from ..storage import (
    UploadRejected,
    discard_asset,
    read_asset_bytes,
    safe_download_name,
    keeps_bytes,
    store_asset,
    validate_upload,
)
from ..util import new_id, utcnow_iso
from .common import check_version, cv_out, get_cv_or_404

router = APIRouter(prefix="/api/cvs", tags=["files"])


async def _read_upload(upload: UploadFile, limit: int) -> bytes:
    data = await upload.read(limit + 1)
    if len(data) > limit:
        raise ApiError(
            413,
            "file_too_large",
            f"That file is larger than the {limit // 1024 // 1024} MB limit for this upload.",
        )
    return data


@router.post("/{cv_id}/photo", response_model=CVOut)
async def upload_photo(
    cv_id: str,
    request: Request,
    photo: UploadFile = File(...),
    session: Session = Depends(get_session),
) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    if cv.archived_at:
        raise ApiError(409, "cv_archived", "This CV is archived. Restore it before uploading.")
    check_version(request, cv)

    try:
        data = await _read_upload(photo, UPLOAD_LIMITS["photo"])
        mime, extension = validate_upload("photo", photo.filename or "", photo.content_type, data)
        stored_name, digest = store_asset("photo", data, extension)
    except UploadRejected as exc:
        raise ApiError(400, exc.code, exc.message) from exc

    asset = FileAsset(
        id=new_id(),
        cv_id=cv.id,
        kind="photo",
        original_name=photo.filename or "photo",
        stored_name=stored_name,
        data=data if keeps_bytes() else None,
        mime_type=mime,
        size_bytes=len(data),
        sha256=digest,
        created_at=utcnow_iso(),
    )
    session.add(asset)
    session.flush()

    previous = session.get(FileAsset, cv.photo_file_id) if cv.photo_file_id else None
    cv.photo_file_id = asset.id
    # A new original starts at the default framing and needs fresh consent.
    cv.photo_position_y = 50
    cv.photo_position_x = 50
    cv.photo_zoom = 1.0
    cv.photo_crop_confirmed = True
    cv.photo_consent_given = False
    cv.photo_consent_at = None
    _touch(cv, utcnow_iso())
    session.commit()

    if previous is not None and previous.id != asset.id:
        discard_asset(previous)
        session.delete(previous)
        session.commit()

    session.refresh(cv)
    return cv_out(cv)


@router.get("/{cv_id}/photo")
def read_photo(cv_id: str, session: Session = Depends(get_session)) -> Response:
    # Serving one image needs two columns, not the whole CV. `get_cv_or_404()`
    # eager-loads ten collections, which cost ~0.7 s per photo against a hosted
    # database — and the library requests one photo per CV on every load.
    principal = current_principal() if settings.auth_enabled else None
    if principal is None and settings.auth_enabled:
        raise ApiError(401, "not_signed_in", "Sign in to continue.")
    row = session.execute(
        select(CV.photo_file_id, CV.released_at).where(CV.id == cv_id)
    ).first()
    if row is None:
        raise ApiError(404, "cv_not_found", "That CV does not exist in this library.")
    photo_file_id, released_at = row
    if released_at is not None and (principal is None or not principal.is_admin):
        # Same rule as the CV itself: a released record is admin-only, photo
        # included.
        raise ApiError(404, "cv_not_found", "That CV does not exist in this library.")
    if not photo_file_id:
        raise ApiError(404, "photo_missing", "This CV has no confirmed photo.")
    asset = session.get(FileAsset, photo_file_id)
    if asset is None or asset.cv_id != cv_id:
        raise ApiError(404, "photo_missing", "This CV has no confirmed photo.")
    try:
        payload = read_asset_bytes(asset)
    except UploadRejected as exc:
        raise ApiError(404, exc.code, exc.message) from exc
    return Response(
        content=payload,
        media_type=asset.mime_type,
        headers={"Cache-Control": "no-store"},
    )


@router.delete("/{cv_id}/photo", response_model=CVOut)
def delete_photo(cv_id: str, session: Session = Depends(get_session)) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    asset = session.get(FileAsset, cv.photo_file_id) if cv.photo_file_id else None
    cv.photo_file_id = None
    cv.photo_position_y = 50
    cv.photo_position_x = 50
    cv.photo_zoom = 1.0
    cv.photo_crop_confirmed = False
    cv.photo_consent_given = False
    cv.photo_consent_at = None
    _touch(cv, utcnow_iso())
    if asset is not None:
        session.delete(asset)
    session.commit()
    discard_asset(asset)
    session.refresh(cv)
    return cv_out(cv)


@router.get("/{cv_id}/files")
def list_files(cv_id: str, session: Session = Depends(get_session)) -> dict:
    cv = get_cv_or_404(session, cv_id)
    return {
        "files": [
            {
                "id": asset.id,
                "kind": asset.kind,
                "name": asset.original_name,
                "mime_type": asset.mime_type,
                "size_bytes": asset.size_bytes,
                "created_at": asset.created_at,
                "download_url": f"/api/cvs/{cv.id}/files/{asset.id}",
            }
            for asset in sorted(cv.files, key=lambda item: item.created_at)
        ]
    }


@router.post("/{cv_id}/files", response_model=CVOut)
async def upload_certificate_file(
    cv_id: str,
    request: Request,
    certificate_id: str,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    if cv.archived_at:
        raise ApiError(409, "cv_archived", "This CV is archived. Restore it before uploading.")
    check_version(request, cv)
    certificate = session.get(CertificateRow, certificate_id)
    if certificate is None or certificate.cv_id != cv.id:
        raise ApiError(404, "certificate_not_found", "That certificate row does not belong to this CV.")

    try:
        data = await _read_upload(file, UPLOAD_LIMITS["certificate"])
        mime, extension = validate_upload(
            "certificate", file.filename or "", file.content_type, data
        )
        stored_name, digest = store_asset("certificate", data, extension)
    except UploadRejected as exc:
        raise ApiError(400, exc.code, exc.message) from exc

    previous = session.get(FileAsset, certificate.file_id) if certificate.file_id else None
    previous_original = (
        session.get(FileAsset, certificate.original_file_id)
        if certificate.original_file_id
        else None
    )
    certificate.original_file_id = None
    asset = FileAsset(
        id=new_id(),
        cv_id=cv.id,
        kind="certificate",
        original_name=file.filename or "certificate",
        stored_name=stored_name,
        data=data if keeps_bytes() else None,
        mime_type=mime,
        size_bytes=len(data),
        sha256=digest,
        created_at=utcnow_iso(),
    )
    session.add(asset)
    session.flush()
    certificate.file_id = asset.id
    certificate.confirmed = True
    _touch(cv, utcnow_iso())
    session.commit()

    for stale in (previous, previous_original):
        if stale is not None and stale.id != asset.id:
            discard_asset(stale)
            session.delete(stale)
    if previous is not None or previous_original is not None:
        session.commit()

    session.refresh(cv)
    return cv_out(cv)


@router.get("/{cv_id}/files/{file_id}")
def download_file(cv_id: str, file_id: str, session: Session = Depends(get_session)) -> Response:
    cv = get_cv_or_404(session, cv_id)
    asset = session.get(FileAsset, file_id)
    if asset is None or asset.cv_id != cv.id:
        raise ApiError(404, "file_not_found", "That file does not belong to this CV.")
    try:
        payload = read_asset_bytes(asset)
    except UploadRejected as exc:
        raise ApiError(404, exc.code, exc.message) from exc
    name = safe_download_name(asset.original_name, asset.stored_name or asset.id)
    return Response(
        content=payload,
        media_type=asset.mime_type,
        headers={
            "Cache-Control": "no-store",
            "Content-Disposition": f'attachment; filename="{name}"',
        },
    )


@router.delete("/{cv_id}/files/{file_id}", response_model=CVOut)
def remove_file(cv_id: str, file_id: str, session: Session = Depends(get_session)) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    asset = session.get(FileAsset, file_id)
    if asset is None or asset.cv_id != cv.id:
        raise ApiError(404, "file_not_found", "That file does not belong to this CV.")
    if cv.photo_file_id == asset.id:
        cv.photo_file_id = None
        cv.photo_crop_confirmed = False
        cv.photo_consent_given = False
        cv.photo_consent_at = None
    for certificate in cv.certificates:
        if certificate.file_id == asset.id:
            certificate.file_id = None
            certificate.confirmed = False
        if certificate.original_file_id == asset.id:
            certificate.original_file_id = None
    session.delete(asset)
    _touch(cv, utcnow_iso())
    session.commit()
    discard_asset(asset)
    session.refresh(cv)
    return cv_out(cv)


@router.post("/{cv_id}/certificates/{certificate_id}/restore")
def restore_certificate_scan(
    cv_id: str,
    certificate_id: str,
    session: Session = Depends(get_session),
) -> dict:
    """Put the uploaded scan back after a crop."""
    cv = get_cv_or_404(session, cv_id, write=True)
    certificate = session.get(CertificateRow, certificate_id)
    if certificate is None or certificate.cv_id != cv.id:
        raise ApiError(404, "certificate_not_found", "That certificate does not belong to this CV.")
    if not certificate.original_file_id:
        raise ApiError(422, "no_original", "This certificate has not been cropped.")

    current = session.get(FileAsset, certificate.file_id) if certificate.file_id else None
    certificate.file_id = certificate.original_file_id
    certificate.original_file_id = None
    _touch(cv, utcnow_iso())
    session.commit()

    if current is not None and current.id not in {certificate.file_id, certificate.original_file_id}:
        discard_asset(current)
        session.delete(current)
        session.commit()

    session.refresh(cv)
    return {"cv": cv_out(cv).model_dump(), "message": "Restored the original scan."}


@router.post("/{cv_id}/certificates/{certificate_id}/crop")
async def crop_certificate_scan(
    cv_id: str,
    certificate_id: str,
    request: Request,
    file: UploadFile = File(...),
    session: Session = Depends(get_session),
) -> dict:
    """Replace a certificate with the volunteer's free crop of it.

    The first upload is kept as ``original_file_id`` (Restore returns to it);
    a later crop replaces the previous cropped copy.
    """
    cv = get_cv_or_404(session, cv_id, write=True)
    if cv.archived_at:
        raise ApiError(409, "cv_archived", "This CV is archived. Restore it before editing.")
    certificate = session.get(CertificateRow, certificate_id)
    if certificate is None or certificate.cv_id != cv.id:
        raise ApiError(404, "certificate_not_found", "That certificate does not belong to this CV.")
    if not certificate.file_id:
        raise ApiError(422, "no_file", "Upload the certificate image first.")

    try:
        data = await _read_upload(file, UPLOAD_LIMITS["certificate"])
        mime, extension = validate_upload(
            "certificate", file.filename or "crop.jpg", file.content_type or "image/jpeg", data
        )
        if mime not in ALLOWED_IMAGE_TYPES:
            raise UploadRejected("unsupported_type", "Crop the photo, not a PDF.")
        stored_name, digest = store_asset("certificate", data, extension)
    except UploadRejected as exc:
        raise ApiError(400, exc.code, exc.message) from exc

    current = session.get(FileAsset, certificate.file_id)
    before = dimensions(read_asset_bytes(current)) if current is not None else (0, 0)
    if current is not None and not certificate.original_file_id:
        certificate.original_file_id = current.id

    asset = FileAsset(
        id=new_id(),
        cv_id=cv.id,
        kind="certificate",
        original_name=file.filename or "certificate-crop.jpg",
        stored_name=stored_name,
        data=data if keeps_bytes() else None,
        mime_type=mime,
        size_bytes=len(data),
        sha256=digest,
        created_at=utcnow_iso(),
    )
    session.add(asset)
    session.flush()
    certificate.file_id = asset.id
    certificate.confirmed = True
    _touch(cv, utcnow_iso())
    session.commit()

    if current is not None and current.id not in {asset.id, certificate.original_file_id}:
        discard_asset(current)
        session.delete(current)
        session.commit()

    after = dimensions(data)
    session.refresh(cv)
    return {
        "cv": cv_out(cv).model_dump(),
        "message": (
            f"Cropped: {before[0]}×{before[1]} → {after[0]}×{after[1]}."
            if before != after
            else "Cropped."
        ),
    }
