"""Serialization and write rules shared by the CV routes.

The important behaviours live here so every entry point obeys the same rules:

* a step change never edits CV content;
* editing Khmer unlinks the English result but never deletes it;
* editing English rebinds it as a manual result and drops the approval;
* an approval only counts while the binding matches the current Khmer text.
"""

from __future__ import annotations

from typing import cast
from sqlalchemy.orm import Session, object_session

from .models import (
    CV,
    FileAsset,
    JobListing,
    JobRequirement,
    ReferenceRow,
    Skill,
    TranslationReview,
)
from .models import (
    Certificate as CertificateRow,
)
from .models import (
    Education as EducationRow,
)
from .models import (
    Experience as ExperienceRow,
)
from .models import (
    Language as LanguageRow,
)
from .schemas import (
    Certificate,
    CVBase,
    CVOut,
    Education,
    Experience,
    JobListingOut,
    JobRequirements,
    RequirementCategory,
    RequirementPriority,
    RequirementPriorityValue,
    Language,
    PhotoConsent,
    Reference,
    TranslationBinding,
)
from .storage import UploadRejected, discard_asset, read_asset_bytes
from .util import clean, new_id, stable_json
from .validation import CONTACT_FIELDS

# Education columns that hold whatever the volunteer typed, Khmer or English, and
# therefore carry their own Khmer snapshot when the English replaced it in place.
EDUCATION_TRANSLATABLE = ("institution", "field", "description")


def get_review(cv: CV, field_key: str) -> TranslationReview | None:
    for row in cv.translations:
        if row.field_key == field_key:
            return row
    return None


def _binding_from_row(row: TranslationReview | None) -> TranslationBinding | None:
    if not row:
        return None
    return TranslationBinding(
        source_snapshot=row.source_snapshot,
        generated_sample=row.english_result if row.result_type == "prototype" else "",
        state=row.state,
        error="" if row.state != "unavailable" else "Sample output unavailable",
        is_demo_output=row.is_demo_output,
        result_type=row.result_type,  # type: ignore[arg-type]
    )


