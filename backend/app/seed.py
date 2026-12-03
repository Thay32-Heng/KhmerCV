"""Fictional demo data only.

Nothing in this file is a real candidate, employer, or contact. It exists so the
local app has something to open on a fresh database without importing any
browser data.
"""

from __future__ import annotations

import hashlib
import json
import logging
from contextlib import contextmanager
from functools import wraps
from pathlib import Path
from typing import Callable, Iterator

from sqlalchemy import select, text
from sqlalchemy.engine import Connection
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from .company_keys import company_identity
from .khmer_detector import detect_garbled_khmer

from .models import (
    AppState,
    Certificate,
    Company,
    CV,
    Education,
    Experience,
    JobListing,
    JobRequirement,
    Language,
    ReferenceRow,
    Skill,
    TranslationReview,
)
from .schemas import JobRequirements
from .service import replace_requirements
from .util import new_id, utcnow_iso

logger = logging.getLogger("khmercv.seed")

DEMO_EXPERIENCE_ONE = (
    "ធ្វើការជាជំនួយការសេវាអតិថិជននៅមជ្ឈមណ្ឌលគាំទ្រទន្លេ។ ទទួលសំណួររបស់ភ្ញៀវ "
    "កត់ត្រាព័ត៌មាន និងបញ្ជូនសំណើទៅក្រុមការងារ"
)
DEMO_EXPERIENCE_TWO = (
    "ធ្វើការជាជំនួយការរដ្ឋបាលនៅក្រុមហ៊ុនគំរូមេគង្គ។ រៀបចំឯកសារ កំណត់ពេលប្រជុំ "
    "និងជួយការងារការិយាល័យប្រចាំថ្ងៃ"
)


CATALOG_STATE_KEY = "datasheet_catalog_fingerprint"

# Advisory-lock key for the catalog seed. Arbitrary but stable: two instances
# must agree on it, and it must not collide with another lock in this app.
SEED_LOCK_KEY = 4215991713


def _catalog_fingerprint(catalog_path: Path) -> str:
    return hashlib.sha256(catalog_path.read_bytes()).hexdigest()


@contextmanager
def _seed_lock(session: Session) -> Iterator[bool]:
    """Serialise the seed across serverless instances.

    Two cold starts that boot together used to both see "no fingerprint" and
    both insert the catalog. The loser died on ``job_listings_pkey`` inside
    ``lifespan``, and that instance answered every request with a failed
    startup until it was recycled — a volunteer uploading four CVs got one
    import and three dead requests, at random.

    A dedicated connection holds the lock: ``Session.commit()`` returns its
    connection to the pool, and an unlock issued on a different connection
    would leak the lock. On SQLite there is no second instance to race with.
    """
    bind = session.get_bind()
    if bind is None or bind.dialect.name != "postgresql":
        yield True
        return
    owns_connection = not isinstance(bind, Connection)
    connection = bind.connect() if owns_connection else bind
    acquired = False
    try:
        acquired = bool(
            connection.execute(
                text("SELECT pg_try_advisory_lock(:key)"), {"key": SEED_LOCK_KEY}
            ).scalar()
        )
        yield acquired
    finally:
        if acquired:
            try:
                connection.execute(
                    text("SELECT pg_advisory_unlock(:key)"), {"key": SEED_LOCK_KEY}
                )
            except Exception:  # pragma: no cover - a closing connection releases it
                logger.warning("Could not release the catalog seed lock", exc_info=True)
        if owns_connection:
            connection.close()


def _serialized_seed(function: Callable[..., int]) -> Callable[..., int]:
    @wraps(function)
    def wrapper(session: Session, *args: object, **kwargs: object) -> int:
        with _seed_lock(session) as acquired:
            if not acquired:
                # Someone else is seeding the same catalog right now. Their pass
                # makes this one unnecessary, and waiting would block a 60 s
                # function that has nothing useful to do.
                logger.info("Catalog seed already running in another instance; skipping.")
                return 0
            return function(session, *args, **kwargs)

    return wrapper


