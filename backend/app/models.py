"""Database models.

IDs are short opaque strings so they stay compatible with the frontend's
`uid()` style (7-char base36). Timestamps are ISO-8601 UTC strings, which sort
lexically and match what the browser already stores.
"""

from __future__ import annotations

from typing import Optional

from sqlalchemy import Boolean, ForeignKey, Integer, LargeBinary, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def _id_column() -> Mapped[str]:
    return mapped_column(String(40), primary_key=True)


class AppState(Base):
    """Bookkeeping the app keeps between boots.

    One row per key. The catalog fingerprint lives here so a cold start can
    skip re-seeding 271 unchanged listings.
    """

    __tablename__ = "app_state"

    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)



class User(Base):
    """A volunteer or administrator account.

    ``password_hash`` is empty for Supabase-managed accounts; those authenticate
    against Supabase and are provisioned here on first sign-in.
    """

    __tablename__ = "users"

    id: Mapped[str] = _id_column()
    email: Mapped[str] = mapped_column(String(320), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(Text, default="", nullable=False)
    role: Mapped[str] = mapped_column(String(16), default="user", nullable=False)
    password_hash: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_active: Mapped[bool] = mapped_column(default=True, nullable=False)
    # Bumped on password reset or disable; older tokens stop verifying.
    token_version: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    created_by: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    last_login_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)


class CV(Base):
    __tablename__ = "cvs"

    id: Mapped[str] = _id_column()
    # Null only for rows created before accounts existed; those are adopted by
    # the first administrator at startup.
    owner_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    status: Mapped[str] = mapped_column(String(16), default="Draft", nullable=False)
    wizard_step: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    template: Mapped[str] = mapped_column(String(16), default="modern", nullable=False)
    is_demo: Mapped[bool] = mapped_column(default=False, nullable=False)
    version: Mapped[int] = mapped_column(Integer, default=1, nullable=False)

    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    completed_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    archived_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # Set when the owning account is deleted. The row is the volunteer's work and
    # stays, but this stops the boot adoption pass from making it an admin's own.
    released_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    # Candidate block
    name_km: Mapped[str] = mapped_column(Text, default="", nullable=False)
    name_en: Mapped[str] = mapped_column(Text, default="", nullable=False)
    position_km: Mapped[str] = mapped_column(Text, default="", nullable=False)
    position_en: Mapped[str] = mapped_column(Text, default="", nullable=False)
    phone: Mapped[str] = mapped_column(Text, default="", nullable=False)
    phone_telegram: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    email: Mapped[str] = mapped_column(Text, default="", nullable=False)
    birth_date: Mapped[str] = mapped_column(Text, default="", nullable=False)
    gender: Mapped[str] = mapped_column(Text, default="", nullable=False)
    address_km: Mapped[str] = mapped_column(Text, default="", nullable=False)
    address_en: Mapped[str] = mapped_column(Text, default="", nullable=False)
    profile_km: Mapped[str] = mapped_column(Text, default="", nullable=False)
    profile_en: Mapped[str] = mapped_column(Text, default="", nullable=False)
    profile_enabled: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # One generated sentence under the keyword line, so a CV can say how the
    # skills were used without losing the scannable keywords.
    skills_note_en: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # How much the AI may write: translated facts only, or a described CV.
    detail_level: Mapped[str] = mapped_column(String(8), default="low", nullable=False)

    # Photo: only the original file plus confirmed crop values.
    photo_file_id: Mapped[Optional[str]] = mapped_column(
        String(40), ForeignKey("file_assets.id", ondelete="SET NULL"), nullable=True
    )
    photo_position_y: Mapped[float] = mapped_column(default=50.0, nullable=False)
    photo_position_x: Mapped[float] = mapped_column(default=50.0, nullable=False)
    photo_zoom: Mapped[float] = mapped_column(default=1.0, nullable=False)
    photo_crop_confirmed: Mapped[bool] = mapped_column(default=False, nullable=False)
    photo_consent_given: Mapped[bool] = mapped_column(default=False, nullable=False)
    photo_consent_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    experiences: Mapped[list["Experience"]] = relationship(
        back_populates="cv", cascade="all, delete-orphan", order_by="Experience.position"
    )
    education: Mapped[list["Education"]] = relationship(
        back_populates="cv", cascade="all, delete-orphan", order_by="Education.position"
    )
    skills: Mapped[list["Skill"]] = relationship(
        back_populates="cv", cascade="all, delete-orphan", order_by="Skill.position"
    )
    languages: Mapped[list["Language"]] = relationship(
        back_populates="cv", cascade="all, delete-orphan", order_by="Language.position"
    )
    certificates: Mapped[list["Certificate"]] = relationship(
        back_populates="cv", cascade="all, delete-orphan", order_by="Certificate.position"
    )
    references: Mapped[list["ReferenceRow"]] = relationship(
        back_populates="cv", cascade="all, delete-orphan", order_by="ReferenceRow.position"
    )
    translations: Mapped[list["TranslationReview"]] = relationship(
        back_populates="cv", cascade="all, delete-orphan"
    )
    files: Mapped[list["FileAsset"]] = relationship(
        back_populates="cv",
        cascade="all, delete-orphan",
        foreign_keys="FileAsset.cv_id",
    )
    suggestions: Mapped[list["JobSuggestion"]] = relationship(
        back_populates="cv", cascade="all, delete-orphan"
    )
    # Read-only convenience join: owner_id deliberately has no FK constraint so
    # legacy databases can be upgraded with a plain ALTER TABLE.
    owner: Mapped[Optional["User"]] = relationship(
        "User",
        primaryjoin="foreign(CV.owner_id) == User.id",
        viewonly=True,
    )