def cv_to_out(cv: CV, *, photo_url: str | None = None) -> CVOut:
    experiences = []
    for row in sorted(cv.experiences, key=lambda item: item.position):
        review = get_review(cv, f"experience:{row.id}")
        experiences.append(
            Experience(
                id=row.id,
                title_km=row.title_km,
                title_en=row.title_en,
                company=row.company,
                location=row.location,
                start=row.start,
                end=row.end,
                current=row.current,
                description_km=row.description_km,
                description_en=row.description_en,
                approved=bool(review and review.approved_at),
                source_snapshot=review.source_snapshot if review else "",
                result_type=(review.result_type if review else "manual"),  # type: ignore[arg-type]
            )
        )

    translations: dict[str, TranslationBinding] = {}
    approvals: dict[str, bool] = {}
    for row in cv.translations:
        binding = _binding_from_row(row)
        if binding:
            translations[row.field_key] = binding
        approvals[row.field_key] = bool(row.approved_at)

    return CVOut(
        id=cv.id,
        status=cv.status,  # type: ignore[arg-type]
        template=cv.template,  # type: ignore[arg-type]
        wizard_step=cv.wizard_step,
        is_demo=cv.is_demo,
        version=cv.version,
        created_at=cv.created_at,
        updated_at=cv.updated_at,
        completed_at=cv.completed_at,
        archived_at=cv.archived_at,
        source_file_name=next(
            (asset.original_name for asset in cv.files if asset.kind == "cv_source"),
            None,
        ),
        name_km=cv.name_km,
        name_en=cv.name_en,
        position_km=cv.position_km,
        position_en=cv.position_en,
        phone=cv.phone,
        phone_telegram=cv.phone_telegram,
        email=cv.email,
        birth_date=cv.birth_date,
        gender=cv.gender,
        address_km=cv.address_km,
        address_en=cv.address_en,
        profile_km=cv.profile_km,
        profile_en=cv.profile_en,
        profile_enabled=cv.profile_enabled,
        skills_note_en=cv.skills_note_en,
        detail_level=cv.detail_level,  # type: ignore[arg-type]
        photo_file_id=cv.photo_file_id,
        photo_url=photo_url,
        photo_position_y=cv.photo_position_y,
        photo_position_x=cv.photo_position_x,
        photo_zoom=cv.photo_zoom,
        photo_crop_confirmed=cv.photo_crop_confirmed,
        photo_consent=PhotoConsent(
            given=cv.photo_consent_given,
            at=cv.photo_consent_at,
        ),
        experiences=experiences,
        education=[
            Education(
                id=row.id,
                institution=row.institution,
                level=row.level,
                field=row.field,
                start=row.start,
                end=row.end,
                description=row.description,
            )
            for row in sorted(cv.education, key=lambda item: item.position)
        ],
        skills_km=[
            row.name
            for row in sorted(cv.skills, key=lambda item: item.position)
            if row.lang == "km"
        ],
        skills_en=[
            row.name
            for row in sorted(cv.skills, key=lambda item: item.position)
            if row.lang == "en"
        ],
        languages=[
            Language(id=row.id, name=row.name, proficiency=row.proficiency)
            for row in sorted(cv.languages, key=lambda item: item.position)
        ],
        certificates=[
            Certificate(
                id=row.id,
                name=row.name,
                organization=row.organization,
                date=row.date,
                description=row.description,
                confirmed=row.confirmed,
                file_id=row.file_id,
                original_file_id=row.original_file_id,
                file_name=_file_name(cv, row.file_id),
                file_type=_file_type(cv, row.file_id),
                file_size=_file_size(cv, row.file_id),
            )
            for row in sorted(cv.certificates, key=lambda item: item.position)
        ],
        references=[
            Reference(
                id=row.id,
                name=row.name,
                relationship=row.relation,
                organization=row.organization,
                phone=row.phone,
                email=row.email,
            )
            for row in sorted(cv.references, key=lambda item: item.position)
        ],
        translations=translations,
        review_approvals=approvals,
        # Suggestions pointing at an archived listing are not shown anywhere, so
        # they must not count toward the five-position cap either.
        suggested_job_ids=sorted(
            item.listing_id
            for item in cv.suggestions
            if item.listing is not None and item.listing.archived_at is None
        ),
    )


def _file_name(cv: CV, file_id: str | None) -> str | None:
    for asset in cv.files:
        if asset.id == file_id:
            return asset.original_name
    return None


def _file_type(cv: CV, file_id: str | None) -> str | None:
    for asset in cv.files:
        if asset.id == file_id:
            return asset.mime_type
    return None


def _file_size(cv: CV, file_id: str | None) -> int | None:
    for asset in cv.files:
        if asset.id == file_id:
            return asset.size_bytes
    return None


def certificate_assets(session: Session, cv: CV) -> list[tuple[bytes, str]]:
    """Certificate photographs in print order, with their mime types.

    PDFs and unreadable assets are skipped: the appendix prints images, and the
    short-courses text already carries every certificate's name and provider.
    """
    assets: list[tuple[bytes, str]] = []
    for certificate in sorted(cv.certificates, key=lambda item: item.position):
        if not certificate.file_id:
            continue
        asset = session.get(FileAsset, certificate.file_id)
        if (
            asset is None
            or asset.cv_id != cv.id
            or not asset.mime_type.startswith("image/")
        ):
            continue
        try:
            assets.append((read_asset_bytes(asset), asset.mime_type))
        except (OSError, ValueError, UploadRejected):
            continue
    return assets


def content_signature(cv_out: CVOut) -> str:
    """Everything that counts as a real CV edit — step position excluded."""
    payload = cv_out.model_dump(
        exclude={
            "wizard_step",
            "updated_at",
            "version",
            "completed_at",
            "archived_at",
            "photo_url",
            "status",
            # Choosing how much AI may write is not itself an edit; the text it
            # produces is. Switching levels must not reopen a Completed CV.
            "detail_level",
        }
    )
    return stable_json(payload)


def _touch(cv: CV, now: str) -> None:
    cv.updated_at = now
    cv.version += 1


