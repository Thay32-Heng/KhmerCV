"""Employers: profile, listings, and the explicit draft/live switch."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..auth import current_principal
from ..company_keys import company_identity
from ..config import settings
from ..db import get_session
from ..errors import ApiError
from ..models import Company, JobListing
from ..schemas import (
    CompanyCreateIn,
    CompanyDetailOut,
    CompanyListingsIn,
    CompanyOut,
    JobListingCreate,
)
from ..service import job_to_out, replace_requirements
from ..util import new_id, utcnow_iso

router = APIRouter(prefix="/api", tags=["companies"])

MAX_LISTINGS_PER_REQUEST = 100


def _principal():
    return current_principal() if settings.auth_enabled else None


def _require_admin() -> None:
    principal = _principal()
    if principal is not None and not principal.is_admin:
        raise ApiError(
            403,
            "admin_only",
            "Only an administrator can manage company listings.",
        )


def _company_or_404(session: Session, company_id: str) -> Company:
    company = session.get(Company, company_id)
    if company is None:
        raise ApiError(404, "company_not_found", "That company does not exist.")
    return company


def _empty_counts() -> dict[str, int]:
    return {"total": 0, "live": 0, "draft": 0, "archived": 0}


def _status_counts(
    session: Session, company_ids: list[str], *, published_only: bool = False
) -> dict[str, dict[str, int]]:
    """One pass over the small listing table instead of one query per company.

    ``published_only`` is what a non-administrator may see: nothing archived and
    nothing unpublished, so drafts cannot be inferred from the counts.
    """
    counts = {company_id: _empty_counts() for company_id in company_ids}
    if not company_ids:
        return counts
    statement = select(
        JobListing.company_id,
        JobListing.published_at,
        JobListing.archived_at,
    ).where(JobListing.company_id.in_(company_ids))
    if published_only:
        statement = statement.where(
            JobListing.archived_at.is_(None),
            JobListing.published_at.is_not(None),
        )
    for company_id, published_at, archived_at in session.execute(statement).all():
        if company_id is None:
            continue
        bucket = counts.get(company_id)
        if bucket is None:
            continue
        bucket["total"] += 1
        if archived_at:
            bucket["archived"] += 1
        elif published_at is None:
            bucket["draft"] += 1
        else:
            bucket["live"] += 1
    return counts


def _company_status(company: Company, counts: dict[str, int]) -> str:
    if company.archived_at:
        return "archived"
    if counts["live"] > 0:
        return "live"
    if counts["draft"] > 0:
        return "draft"
    if counts["archived"] > 0:
        return "archived"
    return "draft"


def _company_out(company: Company, counts: dict[str, int]) -> CompanyOut:
    return CompanyOut(
        id=company.id,
        name=company.name,
        canonical_key=company.canonical_key,
        introduction=company.introduction,
        address=company.address,
        contact=company.contact,
        working_conditions=company.working_conditions,
        created_at=company.created_at,
        updated_at=company.updated_at,
        archived_at=company.archived_at,
        status=_company_status(company, counts),  # type: ignore[arg-type]
        total_listings=counts["total"],
        live_count=counts["live"],
        draft_count=counts["draft"],
        archived_count=counts["archived"],
    )


def _visible_listings(company: Company, principal) -> list[JobListing]:
    """Admins see every listing; everyone else only live (or their own) rows.

    Archived rows are never shown to a volunteer, even if they were published
    before the company or the listing was taken off the list.
    """
    listings = sorted(company.listings, key=lambda item: item.created_at)
    if principal is not None and not principal.is_admin:
        listings = [
            item
            for item in listings
            if item.archived_at is None
            and (
                item.published_at is not None
                or (item.owner_id is not None and item.owner_id == principal.id)
            )
        ]
    return listings


def _company_detail(session: Session, company: Company) -> CompanyDetailOut:
    loaded = session.scalar(
        select(Company)
        .options(selectinload(Company.listings).selectinload(JobListing.requirements))
        .where(Company.id == company.id)
    )
    if loaded is None:
        raise ApiError(404, "company_not_found", "That company does not exist.")
    company = loaded
    principal = _principal()
    include_source = principal is not None and principal.is_admin
    listings = _visible_listings(company, principal)
    if principal is not None and not principal.is_admin and not listings:
        # A draft-only employer is not public yet; saying it exists would leak
        # the profile the directory is hiding.
        raise ApiError(404, "company_not_found", "That company does not exist.")
    counts = _empty_counts()
    for item in listings:
        counts["total"] += 1
        if item.archived_at:
            counts["archived"] += 1
        elif item.published_at is None:
            counts["draft"] += 1
        else:
            counts["live"] += 1
    base = _company_out(company, counts)
    return CompanyDetailOut(
        **base.model_dump(),
        listings=[
            job_to_out(item, include_source_file=include_source) for item in listings
        ],
    )


def _new_listing(
    session: Session,
    company: Company,
    payload: JobListingCreate,
    now: str,
) -> JobListing:
    if not payload.title.strip():
        raise ApiError(
            422,
            "invalid_listing",
            "Every scanned position needs a job title.",
        )
    # A retried request replays the same client IDs. Returning the row it
    # already created keeps the scan idempotent instead of failing on a
    # duplicate primary key.
    if payload.client_id:
        existing = session.get(JobListing, payload.client_id)
        if existing is not None:
            return existing
    listing = JobListing(
        id=payload.client_id or new_id(),
        company_id=company.id,
        owner_id=None,
        source="company",
        is_demo=False,
        is_shared=True,
        source_file=(payload.source_file or "").strip(),
        level=payload.level,
        company=company.name,
        title=payload.title.strip(),
        headcount=payload.headcount,
        location=payload.location.strip(),
        work_type=payload.work_type.strip(),
        summary=payload.summary.strip(),
        category=payload.category.strip(),
        salary=payload.salary.strip(),
        benefits=payload.benefits.strip(),
        responsibilities=payload.responsibilities.strip(),
        active=True,
        # A scan is a draft until an administrator publishes it.
        published_at=None,
        created_at=now,
        updated_at=now,
    )
    session.add(listing)
    session.flush()
    replace_requirements(listing, payload.requirements)
    return listing


@router.get("/companies", response_model=list[CompanyOut])
def list_companies(
    status: str = "all",
    include_archived: bool = False,
    session: Session = Depends(get_session),
) -> list[CompanyOut]:
    if status not in ("all", "live", "draft", "archived"):
        raise ApiError(
            422,
            "invalid_company_status",
            "Use status=all, live, draft or archived.",
        )
    companies = session.scalars(select(Company).order_by(Company.name)).all()
    principal = _principal()
    is_admin = principal is None or principal.is_admin
    # A volunteer's view is built only from live rows, so a draft-only employer
    # never appears and its draft count cannot be inferred.
    counts = _status_counts(
        session,
        [company.id for company in companies],
        published_only=not is_admin,
    )

    out: list[CompanyOut] = []
    for company in companies:
        bucket = counts.get(company.id, _empty_counts())
        if company.archived_at and not include_archived and status != "archived":
            continue
        if not is_admin and company.archived_at:
            continue
        if status == "live" and bucket["live"] == 0:
            continue
        if status == "draft" and bucket["draft"] == 0:
            continue
        if status == "archived" and not (
            company.archived_at or bucket["archived"] > 0
        ):
            continue
        if not is_admin and bucket["total"] == 0:
            continue
        out.append(_company_out(company, bucket))
    return out


@router.post("/companies", response_model=CompanyDetailOut, status_code=201)
def create_company(
    payload: CompanyCreateIn,
    response: Response,
    session: Session = Depends(get_session),
) -> CompanyDetailOut:
    """Create an employer and every job description scanned for it.

    Listings are born as drafts: nothing reaches matching until an administrator
    publishes it.
    """
    _require_admin()
    if len(payload.listings) > MAX_LISTINGS_PER_REQUEST:
        raise ApiError(
            422,
            "too_many_listings",
            f"Add at most {MAX_LISTINGS_PER_REQUEST} positions at a time.",
        )
    if payload.client_id:
        existing = session.get(Company, payload.client_id)
        if existing is not None:
            response.status_code = 200
            return _company_detail(session, existing)

    name = payload.name.strip()
    if not name:
        raise ApiError(422, "invalid_company", "A company needs a name.")
    identity = company_identity(name)
    if identity:
        clash = session.scalar(
            select(Company).where(Company.canonical_key == identity)
        )
        if clash is not None and clash.id != payload.client_id:
            raise ApiError(
                409,
                "company_exists",
                f"{clash.name} is already in the company list.",
                {"company_id": clash.id, "name": clash.name},
            )

    now = utcnow_iso()
    company = Company(
        id=payload.client_id or new_id(),
        name=name,
        canonical_key=identity,
        introduction=payload.introduction.strip(),
        address=payload.address.strip(),
        contact=payload.contact.strip(),
        working_conditions=payload.working_conditions.strip(),
        created_at=now,
        updated_at=now,
    )
    session.add(company)
    session.flush()
    for item in payload.listings:
        _new_listing(session, company, item, now)
    session.commit()
    return _company_detail(session, company)


@router.get("/companies/{company_id}", response_model=CompanyDetailOut)
def get_company(
    company_id: str,
    session: Session = Depends(get_session),
) -> CompanyDetailOut:
    return _company_detail(session, _company_or_404(session, company_id))


@router.put("/companies/{company_id}", response_model=CompanyDetailOut)
def update_company(
    company_id: str,
    payload: CompanyCreateIn,
    session: Session = Depends(get_session),
) -> CompanyDetailOut:
    _require_admin()
    company = _company_or_404(session, company_id)
    name = payload.name.strip()
    if not name:
        raise ApiError(422, "invalid_company", "A company needs a name.")

    identity = company_identity(name)
    if identity and identity != company.canonical_key:
        clash = session.scalar(
            select(Company).where(
                Company.canonical_key == identity, Company.id != company.id
            )
        )
        if clash is not None:
            raise ApiError(
                409,
                "company_exists",
                f"{clash.name} is already in the company list.",
                {"company_id": clash.id, "name": clash.name},
            )

    now = utcnow_iso()
    if name != company.name:
        company.name = name
        company.canonical_key = identity
        # Keep the denormalised listing name in step, or the matching pages
        # would keep grouping this employer under the old spelling.
        for listing in session.scalars(
            select(JobListing).where(JobListing.company_id == company.id)
        ):
            listing.company = name
            listing.updated_at = now
    company.introduction = payload.introduction.strip()
    company.address = payload.address.strip()
    company.contact = payload.contact.strip()
    company.working_conditions = payload.working_conditions.strip()
    company.updated_at = now
    session.commit()
    return _company_detail(session, company)


@router.post("/companies/{company_id}/listings", response_model=CompanyDetailOut)
def add_company_listings(
    company_id: str,
    payload: CompanyListingsIn,
    session: Session = Depends(get_session),
) -> CompanyDetailOut:
    _require_admin()
    company = _company_or_404(session, company_id)
    if company.archived_at:
        raise ApiError(
            409,
            "company_archived",
            "Restore this company before adding positions to it.",
        )
    if len(payload.listings) > MAX_LISTINGS_PER_REQUEST:
        raise ApiError(
            422,
            "too_many_listings",
            f"Add at most {MAX_LISTINGS_PER_REQUEST} positions at a time.",
        )
    now = utcnow_iso()
    for item in payload.listings:
        _new_listing(session, company, item, now)
    company.updated_at = now
    session.commit()
    return _company_detail(session, company)


def _company_listings(session: Session, company_id: str) -> list[JobListing]:
    return list(
        session.scalars(
            select(JobListing)
            .options(selectinload(JobListing.requirements))
            .where(JobListing.company_id == company_id)
        )
    )


@router.post("/companies/{company_id}/publish", response_model=CompanyDetailOut)
def publish_company(
    company_id: str,
    session: Session = Depends(get_session),
) -> CompanyDetailOut:
    """Publish every draft listing under this company.

    A listing with no requirements cannot be published: it would appear in
    matching with nothing to compare a CV against.
    """
    _require_admin()
    company = _company_or_404(session, company_id)
    if company.archived_at:
        raise ApiError(
            409,
            "company_archived",
            "Restore this company before publishing its positions.",
        )
    drafts = [
        listing
        for listing in _company_listings(session, company.id)
        if listing.archived_at is None and listing.published_at is None
    ]
    missing = [
        listing
        for listing in drafts
        if not any(item.value.strip() for item in listing.requirements)
    ]
    if missing:
        raise ApiError(
            422,
            "job_requirements_empty",
            "Every position needs at least one reviewed requirement before it can go live.",
            {"titles": [listing.title for listing in missing]},
        )

    now = utcnow_iso()
    for listing in drafts:
        listing.published_at = now
        if not listing.requirements_reviewed_at:
            listing.requirements_reviewed_at = now
        listing.updated_at = now
    company.updated_at = now
    session.commit()
    return _company_detail(session, company)


@router.post("/companies/{company_id}/archive", response_model=CompanyDetailOut)
def archive_company(
    company_id: str,
    session: Session = Depends(get_session),
) -> CompanyDetailOut:
    _require_admin()
    company = _company_or_404(session, company_id)
    if company.archived_at:
        return _company_detail(session, company)
    now = utcnow_iso()
    company.archived_at = now
    company.updated_at = now
    for listing in _company_listings(session, company.id):
        # Every row under the company now carries a human's intent, including one
        # that a seed pass had already hidden: the seed must not hand any of them
        # back on the next boot.
        listing.admin_archived = True
        if listing.archived_at is None:
            listing.archived_at = now
            listing.active = False
            listing.updated_at = now
    session.commit()
    return _company_detail(session, company)


@router.post("/companies/{company_id}/restore", response_model=CompanyDetailOut)
def restore_company(
    company_id: str,
    session: Session = Depends(get_session),
) -> CompanyDetailOut:
    _require_admin()
    company = _company_or_404(session, company_id)
    archived_at = company.archived_at
    if not archived_at:
        return _company_detail(session, company)
    now = utcnow_iso()
    company.archived_at = None
    company.updated_at = now
    # Only the listings archived with the company come back. A listing the admin
    # archived earlier keeps its own state — its timestamp differs from the
    # company's, except in the 1 ms case where both calls land in the same
    # millisecond, which would resurrect it with the company.
    for listing in _company_listings(session, company.id):
        if listing.archived_at == archived_at:
            listing.archived_at = None
            listing.admin_archived = False
            listing.active = True
            listing.updated_at = now
    session.commit()
    return _company_detail(session, company)


__all__ = ["router", "MAX_LISTINGS_PER_REQUEST"]
