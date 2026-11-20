"""Translation bindings, approvals, and provider-backed generation.

A result is always tied to one CV field and one exact Khmer snapshot. With
``KHMERCV_AI_PROVIDER`` unset the only "translation" is a documented prototype
sample; with a provider configured, generation goes through the seam in
``app.ai`` and every result is checked before it is stored. Either way nothing
becomes usable until a volunteer approves that exact binding.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..db import get_session
from ..errors import ApiError
from ..models import CV
from ..schemas import CVOut, TranslationOut, TranslationWrite
from ..service import _set_review, _touch, content_signature, get_review
from ..translation import (
    UNAVAILABLE_MESSAGE,
    generate_translation,
    prototype_sample,
    resolve_source,
)
from ..util import clean, utcnow_iso
from .common import cv_out, get_cv_or_404

router = APIRouter(prefix="/api/cvs", tags=["translation"])

CONTACT_KEYS = {"contact-name", "contact-position", "contact-address", "contact-profile"}


def _validate_key(cv: CV, field_key: str) -> str:
    if field_key in CONTACT_KEYS:
        return field_key
    if field_key.startswith("experience:"):
        experience_id = field_key.split(":", 1)[1]
        if any(item.id == experience_id for item in cv.experiences):
            return field_key
        raise ApiError(404, "field_not_found", "That experience does not belong to this CV.")
    raise ApiError(404, "field_not_found", "Unknown translation field.")


def _write_english(cv: CV, field_key: str, english: str) -> None:
    if field_key == "contact-name":
        cv.name_en = english
    elif field_key == "contact-position":
        cv.position_en = english
    elif field_key == "contact-address":
        cv.address_en = english
    elif field_key == "contact-profile":
        cv.profile_en = english
    elif field_key.startswith("experience:"):
        experience_id = field_key.split(":", 1)[1]
        for item in cv.experiences:
            if item.id == experience_id:
                item.description_en = english
                return


def _current_source(cv: CV, field_key: str) -> str:
    return clean(resolve_source(cv_out(cv), field_key))


def _binding_payload(cv: CV) -> list[TranslationOut]:
    out = cv_out(cv)
    keys: list[str] = sorted(CONTACT_KEYS)
    keys += [f"experience:{item.id}" for item in cv.experiences]
    payload: list[TranslationOut] = []
    for key in keys:
        row = get_review(cv, key)
        source = clean(resolve_source(out, key))
        if row is None and not source:
            continue
        payload.append(
            TranslationOut(
                field_key=key,
                source_snapshot=row.source_snapshot if row else "",
                english_result=row.english_result if row else "",
                result_type=(row.result_type if row else "manual"),  # type: ignore[arg-type]
                state=row.state if row else "idle",
                is_demo_output=row.is_demo_output if row else False,
                approved=bool(row and row.approved_at),
                approved_at=row.approved_at if row else None,
                current_source=source,
                source_matches=bool(row and row.source_snapshot == source and source),
            )
        )
    return payload


@router.get("/{cv_id}/translations", response_model=list[TranslationOut])
def list_translations(cv_id: str, session: Session = Depends(get_session)) -> list[TranslationOut]:
    return _binding_payload(get_cv_or_404(session, cv_id))


@router.put("/{cv_id}/translations/{field_key}", response_model=CVOut)
def write_translation(
    cv_id: str,
    field_key: str,
    payload: TranslationWrite,
    session: Session = Depends(get_session),
) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    _validate_key(cv, field_key)
    if cv.archived_at:
        raise ApiError(409, "cv_archived", "This CV is archived. Restore it before editing.")

    english = payload.english_result.strip()
    if not english:
        raise ApiError(
            422,
            "empty_result",
            "Enter an English result first. Use the unlink action to remove a binding.",
        )

    source = _current_source(cv, field_key)
    supplied = clean(payload.source_snapshot) or source
    if supplied != source:
        raise ApiError(
            409,
            "source_changed",
            "The Khmer text changed since this result was prepared. Review it again.",
            {"current_source": source},
        )

    before = content_signature(cv_out(cv))
    now = utcnow_iso()
    _write_english(cv, field_key, english)
    _set_review(
        cv,
        field_key,
        source=source,
        english=english,
        result_type=payload.result_type,
        is_demo=payload.is_demo_output,
        approved=False,
        now=now,
    )
    _touch(cv, now)
    if cv.status == "Completed" and content_signature(cv_out(cv)) != before:
        cv.status = "Draft"
        cv.completed_at = None
    session.commit()
    session.refresh(cv)
    return cv_out(cv)


@router.post("/{cv_id}/translations/{field_key}/approve", response_model=CVOut)
def approve_translation(
    cv_id: str,
    field_key: str,
    session: Session = Depends(get_session),
) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    _validate_key(cv, field_key)
    row = get_review(cv, field_key)
    source = _current_source(cv, field_key)
    if row is None or not row.english_result.strip():
        raise ApiError(422, "nothing_to_approve", "There is no English result to approve.")
    # A profile written by `enrich` comes from the CV facts, not from a Khmer
    # snapshot, so it has an empty source and is still approvable. Anything else
    # with an empty source is a stale binding and must be linked again.
    generated_from_facts = (
        field_key == "contact-profile"
        and row.result_type == "ai"
        and row.source_snapshot == ""
    )
    if row.source_snapshot != source or (not source and not generated_from_facts):
        raise ApiError(
            409,
            "source_changed",
            "This result is not linked to the current Khmer text. Link it again before approving.",
        )
    now = utcnow_iso()
    row.approved_at = now
    row.state = "approved"
    row.updated_at = now
    _touch(cv, now)
    session.commit()
    session.refresh(cv)
    return cv_out(cv)


@router.post("/{cv_id}/translations/{field_key}/unlink", response_model=CVOut)
def unlink_translation(
    cv_id: str,
    field_key: str,
    session: Session = Depends(get_session),
) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    _validate_key(cv, field_key)
    row = get_review(cv, field_key)
    if row is not None:
        now = utcnow_iso()
        row.source_snapshot = ""
        row.approved_at = None
        row.state = "needs_review"
        row.updated_at = now
        _touch(cv, now)
        session.commit()
        session.refresh(cv)
    return cv_out(cv)


@router.post("/{cv_id}/translations/{field_key}/prototype-sample")
def generate_sample(
    cv_id: str,
    field_key: str,
    session: Session = Depends(get_session),
) -> dict:
    cv = get_cv_or_404(session, cv_id, write=True)
    _validate_key(cv, field_key)

    if field_key == "contact-name":
        return {
            "available": False,
            "message": (
                "Candidate names have no prototype sample. Use Translate name, or type "
                "the spelling the candidate confirms."
            ),
            "cv": None,
        }

    source = _current_source(cv, field_key)
    if not source:
        return {
            "available": False,
            "message": "Enter the Khmer text first. Nothing was generated.",
            "cv": None,
        }

    sample = prototype_sample(field_key, source)
    if sample.result_type != "prototype" or not sample.english_result.strip():
        return {
            "available": False,
            "message": UNAVAILABLE_MESSAGE,
            "cv": None,
        }

    before = content_signature(cv_out(cv))
    now = utcnow_iso()
    _write_english(cv, field_key, sample.english_result)
    _set_review(
        cv,
        field_key,
        source=source,
        english=sample.english_result,
        result_type="prototype",
        is_demo=True,
        approved=False,
        now=now,
    )
    _touch(cv, now)
    if cv.status == "Completed" and content_signature(cv_out(cv)) != before:
        cv.status = "Draft"
        cv.completed_at = None
    session.commit()
    session.refresh(cv)
    return {
        "available": True,
        "message": (
            "Prototype sample matched to this exact Khmer text. It is not a real "
            "translation and stays needs-review until approved."
        ),
        "cv": cv_out(cv).model_dump(),
    }


@router.post("/{cv_id}/translations/{field_key}/generate")
def generate_translation_result(
    cv_id: str,
    field_key: str,
    mode: str = "Professional",
    allow_sample: bool = False,
    session: Session = Depends(get_session),
) -> dict:
    """Generate English through the provider seam (Step 3).

    Returns the same envelope as the prototype route so a frontend can switch
    between them without branching. A rejected or failed generation returns
    ``available: false`` with the reason, never a half-written CV field.
    """
    cv = get_cv_or_404(session, cv_id, write=True)
    _validate_key(cv, field_key)
    if cv.archived_at:
        raise ApiError(409, "cv_archived", "This CV is archived. Restore it before editing.")

    source = _current_source(cv, field_key)
    if not source:
        return {
            "available": False,
            "message": "Enter the Khmer text first. Nothing was generated.",
            "cv": None,
        }

    result, message = generate_translation(field_key, source, mode, allow_sample=allow_sample)
    if result.result_type == "unavailable" or not result.english_result.strip():
        return {"available": False, "message": message, "cv": None}

    before = content_signature(cv_out(cv))
    now = utcnow_iso()
    _write_english(cv, field_key, result.english_result)
    _set_review(
        cv,
        field_key,
        source=source,
        english=result.english_result,
        result_type=result.result_type,
        is_demo=result.is_demo_output,
        approved=False,
        now=now,
    )
    _touch(cv, now)
    if cv.status == "Completed" and content_signature(cv_out(cv)) != before:
        cv.status = "Draft"
        cv.completed_at = None
    session.commit()
    session.refresh(cv)
    return {
        "available": True,
        "message": message,
        "english": result.english_result,
        "result_type": result.result_type,
        "cv": cv_out(cv).model_dump(),
    }
