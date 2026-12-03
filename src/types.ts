export type Language = "km" | "en";
export type Page =
  | "dashboard"
  | "create"
  | "cvs"
  | "matching"
  | "templates"
  | "companies"
  | "users"
  | "settings";
export type TemplateId =
  | "modern"
  | "classic"
  | "purple"
  | "slate"
  | "navy"
  | "reference"
  | "sheet"
  | "ribbon"
  | "muth"
  | "mono"
  | "charcoal";

/** How much the AI may write beyond the sheet facts. */
export type DetailLevel = "low" | "medium" | "high";

export type CVStatus = "Draft" | "Completed";
export type TranslationState = "idle" | "loading" | "success" | "error";
export type TranslationResultType = "manual" | "prototype" | "ai" | "unavailable";

/**
 * A prototype translation result is only valid while `sourceSnapshot` matches the
 * exact Khmer text it was created from. Results are stored per field key so a
 * result can never be reused by another field, section, or candidate.
 */
export interface TranslationBinding {
  sourceSnapshot: string;
  generatedSample: string;
  state: TranslationState;
  error: string;
  isDemoOutput: boolean;
  /**
   * Where the English came from. Required on purpose: a binding that forgets it
   * would silently relabel an AI result as volunteer-typed on the next save.
   */
  resultType: TranslationResultType;
}

export interface PhotoConsent {
  given: boolean;
  at: string;
}

export interface Experience {
  id: string;
  titleKm: string;
  titleEn: string;
  company: string;
  location: string;
  start: string;
  end: string;
  current: boolean;
  descriptionKm: string;
  descriptionEn: string;
  approved: boolean;
  translationState?: "idle" | "success" | "error";
  sourceSnapshot?: string;
  generatedSample?: string;
  translationError?: string;
  isDemoOutput?: boolean;
  resultType: TranslationResultType;
}

export interface Education {
  id: string;
  institution: string;
  level: string;
  field: string;
  start: string;
  end: string;
  description: string;
}

export interface Certificate {
  id: string;
  /** Deprecated: certificates are image-only. Kept so older records still load. */
  name: string;
  /** Short-course provider, printed as "Name — Provider" (skipped when equal to the name). */
  organization: string;
  date: string;
  description: string;
  fileName?: string;
  fileType?: string;
  fileSize?: number;
  preview?: string;
  /** Server-side file id when the CV is stored in the local backend. */
  fileId?: string;
  /** The scan as uploaded, kept after "Clean scan" so it can be restored. */
  originalFileId?: string;
  confirmed: boolean;
}

export interface Reference {
  id: string;
  name: string;
  relationship: string;
  organization: string;
  phone: string;
  email: string;
}

export interface Candidate {
  id: string;
  isDemo?: boolean;
  /** Ephemeral matching-only profile; never serialized to CV storage. */
  isTemporary?: boolean;
  /** Retained original upload; downloadable/previewable from the account CV. */
  sourceFileName?: string;
  nameKm: string;
  nameEn: string;
  positionKm: string;
  positionEn: string;
  phone: string;
  /** Prints "(Telegram)" under the number, like the HRCC reference CVs. */
  phoneTelegram?: boolean;
  email: string;
  birthDate: string;
  gender: string;
  addressKm: string;
  addressEn: string;
  /** "About me" paragraph, Khmer source and reviewed English. */
  profileKm: string;
  profileEn: string;
  /** Cleared when the volunteer does not want an About me block on the CV. */
  profileEnabled?: boolean;
  /** One generated sentence under the keyword list. */
  skillsNoteEn?: string;
  /** Chosen at import; also the level the AI Review step regenerates at. */
  detailLevel?: DetailLevel;
  photo?: string;
  /** Server-side photo file id when the CV is stored in the local backend. */
  photoFileId?: string;
  photoName?: string;
  photoType?: string;
  photoSize?: number;
  photoPosition: number;
  photoPositionX?: number;
  photoZoom?: number;
  experiences: Experience[];
  education: Education[];
  skillsKm: string[];
  skillsEn: string[];
  languages: { id: string; name: string; proficiency: string }[];
  certificates: Certificate[];
  references: Reference[];
  reviewApprovals?: Record<string, boolean>;
  translations?: Record<string, TranslationBinding>;
  suggestedJobIds?: string[];
  template: TemplateId;
  status: CVStatus;
  wizardStep?: number;
  completedAt?: string;
  photoCropConfirmed?: boolean;
  photoConsent?: PhotoConsent;
  updatedAt: string;
  createdAt: string;
  /** Set when the record was archived in the local backend (null when active). */
  archivedAt?: string;
  /** Administrator-only: which account owns this CV. */
  ownerEmail?: string;
  /** Server permission: false means the CV is visible but read-only here. */
  canEdit?: boolean;
  /** Optimistic-concurrency version from the local backend. */
  version?: number;
}