def _remember_catalog_fingerprint(session: Session, fingerprint: str) -> None:
    state = session.get(AppState, CATALOG_STATE_KEY)
    if state is None:
        session.add(
            AppState(
                key=CATALOG_STATE_KEY,
                value=fingerprint,
                updated_at=utcnow_iso(),
            )
        )
    else:
        state.value = fingerprint
        state.updated_at = utcnow_iso()
    session.commit()


@_serialized_seed
def seed_datasheet_jobs(session: Session, *, force: bool = False) -> int:
    """Upsert clean company job listings from src/data/datasheetJobs.json.

    The catalog only changes when a deploy ships a new file, but this used to
    replay all 271 upserts (and their requirement rows) on every boot, which
    dominated the serverless cold start. A fingerprint of the catalog bytes is
    stored in ``app_state``; an unchanged catalog skips the replay. ``force``
    re-runs it, which is what tests and a manual re-import need.

    Serialised with ``_serialized_seed``: concurrent boots must not both seed.
    """
    # The deployed function only contains this package, so the catalog is
    # mirrored to app/datasheet_catalog.json by
    # backend/scripts/split_multi_role_listings.py. The repo copy is still read
    # when running from a checkout.
    here = Path(__file__).resolve().parent
    catalog_path = here / "datasheet_catalog.json"
    if not catalog_path.exists():
        catalog_path = here.parents[1] / "src" / "data" / "datasheetJobs.json"
    if not catalog_path.exists():
        # This used to return 0 in silence. That is exactly how production sat at
        # 219 of 247 listings for days: the function bundle had no catalog, the
        # seed no-oped, and nothing in the logs said so.
        logger.error(
            "Job catalog not found (looked for %s and the repo copy). "
            "No employer listings were seeded.",
            here / "datasheet_catalog.json",
        )
        return 0
    fingerprint = _catalog_fingerprint(catalog_path)
    if not force:
        state = session.get(AppState, CATALOG_STATE_KEY)
        if state is not None and state.value == fingerprint:
            # Nothing changed since the last successful seed. The hide pass is
            # still cheap and keeps its promise, so run only that.
            archive_split_parents(session)
            return 0
    records = json.loads(catalog_path.read_text(encoding="utf-8"))
    if not isinstance(records, list) or not records:
        return 0

    now = utcnow_iso()
    upserted = 0
    for rec in records:
        job_id = str(rec.get("id") or "").strip()
        if not job_id:
            continue
        company = str(rec.get("company") or "").strip()
        title = str(rec.get("title") or "").strip()
        summary = str(rec.get("summary") or "").strip()
        responsibilities = str(rec.get("responsibilities") or "").strip()
        benefits = str(rec.get("benefits") or "").strip()
        source_file = str(rec.get("source_file") or "").strip()
        location = str(rec.get("location") or "").strip()
        work_type = str(rec.get("work_type") or "").strip()
        category = str(rec.get("category") or "").strip()
        salary = str(rec.get("salary") or "").strip()
        headcount: int | None = None
        if rec.get("headcount") is not None:
            try:
                headcount = max(1, int(rec["headcount"]))
            except (TypeError, ValueError):
                headcount = None

        combined = "\n".join(x for x in (title, responsibilities, summary, benefits) if x)
        # The guard catches Khmer text an extractor mangled. It must not demand
        # Khmer: a Khmer-language document is routinely read to English, and
        # asking for Khmer characters rejects every one of those listings.
        curated = bool(rec.get("split_from") or rec.get("curated_added"))
        if not curated and detect_garbled_khmer(combined):
            continue

        existing = session.get(JobListing, job_id)
        if existing is None:
            listing = JobListing(
                id=job_id,
                owner_id=None,
                source="company",
                is_demo=False,
                is_shared=True,
                company=company,
                title=title,
                headcount=headcount or 1,
                location=location,
                work_type=work_type,
                summary=summary,
                category=category,
                salary=salary,
                benefits=benefits,
                responsibilities=responsibilities,
                source_file=source_file,
                active=True,
                # The curated datasheet is the published catalog it always was;
                # only listings created through the admin UI start as drafts.
                published_at=now,
                requirements_reviewed_at=now,
                created_at=now,
                updated_at=now,
            )
            try:
                # A savepoint, not ``session.rollback()``: a full rollback would
                # discard every listing this pass already flushed, and the
                # fingerprint written at the end would then tell the next boot
                # the catalog is complete when it is not. The insert happens
                # inside the savepoint so the failure can be undone without
                # poisoning the rest of the transaction.
                with session.begin_nested():
                    session.add(listing)
                    session.flush()
                    # Requirements share the savepoint: their own key can collide
                    # too, and an exception escaping here would poison the rest
                    # of the pass and leave the fingerprint unwritten.
                    replace_requirements(
                        listing, JobRequirements.model_validate(rec.get("requirements") or {})
                    )
            except IntegrityError:
                # The advisory lock above makes this unreachable in practice;
                # it stays because a failed boot in a lambda is not a slow
                # feature, it is an outage. The row is only "kept" when it is
                # actually there: a failure in the requirements (restored by the
                # savepoint) leaves this listing absent, and counting it would
                # let the fingerprint claim a catalog that is short.
                session.expire_all()
                if session.get(JobListing, job_id) is not None:
                    logger.warning(
                        "Catalog row %s was inserted by another instance; keeping it.",
                        job_id,
                    )
                    upserted += 1
                else:
                    logger.warning(
                        "Catalog row %s could not be written; leaving it for the next boot.",
                        job_id,
                    )
                continue
            # `replace_requirements` stamps the review only when the requirement
            # signature is unchanged, and a brand-new row has no stored one. The
            # catalog is curated, so it is reviewed; without this the whole
            # seeded feed was live but unreviewed and returned 0 CV matches.
            listing.published_at = now
            listing.requirements_reviewed_at = now
            upserted += 1
        else:
            existing.owner_id = None
            existing.source = "company"
            existing.is_shared = True
            # A curated record can genuinely not know a field - the source sheet
            # prints no salary, or the roles share one work type. Writing that
            # blank would erase what production already holds, so an empty value
            # means "keep the stored one".
            existing.company = company or existing.company
            existing.title = title or existing.title
            existing.location = location or existing.location
            existing.work_type = work_type or existing.work_type
            existing.summary = summary or existing.summary
            existing.category = category or existing.category
            existing.salary = salary or existing.salary
            existing.benefits = benefits or existing.benefits
            existing.responsibilities = responsibilities or existing.responsibilities
            existing.source_file = source_file or existing.source_file
            if headcount:
                existing.headcount = headcount
            # The catalog is the source of truth for a curated row, so a row it
            # declares visible cannot stay hidden for ever because one boot ran
            # while the role was briefly missing from the curation. An archive an
            # administrator made is different: the seed re-asserts the catalog's
            # visibility, not its own, so it must never undo a human's decision.
            if curated and existing.archived_at is not None and not existing.admin_archived:
                existing.archived_at = None
                existing.active = True
            existing.updated_at = now
            replace_requirements(existing, JobRequirements.model_validate(rec.get("requirements") or {}))
            # A deploy that changes a catalog requirement clears the review.
            # The catalog is curated, so a published row keeps it instead of
            # silently dropping out of matching. The seed never *publishes* a
            # row: an admin's Unpublish has to survive the next boot.
            if existing.published_at is not None and not existing.requirements_reviewed_at:
                existing.requirements_reviewed_at = now
            upserted += 1

    if upserted:
        session.commit()
    archive_split_parents(session, records)
    if upserted:
        _remember_catalog_fingerprint(session, fingerprint)
    return upserted