def _set_review(
    cv: CV,
    field_key: str,
    *,
    source: str,
    english: str,
    result_type: str,
    is_demo: bool,
    approved: bool,
    now: str,
    state: str | None = None,
) -> None:
    row = get_review(cv, field_key)
    if not english.strip():
        if row:
            cv.translations.remove(row)
        return
    if not row:
        row = TranslationReview(
            id=new_id(),
            cv_id=cv.id,
            field_key=field_key,
            created_at=now,
        )
        cv.translations.append(row)
    row.source_snapshot = source
    row.english_result = english
    row.result_type = result_type
    row.is_demo_output = is_demo
    row.approved_at = now if approved else None
    row.updated_at = now
    row.state = state or ("approved" if approved else "needs_review")


def _sync_field(
    cv: CV,
    field_key: str,
    *,
    old_source: str,
    old_english: str,
    new_source: str,
    new_english: str,
    incoming: TranslationBinding | None,
    approval: bool | None,
    now: str,
) -> None:
    """Write one field's binding.

    ``approval`` is the value the caller sent for this key: ``True`` approves,
    ``False`` revokes, and ``None`` means the payload never mentioned it — in
    that case an approval that is still valid is kept rather than silently
    dropped by a save that had nothing to do with it.
    """
    new_source = clean(new_source)
    new_english = new_english.strip()

    if not clean(old_source) and not old_english.strip() and new_english:
        # Brand-new field: a supplied binding is kept only when it matches this
        # exact source; otherwise the text is treated as volunteer-entered.
        if incoming is not None and clean(incoming.source_snapshot) == new_source:
            _set_review(
                cv,
                field_key,
                source=new_source,
                english=new_english,
                result_type=incoming.result_type,
                is_demo=incoming.is_demo_output,
                approved=bool(approval),
                now=now,
            )
        else:
            _set_review(
                cv,
                field_key,
                source=new_source,
                english=new_english,
                result_type="manual",
                is_demo=False,
                # Typed and approved in the same save is a real approval: the
                # volunteer reviewed the text they just wrote.
                approved=bool(approval),
                now=now,
                state="needs_review" if not approval else "approved",
            )
        return

    if not new_english:
        row = get_review(cv, field_key)
        if row:
            cv.translations.remove(row)
        return

    if new_source != clean(old_source):
        # Khmer edited: the English stays usable. On most of these CVs the English
        # is the original text, not a translation of the Khmer beside it, so an
        # edit to the Khmer must not invalidate it. A review that was already given
        # survives when the English itself did not change; editing both in one save
        # makes the text the volunteer's own, so provenance is dropped.
        previous = get_review(cv, field_key)
        kept_text = new_english == old_english.strip()
        keep_approval = bool(previous and kept_text and previous.approved_at)
        _set_review(
            cv,
            field_key,
            source=new_source,
            english=new_english,
            result_type=(previous.result_type if previous and kept_text else "manual"),
            is_demo=bool(previous and kept_text and previous.is_demo_output),
            approved=keep_approval,
            now=now,
            state="approved" if keep_approval else "needs_review",
        )
        return

    if new_english != old_english.strip():
        _set_review(
            cv,
            field_key,
            source=clean(old_source),
            english=new_english,
            result_type="manual",
            is_demo=False,
            approved=bool(approval),
            now=now,
            state="needs_review" if not approval else "approved",
        )
        return

    row = get_review(cv, field_key)
    snapshot = row.source_snapshot if row else ""
    result_type = row.result_type if row else "manual"
    is_demo = row.is_demo_output if row else False
    if incoming is not None and clean(incoming.source_snapshot) == clean(old_source):
        snapshot = clean(incoming.source_snapshot)
        result_type = incoming.result_type
        is_demo = incoming.is_demo_output
    if not clean(snapshot) and new_english:
        # An English result stored without a snapshot (older imports, or the English
        # typed before the Khmer) is pointed at the text it now sits beside.
        snapshot = new_source
    if approval is None:
        approved = bool(row and row.approved_at) and snapshot == clean(old_source)
    else:
        approved = bool(approval) and snapshot == clean(old_source)
    _set_review(
        cv,
        field_key,
        source=snapshot,
        english=new_english,
        result_type=result_type,
        is_demo=is_demo,
        approved=approved,
        now=now,
    )


