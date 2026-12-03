/**
 * Typed client for the local KhmerCV backend.
 *
 * The app works in two storage modes:
 *  - "browser" (default): localStorage, exactly as before;
 *  - "server": this API, backed by SQLite on 127.0.0.1.
 *
 * Nothing here reads or migrates localStorage. A server record is never
 * substituted for a browser record, and a failed request never reports success.
 */

import type {
  Candidate,
  Certificate,
  Company,
  CompanyDetail,
  JobListing,
  JobRequirements,
  TemporaryMatchProfile,
  TemplateId,
  TranslationBinding,
} from "./types";

const RAW_BASE = (import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "";

/**
 * Ask the server to finish an upload that is already assembled.
 *
 * `/complete` is idempotent per token, so calling it again is free when the
 * first attempt finished and correct when it did not. Waiting and asking again
 * is better than re-uploading: a 409 `upload_in_progress` means the bytes are
 * already there and another request is reading them.
 */
async function completeCvImport(basePath: string, token: string) {
  const url = `${basePath}/complete?client_token=${encodeURIComponent(token)}`;
  // The server function is capped at 60 s and claims for 120 s. These waits add
  // up to more than that, so the last attempt finds either the finished CV or a
  // claim old enough to be treated as a killed function.
  const waits = [10_000, 25_000, 50_000, 45_000];
  for (let attempt = 0; ; attempt += 1) {
    try {
      return await request<{
        cv: ApiCV;
        dropped_jobs: number;
        scanned_certificates: number;
        ocr_used: boolean;
      }>("POST", url, { timeoutMs: 60_000 });
    } catch (error) {
      const busy = error instanceof ApiError && error.code === "upload_in_progress";
      if (!busy || attempt >= waits.length) throw error;
      await new Promise((resolve) => window.setTimeout(resolve, waits[attempt]));
    }
  }
}

export const API_BASE = (RAW_BASE || "http://127.0.0.1:8000").replace(/\/+$/, "");
// A CV is not a video: 50 MB is a safety ceiling, not a rule the UI enforces
// beyond this, and it exists because the bytes are stored in the database.
export const MAX_CV_IMPORT_BYTES = 50 * 1024 * 1024;
export const MAX_CV_IMPORT_MB = MAX_CV_IMPORT_BYTES / (1024 * 1024);

/**
 * One identifier per file attempt. Random, not derived from the file: two files
 * with the same name and size are still different documents.
 */
export function newImportToken(): string {
  const cryptoApi = globalThis.crypto;
  if (cryptoApi?.randomUUID) return cryptoApi.randomUUID();
  return `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

/** True when the API runs on this machine, so copy can say where data lives. */
export const LOCAL_API = /^(https?:\/\/)?(127\.0\.0\.1|localhost)([:/]|$)/i.test(API_BASE);

/**
 * Coerce a requirement list to strings.
 *
 * A job row is edited by hand and by import, so a list can arrive holding a
 * number, a null, or a nested object. Rendering then calls `.toLowerCase()` on a
 * non-string and React unmounts the whole root — a blank page from one bad cell.
 * Normalising at the boundary means every view downstream can trust the type.
 */
function stringList(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  const out: string[] = [];
  for (const item of value) {
    // Only primitives that a human could have typed. An object would become
    // "[object Object]" and then be scored as a real requirement, which turns
    // corrupt data into a confident-looking match percentage instead of a
    // visible gap.
    if (typeof item === "string") {
      const text = item.trim();
      if (text) out.push(text);
    } else if (typeof item === "number" && Number.isFinite(item)) {
      out.push(String(item));
    }
  }
  return out;
}

/** A hosted function that never answers must surface as an error, not a spinner. */
const REQUEST_TIMEOUT_MS = 20_000;

/** Session token + account. Stored under its own key; CV storage is untouched. */
const SESSION_KEY = "khmercv-session-v1";

export interface SessionUser {
  id: string;
  email: string;
  name: string;
  role: "admin" | "user";
}

export interface Session {
  token: string;
  user: SessionUser;
}

export function readSession(): Session | null {
  try {
    const raw = localStorage.getItem(SESSION_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Session;
    if (!parsed?.token || !parsed?.user?.id) return null;
    return parsed;
  } catch {
    return null;
  }
}

export function writeSession(session: Session): void {
  try {
    localStorage.setItem(SESSION_KEY, JSON.stringify(session));
  } catch {
    /* the app still works for this tab */
  }
}

export function clearSession(): void {
  try {
    localStorage.removeItem(SESSION_KEY);
  } catch {
    /* ignore */
  }
}

let currentToken: string | null = null;
let authExpiredHandler: ((rejectedToken: string | null) => void) | null = null;

export function setAuthToken(token: string | null): void {
  currentToken = token;
}

/** Registered by the app; called when the API rejects the session. */
export function setAuthExpiredHandler(
  handler: ((rejectedToken: string | null) => void) | null,
): void {
  authExpiredHandler = handler;
}

export class ApiError extends Error {
  code: string;
  status?: number;
  details?: unknown;

  constructor(message: string, code = "api_error", status?: number, details?: unknown) {
    super(message);
    this.code = code;
    this.status = status;
    this.details = details;
  }
}

export interface CompletionIssue {
  step: number;
  section: string;
  field: string;
  message: string;
}

export interface HealthPayload {
  status: string;
  app: string;
  version: string;
  database: string;
  uploads_writable: boolean;
  cvs: { draft: number; completed: number };
  allowed_origins: string[];
  /** "local" when the backend writes to a database on this machine. */
  deployment?: "local" | "hosted";
  file_storage?: string;
}

/** Wording that matches reality: a hosted API is never "started" by the user. */
function connectionMessage(reason: "timeout" | "network", write = false): string {
  if (LOCAL_API) {
    if (reason === "network") {
      return `The local backend is not reachable at ${API_BASE}. Start it, then try again.`;
    }
    return write
      ? `The local backend at ${API_BASE} did not answer in time. Reload this CV before saving again.`
      : `The local backend at ${API_BASE} did not answer in time. Check that it is still running, then retry.`;
  }
  if (reason === "network") {
    return `The server at ${API_BASE} could not be reached. Check your connection, then retry.`;
  }
  // A timed-out write is not a failed write: the server may have committed it.
  return write
    ? "The server did not answer in time, so this change may or may not have been saved. Reload the CV before saving again."
    : `The server did not answer within ${REQUEST_TIMEOUT_MS / 1000} seconds. Retry in a moment.`;
}

function failureCode(reason: "timeout" | "network"): string {
  return reason === "timeout" ? "request_timeout" : "connection_failed";
}

function readError(payload: unknown): { code?: string; message?: string; details?: unknown } {
  if (payload && typeof payload === "object" && "error" in payload) {
    const error = (payload as { error?: unknown }).error;
    if (error && typeof error === "object") {
      return error as { code?: string; message?: string; details?: unknown };
    }
  }
  return {};
}

async function request<T>(
  method: string,
  path: string,
  options: {
    json?: unknown;
    body?: BodyInit;
    headers?: Record<string, string>;
    /** Long-running calls (the sheet import) need more than the default budget. */
    timeoutMs?: number;
  } = {},
): Promise<T> {
  const usedToken = currentToken;
  const headers = {
    ...(options.json === undefined ? {} : { "Content-Type": "application/json" }),
    ...(currentToken ? { Authorization: `Bearer ${currentToken}` } : {}),
    ...options.headers,
  };
  const url = `${API_BASE}${path}`;
  const body = options.json === undefined ? options.body : JSON.stringify(options.json);
  const write = !(method === "GET" || method === "HEAD");
  // A GET may be replayed safely; a write must never be sent twice.
  const attempts = write ? 1 : 2;
  let failure: "timeout" | "network" = "network";

  for (let attempt = 0; attempt < attempts; attempt += 1) {
    const controller = new AbortController();
    // The timer covers the body too: headers arriving and then stalling is a
    // real hosted failure mode, and it must not leave the UI spinning.
    const timer = window.setTimeout(
      () => controller.abort(),
      options.timeoutMs ?? REQUEST_TIMEOUT_MS,
    );
    try {
      const response = await fetch(url, { method, headers, body, signal: controller.signal });
      const text = await response.text();
      let payload: unknown = null;
      if (text) {
        try {
          payload = JSON.parse(text);
        } catch {
          payload = null; // HTML error page from the platform, not our JSON shape
        }
      }

      if (!response.ok) {
        if (response.status === 502 || response.status === 503 || response.status === 504) {
          // The platform's own HTML error page carries no message, but our API
          // does: a 503 from the scan reader says the AI is busy, which is more
          // useful than "the server did not answer". Only fall back to the
          // generic copy when the body was not our error shape.
          const serverError = readError(payload);
          throw new ApiError(
            serverError.message ?? connectionMessage("timeout", write),
            serverError.code ?? "request_timeout",
            response.status,
            serverError.details,
          );
        }
        const error = readError(payload);
        const code = error.code ?? "api_error";
        if (response.status === 401 && code === "not_signed_in") authExpiredHandler?.(usedToken);
        throw new ApiError(
          error.message ?? `The backend rejected this request (${response.status}).`,
          code,
          response.status,
          error.details,
        );
      }

      return (response.status === 204 ? undefined : payload) as T;
    } catch (error) {
      // A rejection from the server is final; only transport failures retry.
      if (error instanceof ApiError) throw error;
      failure =
        error instanceof DOMException && error.name === "AbortError" ? "timeout" : "network";
      // A cold start or a dropped keep-alive is worth one retry; a timeout is not.
      if (attempt + 1 < attempts && failure === "network") {
        await new Promise((resolve) => window.setTimeout(resolve, 900));
        continue;
      }
      throw new ApiError(connectionMessage(failure, write), failureCode(failure));
    } finally {
      window.clearTimeout(timer);
    }
  }
  throw new ApiError(connectionMessage(failure, write), failureCode(failure));
}

/* ------------------------------------------------------------------ types */

export interface ApiTranslation {
  source_snapshot: string;
  generated_sample: string;
  state: string;
  error: string;
  is_demo_output: boolean;
  result_type: "manual" | "prototype" | "ai" | "unavailable";
}

/** Envelope from `POST /api/cvs/{id}/translations/{field}/generate`. */
export interface ApiGenerateResult {
  available: boolean;
  message: string;
  /** Present only when `available` is true: the exact English that was stored. */
  english?: string;
  result_type?: "prototype" | "ai";
  cv?: ApiCV | null;
}

export interface ApiExperience {
  id: string;
  title_km: string;
  title_en: string;
  company: string;
  location: string;
  start: string;
  end: string;
  current: boolean;
  description_km: string;
  description_en: string;
  approved: boolean;
  source_snapshot: string;
  result_type: "manual" | "prototype" | "ai" | "unavailable";
}

export interface ApiEducation {
  id: string;
  institution: string;
  level: string;
  field: string;
  start: string;
  end: string;
  description: string;
}

export interface ApiCertificate {
  id: string;
  name: string;
  organization: string;
  date: string;
  description: string;
  confirmed: boolean;
  file_id: string | null;
  original_file_id: string | null;
  file_name: string | null;
  file_type: string | null;
  file_size: number | null;
}

export interface ApiReference {
  id: string;
  name: string;
  relationship: string;
  organization: string;
  phone: string;
  email: string;
}

export interface ApiLanguage {
  id: string;
  name: string;
  proficiency: string;
}

export interface ApiUser {
  id: string;
  email: string;
  name: string;
  role: "admin" | "user";
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface BulkResult {
  updated: string[];
  skipped: string[];
}

export interface ApiCV {
  id: string;
  status: "Draft" | "Completed";
  template: TemplateId;
  wizard_step: number;
  is_demo: boolean;
  version: number;
  created_at: string;
  updated_at: string;
  completed_at: string | null;
  archived_at: string | null;
  name_km: string;
  name_en: string;
  position_km: string;
  position_en: string;
  phone: string;
  phone_telegram: boolean;
  email: string;
  birth_date: string;
  gender: string;
  address_km: string;
  address_en: string;
  profile_km: string;
  profile_en: string;
  profile_enabled: boolean;
  skills_note_en: string;
  detail_level: "low" | "medium" | "high";
  photo_file_id: string | null;
  photo_url: string | null;
  source_file_name: string | null;
  can_edit: boolean;
  owner_email: string | null;
  photo_position_y: number;
  photo_position_x: number;
  photo_zoom: number;
  photo_crop_confirmed: boolean;
  photo_consent: { given: boolean; at: string | null };
  experiences: ApiExperience[];
  education: ApiEducation[];
  skills_km: string[];
  skills_en: string[];
  languages: ApiLanguage[];
  certificates: ApiCertificate[];
  references: ApiReference[];
  translations: Record<string, ApiTranslation>;
  review_approvals: Record<string, boolean>;
  suggested_job_ids: string[];
}

export interface ApiJob {
  id: string;
  company_id: string | null;
  source: "demo" | "volunteer" | "company";
  is_demo: boolean;
  is_shared: boolean;
  source_file: string;
  level: "entry" | "mid" | "senior" | "unclassified";
  title: string;
  company: string;
  headcount: number | null;
  location: string;
  work_type: string;
  summary: string;
  category?: string;
  salary?: string;
  benefits?: string;
  responsibilities?: string;
  requirements: JobRequirements;
  requirements_reviewed_at: string | null;
  published_at: string | null;
  status: "live" | "draft" | "archived";
  active: boolean;
  created_at: string;
  updated_at: string;
  archived_at: string | null;
}

export interface ApiCompany {
  id: string;
  name: string;
  canonical_key: string;
  introduction: string;
  address: string;
  contact: string;
  working_conditions: string;
  created_at: string;
  updated_at: string;
  archived_at: string | null;
  status: "live" | "draft" | "archived";
  total_listings: number;
  live_count: number;
  draft_count: number;
  archived_count: number;
}

export interface ApiCompanyDetail extends ApiCompany {
  listings: ApiJob[];
}

interface ApiTemporaryMatchProfile {
  skills: string[];
  experiences: {
    title_km: string;
    title_en: string;
    description_km: string;
    description_en: string;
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

/* -------------------------------------------------------------- mapping */

/** Convert an API CV into the shape the existing components already use. */
const CLIENT_TRANSLATION_STATE: Record<string, TranslationBinding["state"]> = {
  approved: "success",
  needs_review: "success",
  success: "success",
  error: "error",
  unavailable: "error",
  idle: "idle",
  loading: "loading",
};

export function candidateFromApi(cv: ApiCV, photo?: string): Candidate {
  const translations: Record<string, TranslationBinding> = {};
  for (const [key, value] of Object.entries(cv.translations ?? {})) {
    translations[key] = {
      sourceSnapshot: value.source_snapshot,
      generatedSample: value.generated_sample,
      state: CLIENT_TRANSLATION_STATE[value.state] ?? "idle",
      error: value.error,
      isDemoOutput: value.is_demo_output,
      resultType: value.result_type,
    };
  }

  return {
    id: cv.id,
    isDemo: cv.is_demo,
    nameKm: cv.name_km,
    nameEn: cv.name_en,
    positionKm: cv.position_km,
    positionEn: cv.position_en,
    phone: cv.phone,
    phoneTelegram: cv.phone_telegram,
    email: cv.email,
    birthDate: cv.birth_date,
    gender: cv.gender,
    addressKm: cv.address_km,
    addressEn: cv.address_en,
    profileKm: cv.profile_km,
    profileEn: cv.profile_en,
    profileEnabled: cv.profile_enabled,
    skillsNoteEn: cv.skills_note_en,
    detailLevel: cv.detail_level,
    // Photos need a token, so they are fetched as data URLs; a bare URL would
    // always 401 once accounts are enabled.
    photo: photo ?? undefined,
    photoFileId: cv.photo_file_id ?? undefined,
    sourceFileName: cv.source_file_name ?? undefined,
    photoPosition: cv.photo_position_y,
    photoPositionX: cv.photo_position_x,
    photoZoom: cv.photo_zoom,
    experiences: cv.experiences.map((item) => ({
      id: item.id,
      titleKm: item.title_km,
      titleEn: item.title_en,
      company: item.company,
      location: item.location,
      start: item.start,
      end: item.end,
      current: item.current,
      descriptionKm: item.description_km,
      descriptionEn: item.description_en,
      approved: item.approved,
      translationState: item.description_en
        ? "success"
        : item.result_type === "unavailable"
          ? "error"
          : "idle",
      sourceSnapshot: item.source_snapshot,
      generatedSample: item.result_type === "prototype" ? item.description_en : "",
      translationError: "",
      isDemoOutput: item.result_type === "prototype",
      resultType: item.result_type,
    })),
    education: cv.education.map((item) => ({
      id: item.id,
      institution: item.institution,
      level: item.level,
      field: item.field,
      start: item.start,
      end: item.end,
      description: item.description,
    })),
    skillsKm: [...cv.skills_km],
    skillsEn: [...cv.skills_en],
    languages: cv.languages.map((item) => ({ ...item })),
    certificates: cv.certificates.map((item): Certificate => ({
      id: item.id,
      name: item.name,
      organization: item.organization,
      date: item.date,
      description: item.description,
      confirmed: item.confirmed,
      fileName: item.file_name ?? undefined,
      fileType: item.file_type ?? undefined,
      fileSize: item.file_size ?? undefined,
      fileId: item.file_id ?? undefined,
      originalFileId: item.original_file_id ?? undefined,
    })),
    references: cv.references.map((item) => ({ ...item })),
    reviewApprovals: { ...cv.review_approvals },
    translations,
    suggestedJobIds: [...cv.suggested_job_ids],
    template: cv.template,
    status: cv.status,
    wizardStep: cv.wizard_step,
    completedAt: cv.completed_at ?? undefined,
    photoCropConfirmed: cv.photo_crop_confirmed,
    photoConsent: { given: cv.photo_consent.given, at: cv.photo_consent.at ?? "" },
    version: cv.version,
    updatedAt: cv.updated_at,
    createdAt: cv.created_at,
    archivedAt: cv.archived_at ?? undefined,
    ownerEmail: cv.owner_email ?? undefined,
    canEdit: cv.can_edit,
  };
}

/** Fields the API accepts on write. */
export function payloadFromCandidate(candidate: Candidate) {
  return {
    template: candidate.template,
    wizard_step: candidate.wizardStep ?? 0,
    name_km: candidate.nameKm,
    name_en: candidate.nameEn,
    position_km: candidate.positionKm,
    position_en: candidate.positionEn,
    phone: candidate.phone,
    phone_telegram: Boolean(candidate.phoneTelegram),
    email: candidate.email,
    birth_date: candidate.birthDate,
    gender: candidate.gender,
    address_km: candidate.addressKm,
    address_en: candidate.addressEn,
    profile_km: candidate.profileKm,
    profile_en: candidate.profileEn,
    profile_enabled: candidate.profileEnabled !== false,
    skills_note_en: candidate.skillsNoteEn ?? "",
    detail_level: candidate.detailLevel ?? "low",
    photo_position_y: candidate.photoPosition,
    photo_position_x: candidate.photoPositionX ?? 50,
    photo_zoom: candidate.photoZoom ?? 1,
    photo_crop_confirmed: Boolean(candidate.photoCropConfirmed),
    photo_consent: {
      given: Boolean(candidate.photoConsent?.given),
      at: candidate.photoConsent?.at || null,
    },
    experiences: candidate.experiences.map((item) => ({
      id: item.id,
      title_km: item.titleKm,
      title_en: item.titleEn,
      company: item.company,
      location: item.location,
      start: item.start,
      end: item.end,
      current: item.current,
      description_km: item.descriptionKm,
      description_en: item.descriptionEn,
      approved: item.approved,
      source_snapshot: item.sourceSnapshot ?? "",
      result_type: item.resultType ?? (item.isDemoOutput ? "prototype" : "manual"),
    })),
    education: candidate.education.map((item) => ({ ...item })),
    skills_km: candidate.skillsKm,
    skills_en: candidate.skillsEn,
    languages: candidate.languages.map((item) => ({ ...item })),
    certificates: candidate.certificates.map((item) => ({
      id: item.id,
      name: item.name,
      organization: item.organization,
      date: item.date,
      description: item.description,
      confirmed: item.confirmed,
    })),
    references: candidate.references.map((item) => ({ ...item })),
    // The API schema is snake_case; camelCase keys would deserialize to empty
    // bindings and silently drop approvals.
    translations: Object.fromEntries(
      Object.entries(candidate.translations ?? {}).map(([key, value]) => [
        key,
        {
          source_snapshot: value.sourceSnapshot,
          generated_sample: value.generatedSample,
          state: value.state,
          error: value.error,
          is_demo_output: value.isDemoOutput,
          result_type: value.resultType ?? (value.isDemoOutput ? "prototype" : "manual"),
        },
      ]),
    ),
    review_approvals: candidate.reviewApprovals ?? {},
    suggested_job_ids: candidate.suggestedJobIds ?? [],
  };
}

export function jobFromApi(job: ApiJob): JobListing {
  return {
    id: job.id,
    isDemo: job.is_demo,
    source: job.source,
    isShared: job.is_shared,
    companyId: job.company_id ?? null,
    level: job.level,
    title: job.title,
    company: job.company,
    headcount: job.headcount ?? null,
    location: job.location,
    workType: job.work_type,
    summary: job.summary,
    category: job.category || "",
    salary: job.salary || "",
    benefits: job.benefits || "",
    responsibilities: job.responsibilities || "",
    sourceFile: job.source_file || "",
    requirements: {
      skills: stringList(job.requirements?.skills),
      experience: stringList(job.requirements?.experience),
      languages: stringList(job.requirements?.languages),
      education: stringList(job.requirements?.education),
      ...(stringList(job.requirements?.duty_keywords).length
        ? { duty_keywords: stringList(job.requirements?.duty_keywords) }
        : {}),
      ...(stringList(job.requirements?.education_fields).length
        ? { education_fields: stringList(job.requirements?.education_fields) }
        : {}),
      priorities: [...(job.requirements.priorities ?? [])],
    },
    requirementsReviewedAt: job.requirements_reviewed_at,
    publishedAt: job.published_at,
    status: job.status,
    archivedAt: job.archived_at,
    updatedAt: job.updated_at,
  };
}

export function companyFromApi(company: ApiCompany): Company {
  return {
    id: company.id,
    name: company.name,
    canonicalKey: company.canonical_key,
    introduction: company.introduction,
    address: company.address,
    contact: company.contact,
    workingConditions: company.working_conditions,
    createdAt: company.created_at,
    updatedAt: company.updated_at,
    archivedAt: company.archived_at,
    status: company.status,
    totalListings: company.total_listings,
    liveCount: company.live_count,
    draftCount: company.draft_count,
    archivedCount: company.archived_count,
  };
}

export function companyDetailFromApi(company: ApiCompanyDetail): CompanyDetail {
  return {
    ...companyFromApi(company),
    listings: company.listings.map(jobFromApi),
  };
}

export interface CompanyProfileInput {
  name: string;
  introduction: string;
  address: string;
  contact: string;
  workingConditions: string;
}

function jobPayload(listing: JobListing, includeClientId = false) {
  return {
    ...(includeClientId ? { client_id: listing.id } : {}),
    title: listing.title,
    company: listing.company,
    headcount: listing.headcount ?? null,
    location: listing.location,
    work_type: listing.workType,
    summary: listing.summary,
    category: listing.category ?? "",
    salary: listing.salary ?? "",
    benefits: listing.benefits ?? "",
    responsibilities: listing.responsibilities ?? "",
    source_file: listing.sourceFile ?? "",
    level: listing.level ?? "unclassified",
    requirements: listing.requirements,
  };
}

/* ------------------------------------------------------------- endpoints */

export const api = {
  health: () => request<HealthPayload>("GET", "/api/health"),

  authConfig: () =>
    request<{ mode: string; enabled: boolean; supabase_url: string }>("GET", "/api/auth/config"),

  login: (email: string, password: string) =>
    request<{ token: string; user: SessionUser }>("POST", "/api/auth/login", {
      json: { email, password },
    }),

  me: () => request<{ user: SessionUser }>("GET", "/api/auth/me"),

  logout: () => request<{ ok: boolean }>("POST", "/api/auth/logout"),

  listUsers: () => request<{ users: ApiUser[]; current_user_id: string }>("GET", "/api/users"),

  createUser: (input: { email: string; name: string; role: "admin" | "user"; password: string }) =>
    request<{ user: ApiUser }>("POST", "/api/users", { json: input }),

  setUserActive: (id: string, isActive: boolean) =>
    request<{ user: ApiUser }>("POST", `/api/users/${id}/active`, {
      json: { is_active: isActive },
    }),

  setUserPassword: (id: string, password: string) =>
    request<{ ok: boolean; token?: string }>("POST", `/api/users/${id}/password`, {
      json: { password },
    }),

  setUserRole: (id: string, role: "admin" | "user") =>
    request<{ user: ApiUser }>("POST", `/api/users/${id}/role`, { json: { role } }),

  deleteUser: (id: string) => request<{ ok: boolean }>("DELETE", `/api/users/${id}`),

  listCvs: (includeArchived = false) =>
    request<ApiCV[]>("GET", `/api/cvs?include_archived=${includeArchived ? "true" : "false"}`),

  createCv: (template: TemplateId = "modern") =>
    request<ApiCV>("POST", "/api/cvs", { json: { template, is_demo: false } }),

  /** One pasted spreadsheet row → a draft CV with every field filled. */
  importCv: (
    row: string,
    defaultReference?: { name: string; relationship: string; phone: string },
    template: TemplateId = "modern",
    detail: "low" | "medium" | "high" = "low",
  ) =>
    request<{ cv: ApiCV; dropped_jobs: number }>("POST", "/api/cvs/import", {
      json: { row, default_reference: defaultReference, template, detail },
      // One row is a large prompt: the model can take 20-40 s. The server budget
      // is 45 s, so this only fires when the platform itself is unreachable.
      timeoutMs: 60_000,
    }),

  /** Chunked upload bypasses Vercel's 4.5 MiB per-request cap.
   *
   * `clientToken` makes a retry safe: /complete is idempotent per token, so a
   * browser that timed out and cannot know whether the server finished gets the
   * existing CV back instead of importing the same file a second time.
   */
  importCvFile: async (file: File, template: TemplateId = "modern", clientToken = "") => {
    const token = clientToken || newImportToken();
    const upload = await request<{ upload_id: string; chunk_size: number }>(
      "POST",
      "/api/cvs/import-file/uploads",
      {
        json: {
          filename: file.name,
          size_bytes: file.size,
          permission_confirmed: true,
          template_name: template,
          client_token: token,
        },
      },
    );
    const basePath = `/api/cvs/import-file/uploads/${encodeURIComponent(upload.upload_id)}`;
    try {
      if (upload.chunk_size < 1 || upload.chunk_size > 2 * 1024 * 1024) {
        throw new ApiError("The server returned an invalid upload chunk size.");
      }
      const chunkCount = Math.ceil(file.size / upload.chunk_size);
      for (let index = 0; index < chunkCount; index += 1) {
        const chunk = file.slice(
          index * upload.chunk_size,
          Math.min(file.size, (index + 1) * upload.chunk_size),
        );
        await request<{ chunk_index: number; bytes_received: number }>(
          "PUT",
          `${basePath}/chunks/${index}`,
          {
            body: chunk,
            headers: { "Content-Type": "application/octet-stream" },
            timeoutMs: 60_000,
          },
        );
      }
      return await completeCvImport(basePath, token);
    } catch (error) {
      // Deleting while the server may still be importing would pull the chunks
      // (or, worse, the idempotency row) out from under it. Only a definite
      // rejection of this upload is cleaned up here.
      const keepUpload =
        error instanceof ApiError &&
        (error.code === "connection_failed" ||
          error.code === "request_timeout" ||
          error.code === "upload_in_progress");
      if (!keepUpload) {
        try {
          await request("DELETE", basePath);
        } catch {
          // Expired or already-cleaned sessions are removed by the backend.
        }
      }
      throw error;
    }
  },

  /** Parse a job-description PDF via page-to-JPG vision extraction (never text-layer). */
  parseJobPdf: async (file: File) => {
    const body = new FormData();
    body.append("file", file, file.name);
    return request<{
      pages: number;
      listing: {
        company: string;
        title: string;
        location: string;
        work_type: string;
        salary: string;
        benefits: string;
        category: string;
        responsibilities: string;
        summary: string;
        source_file: string;
      };
      needs_review?: boolean;
      warnings?: string[];
    }>("POST", "/api/jobs/parse-pdf", {
      body,
      timeoutMs: 90_000,
    });
  },

  /** Extract qualifications for one-time matching; this never creates a CV row. */
  matchTemporaryCv: async (file: File): Promise<TemporaryMatchProfile> => {
    const body = new FormData();
    body.append("file", file, file.name);
    body.append("permission_confirmed", "true");
    const profile = await request<ApiTemporaryMatchProfile>("POST", "/api/matching/temporary-cv", {
      body,
      timeoutMs: 60_000,
    });
    return {
      skills: profile.skills,
      experiences: profile.experiences.map((item) => ({
        titleKm: item.title_km,
        titleEn: item.title_en,
        descriptionKm: item.description_km,
        descriptionEn: item.description_en,
      })),
      education: profile.education,
      languages: profile.languages,
    };
  },

  getCv: (id: string) => request<ApiCV>("GET", `/api/cvs/${id}`),

  getCvSourceFile: async (id: string): Promise<Blob> => {
    const usedToken = currentToken;
    const response = await fetch(`${API_BASE}/api/cvs/${id}/source`, {
      headers: currentToken ? { Authorization: `Bearer ${currentToken}` } : {},
    });
    if (!response.ok) {
      if (response.status === 401) authExpiredHandler?.(usedToken);
      throw new ApiError(
        response.status === 404
          ? "The original uploaded CV is no longer available."
          : "The original CV could not be loaded. Try again.",
        response.status === 404 ? "cv_source_not_found" : "cv_source_failed",
        response.status,
      );
    }
    return response.blob();
  },

  updateCv: (candidate: Candidate) =>
    request<ApiCV>("PUT", `/api/cvs/${candidate.id}`, {
      json: payloadFromCandidate(candidate),
      headers: { "If-Match": String(candidate.version ?? 1) },
    }),

  saveDraft: (candidate: Candidate) =>
    request<{ cv: ApiCV; saved_at: string; status: string }>(
      "POST",
      `/api/cvs/${candidate.id}/save-draft`,
      {
        json: payloadFromCandidate(candidate),
        headers: { "If-Match": String(candidate.version ?? 1) },
      },
    ),

  finish: (candidate: Candidate) =>
    request<ApiCV>("POST", `/api/cvs/${candidate.id}/finish`, {
      json: payloadFromCandidate(candidate),
      headers: { "If-Match": String(candidate.version ?? 1) },
    }),

  archiveCv: (id: string) => request<ApiCV>("POST", `/api/cvs/${id}/archive`),
  bulkArchive: (ids: string[]) =>
    request<BulkResult>("POST", "/api/cvs/bulk/archive", { json: { ids } }),
  bulkRestore: (ids: string[]) =>
    request<BulkResult>("POST", "/api/cvs/bulk/restore", { json: { ids } }),
  bulkDelete: (ids: string[]) =>
    request<BulkResult>("DELETE", "/api/cvs/bulk/delete", { json: { ids } }),
  restoreCv: (id: string) => request<ApiCV>("POST", `/api/cvs/${id}/restore`),
  duplicateCv: (id: string) => request<ApiCV>("POST", `/api/cvs/${id}/duplicate`),

  photoDataUrl: async (id: string): Promise<string | null> => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    try {
      const response = await fetch(`${API_BASE}/api/cvs/${id}/photo`, {
        cache: "no-store",
        headers: currentToken ? { Authorization: `Bearer ${currentToken}` } : {},
        signal: controller.signal,
      });
      if (!response.ok) return null;
      const blob = await response.blob();
      return await new Promise<string | null>((resolve) => {
        const reader = new FileReader();
        reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : null);
        reader.onerror = () => resolve(null);
        reader.readAsDataURL(blob);
      });
    } catch {
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  },

  /** Certificate images are auth-protected too, so they load as data URLs. */
  fileDataUrl: async (cvId: string, fileId: string): Promise<string | null> => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), REQUEST_TIMEOUT_MS);
    try {
      const response = await fetch(`${API_BASE}/api/cvs/${cvId}/files/${fileId}`, {
        cache: "no-store",
        headers: currentToken ? { Authorization: `Bearer ${currentToken}` } : {},
        signal: controller.signal,
      });
      if (!response.ok) return null;
      const blob = await response.blob();
      return await new Promise<string | null>((resolve) => {
        const reader = new FileReader();
        reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : null);
        reader.onerror = () => resolve(null);
        reader.readAsDataURL(blob);
      });
    } catch {
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  },

  uploadPhoto: (candidate: Candidate, file: File) => {
    const body = new FormData();
    body.append("photo", file, file.name);
    return request<ApiCV>("POST", `/api/cvs/${candidate.id}/photo`, {
      body,
      headers: { "If-Match": String(candidate.version ?? 1) },
    });
  },

  deletePhoto: (candidate: Candidate) => request<ApiCV>("DELETE", `/api/cvs/${candidate.id}/photo`),

  deleteFile: (cvId: string, fileId: string) =>
    request<ApiCV>("DELETE", `/api/cvs/${cvId}/files/${fileId}`),

  uploadCertificate: (candidate: Candidate, certificateId: string, file: File) => {
    const body = new FormData();
    body.append("file", file, file.name);
    return request<ApiCV>(
      "POST",
      `/api/cvs/${candidate.id}/files?certificate_id=${encodeURIComponent(certificateId)}`,
      { body, headers: { "If-Match": String(candidate.version ?? 1) } },
    );
  },

  fileUrl: (cvId: string, fileId: string) => `${API_BASE}/api/cvs/${cvId}/files/${fileId}`,

  /** The CV as an editable PowerPoint (also the file Canva imports as a design). */
  pptxBlob: async (cvId: string): Promise<Blob | null> => {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 60_000);
    try {
      const response = await fetch(`${API_BASE}/api/cvs/${cvId}/pptx`, {
        headers: currentToken ? { Authorization: `Bearer ${currentToken}` } : {},
        signal: controller.signal,
      });
      if (!response.ok) return null;
      return await response.blob();
    } catch {
      return null;
    } finally {
      window.clearTimeout(timer);
    }
  },

  /**
   * Step 3/4: ask the backend for English for one exact Khmer snapshot.
   *
   * The backend decides everything — provider, guards, offline sample — and
   * returns `available: false` with a reason instead of a half-written field.
   * `allowSample` is opt-in so a failed provider call cannot overwrite English
   * the volunteer already typed.
   */
  generateTranslation: (
    cvId: string,
    fieldKey: string,
    mode: "Translate Only" | "Professional" | "Detailed" = "Professional",
    allowSample = false,
  ) =>
    request<ApiGenerateResult>(
      "POST",
      `/api/cvs/${cvId}/translations/${encodeURIComponent(fieldKey)}/generate` +
        `?mode=${encodeURIComponent(mode)}&allow_sample=${allowSample ? "true" : "false"}`,
    ),

  /** Translate one Khmer string (education, certificates) without touching a CV. */
  translateText: (text: string, kind: string) =>
    request<{ available: boolean; english: string; message: string }>("POST", "/api/translate", {
      json: { text, kind },
      timeoutMs: 60_000,
    }),

  /** Replace a certificate with the volunteer's free crop. */
  cropCertificate: (cvId: string, certificateId: string, file: File) => {
    const body = new FormData();
    body.append("file", file, file.name);
    return request<{ cv: ApiCV; message: string }>(
      "POST",
      `/api/cvs/${cvId}/certificates/${certificateId}/crop`,
      { body, timeoutMs: 30_000 },
    );
  },

  restoreCertificate: (cvId: string, certificateId: string) =>
    request<{ cv: ApiCV; message: string }>(
      "POST",
      `/api/cvs/${cvId}/certificates/${certificateId}/restore`,
      { timeoutMs: 30_000 },
    ),

  /** Write About me (and the skills note) from the CV's own facts. */
  enrichCv: (
    cvId: string,
    level: "low" | "medium" | "high" = "medium",
    skillsMode: "description" | "list" = "description",
  ) =>
    request<{ available: boolean; message: string; cv: ApiCV | null }>(
      "POST",
      `/api/cvs/${cvId}/enrich`,
      { json: { level, skills_mode: skillsMode }, timeoutMs: 60_000 },
    ),

  /** Configuration only, unless `probe` asks for one tiny live call (cached 2 min). */
  aiStatus: (probe = false) =>
    request<{
      provider: string;
      configured: boolean;
      model: string;
      timeout_seconds: number;
      detail: string;
      ok?: boolean;
      code?: string;
      message?: string;
      latency_ms?: number;
      endpoint_host?: string;
      checked_at?: string;
      cached?: boolean;
    }>("GET", probe ? "/api/ai/status?probe=1" : "/api/ai/status", { timeoutMs: 20_000 }),

  /* ------------------------------------------------------------ canva */
  canvaStatus: () =>
    request<{
      configured: boolean;
      connected: boolean;
      message: string;
      client_id: string;
      redirect_uri: string;
      /** True when one connected Canva account serves the whole deployment. */
      shared?: boolean;
    }>("GET", "/api/canva/status"),

  canvaConnectUrl: () => request<{ url: string }>("GET", "/api/canva/connect"),

  /** Prove the deployed client ID and secret are the pair Canva issued. */
  canvaCheck: () =>
    request<{
      ok: boolean;
      code: string;
      message: string;
      client_id: string;
      redirect_uri: string;
      authorize_host: string;
      /** Pre-flight notes on the client ID / secret shape. */
      warnings?: string[];
      /** Canva's own error code and message, when it answered at all. */
      canva_code?: string;
      canva_message?: string;
    }>("GET", "/api/canva/check", { timeoutMs: 30_000 }),

  /** Import this CV into Canva as an editable design; returns the edit link. */
  canvaImport: (cvId: string) =>
    request<{ edit_url: string }>("POST", `/api/canva/import/${cvId}`, { timeoutMs: 90_000 }),

  listJobs: (includeArchived = false) =>
    request<ApiJob[]>("GET", `/api/jobs?include_archived=${includeArchived ? "true" : "false"}`),

  listJobsByStatus: (status: "all" | "live" | "draft" | "archived", includeArchived = false) =>
    request<ApiJob[]>(
      "GET",
      `/api/jobs?status=${status}&include_archived=${includeArchived ? "true" : "false"}`,
    ),

  /* --------------------------------------------------------- companies */
  listCompanies: (status: "all" | "live" | "draft" | "archived" = "all", includeArchived = false) =>
    request<ApiCompany[]>(
      "GET",
      `/api/companies?status=${status}&include_archived=${includeArchived ? "true" : "false"}`,
    ),

  getCompany: (id: string) => request<ApiCompanyDetail>("GET", `/api/companies/${id}`),

  createCompany: (input: CompanyProfileInput & { listings?: JobListing[] }) =>
    request<ApiCompanyDetail>("POST", "/api/companies", {
      json: {
        client_id: `co-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`,
        name: input.name,
        introduction: input.introduction,
        address: input.address,
        contact: input.contact,
        working_conditions: input.workingConditions,
        listings: (input.listings ?? []).map((listing) => jobPayload(listing, true)),
      },
      timeoutMs: 60_000,
    }),

  updateCompany: (id: string, input: CompanyProfileInput) =>
    request<ApiCompanyDetail>("PUT", `/api/companies/${id}`, {
      json: {
        name: input.name,
        introduction: input.introduction,
        address: input.address,
        contact: input.contact,
        working_conditions: input.workingConditions,
      },
    }),

  addCompanyListings: (id: string, listings: JobListing[]) =>
    request<ApiCompanyDetail>("POST", `/api/companies/${id}/listings`, {
      json: { listings: listings.map((listing) => jobPayload(listing, true)) },
      timeoutMs: 60_000,
    }),

  publishCompany: (id: string) => request<ApiCompanyDetail>("POST", `/api/companies/${id}/publish`),

  archiveCompany: (id: string) => request<ApiCompanyDetail>("POST", `/api/companies/${id}/archive`),

  restoreCompany: (id: string) => request<ApiCompanyDetail>("POST", `/api/companies/${id}/restore`),

  publishJob: (id: string) => request<ApiJob>("POST", `/api/jobs/${id}/publish`),

  unpublishJob: (id: string) => request<ApiJob>("POST", `/api/jobs/${id}/unpublish`),

  restoreJob: (id: string) => request<ApiJob>("POST", `/api/jobs/${id}/restore`),

  suggestJobRequirements: (input: {
    title: string;
    company?: string;
    workType?: string;
    summary?: string;
  }) =>
    request<JobRequirements>("POST", "/api/jobs/suggest-requirements", {
      json: {
        title: input.title,
        company: input.company ?? "",
        work_type: input.workType ?? "",
        summary: input.summary ?? "",
      },
      timeoutMs: 60_000,
    }),

  createJob: (listing: JobListing) =>
    request<ApiJob>("POST", "/api/jobs", { json: jobPayload(listing, true) }),

  updateJob: (listing: JobListing) =>
    request<ApiJob>("PUT", `/api/jobs/${listing.id}`, { json: jobPayload(listing) }),

  reviewJobRequirements: (id: string, requirements: JobRequirements) =>
    request<ApiJob>("PUT", `/api/jobs/${id}/requirements-review`, {
      json: { requirements },
    }),

  archiveJob: (id: string) => request<ApiJob>("POST", `/api/jobs/${id}/archive`),

  toggleSuggestion: (cvId: string, jobId: string) =>
    request<ApiCV>("POST", `/api/cvs/${cvId}/suggestions/${jobId}`),

  validation: (id: string) =>
    request<{ complete: boolean; issues: CompletionIssue[] }>("GET", `/api/cvs/${id}/validation`),
};
