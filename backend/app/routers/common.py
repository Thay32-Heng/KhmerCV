"""Shared route helpers: ownership checks and version conflicts."""

from __future__ import annotations

from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session, selectinload

from ..auth import Principal, current_principal
from ..config import settings
from ..errors import ApiError
from ..models import CV, FileAsset
from ..schemas import CVOut
from ..service import cv_to_out

# `cv_to_out()` walks every child collection of a CV. Loaded lazily that is one
# round trip per collection per row, which is fatal on a hosted database (70
# drafts x 10 queries x ~250 ms = a 30 second function timeout). These options
# turn the whole list into a fixed handful of queries regardless of row count.
# File *bytes* stay deferred: only certificate metadata is read here.
CV_LOAD_OPTIONS: tuple[Any, ...] = (
    selectinload(CV.experiences),
    selectinload(CV.education),
    selectinload(CV.skills),
    selectinload(CV.languages),
    selectinload(CV.certificates),
    selectinload(CV.references),
    selectinload(CV.translations),
    selectinload(CV.suggestions),
    selectinload(CV.owner),
    selectinload(CV.files).defer(FileAsset.data),
)


def _visible(cv: CV, principal: Principal | None) -> bool:
    if principal is None:
        if settings.auth_enabled:
            raise ApiError(401, "not_signed_in", "Sign in to continue.")
        return True  # auth disabled (local experiments only)
    # A released CV belongs to a deleted account. It is kept as a record for the
    # administrators (`delete_user` promises exactly that), not handed to every
    # volunteer who guesses its id.
    if cv.released_at is not None:
        return principal.is_admin
    # Signed-in users may read every CV. The separate write check below keeps
    # changes restricted to the owner and administrators.
    return True


def get_cv_or_404(session: Session, cv_id: str, *, write: bool = False) -> CV:
    cv = session.get(CV, cv_id, options=CV_LOAD_OPTIONS)
    principal = current_principal() if settings.auth_enabled else None
    # A CV the caller may not see is reported as missing, never as forbidden.
    if cv is None or not _visible(cv, principal):
        raise ApiError(404, "cv_not_found", "That CV does not exist in this library.")
    if write and principal is not None:
        owned = principal.is_admin or cv.owner_id == principal.id
        shared_demo = cv.owner_id is None and cv.is_demo and principal.is_admin
        if not owned and not shared_demo:
            raise ApiError(
                403,
                "not_your_cv",
                "This CV belongs to another account. Ask an administrator for access.",
            )
    return cv


def check_version(request: Request, cv: CV) -> None:
    """Optimistic concurrency: a stale wizard must never overwrite a newer CV."""
    raw = request.headers.get("if-match")
    if raw is None:
        return
    try:
        expected = int(raw.strip().strip('"'))
    except ValueError:
        raise ApiError(400, "invalid_version", "The If-Match header must be a CV version number.")
    if expected != cv.version:
        raise ApiError(
            409,
            "version_conflict",
            "This CV was saved elsewhere since it was opened. Reload it before saving.",
            {"current_version": cv.version},
        )


def cv_out(cv: CV) -> CVOut:
    url = f"/api/cvs/{cv.id}/photo" if cv.photo_file_id else None
    out = cv_to_out(cv, photo_url=url)
    principal = current_principal() if settings.auth_enabled else None
    out.can_edit = (
        not settings.auth_enabled
        or (
            principal is not None
            and (principal.is_admin or cv.owner_id == principal.id)
        )
    )
    if principal is not None:
        # Every volunteer can read the whole library, so each row says whose CV
        # it is; the dashboard and job matching filter by this owner email.
        out.owner_email = cv.owner.email if cv.owner is not None else None
    return out
