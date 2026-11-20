"""Job listings, explainable matching, and volunteer suggestions."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..auth import current_principal
from ..config import settings
from ..db import get_session
from ..errors import ApiError
from ..matching import calculate_match
from ..models import CV, JobListing, JobSuggestion
from ..schemas import CVOut, JobListingIn, JobListingOut, MatchResult
from ..service import _touch, job_to_out, replace_requirements
from ..util import new_id, utcnow_iso
from .common import cv_out, get_cv_or_404

router = APIRouter(prefix="/api", tags=["jobs"])


def _require_editable(listing: JobListing) -> None:
    if listing.is_demo or listing.source == "demo":
        raise ApiError(
            403,
            "demo_listing_readonly",
            "DEMO listings are fictional reference data and cannot be edited or archived.",
        )




def _owned_listing(session: Session, job_id: str) -> JobListing:
    """A volunteer listing is private to its owner; demo listings are shared."""
    listing = session.get(JobListing, job_id)
    principal = current_principal() if settings.auth_enabled else None
    if listing is None:
        raise ApiError(404, "job_not_found", "That listing does not exist.")
    if principal is not None and not principal.is_admin:
        if listing.is_demo:
            return listing
        if listing.owner_id != principal.id:
            raise ApiError(404, "job_not_found", "That listing does not exist.")
    return listing


@router.get("/jobs", response_model=list[JobListingOut])
def list_jobs(
    include_archived: bool = False,
    session: Session = Depends(get_session),
) -> list[JobListingOut]:
    principal = current_principal() if settings.auth_enabled else None
    statement = select(JobListing).order_by(JobListing.created_at)
    if not include_archived:
        statement = statement.where(JobListing.archived_at.is_(None))
    if principal is not None and not principal.is_admin:
        statement = statement.where(
            (JobListing.owner_id == principal.id) | (JobListing.is_demo.is_(True))
        )
    return [job_to_out(listing) for listing in session.scalars(statement)]


@router.post("/jobs", response_model=JobListingOut, status_code=201)
def create_job(payload: JobListingIn, session: Session = Depends(get_session)) -> JobListingOut:
    if not payload.title.strip() or not payload.company.strip():
        raise ApiError(
            422,
            "invalid_listing",
            "A listing needs a job title and a company name.",
        )
    now = utcnow_iso()
    principal = current_principal() if settings.auth_enabled else None
    listing = JobListing(
        id=new_id(),
        owner_id=principal.id if principal else None,
        source="volunteer",
        is_demo=False,
        title=payload.title.strip(),
        company=payload.company.strip(),
        location=payload.location.strip(),
        work_type=payload.work_type.strip(),
        summary=payload.summary.strip(),
        active=True,
        created_at=now,
        updated_at=now,
    )
    session.add(listing)
    session.flush()
    replace_requirements(listing, payload.requirements)
    session.commit()
    session.refresh(listing)
    return job_to_out(listing)


@router.put("/jobs/{job_id}", response_model=JobListingOut)
def update_job(
    job_id: str,
    payload: JobListingIn,
    session: Session = Depends(get_session),
) -> JobListingOut:
    listing = _owned_listing(session, job_id)
    _require_editable(listing)
    if not payload.title.strip() or not payload.company.strip():
        raise ApiError(422, "invalid_listing", "A listing needs a job title and a company name.")

    listing.title = payload.title.strip()
    listing.company = payload.company.strip()
    listing.location = payload.location.strip()
    listing.work_type = payload.work_type.strip()
    listing.summary = payload.summary.strip()
    listing.updated_at = utcnow_iso()
    replace_requirements(listing, payload.requirements)
    session.commit()
    session.refresh(listing)
    return job_to_out(listing)


@router.post("/jobs/{job_id}/archive", response_model=JobListingOut)
def archive_job(job_id: str, session: Session = Depends(get_session)) -> JobListingOut:
    listing = _owned_listing(session, job_id)
    _require_editable(listing)
    if not listing.archived_at:
        now = utcnow_iso()
        listing.archived_at = now
        listing.active = False
        listing.updated_at = now
        session.commit()
        session.refresh(listing)
    return job_to_out(listing)


@router.post("/jobs/{job_id}/restore", response_model=JobListingOut)
def restore_job(job_id: str, session: Session = Depends(get_session)) -> JobListingOut:
    listing = _owned_listing(session, job_id)
    _require_editable(listing)
    if listing.archived_at:
        listing.archived_at = None
        listing.active = True
        listing.updated_at = utcnow_iso()
        session.commit()
        session.refresh(listing)
    return job_to_out(listing)


@router.get("/cvs/{cv_id}/matches", response_model=list[MatchResult])
def matches_for_cv(cv_id: str, session: Session = Depends(get_session)) -> list[MatchResult]:
    cv = get_cv_or_404(session, cv_id)
    principal = current_principal() if settings.auth_enabled else None
    statement = select(JobListing).where(JobListing.archived_at.is_(None))
    if principal is not None and not principal.is_admin:
        statement = statement.where(
            (JobListing.owner_id == principal.id) | (JobListing.is_demo.is_(True))
        )
    listings = session.scalars(statement.order_by(JobListing.created_at)).all()
    out = cv_out(cv)
    return sorted(
        (calculate_match(out, job_to_out(listing)) for listing in listings),
        key=lambda result: result.percentage,
        reverse=True,
    )


@router.post("/cvs/{cv_id}/suggestions/{job_id}", response_model=CVOut)
def toggle_suggestion(
    cv_id: str,
    job_id: str,
    session: Session = Depends(get_session),
) -> CVOut:
    cv = get_cv_or_404(session, cv_id, write=True)
    listing = _owned_listing(session, job_id)

    existing = next((item for item in cv.suggestions if item.listing_id == job_id), None)
    if existing is not None:
        cv.suggestions.remove(existing)
    else:
        cv.suggestions.append(
            JobSuggestion(
                id=new_id(),
                cv_id=cv.id,
                listing_id=job_id,
                created_at=utcnow_iso(),
            )
        )
    _touch(cv, utcnow_iso())
    session.commit()
    session.refresh(cv)
    return cv_out(cv)
