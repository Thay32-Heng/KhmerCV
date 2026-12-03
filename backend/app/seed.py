"""Fictional demo data only.

Nothing in this file is a real candidate, employer, or contact. It exists so the
local app has something to open on a fresh database without importing any
browser data.
"""

from __future__ import annotations

import json
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from .khmer_detector import detect_garbled_khmer, source_names_khmer

from .models import (
    Certificate,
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

DEMO_EXPERIENCE_ONE = (
    "ធ្វើការជាជំនួយការសេវាអតិថិជននៅមជ្ឈមណ្ឌលគាំទ្រទន្លេ។ ទទួលសំណួររបស់ភ្ញៀវ "
    "កត់ត្រាព័ត៌មាន និងបញ្ជូនសំណើទៅក្រុមការងារ"
)
DEMO_EXPERIENCE_TWO = (
    "ធ្វើការជាជំនួយការរដ្ឋបាលនៅក្រុមហ៊ុនគំរូមេគង្គ។ រៀបចំឯកសារ កំណត់ពេលប្រជុំ "
    "និងជួយការងារការិយាល័យប្រចាំថ្ងៃ"
)


def seed_datasheet_jobs(session: Session) -> int:
    """Upsert clean company job listings from src/data/datasheetJobs.json."""
    catalog_path = Path(__file__).resolve().parents[2] / "src" / "data" / "datasheetJobs.json"
    if not catalog_path.exists():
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
        try:
            headcount = int(rec.get("headcount") or 1)
        except (TypeError, ValueError):
            headcount = 1

        combined = "\n".join(x for x in (title, responsibilities, summary, benefits) if x)
        # The guard exists to catch text a PDF extractor mangled. Curated records
        # are written by hand in English on purpose - a child of a Khmer document
        # has a Khmer file name and an English body - so the guard must not
        # second-guess them, or the roles never reach the database at all.
        curated = bool(rec.get("split_from") or rec.get("curated_added"))
        if not curated and detect_garbled_khmer(
            combined, expect_khmer=source_names_khmer(source_file)
        ):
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
                headcount=headcount if headcount > 0 else 1,
                location=location,
                work_type=work_type,
                summary=summary,
                category=category,
                salary=salary,
                benefits=benefits,
                responsibilities=responsibilities,
                source_file=source_file,
                active=True,
                created_at=now,
                updated_at=now,
            )
            session.add(listing)
            session.flush()
            replace_requirements(listing, JobRequirements.model_validate(rec.get("requirements") or {}))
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
            existing.updated_at = now
            replace_requirements(existing, JobRequirements.model_validate(rec.get("requirements") or {}))
            upserted += 1

    if upserted:
        session.commit()
    archive_split_parents(session, records)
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