def _safe_child_id(session: Session | None, model: type, requested: str) -> str:
    """Child IDs come from the client; never let two CVs collide on one primary key."""
    if not requested:
        return new_id()
    if session is None:
        return requested
    return requested if session.get(model, requested) is None else new_id()


def apply_update(
    cv: CV,
    payload: CVBase,
    now: str,
    provided: set[str] | frozenset[str] | None = None,
) -> None:
    """Write a CV payload onto a row.

    ``provided`` carries the field names the caller actually sent. When it is
    given, anything it does not name keeps its stored value; that is what makes
    a partial PUT additive instead of destructive. ``None`` means "the payload
    is complete", which is how the wizard saves and how imports write.
    """

    def wants(field: str) -> bool:
        return provided is None or field in provided

    session = object_session(cv)
    previous = {
        "name_km": cv.name_km,
        "name_en": cv.name_en,
        "position_km": cv.position_km,
        "position_en": cv.position_en,
        "address_km": cv.address_km,
        "address_en": cv.address_en,
        "profile_km": cv.profile_km,
        "profile_en": cv.profile_en,
        "skills_note_en": cv.skills_note_en,
        "profile_enabled": cv.profile_enabled,
        "detail_level": cv.detail_level,
    }
    previous_experiences = {
        row.id: (row.description_km, row.description_en) for row in cv.experiences
    }

    for field in (
        "template",
        "wizard_step",
        "name_km",
        "name_en",
        "position_km",
        "position_en",
        "phone",
        "phone_telegram",
        "email",
        "birth_date",
        "gender",
        "address_km",
        "address_en",
        "profile_km",
        "profile_en",
        "profile_enabled",
        "skills_note_en",
        "detail_level",
        "photo_position_y",
        "photo_position_x",
        "photo_zoom",
        "photo_crop_confirmed",
    ):
        if wants(field):
            setattr(cv, field, getattr(payload, field))

    if wants("photo_consent"):
        cv.photo_consent_given = payload.photo_consent.given
        cv.photo_consent_at = payload.photo_consent.at

    # Contact pairs (name / position / address)
    for key, english_field, source_field in CONTACT_FIELDS:
        if provided is not None and not (
            {key, english_field, source_field, "translations", "review_approvals"}
            & provided
        ):
            continue
        _sync_field(
            cv,
            key,
            old_source=previous[source_field],
            old_english=previous[english_field],
            new_source=getattr(cv, source_field),
            new_english=getattr(cv, english_field),
            incoming=payload.translations.get(key),
            approval=payload.review_approvals.get(key),
            now=now,
        )

    orphaned_assets: list = []

    if wants("experiences"):
        # Experiences
        incoming_by_id = {item.id: item for item in payload.experiences}
        kept_ids = set(incoming_by_id)
        for row in list(cv.experiences):
            if row.id not in kept_ids:
                cv.experiences.remove(row)
                review = get_review(cv, f"experience:{row.id}")
                if review:
                    cv.translations.remove(review)

        for index, item in enumerate(payload.experiences):
            row = next(
                (candidate for candidate in cv.experiences if candidate.id == item.id),
                None,
            )
            if row is None:
                row = ExperienceRow(
                    id=_safe_child_id(session, ExperienceRow, item.id), cv_id=cv.id
                )
                cv.experiences.append(row)
                old_source, old_english = "", ""
            else:
                old_source, old_english = previous_experiences.get(row.id, ("", ""))
            row.position = index
            row.title_km = item.title_km
            row.title_en = item.title_en
            row.company = item.company
            row.location = item.location
            row.start = item.start
            row.end = item.end
            row.current = item.current
            row.description_km = item.description_km
            row.description_en = item.description_en
            experience_key = f"experience:{row.id}"
            incoming = payload.translations.get(experience_key)
            if incoming is None and (item.source_snapshot or item.description_en):
                incoming = TranslationBinding(
                    source_snapshot=item.source_snapshot,
                    generated_sample=item.description_en
                    if item.result_type == "prototype"
                    else "",
                    state="success" if item.description_en else "idle",
                    is_demo_output=item.result_type == "prototype",
                    result_type=item.result_type,
                )
            _sync_field(
                cv,
                experience_key,
                old_source=old_source,
                old_english=old_english,
                new_source=item.description_km,
                new_english=item.description_en,
                incoming=incoming,
                approval=(
                    item.approved if "approved" in item.model_fields_set else None
                ),
                now=now,
            )

    if wants("education"):
        # Education rows are rebuilt on every save, so their translation bindings
        # are keyed by row id and written here. Without this the Khmer original of
        # an in-place translation would be lost on the next reload, which is data
        # loss, not a missing convenience.
        kept_keys: set[str] = set()
        cv.education.clear()
        for index, item in enumerate(payload.education):
            row_id = _safe_child_id(session, EducationRow, item.id)
            cv.education.append(
                EducationRow(
                    id=row_id,
                    cv_id=cv.id,
                    position=index,
                    institution=item.institution,
                    level=item.level,
                    field=item.field,
                    start=item.start,
                    end=item.end,
                    description=item.description,
                )
            )
            for kind in EDUCATION_TRANSLATABLE:
                key = f"education:{row_id}:{kind}"
                incoming = payload.translations.get(f"education:{item.id}:{kind}")
                english = getattr(item, kind).strip()
                if (
                    incoming is None
                    or not incoming.source_snapshot.strip()
                    or not english
                ):
                    continue
                kept_keys.add(key)
                _set_review(
                    cv,
                    key,
                    source=incoming.source_snapshot,
                    english=english,
                    result_type=incoming.result_type,
                    is_demo=incoming.is_demo_output,
                    approved=False,
                    now=now,
                    state="success",
                )
        for review in list(cv.translations):
            if (
                review.field_key.startswith("education:")
                and review.field_key not in kept_keys
            ):
                cv.translations.remove(review)

    if wants("skills_en") or wants("skills_km"):
        # Two independent lists: a payload that renames one must not empty the
        # other, which is what rebuilding both from the payload would do.
        for row in list(cv.skills):
            if row.lang == "en" and wants("skills_en"):
                cv.skills.remove(row)
            elif row.lang == "km" and wants("skills_km"):
                cv.skills.remove(row)
        for lang, field, names in (
            ("en", "skills_en", payload.skills_en),
            ("km", "skills_km", payload.skills_km),
        ):
            if not wants(field):
                continue
            for index, name in enumerate(names):
                if not name.strip():
                    continue
                cv.skills.append(
                    Skill(
                        id=new_id(),
                        cv_id=cv.id,
                        position=index,
                        lang=lang,
                        name=name.strip(),
                    )
                )

    if wants("languages"):
        # Languages
        cv.languages.clear()
        for index, item in enumerate(payload.languages):
            if not item.name.strip():
                continue
            cv.languages.append(
                LanguageRow(
                    id=_safe_child_id(session, LanguageRow, item.id),
                    cv_id=cv.id,
                    position=index,
                    name=item.name.strip(),
                    proficiency=item.proficiency,
                )
            )

    if wants("certificates"):
        # Certificates: preserve the attached file for known ids only. Removing a
        # certificate row also removes its private file so nothing is orphaned.
        incoming_ids = {item.id for item in payload.certificates}
        for row in list(cv.certificates):
            if row.id not in incoming_ids:
                if row.file_id and session is not None:
                    asset = session.get(FileAsset, row.file_id)
                    if asset is not None:
                        orphaned_assets.append(asset)
                        row.file_id = None
                        session.delete(asset)
                cv.certificates.remove(row)
        for index, item in enumerate(payload.certificates):
            row = next(
                (candidate for candidate in cv.certificates if candidate.id == item.id),
                None,
            )
            if row is None:
                row = CertificateRow(
                    id=_safe_child_id(session, CertificateRow, item.id), cv_id=cv.id
                )
                cv.certificates.append(row)
            row.position = index
            row.name = item.name
            row.organization = item.organization
            row.date = item.date
            row.description = item.description
            row.confirmed = item.confirmed

    if wants("references"):
        # References
        cv.references.clear()
        for index, item in enumerate(payload.references):
            cv.references.append(
                ReferenceRow(
                    id=_safe_child_id(session, ReferenceRow, item.id),
                    cv_id=cv.id,
                    position=index,
                    name=item.name,
                    relation=item.relationship,
                    organization=item.organization,
                    phone=item.phone,
                    email=item.email,
                )
            )

    _touch(cv, now)
    if orphaned_assets and session is not None:
        # Bytes are removed only after the transaction commits, so a rejected
        # request (e.g. finish failing validation) cannot orphan a live row.
        session.info.setdefault("pending_asset_deletes", []).extend(orphaned_assets)