def archive_split_parents(session: Session, records: list[dict] | None = None) -> int:
    """Hide a document once a listing exists for every role on it.

    The row is kept, not deleted: existing matches point at it, and a suggestion
    to a hidden listing is filtered out rather than broken.

    The gate reads the database, not the catalog. ``seed_datasheet_jobs`` skips a
    record the garbled-Khmer guard rejects, so an id can be present in the JSON
    with no row behind it; hiding the parent then takes the only visible copy of
    those roles off the site. The same gate retires stale rows left by the old
    one-document-one-row import.
    """
    from .job_role_splits import ROLE_SPLITS, STALE_LISTINGS, declared_child_ids

    def live(listing_id: str) -> bool:
        row = session.get(JobListing, listing_id)
        return row is not None and row.archived_at is None

    now = utcnow_iso()
    hidden: list[str] = []
    for parent_id, roles in ROLE_SPLITS.items():
        if not roles:
            continue
        if all(live(f"{parent_id}-{role['slug']}") for role in roles):
            hidden.append(parent_id)
    for stale_id, replacements in STALE_LISTINGS.items():
        if replacements and all(live(item) for item in replacements):
            hidden.append(stale_id)

    # A role retracted from the curation leaves its child row behind. It is not
    # in the catalog any more, so nothing else would ever hide it.
    declared = declared_child_ids()
    for row in session.query(JobListing).filter(JobListing.id.like("ds-%")).all():
        if row.id in declared:
            continue
        if any(row.id.startswith(f"{parent_id}-") for parent_id in ROLE_SPLITS):
            hidden.append(row.id)

    archived = 0
    for listing_id in dict.fromkeys(hidden):
        listing = session.get(JobListing, listing_id)
        if listing is not None and listing.archived_at is None:
            listing.archived_at = now
            # The admin archive route clears both flags; leaving ``active`` set
            # made a hidden listing read as active-but-archived to clients.
            listing.active = False
            listing.updated_at = now
            archived += 1
    if archived:
        session.commit()
    return archived


