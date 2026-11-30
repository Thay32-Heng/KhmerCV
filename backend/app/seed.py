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

from .khmer_detector import detect_garbled_khmer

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

DEMO_JOBS: list[tuple[str, str, str, str, str, str, JobRequirements]] = [
    (
        "demo-job-customer-support",
        "Customer Support Assistant",
        "Tonle Digital Support Co. (Fictional)",
        "Phnom Penh",
        "Full-time · Demo listing",
        "Support customer questions, record service requests, and coordinate follow-up with an internal team.",
        JobRequirements(
            skills=["Communication", "Teamwork", "Time Management"],
            experience=["Customer Service"],
            education=["Grade 12"],
            languages=["Khmer", "English"],
        ),
    ),
    (
        "demo-job-admin-assistant",
        "Administrative Assistant",
        "Mekong Office Works (Fictional)",
        "Phnom Penh",
        "Full-time · Demo listing",
        "Organize documents, schedule meetings, and provide practical support for daily office administration.",
        JobRequirements(
            skills=["Attention to Detail", "Time Management", "Responsibility"],
            experience=["Administrative"],
            education=["Grade 12"],
            languages=["Khmer"],
        ),
    ),
    (
        "demo-job-operations",
        "Operations Support Assistant",
        "Angkor Community Logistics (Fictional)",
        "Siem Reap",
        "Full-time · Demo listing",
        "Help maintain daily records, communicate with team members, and support basic logistics coordination.",
        JobRequirements(
            skills=["Teamwork", "Problem-Solving", "Adaptability"],
            experience=["Operations", "Logistics"],
            education=["Grade 12"],
            languages=["Khmer", "English"],
        ),
    ),
    (
        "demo-job-language-support",
        "Korean Language Support Assistant",
        "Lotus Language Services (Fictional)",
        "Phnom Penh",
        "Contract · Demo listing",
        "Assist with basic Korean-language communication and help organize translated office information.",
        JobRequirements(
            skills=["Communication", "Attention to Detail"],
            experience=["Translation", "Customer Service"],
            education=["Short Course"],
            languages=["Khmer", "Korean"],
        ),
    ),
]


def seed_demo_jobs(session: Session) -> int:
    """Insert the fictional demo listings once. Returns how many were added."""
    existing = session.scalars(
        select(JobListing).where(JobListing.is_demo.is_(True))
    ).all()
    if existing:
        return 0
    now = utcnow_iso()
    for index, (job_id, title, company, location, work_type, summary, requirements) in enumerate(
        DEMO_JOBS
    ):
        listing = JobListing(
            id=job_id,
            source="demo",
            is_demo=True,
            title=title,
            company=company,
            location=location,
            work_type=work_type,
            summary=summary,
            active=True,
            created_at=now,
            updated_at=now,
        )
        session.add(listing)
        session.flush()
        replace_requirements(listing, requirements)
        for position, item in enumerate(listing.requirements):
            item.position = position + index * 10
    session.commit()
    return len(DEMO_JOBS)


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

        combined = "\n".join(x for x in (title, responsibilities, summary, benefits) if x)
        if detect_garbled_khmer(combined, expect_khmer="khmer" in source_file.lower()):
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
                headcount=1,
                location=str(rec.get("location") or "").strip(),
                work_type=str(rec.get("work_type") or "").strip(),
                summary=summary,
                category=str(rec.get("category") or "").strip(),
                salary=str(rec.get("salary") or "").strip(),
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
            existing.company = company
            existing.title = title
            existing.location = str(rec.get("location") or "").strip()
            existing.work_type = str(rec.get("work_type") or "").strip()
            existing.summary = summary
            existing.category = str(rec.get("category") or "").strip()
            existing.salary = str(rec.get("salary") or "").strip()
            existing.benefits = benefits
            existing.responsibilities = responsibilities
            existing.source_file = source_file
            existing.updated_at = now
            replace_requirements(existing, JobRequirements.model_validate(rec.get("requirements") or {}))
            upserted += 1

    if upserted:
        session.commit()
    return upserted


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