class Experience(Base):
    __tablename__ = "experiences"

    id: Mapped[str] = _id_column()
    cv_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cvs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    title_km: Mapped[str] = mapped_column(Text, default="", nullable=False)
    title_en: Mapped[str] = mapped_column(Text, default="", nullable=False)
    company: Mapped[str] = mapped_column(Text, default="", nullable=False)
    location: Mapped[str] = mapped_column(Text, default="", nullable=False)
    start: Mapped[str] = mapped_column(Text, default="", nullable=False)
    end: Mapped[str] = mapped_column(Text, default="", nullable=False)
    current: Mapped[bool] = mapped_column(default=False, nullable=False)
    description_km: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description_en: Mapped[str] = mapped_column(Text, default="", nullable=False)

    cv: Mapped[CV] = relationship(back_populates="experiences")


class Education(Base):
    __tablename__ = "education"

    id: Mapped[str] = _id_column()
    cv_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cvs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    institution: Mapped[str] = mapped_column(Text, default="", nullable=False)
    level: Mapped[str] = mapped_column(Text, default="", nullable=False)
    field: Mapped[str] = mapped_column(Text, default="", nullable=False)
    start: Mapped[str] = mapped_column(Text, default="", nullable=False)
    end: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)

    cv: Mapped[CV] = relationship(back_populates="education")


class Skill(Base):
    __tablename__ = "skills"

    id: Mapped[str] = _id_column()
    cv_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cvs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    lang: Mapped[str] = mapped_column(String(2), default="en", nullable=False)
    name: Mapped[str] = mapped_column(Text, default="", nullable=False)

    cv: Mapped[CV] = relationship(back_populates="skills")


class Language(Base):
    __tablename__ = "languages"

    id: Mapped[str] = _id_column()
    cv_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cvs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    name: Mapped[str] = mapped_column(Text, default="", nullable=False)
    proficiency: Mapped[str] = mapped_column(Text, default="", nullable=False)

    cv: Mapped[CV] = relationship(back_populates="languages")


class Certificate(Base):
    __tablename__ = "certificates"

    id: Mapped[str] = _id_column()
    cv_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cvs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    name: Mapped[str] = mapped_column(Text, default="", nullable=False)
    organization: Mapped[str] = mapped_column(Text, default="", nullable=False)
    date: Mapped[str] = mapped_column(Text, default="", nullable=False)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    confirmed: Mapped[bool] = mapped_column(default=False, nullable=False)
    file_id: Mapped[Optional[str]] = mapped_column(
        String(40), ForeignKey("file_assets.id", ondelete="SET NULL"), nullable=True
    )
    # The scan as it was uploaded, kept when "Clean scan" replaces the visible
    # file so the volunteer can undo it.
    original_file_id: Mapped[Optional[str]] = mapped_column(
        String(40), ForeignKey("file_assets.id", ondelete="SET NULL"), nullable=True
    )

    cv: Mapped[CV] = relationship(back_populates="certificates")


class ReferenceRow(Base):
    __tablename__ = "references"

    id: Mapped[str] = _id_column()
    cv_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cvs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    name: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # NB: stored under the column name "relationship"; the attribute is renamed
    # so it cannot shadow SQLAlchemy's relationship() inside the class body.
    relation: Mapped[str] = mapped_column("relationship", Text, default="", nullable=False)
    organization: Mapped[str] = mapped_column(Text, default="", nullable=False)
    phone: Mapped[str] = mapped_column(Text, default="", nullable=False)
    email: Mapped[str] = mapped_column(Text, default="", nullable=False)

    cv: Mapped[CV] = relationship(back_populates="references")


