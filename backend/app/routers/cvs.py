"""CV draft, completion, archive, print and duplicate routes."""

from __future__ import annotations

import base64
from typing import cast

from fastapi import APIRouter, Depends, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_principal
from ..config import settings
from ..db import get_session
from ..errors import ApiError
from ..models import (
    Certificate as CertificateRow,
    CV,
    Education as EducationRow,
    Experience as ExperienceRow,
    FileAsset,
    Language as LanguageRow,
    ReferenceRow,
    Skill,
    TranslationReview,
)
from ..print_view import render_cv_html
from ..pptx_view import build_cv_pptx, pptx_filename
from ..import_cv import ImportRequest, build_update, extract_person, message_for
from ..schemas import CVCreate, CVOut, CVUpdate, ImportResult, SaveDraftResult, Template
from ..schemas import BulkIds, BulkResult
from ..service import (
    apply_update,
    certificate_assets,
    content_signature,
    finalize_asset_deletes,
)
from ..storage import UploadRejected, discard_asset, keeps_bytes, read_asset_bytes, store_asset
from ..util import new_id, utcnow_iso
from ..validation import get_completion_issues
from .common import CV_LOAD_OPTIONS, check_version, cv_out, get_cv_or_404

router = APIRouter(prefix="/api/cvs", tags=["cvs"])


@router.get("", response_model=list[CVOut])
def list_cvs(
    include_archived: bool = False,
    session: Session = Depends(get_session),
) -> list[CVOut]:
    principal = current_principal() if settings.auth_enabled else None
    statement = (
        select(CV).options(*CV_LOAD_OPTIONS).order_by(CV.updated_at.desc())
    )
    if not include_archived:
        statement = statement.where(CV.archived_at.is_(None))
    if principal is not None and not principal.is_admin:
        # Shared demo rows stay visible; everyone else sees only their own CVs.
        statement = statement.where(
            (CV.owner_id == principal.id) | (CV.owner_id.is_(None) & CV.is_demo.is_(True))
        )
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
        raise ApiError(status, provider_code or "import_failed", message_for(code))

    now = utcnow_iso()
    principal = current_principal() if settings.auth_enabled else None
    template: Template = cast(
        Template,
        payload.template
        if payload.template
        in {"modern", "classic", "purple", "slate", "navy", "sheet", "ribbon"}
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


@router.get("/{cv_id}", response_model=CVOut)
def read_cv(cv_id: str, session: Session = Depends(get_session)) -> CVOut:
    return cv_out(get_cv_or_404(session, cv_id))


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
def bulk_archive(payload: BulkIds, session: Session = Depends(get_session)) -> BulkResult:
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
def bulk_restore(payload: BulkIds, session: Session = Depends(get_session)) -> BulkResult:
    found, skipped = _bulk_targets(session, payload.ids, want_archived=True)
    now = utcnow_iso()
    for cv in found:
        cv.archived_at = None
        cv.updated_at = now
        cv.version += 1
    session.commit()
    return BulkResult(updated=[cv.id for cv in found], skipped=skipped)


@router.delete("/bulk/delete", response_model=BulkResult)
def bulk_delete(payload: BulkIds, session: Session = Depends(get_session)) -> BulkResult:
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
        raise ApiError(409, "cv_archived", "This CV is archived. Restore it before saving.")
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
        raise ApiError(409, "cv_archived", "This CV is archived. Restore it before finishing.")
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
    source = get_cv_or_404(session, cv_id)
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
            Skill(id=new_id(), cv_id=copy.id, position=item.position, lang=item.lang, name=item.name)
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
                item for item in copy.certificates if item.position == certificate.position
            )
            target.file_id = copied.id

    session.commit()
    session.refresh(copy)
    return cv_out(copy)


def _copy_asset(session: Session, source_cv: CV, file_id: str, new_cv_id: str) -> FileAsset | None:
    asset = session.get(FileAsset, file_id)
    if asset is None or asset.cv_id != source_cv.id:
        return None
    try:
        data = read_asset_bytes(asset)
    except (OSError, ValueError, UploadRejected):
        return None
    from ..config import ALLOWED_CERTIFICATE_TYPES, ALLOWED_IMAGE_TYPES

    extension = (ALLOWED_CERTIFICATE_TYPES | ALLOWED_IMAGE_TYPES).get(asset.mime_type, "")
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
                photo_uri = f"data:{asset.mime_type};base64,{base64.b64encode(raw).decode()}"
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