def seed_demo_cv(session: Session) -> str:
    """Create one fictional demo CV if the database has none."""
    existing = session.scalars(select(CV).where(CV.is_demo.is_(True))).first()
    if existing is not None:
        return existing.id

    now = utcnow_iso()
    cv = CV(
        id="demo-sokha-chan",
        status="Completed",
        template="modern",
        wizard_step=0,
        is_demo=True,
        version=1,
        created_at=now,
        updated_at=now,
        completed_at=now,
        name_km="ចាន់ សុខា",
        name_en="SOKHA CHAN",
        position_km="ជំនួយការសេវាអតិថិជន",
        position_en="Customer Service Assistant",
        phone="012 345 678",
        email="sokha.chan@example.com",
        birth_date="2000-01-01",
        gender="Female",
        address_km="អាសយដ្ឋានគំរូ រាជធានីភ្នំពេញ",
        address_en="Fictional address, Phnom Penh",
        photo_position_y=50,
        photo_position_x=50,
        photo_zoom=1.0,
        photo_crop_confirmed=False,
        photo_consent_given=False,
    )
    session.add(cv)
    session.flush()

    experiences = [
        (
            "demo-exp-1",
            "ជំនួយការសេវាអតិថិជន",
            "Customer Service Assistant",
            "Tonle Support Center (Fictional)",
            "2023",
            "2025",
            DEMO_EXPERIENCE_ONE,
            "Responded to customer questions.\nRecorded customer information.\n"
            "Forwarded requests to the appropriate team.",
        ),
        (
            "demo-exp-2",
            "ជំនួយការរដ្ឋបាល",
            "Administrative Assistant",
            "Mekong Sample Services (Fictional)",
            "2021",
            "2023",
            DEMO_EXPERIENCE_TWO,
            "Organized office documents.\nScheduled meetings.\n"
            "Supported daily office administration.",
        ),
    ]
    for position, (
        exp_id,
        title_km,
        title_en,
        company,
        start,
        end,
        description_km,
        description_en,
    ) in enumerate(experiences):
        cv.experiences.append(
            Experience(
                id=exp_id,
                cv_id=cv.id,
                position=position,
                title_km=title_km,
                title_en=title_en,
                company=company,
                location="Phnom Penh",
                start=start,
                end=end,
                current=False,
                description_km=description_km,
                description_en=description_en,
            )
        )
        cv.translations.append(
            TranslationReview(
                id=new_id(),
                cv_id=cv.id,
                field_key=f"experience:{exp_id}",
                source_snapshot=description_km.strip(),
                english_result=description_en,
                result_type="prototype",
                state="approved",
                is_demo_output=True,
                approved_at=now,
                created_at=now,
                updated_at=now,
            )
        )

    cv.education.append(
        Education(
            id="demo-edu-1",
            cv_id=cv.id,
            position=0,
            institution="Phnom Penh Community School (Fictional)",
            level="Grade 12",
            field="General Studies",
            start="2015",
            end="2018",
            description="",
        )
    )
    for position, name in enumerate(["Customer service", "Teamwork", "Record keeping"]):
        cv.skills.append(Skill(id=new_id(), cv_id=cv.id, position=position, lang="en", name=name))
    for position, name in enumerate(["សេវាអតិថិជន", "ការងារក្រុម", "ការកត់ត្រាឯកសារ"]):
        cv.skills.append(
            Skill(id=new_id(), cv_id=cv.id, position=position + 3, lang="km", name=name)
        )
    cv.languages.append(
        Language(id=new_id(), cv_id=cv.id, position=0, name="Khmer", proficiency="Native")
    )
    cv.languages.append(
        Language(id=new_id(), cv_id=cv.id, position=1, name="English", proficiency="Intermediate")
    )
    cv.certificates.append(
        Certificate(
            id="demo-cert-1",
            cv_id=cv.id,
            position=0,
            name="Customer Service Basics",
            organization="Fictional Training Center",
            date="2022",
            description="Short course completed for demonstration only.",
            confirmed=False,
        )
    )
    cv.references.append(
        ReferenceRow(
            id="demo-ref-1",
            cv_id=cv.id,
            position=0,
            name="Demo Reference",
            relation="Former supervisor (fictional)",
            organization="Tonle Support Center (Fictional)",
            phone="010 000 000",
            email="reference@example.com",
        )
    )

    contact_rows = [
        (
            "contact-name",
            cv.name_km,
            cv.name_en,
            "manual",
        ),
        (
            "contact-position",
            cv.position_km,
            cv.position_en,
            "prototype",
        ),
        (
            "contact-address",
            cv.address_km,
            cv.address_en,
            "prototype",
        ),
    ]
    for key, source, english, result_type in contact_rows:
        cv.translations.append(
            TranslationReview(
                id=new_id(),
                cv_id=cv.id,
                field_key=key,
                source_snapshot=source.strip(),
                english_result=english,
                result_type=result_type,
                state="approved",
                is_demo_output=result_type == "prototype",
                approved_at=now,
                created_at=now,
                updated_at=now,
            )
        )

    session.commit()
    return cv.id