class FileAsset(Base):
    """A private local file (photo or certificate) owned by exactly one CV."""

    __tablename__ = "file_assets"

    id: Mapped[str] = _id_column()
    cv_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cvs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)  # photo | certificate
    original_name: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # Local mode writes files to the private upload directory; cloud mode keeps
    # the bytes here so no external bucket is required.
    stored_name: Mapped[Optional[str]] = mapped_column(String(64), nullable=True, unique=True)
    # Deferred: list/print metadata must not pull multi-megabyte uploads.
    data: Mapped[Optional[bytes]] = mapped_column(LargeBinary, nullable=True, deferred=True)
    mime_type: Mapped[str] = mapped_column(String(64), nullable=False)
    size_bytes: Mapped[int] = mapped_column(nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    replaced_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    cv: Mapped[CV] = relationship(back_populates="files", foreign_keys=[cv_id])


class CVImportUpload(Base):
    """Short-lived, account-owned metadata for a chunked CV import."""

    __tablename__ = "cv_import_uploads"

    id: Mapped[str] = _id_column()
    owner_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    original_name: Mapped[str] = mapped_column(Text, nullable=False)
    size_bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    template: Mapped[str] = mapped_column(String(16), default="modern", nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    # Idempotency: the browser sends this once per file and re-sends it on a
    # retry, so a timed-out /complete can return the CV instead of importing
    # the same document a second time.
    client_token: Mapped[Optional[str]] = mapped_column(
        String(64), nullable=True, index=True
    )
    #: The finished import, kept for the upload TTL so a retried /complete
    #: returns this instead of importing the document a second time.
    result_json: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class CVImportChunk(Base):
    """One bounded upload part; deleting its upload cascades to all parts."""

    __tablename__ = "cv_import_chunks"

    upload_id: Mapped[str] = mapped_column(
        String(40),
        ForeignKey("cv_import_uploads.id", ondelete="CASCADE"),
        primary_key=True,
    )
    chunk_index: Mapped[int] = mapped_column(Integer, primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class TranslationReview(Base):
    """One English result bound to one exact field and Khmer source snapshot."""

    __tablename__ = "translation_reviews"
    __table_args__ = (UniqueConstraint("cv_id", "field_key", name="uq_translation_field"),)

    id: Mapped[str] = _id_column()
    cv_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cvs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    field_key: Mapped[str] = mapped_column(String(80), nullable=False)
    source_snapshot: Mapped[str] = mapped_column(Text, default="", nullable=False)
    english_result: Mapped[str] = mapped_column(Text, default="", nullable=False)
    result_type: Mapped[str] = mapped_column(String(16), default="manual", nullable=False)
    state: Mapped[str] = mapped_column(String(16), default="needs_review", nullable=False)
    is_demo_output: Mapped[bool] = mapped_column(default=False, nullable=False)
    approved_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)

    cv: Mapped[CV] = relationship(back_populates="translations")


class Company(Base):
    """One employer, one row.

    Job listings used to be grouped by spelling at read time, so a company could
    not hold a profile or a draft/published state. The company row now owns the
    profile and every listing points at it with ``company_id``.
    """

    __tablename__ = "companies"

    id: Mapped[str] = _id_column()
    name: Mapped[str] = mapped_column(Text, nullable=False)
    # Normalised identity used to match spellings ("Co., Ltd" / "Co., Ltd.").
    canonical_key: Mapped[str] = mapped_column(
        String(300), default="", nullable=False, index=True
    )
    introduction: Mapped[str] = mapped_column(Text, default="", nullable=False)
    address: Mapped[str] = mapped_column(Text, default="", nullable=False)
    contact: Mapped[str] = mapped_column(Text, default="", nullable=False)
    working_conditions: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    archived_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    listings: Mapped[list["JobListing"]] = relationship(
        back_populates="company_profile",
        order_by="JobListing.created_at",
    )


class JobListing(Base):
    __tablename__ = "job_listings"

    # 64, not the usual 40: a split role id is ``ds-<hash>-<role-slug>`` and the
    # longest one in the catalog is 53 characters. Postgres enforces the length
    # while SQLite does not, so a too-short column only failed on the hosted
    # deploy — at boot, taking the whole API down.
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    # Demo listings are shared reference data (owner is NULL) and read-only.
    owner_id: Mapped[Optional[str]] = mapped_column(String(40), nullable=True, index=True)
    # The employer this listing belongs to. Nullable for legacy rows until the
    # startup link pass adopts them.
    company_id: Mapped[Optional[str]] = mapped_column(
        String(40), ForeignKey("companies.id", ondelete="SET NULL"), nullable=True, index=True
    )
    source: Mapped[str] = mapped_column(String(16), default="volunteer", nullable=False)
    is_demo: Mapped[bool] = mapped_column(default=False, nullable=False)
    # Company listings are shared reference data imported from employer job
    # descriptions: every volunteer can read them, only an admin can edit.
    is_shared: Mapped[bool] = mapped_column(default=False, nullable=False)
    # Set when the owning account is deleted; the row stays and stays unowned.
    released_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # Original filename is retained for admin provenance, not public display.
    source_file: Mapped[str] = mapped_column(Text, default="", nullable=False)
    level: Mapped[str] = mapped_column(
        String(16), default="unclassified", nullable=False
    )
    company: Mapped[str] = mapped_column(Text, nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    headcount: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    location: Mapped[str] = mapped_column(Text, default="", nullable=False)
    work_type: Mapped[str] = mapped_column(Text, default="", nullable=False)
    summary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    category: Mapped[str] = mapped_column(String(64), default="", nullable=False)
    salary: Mapped[str] = mapped_column(Text, default="", nullable=False)
    benefits: Mapped[str] = mapped_column(Text, default="", nullable=False)
    responsibilities: Mapped[str] = mapped_column(Text, default="", nullable=False)
    requirements_reviewed_at: Mapped[Optional[str]] = mapped_column(
        String(40), nullable=True
    )
    # NULL means the listing is a draft. An explicit publish is what makes it
    # visible to matching, so a freshly scanned JD can never go live by accident.
    published_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    active: Mapped[bool] = mapped_column(default=True, nullable=False)
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)
    updated_at: Mapped[str] = mapped_column(String(40), nullable=False)
    archived_at: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # An archive an administrator asked for. The catalog seed re-asserts its own
    # visibility on a curated row, so without this flag the next boot handed the
    # row back and the admin's archive looked like it silently failed. Only a
    # human clicking Restore clears it.
    admin_archived: Mapped[bool] = mapped_column(default=False, nullable=False)

    company_profile: Mapped[Optional[Company]] = relationship(back_populates="listings")
    requirements: Mapped[list["JobRequirement"]] = relationship(
        back_populates="listing",
        cascade="all, delete-orphan",
        order_by="JobRequirement.position",
    )
    suggestions: Mapped[list["JobSuggestion"]] = relationship(
        back_populates="listing", cascade="all, delete-orphan"
    )


class JobRequirement(Base):
    __tablename__ = "job_requirements"

    id: Mapped[str] = _id_column()
    listing_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("job_listings.id", ondelete="CASCADE"), nullable=False, index=True
    )
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    value: Mapped[str] = mapped_column(Text, nullable=False)
    priority: Mapped[str] = mapped_column(
        String(16), default="preferred", nullable=False
    )
    position: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    listing: Mapped[JobListing] = relationship(back_populates="requirements")


class JobSuggestion(Base):
    __tablename__ = "job_suggestions"
    __table_args__ = (UniqueConstraint("cv_id", "listing_id", name="uq_suggestion"),)

    id: Mapped[str] = _id_column()
    cv_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("cvs.id", ondelete="CASCADE"), nullable=False, index=True
    )
    listing_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("job_listings.id", ondelete="CASCADE"), nullable=False
    )
    created_at: Mapped[str] = mapped_column(String(40), nullable=False)

    cv: Mapped[CV] = relationship(back_populates="suggestions")
    listing: Mapped[JobListing] = relationship(back_populates="suggestions")


class CanvaAuth(Base):
    """One Canva connection per account: the tokens never leave the server."""

    __tablename__ = "canva_auth"

    user_id: Mapped[str] = mapped_column(
        String(40), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    access_token: Mapped[str] = mapped_column(Text, default="", nullable=False)
    refresh_token: Mapped[str] = mapped_column(Text, default="", nullable=False)
    expires_at: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    #: One row may serve the whole deployment: a draft Canva app only lets its
    #: owner sign in, so the owner's connection is the only working one.
    is_shared: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    created_at: Mapped[str] = mapped_column(Text, default="", nullable=False)
    updated_at: Mapped[str] = mapped_column(Text, default="", nullable=False)


class CanvaPending(Base):
    """A short-lived PKCE pair, so the callback can prove the same browser started it."""

    __tablename__ = "canva_pending"

    state: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(40), default="", nullable=False)
    verifier: Mapped[str] = mapped_column(Text, default="", nullable=False)
    created_at: Mapped[str] = mapped_column(Text, default="", nullable=False)