def job_status(listing: JobListing) -> str:
    """Archived wins, then an unpublished row is a draft, otherwise live."""
    if listing.archived_at:
        return "archived"
    if listing.published_at is None:
        return "draft"
    return "live"


def job_to_out(listing: JobListing, *, include_source_file: bool = False) -> JobListingOut:
    requirements = JobRequirements()
    for requirement in sorted(listing.requirements, key=lambda item: item.position):
        bucket = getattr(requirements, requirement.category, None)
        if bucket is not None:
            bucket.append(requirement.value)
            requirements.priorities.append(
                RequirementPriority(
                    category=cast(RequirementCategory, requirement.category),
                    value=requirement.value,
                    priority=cast(RequirementPriorityValue, requirement.priority),
                )
            )
    return JobListingOut(
        id=listing.id,
        company_id=listing.company_id,
        source=listing.source,  # type: ignore[arg-type]
        is_demo=listing.is_demo,
        is_shared=listing.is_shared,
        # Original filenames can contain the name of the person who submitted
        # the JD. Only admin listing views need that provenance.
        source_file=listing.source_file if include_source_file else "",
        level=listing.level,  # type: ignore[arg-type]
        company=listing.company,
        title=listing.title,
        headcount=listing.headcount,
        location=listing.location,
        work_type=listing.work_type,
        summary=listing.summary,
        category=listing.category,
        salary=listing.salary,
        benefits=listing.benefits,
        responsibilities=listing.responsibilities,
        requirements=requirements,
        active=listing.active,
        requirements_reviewed_at=listing.requirements_reviewed_at,
        published_at=listing.published_at,
        status=job_status(listing),  # type: ignore[arg-type]
        created_at=listing.created_at,
        updated_at=listing.updated_at,
        archived_at=listing.archived_at,
    )


