"""Pydantic schemas for the local API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from .cv_file_import import MAX_CV_FILE_BYTES

Status = Literal["Draft", "Completed"]
Template = Literal[
    "modern",
    "classic",
    "purple",
    "slate",
    "navy",
    "reference",
    "sheet",
    "ribbon",
    "muth",
    "mono",
    "charcoal",
]
ResultType = Literal["manual", "prototype", "ai", "unavailable"]
DetailLevel = Literal["low", "medium", "high"]


class TranslationBinding(BaseModel):
    source_snapshot: str = ""
    generated_sample: str = ""
    state: str = "idle"
    error: str = ""
    is_demo_output: bool = False
    result_type: ResultType = "manual"


class Experience(BaseModel):
    id: str
    title_km: str = ""
    title_en: str = ""
    company: str = ""
    location: str = ""
    start: str = ""
    end: str = ""
    current: bool = False
    description_km: str = ""
    description_en: str = ""
    approved: bool = False
    source_snapshot: str = ""
    result_type: ResultType = "manual"


class Education(BaseModel):
    id: str
    institution: str = ""
    level: str = ""
    field: str = ""
    start: str = ""
    end: str = ""
    description: str = ""


class Certificate(BaseModel):
    id: str
    name: str = ""
    organization: str = ""
    date: str = ""
    description: str = ""
    confirmed: bool = False
    file_id: str | None = None
    original_file_id: str | None = None
    file_name: str | None = None
    file_type: str | None = None
    file_size: int | None = None


class Reference(BaseModel):
    id: str
    name: str = ""
    relationship: str = ""
    organization: str = ""
    phone: str = ""
    email: str = ""


class Language(BaseModel):
    id: str
    name: str = ""
    proficiency: str = ""


class PhotoConsent(BaseModel):
    given: bool = False
    at: str | None = None


class CVBase(BaseModel):
    template: Template = "modern"
    wizard_step: int = Field(default=0, ge=0, le=7)

    name_km: str = ""
    name_en: str = ""
    position_km: str = ""
    position_en: str = ""
    phone: str = ""
    phone_telegram: bool = False
    email: str = ""
    birth_date: str = ""
    gender: str = ""
    address_km: str = ""
    address_en: str = ""
    profile_km: str = ""
    profile_en: str = ""
    profile_enabled: bool = True
    skills_note_en: str = ""
    detail_level: DetailLevel = "low"

    photo_position_y: float = Field(default=50, ge=0, le=100)
    photo_position_x: float = Field(default=50, ge=0, le=100)
    photo_zoom: float = Field(default=1.0, ge=0.5, le=3.0)
    photo_crop_confirmed: bool = False
    photo_consent: PhotoConsent = Field(default_factory=PhotoConsent)

    experiences: list[Experience] = Field(default_factory=list)
    education: list[Education] = Field(default_factory=list)
    skills_km: list[str] = Field(default_factory=list)
    skills_en: list[str] = Field(default_factory=list)
    languages: list[Language] = Field(default_factory=list)
    certificates: list[Certificate] = Field(default_factory=list)
    references: list[Reference] = Field(default_factory=list)

    translations: dict[str, TranslationBinding] = Field(default_factory=dict)
    review_approvals: dict[str, bool] = Field(default_factory=dict)
    suggested_job_ids: list[str] = Field(default_factory=list)

    @field_validator("wizard_step", mode="before")
    @classmethod
    def _coerce_step(cls, value: object) -> int:
        try:
            number = float(value)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            return 0
        if number != number:  # NaN
            return 0
        return max(0, min(7, int(number)))


class CVCreate(BaseModel):
    template: Template = "modern"
    is_demo: bool = False


class CVUpdate(CVBase):
    pass


class CVOut(CVBase):
    id: str
    status: Status = "Draft"
    is_demo: bool = False
    version: int = 1
    created_at: str
    updated_at: str
    completed_at: str | None = None
    archived_at: str | None = None
    photo_file_id: str | None = None
    photo_url: str | None = None
    source_file_name: str | None = None
    # Whether the current account may change this CV; regular users can still
    # read CVs owned by other accounts.
    can_edit: bool = False
    # Only filled for administrators, so oversight lists show whose CV it is.
    owner_email: str | None = None


class ImportResult(BaseModel):
    """The new draft, plus what the provider was not asked to read.

    ``dropped_jobs`` is non-zero only when the pasted row was so long that older
    job lines had to be left out of the prompt to stay inside the time budget.
    The dialog says so, because a missing job is the volunteer's to add.
    """

    cv: CVOut
    dropped_jobs: int = 0
    #: Image-only pages kept as certificate scans; the volunteer names them.
    scanned_certificates: int = 0
    #: True when the document had no text layer and the page images were read
    #: by the vision model. The dialog tells the volunteer to check the details.
    ocr_used: bool = False


class CVImportUploadStart(BaseModel):
    filename: str = Field(min_length=1, max_length=255)
    # The ceiling lives in cv_file_import so the two can never disagree.
    size_bytes: int = Field(gt=0, le=MAX_CV_FILE_BYTES)
    permission_confirmed: bool = False
    template_name: Template = "modern"
    #: Stable per file attempt, re-sent by the browser on a retry.
    client_token: str = Field(default="", max_length=64)


class CVImportUploadCreated(BaseModel):
    upload_id: str
    chunk_size: int


class BulkIds(BaseModel):
    """A batch action on the library. One request, so it cannot half-apply."""

    ids: list[str] = Field(min_length=1, max_length=500)


class BulkResult(BaseModel):
    updated: list[str] = Field(default_factory=list)
    skipped: list[str] = Field(default_factory=list)


class CompletionIssue(BaseModel):
    step: int
    section: str
    field: str
    message: str


class SaveDraftResult(BaseModel):
    cv: CVOut
    saved_at: str
    status: Status


RequirementCategory = Literal[
    "skills", "experience", "education", "languages", "duty_keywords", "education_fields"
]
RequirementPriorityValue = Literal["essential", "preferred"]
EvidenceStatus = Literal[
    "direct", "transferable", "not_shown", "does_not_meet_minimum"
]


class RequirementPriority(BaseModel):
    category: RequirementCategory
    value: str
    priority: RequirementPriorityValue = "preferred"


class JobRequirements(BaseModel):
    skills: list[str] = Field(default_factory=list)
    experience: list[str] = Field(default_factory=list)
    education: list[str] = Field(default_factory=list)
    languages: list[str] = Field(default_factory=list)
    duty_keywords: list[str] = Field(default_factory=list)
    education_fields: list[str] = Field(default_factory=list)
    priorities: list[RequirementPriority] = Field(default_factory=list)


JobLevel = Literal["entry", "mid", "senior", "unclassified"]


class SuggestJobRequirementsIn(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    company: str = Field(default="", max_length=200)
    work_type: str = Field(default="", max_length=500)
    summary: str = Field(default="", max_length=5_000)


class SuggestedJobRequirements(BaseModel):
    skills: list[str] = Field(default_factory=list, max_length=18)
    experience: list[str] = Field(default_factory=list, max_length=12)
    education: list[str] = Field(default_factory=list, max_length=12)
    languages: list[str] = Field(default_factory=list, max_length=12)


class JobListingIn(BaseModel):
    title: str
    company: str
    headcount: int | None = Field(default=None, ge=1, le=100_000)
    location: str = ""
    work_type: str = ""
    summary: str = ""
    category: str = ""
    salary: str = ""
    benefits: str = ""
    responsibilities: str = ""
    source_file: str = ""
    level: JobLevel = "unclassified"
    requirements: JobRequirements = Field(default_factory=JobRequirements)


class JobListingCreate(JobListingIn):
    """Create payload may carry a stable client ID so network retries are safe."""

    client_id: str | None = Field(default=None, min_length=1, max_length=40)
    # Only an administrator may create a shared company listing; volunteers
    # keep the default and can never publish one.
    source: Literal["volunteer", "company"] = "volunteer"
    source_file: str = Field(default="", max_length=400)
    # Set by the company endpoints; a bare POST /jobs may omit it.
    company_id: str | None = Field(default=None, max_length=40)


JobStatus = Literal["live", "draft", "archived"]
CompanyStatus = Literal["live", "draft", "archived"]


class JobListingOut(JobListingIn):
    id: str
    company_id: str | None = None
    source: Literal["demo", "volunteer", "company"] = "volunteer"
    is_demo: bool = False
    is_shared: bool = False
    source_file: str = ""
    active: bool = True
    requirements_reviewed_at: str | None = None
    published_at: str | None = None
    # Computed by job_to_out: archived wins, then an unpublished row is a draft.
    status: JobStatus = "draft"
    created_at: str
    updated_at: str
    archived_at: str | None = None


class JobRequirementsReviewIn(BaseModel):
    requirements: JobRequirements


class CompanyIn(BaseModel):
    name: str = Field(min_length=1, max_length=300)
    introduction: str = Field(default="", max_length=20_000)
    address: str = Field(default="", max_length=2_000)
    contact: str = Field(default="", max_length=2_000)
    working_conditions: str = Field(default="", max_length=5_000)


class CompanyOut(CompanyIn):
    id: str
    canonical_key: str = ""
    created_at: str
    updated_at: str
    archived_at: str | None = None
    status: CompanyStatus = "draft"
    total_listings: int = 0
    live_count: int = 0
    draft_count: int = 0
    archived_count: int = 0


class CompanyDetailOut(CompanyOut):
    listings: list[JobListingOut] = Field(default_factory=list)


class CompanyCreateIn(CompanyIn):
    """Create a company together with the listings scanned for it."""

    client_id: str | None = Field(default=None, min_length=1, max_length=40)
    listings: list[JobListingCreate] = Field(default_factory=list)


class CompanyListingsIn(BaseModel):
    listings: list[JobListingCreate] = Field(default_factory=list)


class RequirementScore(BaseModel):
    requirement: str
    matched: bool
    priority: RequirementPriorityValue = "preferred"
    evidence: EvidenceStatus = "not_shown"


class CategoryScore(BaseModel):
    key: str
    label: str
    weight: int
    matched: int
    total: int
    matched_items: list[str]
    missing_items: list[str]
    items: list[RequirementScore] = Field(default_factory=list)
    score: float


class MatchResult(BaseModel):
    job: JobListingOut
    percentage: int
    matched: list[str]
    missing: list[str]
    category_scores: list[CategoryScore]
    requires_volunteer_review: bool = True
    scored_fields: list[str] = Field(
        default_factory=lambda: ["skills", "work_experience", "languages", "education"]
    )
    excluded_fields: list[str] = Field(
        default_factory=lambda: [
            "name",
            "phone",
            "email",
            "address",
            "date_of_birth",
            "gender",
            "photo",
        ]
    )


class TemporaryMatchExperience(BaseModel):
    title_km: str = ""
    title_en: str = ""
    description_km: str = ""
    description_en: str = ""


class TemporaryMatchEducation(BaseModel):
    level: str = ""
    field: str = ""
    description: str = ""


class TemporaryMatchLanguage(BaseModel):
    name: str = ""
    proficiency: str = ""


class TemporaryMatchProfile(BaseModel):
    """Only job-relevant CV evidence; never contains personal identifiers."""

    skills: list[str] = Field(default_factory=list, max_length=20)
    experiences: list[TemporaryMatchExperience] = Field(
        default_factory=list, max_length=20
    )
    education: list[TemporaryMatchEducation] = Field(
        default_factory=list, max_length=20
    )
    languages: list[TemporaryMatchLanguage] = Field(default_factory=list, max_length=20)


class TranslationWrite(BaseModel):
    source_snapshot: str = ""
    english_result: str = ""
    result_type: ResultType = "manual"
    is_demo_output: bool = False


class TranslationOut(BaseModel):
    field_key: str
    source_snapshot: str
    english_result: str
    result_type: ResultType
    state: str
    is_demo_output: bool
    approved: bool
    approved_at: str | None = None
    current_source: str
    source_matches: bool