export interface TemporaryMatchProfile {
  skills: string[];
  experiences: {
    titleKm: string;
    titleEn: string;
    descriptionKm: string;
    descriptionEn: string;
  }[];
  education: {
    level: string;
    field: string;
    description: string;
  }[];
  languages: {
    name: string;
    proficiency: string;
  }[];
}

export interface Settings {
  language: Language;
  template: TemplateId;
  aiMode: "Translate Only" | "Professional" | "Detailed";
  autosave: boolean;
  /** Added first to every imported CV; the volunteer's own reference follows it. */
  defaultReference: { name: string; relationship: string; phone: string };
  /**
   * Where CVs are stored. "browser" keeps the original localStorage behaviour;
   * "server" uses the local FastAPI backend. Browser data is never migrated.
   */
  storageMode: "browser" | "server";
}

export type RequirementCategory =
  | "skills"
  | "experience"
  | "education"
  | "languages"
  | "duty_keywords"
  | "education_fields";
export type RequirementPriority = "essential" | "preferred";
export type EvidenceStatus = "direct" | "transferable" | "not_shown" | "does_not_meet_minimum";

export interface RequirementPriorityEntry {
  category: RequirementCategory;
  value: string;
  priority: RequirementPriority;
}

export interface JobRequirements {
  skills: string[];
  experience: string[];
  education: string[];
  languages: string[];
  duty_keywords?: string[];
  education_fields?: string[];
  priorities?: RequirementPriorityEntry[];
}

export interface JobListing {
  id: string;
  isDemo: boolean;
  source: "demo" | "volunteer" | "company";
  level?: "entry" | "mid" | "senior" | "unclassified";
  /** Company listings are shared reference data; volunteers can read but not edit. */
  isShared?: boolean;
  /** Employer row this listing belongs to, when the backend linked one. */
  companyId?: string | null;
  /** Source document an imported company listing came from. */
  sourceFile?: string;
  title: string;
  company: string;
  /** Number of openings for this role; null means the form did not specify it. */
  headcount?: number | null;
  location: string;
  workType: string;
  summary: string;
  category?: string;
  salary?: string;
  benefits?: string;
  responsibilities?: string;
  requirements: JobRequirements;
  /** Null means a newly created or changed job still needs admin review. */
  requirementsReviewedAt?: string | null;
  /** Null means the listing is a draft; publishing is what makes it live. */
  publishedAt?: string | null;
  /** Computed by the backend: archived wins, then unpublished is a draft. */
  status?: JobStatus;
  archivedAt?: string | null;
  updatedAt: string;
}

/** The three states the management UI filters by. */
export type JobStatus = "live" | "draft" | "archived";

export interface Company {
  id: string;
  name: string;
  canonicalKey: string;
  introduction: string;
  address: string;
  contact: string;
  workingConditions: string;
  createdAt: string;
  updatedAt: string;
  archivedAt?: string | null;
  status: JobStatus;
  totalListings: number;
  liveCount: number;
  draftCount: number;
  archivedCount: number;
}

export interface CompanyDetail extends Company {
  listings: JobListing[];
}