def replace_requirements(listing: JobListing, requirements: JobRequirements) -> None:
    old_signature = sorted(
        (item.category, item.value.strip().casefold())
        for item in listing.requirements
        if item.value.strip()
    )
    existing_priorities = {
        (item.category, item.value.strip().casefold()): item.priority
        for item in listing.requirements
    }
    supplied_priorities = {
        (item.category, item.value.strip().casefold()): item.priority
        for item in requirements.priorities
    }
    listing.requirements.clear()
    position = 0
    new_signature: list[tuple[str, str]] = []
    for category in ("skills", "experience", "languages", "education", "duty_keywords", "education_fields"):
        for value in getattr(requirements, category):
            if not value.strip():
                continue
            normalized_value = value.strip().casefold()
            new_signature.append((category, normalized_value))
            listing.requirements.append(
                JobRequirement(
                    id=new_id(),
                    listing_id=listing.id,
                    category=category,
                    value=value.strip(),
                    priority=supplied_priorities.get(
                        (category, normalized_value),
                        existing_priorities.get((category, normalized_value), "preferred"),
                    ),
                    position=position,
                )
            )
            position += 1
    if old_signature != sorted(new_signature):
        listing.requirements_reviewed_at = None


def finalize_asset_deletes(session) -> None:
    """Delete files queued by apply_update once the change is committed."""
    for asset in session.info.pop("pending_asset_deletes", []):
        discard_asset(asset)