def link_listings_to_companies(session: Session) -> int:
    """Adopt listings created before companies existed.

    Matches on the same normalised key the browser uses, so ``VINH & CO`` and
    ``VINH and CO., Ltd`` share one employer row. Idempotent: linked rows are
    skipped, and a company is only created for a key that has no row yet.
    """
    known: dict[str, Company] = {
        company.canonical_key: company
        for company in session.scalars(select(Company))
        if company.canonical_key
    }
    orphan_names = session.scalars(
        select(JobListing.company)
        .where(JobListing.company_id.is_(None))
        .distinct()
    ).all()
    if not orphan_names:
        return 0

    now = utcnow_iso()
    created = 0
    by_name: dict[str, Company] = {}
    for raw_name in orphan_names:
        name = (raw_name or "").strip()
        if not name:
            continue
        identity = company_identity(name)
        company = known.get(identity)
        if company is None:
            company = Company(
                id=new_id(),
                name=name,
                canonical_key=identity,
                created_at=now,
                updated_at=now,
            )
            session.add(company)
            session.flush()
            if identity:
                known[identity] = company
            created += 1
        by_name[name] = company

    for listing in session.scalars(
        select(JobListing).where(JobListing.company_id.is_(None))
    ):
        company = by_name.get((listing.company or "").strip())
        if company is not None:
            listing.company_id = company.id

    session.commit()
    if created:
        logger.info("Linked existing job listings to %s new company rows.", created)
    return created

