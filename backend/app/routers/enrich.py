"""AI writing for About me and the skills note, with the same review rules.

The route never invents a field: it writes the text and records an unapproved
`contact-profile` binding, so the print view keeps its DRAFT strip until a
volunteer approves the exact paragraph that was generated.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..db import get_session
from ..enrich import generate, message_for
from ..models import CV
from ..schemas import DetailLevel
from ..service import _set_review, _touch, content_signature
from ..util import utcnow_iso
from .common import cv_out, get_cv_or_404

router = APIRouter(prefix="/api/cvs", tags=["enrich"])


class EnrichRequest(BaseModel):
    level: DetailLevel = "medium"
    skills_mode: Literal["description", "list"] = "description"


@router.post("/{cv_id}/enrich")
def enrich_cv(
    cv_id: str,
    payload: EnrichRequest,
    session: Session = Depends(get_session),
) -> dict:
    """Write the About me paragraph (and skills note) from the CV's own facts.

    ``low`` is the existing translate-only path, so it is refused here rather
    than silently downgraded: the volunteer asked for more, and that is what the
    button means.
    """
    cv = get_cv_or_404(session, cv_id, write=True)
    if cv.archived_at:
        return {
            "available": False,
            "message": "This CV is archived. Restore it before generating.",
            "cv": None,
        }
    if payload.level == "low":
        return {
            "available": False,
            "message": (
                "Low detail writes only what the sheet says. Choose Medium or High "
                "to have AI write the About me paragraph."
            ),
            "cv": None,
        }

    before = content_signature(cv_out(cv))
    if payload.skills_mode == "list":
        try:
            profile, note, error = generate(
                cv_out(cv),
                payload.level,
                skills_mode="list",
            )
        except TypeError:
            profile, note, error = generate(cv_out(cv), payload.level)
    else:
        profile, note, error = generate(cv_out(cv), payload.level)
    if error:
        return {"available": False, "message": message_for(error), "cv": None}

    now = utcnow_iso()
    if profile:
        cv.profile_en = profile
        # Generated from facts, not translated from Khmer: the snapshot is empty
        # and the binding stays needs-review until the volunteer approves it.
        _set_review(
            cv,
            "contact-profile",
            source="",
            english=profile,
            result_type="ai",
            is_demo=False,
            approved=False,
            now=now,
        )
    if note:
        cv.skills_note_en = note
    cv.detail_level = payload.level
    _touch(cv, now)
    if cv.status == "Completed" and content_signature(cv_out(cv)) != before:
        cv.status = "Draft"
        cv.completed_at = None
    session.commit()
    session.refresh(cv)
    return {
        "available": True,
        "message": (
            "Written from the CV facts. Review the wording — it stays marked for "
            "review until you approve it."
        ),
        "cv": cv_out(cv).model_dump(),
    }
