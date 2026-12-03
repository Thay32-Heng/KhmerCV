import {
  ArrowDownToLine,
  ArrowRight,
  BriefcaseBusiness,
  Check,
  CheckCircle2,
  ChevronDown,
  CircleAlert,
  Clock3,
  Copy,
  Database,
  FileCheck2,
  FilePlus2,
  FileText,
  FileUp,
  Grid2X2,
  Info,
  LayoutList,
  ListChecks,
  LoaderCircle,
  RotateCcw,
  Pencil,
  Plus,
  Printer,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  UsersRound,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { CVPreview, PhotoPlaceholder } from "./components/CVPreview";
import { CompanyAndJobs } from "./components/CompanyAndJobs";
import { JobRequirementReviewDialog } from "./components/JobRequirementReviewDialog";
import { JobMatching } from "./components/JobMatching";
import { AppLayout } from "./components/Layout";
import {
  Badge,
  Button,
  Card,
  EmptyState,
  Field,
  Input,
  Modal,
  OwnerFilter,
  Select,
  Skeleton,
} from "./components/ui";
import { LoginScreen } from "./components/Login";
import { UsersPage } from "./components/UsersPage";
import { Wizard } from "./components/Wizard";
import { blankCandidate, defaultSettings, demoCandidate, i18n, uid } from "./data";
import {
  api,
  ApiError,
  candidateFromApi,
  clearSession,
  jobFromApi,
  MAX_CV_IMPORT_BYTES,
  MAX_CV_IMPORT_MB,
  newImportToken,
  readSession,
  setAuthExpiredHandler,
  setAuthToken,
  writeSession,
  type HealthPayload,
  type Session,
} from "./api";
import { LOCKED_STORAGE_MODE, LOCAL_API } from "./env";
import { PPTX_TEMPLATES, TEMPLATES, TEMPLATE_NAMES } from "./templates";
import { formatSavedAt, relativeDate } from "./format";
import { jobStatus } from "./companies";
import { mergeDatasheetCatalog, readVolunteerJobs } from "./jobs";
import { getCvMatchingStatus, getMatchingOverview } from "./matchingStats";
import { ALL_OWNERS, matchesCandidateQuery, matchesOwnerScope } from "./candidateSearch";
import type {
  Candidate,
  DetailLevel,
  JobListing,
  Language,
  Page,
  Settings,
  TemplateId,
  TranslationResultType,
} from "./types";
import { getCompletionIssues } from "./validation";
import { downscaleImage } from "./images";

const STORAGE_KEY = "khmercv-records-v1";
const SETTINGS_KEY = "khmercv-settings-v1";

const PDF_FAILED_MESSAGE =
  "The PDF could not be created in this browser. Use Open browser print and choose Save as PDF.";

/**
 * The export preview can be collapsed by a media query, which makes the CV stage
 * zero-width and impossible to snapshot. Poll a few frames until it is laid out
 * rather than guessing with a fixed delay.
 */
async function waitForMeasurableStage(ref: {
  current: HTMLDivElement | null;
}): Promise<HTMLElement | null> {
  for (let attempt = 0; attempt < 40; attempt += 1) {
    const stage = ref.current?.querySelector<HTMLElement>(".cv-stage") ?? null;
    if (stage && stage.getBoundingClientRect().width > 0) return stage;
    await new Promise<void>((resolve) => requestAnimationFrame(() => resolve()));
  }
  return null;
}

function migrateTranslationBindings(candidate: Candidate): Candidate {
  if (!candidate.isDemo) return candidate;
  return {
    ...candidate,
    reviewApprovals: candidate.reviewApprovals ?? {},
    experiences: candidate.experiences.map((experience) => {
      if (typeof experience.sourceSnapshot === "string") return experience;
      const trustedDemo =
        candidate.id === demoCandidate.id
          ? demoCandidate.experiences.find(
              (sample) =>
                sample.id === experience.id &&
                sample.descriptionKm.trim() === experience.descriptionKm.trim(),
            )
          : undefined;
      if (trustedDemo) return { ...experience, ...trustedDemo };
      return {
        ...experience,
        descriptionEn: "",
        approved: false,
        translationState: "error",
        sourceSnapshot: experience.descriptionKm.trim(),
        generatedSample: "",
        translationError:
          "A previous prototype result was cleared because it was not linked to this exact Khmer source.",
        isDemoOutput: false,
        resultType: "unavailable",
      };
    }),
  };
}

let recordsReadFailed = false;

/**
 * Records saved before provenance existed have no `resultType`. Derive it from
 * the older flag instead of defaulting everything to "manual": a stored sample
 * must never come back looking like the volunteer's own writing.
 */
function normalizeProvenance(candidate: Candidate): Candidate {
  const derive = (binding: { isDemoOutput?: boolean; resultType?: TranslationResultType }) =>
    binding.resultType ?? (binding.isDemoOutput ? "prototype" : "manual");

  return {
    ...candidate,
    translations: Object.fromEntries(
      Object.entries(candidate.translations ?? {}).map(([key, binding]) => [
        key,
        { ...binding, resultType: derive(binding) },
      ]),
    ),
    experiences: candidate.experiences.map((experience) => ({
      ...experience,
      resultType: derive(experience),
    })),
  };
}

function readRecords(): Candidate[] {
  const saved = localStorage.getItem(STORAGE_KEY);
  if (!saved) return [];
  try {
    const parsed: unknown = JSON.parse(saved);
    if (!Array.isArray(parsed)) throw new Error("Stored CV library is not a list");
    return parsed.map((record) => {
      const migrated = migrateTranslationBindings(record as Candidate);
      // Fields added after this record was written: a missing key would make a
      // controlled input uncontrolled on its first keystroke.
      return normalizeProvenance({
        ...migrated,
        profileKm: migrated.profileKm ?? "",
        profileEn: migrated.profileEn ?? "",
        profileEnabled: migrated.profileEnabled !== false,
        skillsNoteEn: migrated.skillsNoteEn ?? "",
        detailLevel: migrated.detailLevel ?? "low",
      });
    });
  } catch {
    // Never silently destroy an unreadable library: keep the raw text under a backup key
    // before the next save can overwrite it.
    recordsReadFailed = true;
    try {
      localStorage.setItem(`${STORAGE_KEY}-unreadable-${Date.now()}`, saved);
    } catch {
      /* storage may be full; the warning below still fires */
    }
    return [];
  }
}

function readSettings(): Settings {
  // A hosted build must never fall back to a browser-only library.
  const forcedMode = LOCKED_STORAGE_MODE ?? undefined;
  const base = forcedMode ? { ...defaultSettings, storageMode: forcedMode } : defaultSettings;
  try {
    const saved = localStorage.getItem(SETTINGS_KEY);
    const merged = saved ? { ...base, ...JSON.parse(saved) } : base;
    return forcedMode ? { ...merged, storageMode: forcedMode } : merged;
  } catch {
    return base;
  }
}

/** Map API rows and hydrate their photo as an authenticated data URL. */
async function mapWithPhotos(rows: Parameters<typeof candidateFromApi>[0][]): Promise<Candidate[]> {
  return Promise.all(
    rows.map(async (cv) => {
      const record = candidateFromApi(cv);
      if (!record.photoFileId) return record;
      try {
        const photo = await api.photoDataUrl(record.id);
        return photo ? { ...record, photo } : record;
      } catch {
        // A missing photo degrades to the placeholder; the library still loads.
        return record;
      }
    }),
  );
}

/** Fill in photos that arrived after the library was already painted. */
function applyPhotos(records: Candidate[], withPhotos: Candidate[]): Candidate[] {
  const photos = new Map(withPhotos.map((record) => [record.id, record.photo]));
  let changed = false;
  const next = records.map((record) => {
    const photo = photos.get(record.id);
    // Never overwrite a photo the volunteer cropped or set while loading.
    if (!photo || !record.photoFileId || record.photo) return record;
    changed = true;
    return { ...record, photo };
  });
  return changed ? next : records;
}

function upsertRecord(records: Candidate[], record: Candidate) {
  return records.some((item) => item.id === record.id)
    ? records.map((item) => (item.id === record.id ? record : item))
    : [record, ...records];
}

/** One row per id: two rows with the same key would silently drop or double a card. */
function dedupeRecords(records: Candidate[]) {
  const seen = new Set<string>();
  return records.filter((record) => {
    if (seen.has(record.id)) return false;
    seen.add(record.id);
    return true;
  });
}

/** Everything that counts as a real edit — step position and timestamps excluded. */
function contentSignature(record: Candidate) {
  const { wizardStep: _step, updatedAt: _updated, ...rest } = record;
  return JSON.stringify(rest);
}

/** What autosave compares: the same as content plus the current step, so reopening lands in place. */
function storageSignature(record: Candidate) {
  const { updatedAt: _updated, ...rest } = record;
  return JSON.stringify(rest);
}

function mergeGeneratedEnrichment(current: Candidate, enriched: Candidate): Candidate {
  const addProfile = !current.profileEn.trim() && Boolean(enriched.profileEn.trim());
  const profileBinding = enriched.translations?.["contact-profile"];
  return {
    ...current,
    profileEn: addProfile ? enriched.profileEn : current.profileEn,
    skillsNoteEn: current.skillsNoteEn?.trim() ? current.skillsNoteEn : enriched.skillsNoteEn,
    ...(addProfile && profileBinding
      ? {
          translations: {
            ...current.translations,
            "contact-profile": profileBinding,
          },
          reviewApprovals: {
            ...current.reviewApprovals,
            "contact-profile": false,
          },
        }
      : {}),
    version: Math.max(current.version ?? 0, enriched.version ?? 0),
  };
}

export default function App() {
  const [page, setPage] = useState<Page>("dashboard");
  const [matchingTargetJobId, setMatchingTargetJobId] = useState<string | null>(null);
  // Shared owner scope: the email picked on one page follows the volunteer to
  // the dashboard, My CVs and Job Matching instead of resetting each time.
  const [ownerScope, setOwnerScope] = useState<string>(ALL_OWNERS);
  const [jobUnderReview, setJobUnderReview] = useState<JobListing | null>(null);
  const [settings, setSettings] = useState<Settings>(readSettings);
  const serverMode = settings.storageMode === "server";
  const [authEnabled, setAuthEnabled] = useState<boolean | null>(null);
  const [session, setSession] = useState<Session | null>(() => {
    const stored = settings.storageMode === "server" ? readSession() : null;
    // Set before the first effect so no request can go out unauthenticated.
    setAuthToken(stored?.token ?? null);
    return stored;
  });
  const sessionRef = useRef<Session | null>(session);
  // In server mode the browser library is never read into the app.
  const [records, setRecords] = useState<Candidate[]>(() =>
    settings.storageMode === "server" ? [] : readRecords(),
  );
  const [editing, setEditing] = useState<Candidate | null>(null);
  const [viewing, setViewing] = useState<Candidate | null>(null);
  const [sourcePreview, setSourcePreview] = useState<Candidate | null>(null);
  const [toast, setToast] = useState("");
  const [deleteId, setDeleteId] = useState<string | null>(null);
  const [bulkAction, setBulkAction] = useState<{
    kind: "archive" | "restore" | "delete";
    ids: string[];
  } | null>(null);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [exporting, setExporting] = useState<Candidate | null>(null);
  const [volunteerJobs] = useState<JobListing[]>(() =>
    settings.storageMode === "server" ? [] : readVolunteerJobs().jobs,
  );
  const [serverListings, setServerListings] = useState<JobListing[] | null>(null);
  const [archivedRecords, setArchivedRecords] = useState<Candidate[]>([]);
  const [serverStatus, setServerStatus] = useState<"idle" | "loading" | "ready" | "error">(
    settings.storageMode === "server" ? "loading" : "idle",
  );
  const [serverError, setServerError] = useState("");
  const [serverInfo, setServerInfo] = useState<HealthPayload | null>(null);
  const [serverRetry, setServerRetry] = useState(0);
  const [storageError, setStorageError] = useState(
    recordsReadFailed
      ? "The saved CV library could not be read. The original data was copied to a backup key in this browser before anything new is saved."
      : "",
  );
  const completedNotified = useRef("");
  const openToken = useRef(0);
  const editingIdRef = useRef<string | null>(null);
  editingIdRef.current = editing?.id ?? null;
  const skipFirstWrite = useRef(recordsReadFailed);

  useEffect(() => {
    if (!serverMode) {
      setAuthEnabled(null);
      return;
    }
    let cancelled = false;
    api
      .authConfig()
      .then((config) => {
        if (!cancelled) setAuthEnabled(config.enabled);
      })
      .catch(() => {
        if (!cancelled) setAuthEnabled(null);
      });
    return () => {
      cancelled = true;
    };
  }, [serverMode]);

  useEffect(() => {
    if (serverMode) return;
    if (skipFirstWrite.current) {
      skipFirstWrite.current = false;
      return;
    }
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(records));
    } catch {
      setStorageError(
        "This browser refused to save the CV library — it is probably full. Remove a photo or an old CV, then try again. The last change is still open in the editor.",
      );
    }
  }, [records, serverMode]);
  useEffect(() => {
    try {
      localStorage.setItem(SETTINGS_KEY, JSON.stringify(settings));
    } catch {
      setStorageError(
        "This browser refused to save your settings — it is probably full. Free some space and try again.",
      );
    }
  }, [settings]);
  useEffect(() => {
    if (serverMode || !settings.autosave || !editing || page !== "create") return;
    const stored = records.find((item) => item.id === editing.id);
    if (stored && storageSignature(stored) === storageSignature(editing)) return;
    const snapshot = editing;
    const timeout = window.setTimeout(() => {
      setRecords((current) => upsertRecord(current, snapshot));
    }, 700);
    return () => window.clearTimeout(timeout);
  }, [editing, page, settings.autosave, records, serverMode]);
  useEffect(() => {
    if (!serverMode || (authEnabled !== false && !session)) return;
    setAuthToken(session?.token ?? null);
    let cancelled = false;
    const loadStartedAt = new Date().toISOString();
    setServerStatus("loading");
    setServerError("");
    // Drop the previous session's archive list instead of painting it again.
    setArchivedRecords([]);
    api
      .listCvs(true)
      .then((list) => {
        const active = list.filter((cv) => !cv.archived_at);
        const archived = list.filter((cv) => cv.archived_at);
        const mapped = active.map((cv) => candidateFromApi(cv));
        const archivedMapped = archived.map((cv) => candidateFromApi(cv));
        if (cancelled) return;
        setRecords((current) => {
          // Keep anything created while this request was in flight; it is
          // already in SQLite, so dropping it would only desync the screen.
          const seen = new Set(mapped.map((record) => record.id));
          const createdDuringLoad = current.filter(
            (record) => !seen.has(record.id) && record.updatedAt > loadStartedAt,
          );
          return dedupeRecords([...createdDuringLoad, ...mapped]);
        });
        setArchivedRecords(archivedMapped);
        // Ready as soon as the records are on screen. Photos are a separate,
        // slow authenticated request per CV and must never hold up the library.
        setServerStatus("ready");
        // Where the data actually lives, so the copy never claims "this computer"
        // while the backend is writing to a hosted database.
        api
          .health()
          .then((info) => {
            if (!cancelled) setServerInfo(info);
          })
          .catch(() => {
            /* the storage line falls back to the safe wording */
          });
        void Promise.all([mapWithPhotos(active), mapWithPhotos(archived)]).then(
          ([activePhotos, archivedPhotos]) => {
            if (cancelled) return;
            setRecords((current) => applyPhotos(current, activePhotos));
            setArchivedRecords((current) => applyPhotos(current, archivedPhotos));
          },
        );
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        if (error instanceof ApiError && error.code === "not_signed_in") return; // handled globally
        setServerStatus("error");
        setServerError(
          error instanceof ApiError
            ? error.message
            : LOCAL_API
              ? "The local backend did not answer."
              : "The server did not answer.",
        );
      });
    return () => {
      cancelled = true;
    };
  }, [authEnabled, serverMode, serverRetry, session]);
  useEffect(() => {
    if (!serverMode || (authEnabled !== false && !session)) return;
    let cancelled = false;
    api
      .listJobs()
      .then((jobs) => {
        if (!cancelled) setServerListings(jobs.map(jobFromApi));
      })
      .catch((error: unknown) => {
        if (cancelled) return;
        setToast(
          error instanceof ApiError ? error.message : "Company listings could not be loaded.",
        );
      });
    return () => {
      cancelled = true;
    };
  }, [authEnabled, serverMode, session, serverRetry]);
  useEffect(() => {
    // Screen readers and Chrome's translate prompt read this attribute, so it
    // must follow the interface language, not the first-paint default.
    document.documentElement.lang = settings.language;
  }, [settings.language]);
  useEffect(() => {
    if (!toast) return;
    const timeout = window.setTimeout(() => setToast(""), 2800);
    return () => window.clearTimeout(timeout);
  }, [toast]);

  const navigate = (next: Page) => {
    openToken.current += 1;
    setPage(next);
    if (next !== "create") setSourcePreview(null);
    if (next !== "create") {
      setEditing(null);
      setViewing(null);
    }
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  useEffect(() => {
    setAuthExpiredHandler((rejectedToken) => {
      // A late 401 from a request started under an old session must not clear
      // the session the user just signed in with.
      const current = sessionRef.current;
      if (!current) return;
      if (rejectedToken && rejectedToken !== current.token) return;
      clearSession();
      setAuthToken(null);
      sessionRef.current = null;
      setEditing(null);
      setRecords([]);
      setArchivedRecords([]);
      setServerListings(null);
      setServerStatus("idle");
      setSession(null);
    });
    return () => setAuthExpiredHandler(null);
  }, []);
  const applySession = (next: Session) => {
    // Update the ref with the token change, not one render later: a late 401
    // must compare against the session that is actually live.
    sessionRef.current = next;
    setAuthToken(next.token);
    writeSession(next);
    setSession(next);
  };
  const handleSignedIn = (next: Session) => {
    applySession(next);
    setServerStatus("loading");
    setPage("dashboard");
    setServerRetry((value) => value + 1);
  };
  const handleSignOut = () => {
    void api.logout().catch(() => undefined);
    clearSession();
    setAuthToken(null);
    sessionRef.current = null;
    setSession(null);
    setEditing(null);
    setRecords([]);
    setArchivedRecords([]);
    setServerListings(null);
    setServerStatus("idle");
    setPage("dashboard");
  };
  const reportApiError = (error: unknown) => {
    // Session expiry is handled once, centrally, by the auth-expired handler.
    if (error instanceof ApiError && error.code === "not_signed_in") return;
    if (error instanceof ApiError) {
      const issues = (
        error.details as { issues?: { field?: string; message?: string }[] } | undefined
      )?.issues;
      const first = issues?.[0];
      setStorageError(
        first
          ? `${error.message} ${first.field ?? ""}: ${first.message ?? ""}`.trim()
          : error.message,
      );
      return;
    }
    setStorageError("The local backend hit an unexpected error. Nothing was saved.");
  };
  /**
   * One pasted spreadsheet row → a draft CV.
   * Returns an error message for the import card, or null on success.
   */
  const importRow = async (row: string, detail: DetailLevel = "low"): Promise<string | null> => {
    const token = ++openToken.current;
    try {
      const { cv, dropped_jobs } = await api.importCv(
        row,
        settings.defaultReference,
        settings.template,
        detail,
      );
      const record = candidateFromApi(cv);
      // The CV exists on the server now: always keep it in the library, even if
      // another action took the screen while the model was thinking.
      setRecords((current) => upsertRecord(current, record));
      if (openToken.current !== token) {
        return null;
      }
      setEditing(record);
      setPage("create");
      // A very long row is trimmed to its newest jobs so the model answers inside
      // the time budget. Say so: a missing job is the volunteer's to add.
      setToast(
        dropped_jobs > 0
          ? `Imported · ${record.experiences.length} jobs. ${dropped_jobs} older job line${dropped_jobs === 1 ? "" : "s"} were left out of a very long row — add them in Work experience.`
          : `Imported · ${record.experiences.length} jobs, ${record.education.length} schools, ${record.certificates.length} courses`,
      );
      // Medium/High write About me (and the skills note) from these facts. The
      // import already succeeded, so a failed enrichment must never look like a
      // failed import: it only shows a toast.
      if (detail !== "low") {
        void api
          .enrichCv(cv.id, detail)
          .then((result) => {
            if (!result.available || !result.cv) {
              if (openToken.current === token) setToast(result.message);
              return;
            }
            const enriched = candidateFromApi(result.cv);
            setRecords((current) =>
              current.map((item) =>
                item.id === enriched.id ? mergeGeneratedEnrichment(item, enriched) : item,
              ),
            );
            setEditing((current) =>
              current?.id === enriched.id ? mergeGeneratedEnrichment(current, enriched) : current,
            );
            if (openToken.current === token) setToast("AI wrote About me from the CV facts");
          })
          .catch(() => {
            if (openToken.current === token) {
              setToast("Imported. About me can be generated from the wizard.");
            }
          });
      }
      return null;
    } catch (error) {
      return error instanceof ApiError
        ? error.message
        : "The row could not be imported. Nothing was created.";
    }
  };

  /** One uploaded file → a saved draft in the account library. */
  const importOneDocument = async (file: File, token: string) => {
    const { cv, scanned_certificates, ocr_used } = await api.importCvFile(
      file,
      settings.template,
      token,
    );
    const record = candidateFromApi(cv);
    setRecords((current) => upsertRecord(current, record));
    return { record, scannedCertificates: scanned_certificates, ocrUsed: ocr_used };
  };

  /**
   * One file, with a single retry when the failure was a timeout, a busy
   * provider, or an import still running server-side. The same token is
   * re-sent, so a request that actually finished returns the CV it built
   * instead of importing the file twice.
   */
  const importWithRetry = async (file: File, token: string) => {
    try {
      return await importOneDocument(file, token);
    } catch (error) {
      const delay = retryDelay(error);
      if (delay === null) throw error;
      await new Promise((resolve) => window.setTimeout(resolve, delay));
      return importOneDocument(file, token);
    }
  };

  const importDocument = async (file: File, detailLevel: DetailLevel): Promise<string | null> => {
    const token = ++openToken.current;
    try {
      // Single files get the same retry and the same idempotency token as a
      // batch; without it, a timed-out /complete left the volunteer with a
      // second copy of the CV when they clicked import again.
      const { record, scannedCertificates, ocrUsed } = await importWithRetry(
        file,
        newImportToken(),
      );
      const nameMissing = !record.nameEn.trim() && !record.nameKm.trim();
      const scannedNote =
        scannedCertificates > 0
          ? ` ${scannedCertificates} scanned certificate page${scannedCertificates === 1 ? "" : "s"} attached — open Certificates and type each name.`
          : "";
      const ocrNote = ocrUsed
        ? " This CV had no text layer, so its pages were read from the images — check every field, especially names and phone numbers."
        : "";
      const successMessage = nameMissing
        ? `CV imported as a draft, but AI could not identify the name. Enter it in the editor and review every extracted field.${scannedNote}${ocrNote}`
        : `CV imported as a draft · ${record.experiences.length} jobs, ${record.education.length} schools, ${record.certificates.length} courses. Review every AI-extracted field.${scannedNote}${ocrNote}`;
      if (openToken.current !== token) {
        return null;
      }
      setEditing(null);
      setSourcePreview(record);
      setPage("create");
      setToast(
        detailLevel === "low"
          ? successMessage
          : `${successMessage} AI is drafting About me from these facts for review…`,
      );
      if (detailLevel !== "low") {
        void api
          .enrichCv(record.id, detailLevel)
          .then((result) => {
            if (!result.available || !result.cv) {
              if (openToken.current === token) {
                setToast(`${successMessage} About me was not generated: ${result.message}`);
              }
              return;
            }
            const enriched = candidateFromApi(result.cv);
            setRecords((current) =>
              current.map((item) =>
                item.id === enriched.id ? mergeGeneratedEnrichment(item, enriched) : item,
              ),
            );
            setSourcePreview((current) =>
              current?.id === enriched.id ? mergeGeneratedEnrichment(current, enriched) : current,
            );
            setEditing((current) =>
              current?.id === enriched.id ? mergeGeneratedEnrichment(current, enriched) : current,
            );
            if (openToken.current === token) {
              setToast(`${successMessage} About me is ready to review.`);
            }
          })
          .catch((error: unknown) => {
            if (openToken.current === token) {
              setToast(
                `${successMessage} About me could not be generated${
                  error instanceof ApiError ? `: ${error.message}` : "."
                }`,
              );
            }
          });
      }
      return null;
    } catch (error) {
      return error instanceof ApiError
        ? error.message
        : "The CV could not be imported. Nothing was saved.";
    }
  };

  /**
   * Several files in one go. Uploaded one at a time on purpose: the server runs an
   * AI scan per document, so parallel requests would only queue at the provider.
   *
   * A file that fails is kept, with its reason, so the page can offer a retry.
   * A timeout is retried once here: the functions have a 60 s ceiling and a
   * cold start can eat part of it, which used to lose a file for no reason.
   */
  const importDocuments = async (
    files: File[],
    detailLevel: DetailLevel,
    onProgress?: (done: number, total: number) => void,
    /** Tokens already used for these files, so a retry keeps its identity. */
    knownTokens?: Map<File, string>,
    /** Jump into the last CV when everything worked. Off for a retry. */
    openLast = true,
  ): Promise<{ imported: number; failures: ImportFailure[] }> => {
    const failures: ImportFailure[] = [];
    let imported = 0;
    let last: Candidate | null = null;

    for (const [index, file] of files.entries()) {
      onProgress?.(index, files.length);
      const token = knownTokens?.get(file) ?? newImportToken();
      try {
        const { record } = await importWithRetry(file, token);
        last = record;
        imported += 1;
      } catch (error) {
        failures.push({
          file,
          name: file.name,
          token,
          message: error instanceof ApiError ? error.message : "could not be imported",
        });
      }
    }
    onProgress?.(files.length, files.length);

    // Only jump into the editor when the whole batch worked. A partial import
    // must stay on this page, because that is where the failed files and their
    // Retry buttons are; navigating away hid the only clue about what failed.
    if (openLast && last && failures.length === 0) {
      const opened = last;
      setEditing(null);
      setSourcePreview(opened);
      setPage("create");
      if (detailLevel !== "low") {
        void api
          .enrichCv(opened.id, detailLevel)
          .then((result) => {
            if (!result.available || !result.cv) return;
            const enriched = candidateFromApi(result.cv);
            setRecords((current) =>
              current.map((item) =>
                item.id === enriched.id ? mergeGeneratedEnrichment(item, enriched) : item,
              ),
            );
            setSourcePreview((current) =>
              current?.id === enriched.id ? mergeGeneratedEnrichment(current, enriched) : current,
            );
            setEditing((current) =>
              current?.id === enriched.id ? mergeGeneratedEnrichment(current, enriched) : current,
            );
          })
          .catch(() => undefined);
      }
    }

    return { imported, failures };
  };

  const enrichCandidate = async (
    id: string,
    level: DetailLevel,
    skillsMode: "description" | "list" = "description",
  ) => {
    try {
      const result = await api.enrichCv(id, level, skillsMode);
      if (!result.available || !result.cv) {
        return { ok: false, message: result.message };
      }
      const enriched = candidateFromApi(result.cv);
      setRecords((current) => upsertRecord(current, enriched));
      setEditing((current) => (current && current.id === enriched.id ? enriched : current));
      return { ok: true, message: result.message, candidate: enriched };
    } catch (error) {
      return {
        ok: false,
        message: error instanceof ApiError ? error.message : "Nothing was generated. Try again.",
      };
    }
  };

  const startNew = async () => {
    const token = ++openToken.current;
    if (!serverMode) {
      setSourcePreview(null);
      setEditing({ ...blankCandidate(), template: settings.template });
      setPage("create");
      return;
    }
    try {
      const cv = await api.createCv(settings.template);
      if (openToken.current !== token) return;
      const created = candidateFromApi(cv);
      setRecords((current) => [created, ...current]);
      setSourcePreview(null);
      setEditing(created);
      setPage("create");
    } catch (error) {
      reportApiError(error);
    }
  };
  const openRecord = async (record: Candidate) => {
    const token = ++openToken.current;
    if (!serverMode) {
      setSourcePreview(null);
      setEditing(structuredClone(record));
      setPage("create");
      return;
    }
    // The library row can be stale: generating English commits server-side and
    // bumps the version, so reopening from an old row would save with a dead
    // If-Match and be rejected as a conflict the volunteer never caused.
    let fresh: Candidate | null = null;
    try {
      fresh = candidateFromApi(await api.getCv(record.id), record.photo);
    } catch {
      // Offline or signed out: fall back to the row we already have.
      fresh = null;
    }
    const source = fresh ? { ...record, ...fresh } : record;
    // Photos live on the server; fetch this one as a data URL so print/export
    // keep working exactly as before. The stored copy uses the same data URL so
    // the dirty-state comparison does not flag the representation difference.
    const photo = source.photoFileId
      ? ((await api.photoDataUrl(source.id)) ?? source.photo)
      : source.photo;
    // A slower fetch must never open a different CV than the one clicked last.
    if (openToken.current !== token) return;
    setRecords((current) =>
      current.map((item) => (item.id === record.id ? { ...source, photo } : item)),
    );
    if (serverMode && source.canEdit !== true) {
      setEditing(null);
      setSourcePreview(null);
      setViewing({ ...structuredClone(source), photo });
      setPage("cvs");
      return;
    }
    setViewing(null);
    if (source.sourceFileName) {
      setEditing(null);
      setSourcePreview({ ...structuredClone(source), photo });
    } else {
      setSourcePreview(null);
      setEditing({ ...structuredClone(source), photo });
    }
    setPage("create");
  };
  /** The only path that persists a draft: status is forced back to Draft. */
  const saveDraft = async (record: Candidate, message?: string) => {
    if (serverMode) {
      try {
        const result = await api.saveDraft(record);
        const saved = candidateFromApi(result.cv, record.photo);
        setRecords((current) => upsertRecord(current, saved));
        // Keep anything typed while the request was in flight.
        setEditing((current) =>
          current && current.id === saved.id
            ? {
                ...current,
                version: saved.version,
                updatedAt: saved.updatedAt,
                status: saved.status,
                completedAt: saved.completedAt,
              }
            : current,
        );
        setToast(
          message ??
            `${LOCAL_API ? "Draft saved to the local server" : "Draft saved to the server"} · ${formatSavedAt(result.saved_at)}`,
        );
      } catch (error) {
        reportApiError(error);
      }
      return;
    }
    // A Completed CV only reaches this path when nothing changed (any real edit
    // already flipped it to Draft), so saving must not demote it.
    const keepCompleted = record.status === "Completed";
    const now = new Date().toISOString();
    const saved: Candidate = {
      ...record,
      status: keepCompleted ? "Completed" : "Draft",
      completedAt: keepCompleted ? (record.completedAt ?? now) : undefined,
      updatedAt: now,
    };
    setRecords((current) => upsertRecord(current, saved));
    setEditing(saved);
    setToast(
      message ??
        (keepCompleted
          ? `No content changes · completion kept · ${formatSavedAt(saved.updatedAt)}`
          : `Draft saved in this browser · ${formatSavedAt(saved.updatedAt)}`),
    );
  };
  /** The only path that persists a Completed CV, and only when validation passes. */
  const completeCandidate = async (record: Candidate) => {
    const issues = getCompletionIssues(record);
    if (issues.length) {
      setToast(`CV stays a draft · ${issues.length} item(s) need review`);
      return;
    }
    if (serverMode) {
      try {
        const cv = await api.finish(record);
        const saved = candidateFromApi(cv, record.photo);
        setRecords((current) => upsertRecord(current, saved));
        if (editingIdRef.current !== saved.id) return;
        setEditing((current) => (current && current.id === saved.id ? null : current));
        setPage("dashboard");
        setToast(
          `${LOCAL_API ? "CV completed on the local server" : "CV completed on the server"} · ${formatSavedAt(saved.completedAt ?? saved.updatedAt)}`,
        );
        window.scrollTo({ top: 0, behavior: "smooth" });
      } catch (error) {
        reportApiError(error);
      }
      return;
    }
    const now = new Date().toISOString();
    const saved: Candidate = {
      ...record,
      status: "Completed",
      completedAt: now,
      updatedAt: now,
    };
    setRecords((current) => upsertRecord(current, saved));
    setEditing(null);
    setPage("dashboard");
    setToast(`CV completed · ${formatSavedAt(now)}`);
    window.scrollTo({ top: 0, behavior: "smooth" });
  };
  const handleEditingChange = (next: Candidate) => {
    if (!editing) {
      setEditing(next);
      return;
    }
    // A late async callback from a closed/replaced wizard must never touch another CV.
    if (next.id !== editing.id) return;
    const changed = contentSignature(next) !== contentSignature(editing);
    if (editing.status === "Completed" && changed) {
      if (completedNotified.current !== editing.id) {
        completedNotified.current = editing.id;
        setToast(
          serverMode
            ? "Editing a completed CV returned it to Draft. Save draft to store it on the local server."
            : settings.autosave
              ? "Editing a completed CV returned it to Draft. Autosave keeps it saved in this browser."
              : "Editing a completed CV returned it to Draft. Save draft to keep the change.",
        );
      }
      setEditing({ ...next, status: "Draft", completedAt: undefined });
      return;
    }
    setEditing(next);
  };
  /** Adopt a version the server committed, even if the editing panel is gone. */
  const adoptServerCommit = (id: string, version: number, status: Candidate["status"]) => {
    setEditing((current) =>
      current && current.id === id
        ? { ...current, version: Math.max(version, current.version ?? 0), status }
        : current,
    );
    setRecords((current) =>
      current.map((record) =>
        record.id === id
          ? { ...record, version: Math.max(version, record.version ?? 0), status }
          : record,
      ),
    );
  };

  /** Persist without a toast, so generation sees the Khmer text just typed. */
  const persistForGeneration = async (record: Candidate) => {
    if (!serverMode) return;
    try {
      const result = await api.saveDraft(record);
      const saved = candidateFromApi(result.cv, record.photo);
      setRecords((current) => upsertRecord(current, saved));
      setEditing((current) =>
        current && current.id === saved.id
          ? {
              ...current,
              version: Math.max(saved.version ?? 0, current.version ?? 0),
              updatedAt: saved.updatedAt,
              status: saved.status,
              completedAt: saved.completedAt,
            }
          : current,
      );
    } catch {
      // Generation reports its own failure; a save conflict here is not fatal.
    }
  };

  const recordSaveState = (() => {
    if (!editing) return { dirty: false, lastSavedAt: undefined as string | undefined };
    const stored = records.find((item) => item.id === editing.id);
    const dirty = !stored || contentSignature(stored) !== contentSignature(editing);
    return { dirty, lastSavedAt: stored?.updatedAt };
  })();
  const duplicate = async (record: Candidate) => {
    if (serverMode) {
      try {
        const cv = await api.duplicateCv(record.id);
        const copy = candidateFromApi(cv);
        setRecords((current) => [copy, ...current]);
        setToast(
          LOCAL_API
            ? "CV duplicated as a new draft on the local server"
            : "CV duplicated as a new draft on the server",
        );
      } catch (error) {
        reportApiError(error);
      }
      return;
    }
    const now = new Date().toISOString();
    const copy = {
      ...structuredClone(record),
      id: uid(),
      nameEn: `${record.nameEn} (Copy)`,
      status: "Draft" as const,
      completedAt: undefined,
      wizardStep: 0,
      updatedAt: now,
      createdAt: now,
    };
    setRecords((current) => [copy, ...current]);
    setToast("CV duplicated as a new draft");
  };
  const deleteRecord = async () => {
    if (!deleteId) return;
    if (serverMode) {
      try {
        const cv = await api.archiveCv(deleteId);
        const stored = candidateFromApi(cv);
        setRecords((current) => current.filter((record) => record.id !== deleteId));
        setArchivedRecords((current) =>
          current.some((item) => item.id === stored.id)
            ? current.map((item) => (item.id === stored.id ? stored : item))
            : [stored, ...current],
        );
        setDeleteId(null);
        setToast("CV archived · restore it from the Archived CVs section in My CVs");
      } catch (error) {
        reportApiError(error);
      }
      return;
    }
    setRecords((current) => current.filter((record) => record.id !== deleteId));
    setDeleteId(null);
    setToast("CV deleted");
  };
  /** Batched so a very large "select all" cannot exceed the API's per-call cap. */
  const BULK_BATCH = 200;
  const runBulkAction = async () => {
    if (!bulkAction || bulkBusy) return;
    const { kind, ids } = bulkAction;
    setBulkBusy(true);
    const movedAt = new Date().toISOString();
    const touched = new Set(ids);
    try {
      if (serverMode) {
        const updatedIds: string[] = [];
        const skippedIds: string[] = [];
        for (let start = 0; start < ids.length; start += BULK_BATCH) {
          const batch = ids.slice(start, start + BULK_BATCH);
          const result =
            kind === "archive"
              ? await api.bulkArchive(batch)
              : kind === "restore"
                ? await api.bulkRestore(batch)
                : await api.bulkDelete(batch);
          updatedIds.push(...result.updated);
          skippedIds.push(...result.skipped);
        }
        const updated = new Set(updatedIds);
        // The server bumped version/updated_at; mirror that so sorting and the
        // next If-Match stay correct until the record is reopened.
        const moved = (record: Candidate) => ({
          ...record,
          updatedAt: movedAt,
          version: (record.version ?? 1) + 1,
        });
        if (kind === "archive") {
          const moving = records
            .filter((record) => updated.has(record.id))
            .map((record) => ({ ...moved(record), archivedAt: movedAt }));
          setRecords((current) => current.filter((record) => !updated.has(record.id)));
          setArchivedRecords((current) => [
            ...moving,
            ...current.filter((record) => !updated.has(record.id)),
          ]);
        } else if (kind === "restore") {
          const moving = archivedRecords
            .filter((record) => updated.has(record.id))
            .map((record) => ({ ...moved(record), archivedAt: undefined }));
          setArchivedRecords((current) => current.filter((record) => !updated.has(record.id)));
          setRecords((current) => [...moving, ...current]);
        } else {
          setArchivedRecords((current) => current.filter((record) => !updated.has(record.id)));
        }
        const verb =
          kind === "archive" ? "moved to Archive" : kind === "restore" ? "restored" : "deleted";
        const skipped = skippedIds.length ? ` · ${skippedIds.length} skipped` : "";
        setToast(
          `${updatedIds.length} ${updatedIds.length === 1 ? "CV" : "CVs"} ${verb}${skipped}`,
        );
      } else {
        setRecords((current) => current.filter((record) => !touched.has(record.id)));
        setToast(`${touched.size} ${touched.size === 1 ? "CV" : "CVs"} deleted from this browser`);
      }
      setBulkAction(null);
    } catch (error) {
      reportApiError(error);
    } finally {
      setBulkBusy(false);
    }
  };

  /** Server mode only: undo an archive. The record returns to the active library. */
  const restoreRecord = async (record: Candidate) => {
    try {
      const cv = await api.restoreCv(record.id);
      const restored = candidateFromApi(cv);
      setArchivedRecords((current) => current.filter((item) => item.id !== record.id));
      setRecords((current) => upsertRecord(current, restored));
      setToast(`CV restored to the active library · ${formatSavedAt(restored.updatedAt)}`);
    } catch (error) {
      reportApiError(error);
    }
  };
  const updateSettings = (updates: Partial<Settings>) =>
    setSettings((current) => {
      if (
        LOCKED_STORAGE_MODE &&
        updates.storageMode &&
        updates.storageMode !== LOCKED_STORAGE_MODE
      ) {
        // Deploy-time decision: the UI cannot move a hosted build into browser mode.
        const { storageMode: _ignored, ...rest } = updates;
        return { ...current, ...rest };
      }
      return { ...current, ...updates };
    });
  // The bundled datasheet is a fallback for an empty feed, not an addition to a
  // real one: appended under other ids it would duplicate the same 271 jobs.
  const allListings = useMemo(() => {
    if (!serverMode) return mergeDatasheetCatalog(volunteerJobs);
    const feed = serverListings ?? [];
    return mergeDatasheetCatalog(feed, feed.length === 0);
  }, [serverMode, serverListings, volunteerJobs]);
  // Matching compares a CV with open positions only. A draft is not published
  // yet, and an archived row was taken off the list; both are managed on the
  // Company and Jobs page instead. The requirement review stays advice, never a
  // gate: the reviewer decides, so an unreviewed live job is still matchable.
  const matchableListings = useMemo(
    () => allListings.filter((job) => jobStatus(job) === "live"),
    [allListings],
  );
  const listingStatusSummary = useMemo(() => {
    const summary = { live: 0, draft: 0, archived: 0 };
    for (const job of allListings) summary[jobStatus(job)] += 1;
    return summary;
  }, [allListings]);
  const saveJobRequirementsReview = async (
    jobId: string,
    requirements: JobListing["requirements"],
  ) => {
    const reviewed = jobFromApi(await api.reviewJobRequirements(jobId, requirements));
    setServerListings((current) =>
      current ? current.map((job) => (job.id === jobId ? reviewed : job)) : current,
    );
    setToast("Job profile approved for volunteer matching");
  };
  // `LOCAL_API` only says the API runs on this machine; the database behind it
  // can still be a hosted Postgres. Storage wording must follow the backend's
  // own answer, never the URL the browser used.
  const dataIsLocal = serverMode && serverInfo?.deployment === "local";
  // The bell shows real library activity, not a decorative red dot.
  const topbarNotices = useMemo(() => {
    const label = (record: (typeof records)[number]) =>
      record.nameEn || record.nameKm || "Untitled CV";
    const fromRecords = records
      .filter((record) => record.id !== demoCandidate.id)
      .map((record) => ({
        id: record.id,
        title: `${label(record)} · ${record.status}`,
        detail: `Updated ${relativeDate(record.updatedAt)}`,
        at: record.updatedAt,
      }));
    const fromArchive = archivedRecords.map((record) => {
      const archivedAt = record.archivedAt ?? record.updatedAt;
      return {
        id: `archived-${record.id}`,
        title: `${label(record)} · Archived`,
        detail: `Archived ${relativeDate(archivedAt)}`,
        at: archivedAt,
      };
    });
    return [...fromRecords, ...fromArchive].sort((a, b) => b.at.localeCompare(a.at)).slice(0, 5);
  }, [records, archivedRecords]);
  const matchingCandidates = serverMode
    ? records
    : [
        records.find((record) => record.id === demoCandidate.id) ?? demoCandidate,
        ...records.filter((record) => record.id !== demoCandidate.id),
      ];
  const toggleSuggestedJob = async (candidate: Candidate, jobId: string) => {
    const isSuggested = candidate.suggestedJobIds?.includes(jobId);
    if (serverMode) {
      try {
        const cv = await api.toggleSuggestion(candidate.id, jobId);
        const mapped = candidateFromApi(cv, candidate.photo);
        setRecords((current) => upsertRecord(current, mapped));
        setEditing((current) =>
          current && current.id === mapped.id
            ? {
                ...current,
                suggestedJobIds: mapped.suggestedJobIds,
                version: mapped.version,
                updatedAt: mapped.updatedAt,
              }
            : current,
        );
        setToast(isSuggested ? "Suggested job removed" : "Job marked for volunteer suggestion");
      } catch (error) {
        reportApiError(error);
      }
      return;
    }
    const updated = {
      ...candidate,
      suggestedJobIds: isSuggested
        ? (candidate.suggestedJobIds ?? []).filter((id) => id !== jobId)
        : [...(candidate.suggestedJobIds ?? []), jobId],
      updatedAt: new Date().toISOString(),
    };
    setRecords((current) =>
      current.some((record) => record.id === candidate.id)
        ? current.map((record) => (record.id === candidate.id ? updated : record))
        : [updated, ...current],
    );
    setToast(isSuggested ? "Suggested job removed" : "Job marked for volunteer suggestion");
  };

  const persistStep = async (candidate: Candidate) => {
    try {
      const cv = await api.updateCv(candidate);
      const saved = candidateFromApi(cv, candidate.photo);
      setRecords((current) => upsertRecord(current, saved));
      // Only sync server-owned fields: typing during the round trip stays intact.
      setEditing((current) =>
        current && current.id === saved.id
          ? {
              ...current,
              version: Math.max(saved.version ?? 0, current.version ?? 0),
              updatedAt: saved.updatedAt,
              status: saved.status,
              completedAt: saved.completedAt,
            }
          : current,
      );
      return true;
    } catch (error) {
      reportApiError(error);
      return false;
    }
  };
  /**
   * The PowerPoint and Canva exports are built from the stored CV, not from the
   * browser state. Flush the last keystroke first, or a paragraph typed after
   * the last step change (About me, for one) misses the exported design while
   * the on-screen preview shows it.
   */
  const openExport = async () => {
    if (!editing) return;
    if (serverMode) {
      const saved = await persistStep(editing);
      if (!saved) return;
    }
    setExporting(editing);
  };
  const uploadPhotoToServer = async (file: File) => {
    if (!editing) return null;
    try {
      // A phone photo is often 3-12 MB; the API body cap is 4.5 MB.
      const prepared = await downscaleImage(file);
      const cv = await api.uploadPhoto(editing, prepared);
      const dataUrl = await api.photoDataUrl(editing.id);
      const meta = {
        photoName: prepared.name,
        photoType: prepared.type,
        photoSize: prepared.size,
      };
      const stored = { ...candidateFromApi(cv, dataUrl ?? undefined), ...meta };
      setRecords((current) => upsertRecord(current, stored));
      // Keep every unsaved form value; only adopt the fields the server owns.
      // The server clears consent for a new image, so the form must too.
      setEditing((current) =>
        current && current.id === cv.id
          ? {
              ...current,
              photo: dataUrl ?? current.photo,
              photoFileId: cv.photo_file_id ?? undefined,
              ...meta,
              photoCropConfirmed: cv.photo_crop_confirmed,
              photoPosition: cv.photo_position_y,
              photoPositionX: cv.photo_position_x,
              photoZoom: cv.photo_zoom,
              photoConsent: { given: false, at: "" },
              version: cv.version,
              updatedAt: cv.updated_at,
            }
          : current,
      );
      setToast("Photo uploaded to the local server");
      return { dataUrl: dataUrl ?? "" };
    } catch (error) {
      reportApiError(error);
      // The wizard only knows "null"; the toast carries the actual reason
      // (file too large, unsupported format, version conflict).
      setToast(
        error instanceof ApiError
          ? error.message
          : "The photo could not be uploaded. Nothing changed.",
      );
      return null;
    }
  };
  const uploadCertificateToServer = async (certificateId: string, file: File) => {
    if (!editing) return null;
    let savedCandidate: Candidate | null = null;
    try {
      // Save first so the certificate row exists on the server.
      const savedCv = await api.updateCv(editing);
      savedCandidate = candidateFromApi(savedCv, editing.photo);
      const cv = await api.uploadCertificate(savedCandidate, certificateId, file);
      const mapped = candidateFromApi(cv, editing.photo);
      setRecords((current) => upsertRecord(current, mapped));
      // Keep the typed text; adopt only the server-owned certificate rows.
      setEditing((current) =>
        current && current.id === cv.id
          ? {
              ...current,
              certificates: mapped.certificates,
              version: cv.version,
              updatedAt: cv.updated_at,
            }
          : current,
      );
      setToast("Certificate uploaded to the local server");
      return { fileName: file.name, fileType: file.type, fileSize: file.size };
    } catch (error) {
      // The pre-upload save may already have committed the form; reflect that.
      if (savedCandidate) {
        const snapshot = savedCandidate;
        setRecords((current) => upsertRecord(current, snapshot));
        setEditing((current) =>
          current && current.id === snapshot.id
            ? { ...current, version: snapshot.version, updatedAt: snapshot.updatedAt }
            : current,
        );
      }
      reportApiError(error);
      return null;
    }
  };

  const removePhotoFromServer = async (): Promise<boolean> => {
    if (!editing) return false;
    try {
      const cv = await api.deletePhoto(editing);
      const stored = candidateFromApi(cv);
      setRecords((current) => upsertRecord(current, stored));
      setEditing((current) =>
        current && current.id === cv.id
          ? {
              ...current,
              photo: undefined,
              photoFileId: undefined,
              photoCropConfirmed: false,
              photoPosition: 50,
              photoPositionX: 50,
              photoZoom: 1,
              photoConsent: { given: false, at: "" },
              version: cv.version,
              updatedAt: cv.updated_at,
            }
          : current,
      );
      setToast("Photo removed from the local server");
      return true;
    } catch (error) {
      reportApiError(error);
      return false;
    }
  };
  const removeCertificateFileFromServer = async (fileId: string): Promise<boolean> => {
    if (!editing) return false;
    try {
      const cv = await api.deleteFile(editing.id, fileId);
      const stored = candidateFromApi(cv, editing.photo);
      setRecords((current) => upsertRecord(current, stored));
      setEditing((current) =>
        current && current.id === cv.id
          ? {
              ...current,
              certificates: stored.certificates,
              version: cv.version,
              updatedAt: cv.updated_at,
            }
          : current,
      );
      setToast("Certificate file removed from the local server");
      return true;
    } catch (error) {
      reportApiError(error);
      return false;
    }
  };
  const switchStorageMode = async (mode: Settings["storageMode"]) => {
    if (mode === settings.storageMode) return;
    if (mode === "server") {
      try {
        await api.health();
      } catch (error) {
        reportApiError(error);
        return;
      }
      setEditing(null);
      // Never render the browser library under a "local server" label.
      setRecords([]);
      setArchivedRecords([]);
      setServerListings(null);
      setPage("dashboard");
      updateSettings({ storageMode: "server" });
      return;
    }
    // Back to the browser library. Server records stay in SQLite untouched.
    setEditing(null);
    setArchivedRecords([]);
    setServerListings(null);
    setServerStatus("idle");
    setServerError("");
    const failedBefore = recordsReadFailed;
    setRecords(readRecords());
    if (!failedBefore && recordsReadFailed) {
      setStorageError(
        "The saved browser library could not be read. Its raw text was copied to a backup key in this browser before anything new is written.",
      );
    }
    setPage("dashboard");
    updateSettings({ storageMode: "browser" });
  };

  if (serverMode && authEnabled !== false && !session) {
    return <LoginScreen onSignedIn={handleSignedIn} notice={storageError || undefined} />;
  }

  // True until the backend's CVs and listings have arrived. Pages use it to
  // show skeletons instead of flashing zero counts or "no CVs yet".
  const dataLoading = serverMode && serverStatus === "loading";

  const content =
    page === "dashboard" ? (
      <Dashboard
        records={records}
        listings={allListings}
        archivedRecords={archivedRecords}
        serverMode={serverMode}
        loading={dataLoading}
        dataIsLocal={dataIsLocal}
        language={settings.language}
        startNew={startNew}
        openRecord={openRecord}
        duplicate={duplicate}
        deleteRecord={setDeleteId}
        navigate={navigate}
        ownerScope={ownerScope}
        onOwnerScope={setOwnerScope}
      />
    ) : page === "create" ? (
      sourcePreview ? (
        <SourceCVPreview
          candidate={sourcePreview}
          canEdit={!serverMode || sourcePreview.canEdit === true}
          onBack={() => {
            setSourcePreview(null);
            if (serverMode && sourcePreview.canEdit !== true) {
              setViewing(sourcePreview);
              setPage("cvs");
            }
          }}
          onEdit={() => {
            // Opened from the editor: keep the unsaved work, just go back.
            setEditing((current) => current ?? structuredClone(sourcePreview));
            setSourcePreview(null);
          }}
        />
      ) : editing ? (
        <Wizard
          key={`wizard-${editing.id}`}
          candidate={editing}
          settings={settings}
          saveState={recordSaveState}
          onChange={handleEditingChange}
          onSaveDraft={saveDraft}
          onComplete={completeCandidate}
          onDone={() => navigate("dashboard")}
          onExport={openExport}
          onViewSource={
            editing.sourceFileName
              ? () => {
                  setSourcePreview(structuredClone(editing));
                }
              : undefined
          }
          uploadPhoto={serverMode ? uploadPhotoToServer : undefined}
          uploadCertificate={serverMode ? uploadCertificateToServer : undefined}
          onRemovePhoto={serverMode ? removePhotoFromServer : undefined}
          onRemoveCertificateFile={serverMode ? removeCertificateFileFromServer : undefined}
          onStepPersist={serverMode ? (candidate) => void persistStep(candidate) : undefined}
          onPersist={serverMode ? persistForGeneration : undefined}
          onServerCommit={adoptServerCommit}
          onEnrich={serverMode ? enrichCandidate : undefined}
        />
      ) : (
        <CreateLanding
          startNew={startNew}
          serverMode={serverMode}
          importRow={importRow}
          importDocument={importDocument}
          importDocuments={importDocuments}
          hasDemo={
            !serverMode ||
            records.some((record) => record.isDemo) ||
            archivedRecords.some((record) => record.isDemo)
          }
          loadDemo={async () => {
            const token = ++openToken.current;
            // Reopen the demo record the volunteer already worked on, so their
            // edits and saved status are not silently replaced by the pristine sample.
            const stored = records.find((record) => record.isDemo);
            if (stored) {
              setEditing(structuredClone(stored));
              setPage("create");
              return;
            }
            if (!serverMode) {
              setEditing(structuredClone(demoCandidate));
              setPage("create");
              return;
            }
            // The seeded demo may be archived; restore it instead of claiming
            // it does not exist.
            const archivedDemo = archivedRecords.find((record) => record.isDemo);
            if (!archivedDemo) {
              reportApiError(
                new ApiError(
                  "No demo CV exists on the local server yet. Run backend/seed.py to create the fictional demo record.",
                  "demo_missing",
                ),
              );
              return;
            }
            try {
              const cv = await api.restoreCv(archivedDemo.id);
              const restored = candidateFromApi(cv);
              setArchivedRecords((current) => current.filter((item) => item.id !== restored.id));
              setRecords((current) => upsertRecord(current, restored));
              // A later click must win: never yank the user back to this CV.
              if (openToken.current !== token) return;
              setEditing(structuredClone(restored));
              setPage("create");
            } catch (error) {
              reportApiError(error);
            }
          }}
        />
      )
    ) : page === "cvs" ? (
      viewing ? (
        <ReadOnlyCVView
          candidate={viewing}
          onBack={() => navigate("cvs")}
          onViewSource={
            viewing.sourceFileName
              ? () => {
                  setSourcePreview(viewing);
                  setViewing(null);
                  setPage("create");
                }
              : undefined
          }
        />
      ) : (
        <MyCVs
          records={records}
          serverMode={serverMode}
          loading={dataLoading}
          dataIsLocal={dataIsLocal}
          archived={archivedRecords}
          onRestore={restoreRecord}
          startNew={startNew}
          openRecord={openRecord}
          duplicate={duplicate}
          deleteRecord={setDeleteId}
          exportRecord={setExporting}
          onBulkArchive={(ids) => setBulkAction({ kind: "archive", ids })}
          onBulkRestore={(ids) => setBulkAction({ kind: "restore", ids })}
          onBulkDelete={(ids) => setBulkAction({ kind: "delete", ids })}
          ownerScope={ownerScope}
          onOwnerScope={setOwnerScope}
        />
      )
    ) : page === "matching" ? (
      <JobMatching
        candidates={matchingCandidates.filter((candidate) =>
          matchesOwnerScope(candidate, ownerScope),
        )}
        listings={matchableListings}
        serverMode={serverMode}
        language={settings.language}
        loading={dataLoading}
        onToggleSuggested={toggleSuggestedJob}
        onOpenCv={openRecord}
        ownerRecords={[...records, ...archivedRecords]}
        ownerScope={ownerScope}
        onOwnerScope={setOwnerScope}
        targetJobId={matchingTargetJobId}
        onClearTargetJob={() => setMatchingTargetJobId(null)}
        statusSummary={listingStatusSummary}
      />
    ) : page === "templates" ? (
      <Templates
        selected={settings.template}
        onSelect={(template) => {
          updateSettings({ template });
          setToast(`${templateName(template)} set as default`);
        }}
        candidate={demoCandidate}
        startNew={startNew}
      />
    ) : page === "companies" ? (
      <CompanyAndJobs
        listings={allListings}
        language={settings.language}
        loading={dataLoading}
        reviewRequired={serverMode}
        admin={serverMode && (authEnabled === false || session?.user.role === "admin")}
        onReviewJob={setJobUnderReview}
        onRefresh={() => setServerRetry((value) => value + 1)}
        onMatchJob={(job) => {
          setMatchingTargetJobId(job.id);
          setPage("matching");
        }}
      />
    ) : page === "users" && session?.user.role === "admin" ? (
      <UsersPage
        currentUserId={session.user.id}
        onSessionRefreshed={(token) => {
          applySession({ token, user: session.user });
        }}
      />
    ) : (
      <SettingsPage
        settings={settings}
        updateSettings={updateSettings}
        serverMode={serverMode}
        serverStatus={serverStatus}
        serverError={serverError}
        dataIsLocal={dataIsLocal}
        onSwitchStorage={switchStorageMode}
        storageLocked={Boolean(LOCKED_STORAGE_MODE)}
        demoCount={records.filter((record) => record.isDemo).length}
        clearDemoData={() => {
          setRecords((current) => current.filter((record) => !record.isDemo));
          setToast("Local demo records cleared; candidate records were preserved");
        }}
      />
    );

  return (
    <AppLayout
      page={page}
      language={settings.language}
      onNavigate={navigate}
      onLanguage={(language) => updateSettings({ language })}
      server={{ mode: serverMode, status: serverStatus }}
      admin={serverMode && session?.user.role === "admin"}
      account={session?.user ?? null}
      notifications={topbarNotices}
      onSignOut={handleSignOut}
    >
      {serverMode && serverStatus === "loading" && (
        <div className="server-banner" role="status">
          <LoaderCircle className="spin" size={17} />
          <span>Connecting to the backend…</span>
        </div>
      )}
      {serverMode && serverStatus === "error" && (
        <div className="server-banner server-banner-error" role="alert">
          <CircleAlert size={18} />
          <span>
            <b>{LOCAL_API ? "Local backend not connected." : "Server not connected."}</b>{" "}
            {serverError} Nothing was loaded, and nothing will be saved until it is reachable.
          </span>
          <Button variant="secondary" onClick={() => setServerRetry((value) => value + 1)}>
            Retry
          </Button>
        </div>
      )}
      {content}
      {deleteId && (
        <DeleteDialog
          archive={serverMode}
          onClose={() => setDeleteId(null)}
          onDelete={deleteRecord}
        />
      )}
      {exporting && (
        <ExportDialog
          key={`export-${exporting.id}`}
          candidate={exporting}
          onClose={() => setExporting(null)}
          serverMode={serverMode}
          onGoToIssue={(step) => {
            setExporting(null);
            setEditing({ ...exporting, wizardStep: step });
            setPage("create");
          }}
        />
      )}
      {jobUnderReview && (
        <JobRequirementReviewDialog
          key={jobUnderReview.id}
          job={jobUnderReview}
          onSave={saveJobRequirementsReview}
          onClose={() => setJobUnderReview(null)}
        />
      )}
      {bulkAction && (
        <BulkDialog
          kind={bulkAction.kind}
          count={bulkAction.ids.length}
          serverMode={serverMode}
          busy={bulkBusy}
          onClose={() => {
            if (!bulkBusy) setBulkAction(null);
          }}
          onConfirm={runBulkAction}
        />
      )}
      {storageError && (
        <div className="toast toast-alert" role="alert">
          <CircleAlert size={18} />
          <span>{storageError}</span>
          <button onClick={() => setStorageError("")} aria-label="Dismiss storage warning">
            <X size={16} />
          </button>
        </div>
      )}
      {toast && (
        <div className="toast">
          <Check size={18} />
          <span>{toast}</span>
          <button onClick={() => setToast("")}>
            <X size={16} />
          </button>
        </div>
      )}
    </AppLayout>
  );
}

type DashboardFilter = "all" | "draft" | "completed" | "today" | "matched" | "notMatched";

function Dashboard({
  records: allRecords,
  listings,
  archivedRecords: allArchivedRecords,
  serverMode,
  loading,
  dataIsLocal,
  language,
  startNew,
  openRecord,
  duplicate,
  deleteRecord,
  navigate,
  ownerScope,
  onOwnerScope,
}: {
  records: Candidate[];
  listings: JobListing[];
  archivedRecords: Candidate[];
  serverMode: boolean;
  /** Backend data is still loading: render placeholders, not zero totals. */
  loading: boolean;
  /** The backend confirmed it writes to a database on this machine. */
  dataIsLocal: boolean;
  language: Language;
  startNew: () => void;
  openRecord: (r: Candidate) => void;
  duplicate: (r: Candidate) => void;
  deleteRecord: (id: string) => void;
  navigate: (p: Page) => void;
  ownerScope: string;
  onOwnerScope: (value: string) => void;
}) {
  const [filter, setFilter] = useState<DashboardFilter>("all");
  const t = i18n[language];
  // One owner at a time: counters, the recent list and the matching totals all
  // describe the same selected owner, never a mix of two scopes.
  const records = useMemo(
    () => allRecords.filter((record) => matchesOwnerScope(record, ownerScope)),
    [allRecords, ownerScope],
  );
  const archivedRecords = useMemo(
    () => allArchivedRecords.filter((record) => matchesOwnerScope(record, ownerScope)),
    [allArchivedRecords, ownerScope],
  );
  const archivedCount = archivedRecords.length;
  const archivedCandidateCount = archivedRecords.filter((record) => !record.isDemo).length;
  const candidateRecords = records.filter((record) => !record.isDemo);
  const completed = candidateRecords.filter((record) => record.status === "Completed").length;
  const today = candidateRecords.filter(
    (record) => new Date(record.createdAt).toDateString() === new Date().toDateString(),
  ).length;
  const matchingOverview = getMatchingOverview(candidateRecords, listings);
  const liveJobIds = new Set(listings.map((job) => job.id));
  const filteredRecords = records.filter((record) => {
    switch (filter) {
      case "draft":
        return record.status === "Draft" && !record.isDemo;
      case "completed":
        return record.status === "Completed" && !record.isDemo;
      case "today":
        return (
          !record.isDemo && new Date(record.createdAt).toDateString() === new Date().toDateString()
        );
      case "matched":
        return getCvMatchingStatus(record, liveJobIds) === "matched";
      case "notMatched":
        return getCvMatchingStatus(record, liveJobIds) === "notMatched";
      default:
        return true;
    }
  });
  const filterLabels: Record<DashboardFilter, string> = {
    all: "all CVs",
    draft: "draft CVs",
    completed: "completed CVs",
    today: "CVs created today",
    matched: "matched CVs",
    notMatched: "CVs not matched yet",
  };
  const stats = [
    {
      key: "all" as const,
      label: "Total CVs Created",
      km: "CV សរុប",
      value: candidateRecords.length,
      icon: FileText,
      tone: "blue",
    },
    {
      key: "draft" as const,
      label: "Draft CVs",
      km: "CV ព្រាង",
      value: candidateRecords.length - completed,
      icon: Clock3,
      tone: "amber",
    },
    {
      key: "completed" as const,
      label: "Completed CVs",
      km: "CV រួចរាល់",
      value: completed,
      icon: FileCheck2,
      tone: "green",
    },
    {
      key: "today" as const,
      label: "Created Today",
      km: "បង្កើតថ្ងៃនេះ",
      value: today,
      icon: Sparkles,
      tone: "purple",
    },
    {
      key: "matched" as const,
      label: "Matched CVs",
      km: "CV ផ្គូផ្គងរួច",
      value: matchingOverview.matched,
      icon: CheckCircle2,
      tone: "green",
    },
    {
      key: "notMatched" as const,
      label: "Not matched yet",
      km: "CV មិនទាន់ផ្គូផ្គង",
      value: matchingOverview.notMatched,
      icon: Clock3,
      tone: "amber",
    },
  ];
  return (
    <div className="dashboard">
      <section className="hero-card">
        <div className="hero-copy">
          <span className="eyebrow">HRCC VOLUNTEER WORKSPACE</span>
          <h2>{t.welcome}</h2>
          <p>{t.subtitle}</p>
          <Button icon={<Plus size={19} />} onClick={startNew}>
            បង្កើត CV ថ្មី <span className="button-sub">Create New CV</span>
          </Button>
        </div>
        <div className="hero-workflow">
          <div className="workflow-line" />
          {[
            ["ខ្មែរ", "Collect"],
            ["AI", "Refine"],
            ["CV", "Generate"],
          ].map(([top, bottom], index) => (
            <div className="workflow-node" key={bottom}>
              <span>{top}</span>
              <b>{bottom}</b>
              {index < 2 && <ArrowRight />}
            </div>
          ))}
        </div>
      </section>
      <div className="privacy-strip dashboard-privacy">
        <ShieldCheck />
        <span>
          {serverMode ? (
            dataIsLocal ? (
              <>
                <b>Local server drafts</b> Candidate records are stored in the SQLite database on
                this computer. Fictional demo records are labeled separately and are excluded from
                candidate statistics.
              </>
            ) : (
              <>
                <b>Shared CV library</b> Candidate records are stored in the backend&apos;s hosted
                database (Postgres), not on this computer. Volunteers can view every CV and edit
                only their own; demo records are excluded from candidate statistics.
              </>
            )
          ) : (
            <>
              <b>Browser-local drafts</b> Candidate records stay only in this browser. Fictional
              demo records are labeled separately and are excluded from candidate statistics.
            </>
          )}
        </span>
      </div>
      {loading ? (
        <div className="stat-grid" role="status" aria-label="Loading dashboard totals">
          {Array.from({ length: 6 }).map((_, index) => (
            <div className="card skeleton-stat-card" key={`stat-skeleton-${index}`}>
              <Skeleton width={46} height={46} radius={11} />
              <div className="skeleton-stat-lines">
                <Skeleton width="60%" height={10} />
                <Skeleton width={44} height={26} />
                <Skeleton width="40%" height={9} />
              </div>
            </div>
          ))}
        </div>
      ) : (
        <div className="stat-grid">
          {stats.map((stat) => {
            const Icon = stat.icon;
            const active = filter === stat.key;
            return (
              <button
                type="button"
                className={`card stat-card stat-card-button${active ? " is-active" : ""}`}
                key={stat.key}
                aria-pressed={active}
                aria-label={`${language === "km" ? stat.km : stat.label}: ${stat.value}. ${language === "km" ? stat.label : stat.km}`}
                onClick={() => setFilter(active ? "all" : stat.key)}
              >
                <div className={`stat-icon ${stat.tone}`}>
                  <Icon />
                </div>
                <div>
                  <span>{language === "km" ? stat.km : stat.label}</span>
                  <strong>{stat.value}</strong>
                  <small>{language === "km" ? stat.label : stat.km}</small>
                </div>
              </button>
            );
          })}
        </div>
      )}
      {(records.some((record) => record.isDemo) || archivedCandidateCount > 0) && (
        <p className="stat-note">
          <Info size={14} />
          <span>
            These counts cover real candidate records only.
            {records.some((record) => record.isDemo) && (
              <>
                {" "}
                The fictional demo
                {records.filter((record) => record.isDemo).length === 1
                  ? " CV is"
                  : " CVs are"}{" "}
                labeled DEMO in Recent CVs and excluded.
              </>
            )}
            {archivedCandidateCount > 0 && (
              <>
                {" "}
                {archivedCandidateCount} archived{" "}
                {archivedCandidateCount === 1 ? "CV is" : "CVs are"} not counted here; restore from
                My CVs to bring {archivedCandidateCount === 1 ? "it" : "them"} back.
              </>
            )}
          </span>
        </p>
      )}
      <Card className="recent-card">
        <div className="card-title-row">
          <div>
            <h2>
              CV ថ្មីៗ <span>/ Recent CVs</span>
            </h2>
            <p>
              {filter === "all"
                ? "Continue your latest candidate work."
                : `Showing ${filterLabels[filter]} · ${filteredRecords.length} ${filteredRecords.length === 1 ? "CV" : "CVs"}`}
            </p>
          </div>
          <div className="recent-card-actions">
            <OwnerFilter
              records={[...allRecords, ...allArchivedRecords]}
              value={ownerScope}
              onChange={onOwnerScope}
            />
            {filter !== "all" && (
              <Button variant="ghost" onClick={() => setFilter("all")}>
                Clear filter
              </Button>
            )}
            {(records.length > 0 || archivedCount > 0) && (
              <Button variant="ghost" onClick={() => navigate("cvs")}>
                View all <ArrowRight size={16} />
              </Button>
            )}
          </div>
        </div>
        {loading ? (
          <div className="skeleton-rows" role="status" aria-label="Loading recent CVs">
            {Array.from({ length: 5 }).map((_, index) => (
              <div className="skeleton-row" key={`recent-skeleton-${index}`}>
                <div className="skeleton-person">
                  <Skeleton width={38} height={38} radius={999} />
                  <div className="skeleton-stat-lines">
                    <Skeleton width="55%" height={11} />
                    <Skeleton width="35%" height={9} />
                  </div>
                </div>
                <Skeleton width="70%" height={10} />
                <Skeleton width={90} height={22} radius={999} />
              </div>
            ))}
          </div>
        ) : filter !== "all" && filteredRecords.length === 0 ? (
          <EmptyState
            icon={<Info />}
            title="No CVs in this category"
            text={`There are no ${filterLabels[filter]} to show. Choose another counter or show all CVs.`}
            action={
              <Button variant="secondary" onClick={() => setFilter("all")}>
                Show all CVs
              </Button>
            }
          />
        ) : records.length === 0 && archivedCount > 0 ? (
          <EmptyState
            icon={<RotateCcw />}
            title="No active CVs"
            text={`${archivedCount} archived ${archivedCount === 1 ? "CV is" : "CVs are"} waiting in My CVs. Restore one, or start a new candidate CV.`}
            action={
              <div className="empty-actions">
                <Button variant="secondary" onClick={() => navigate("cvs")}>
                  Open My CVs
                </Button>
                <Button icon={<Plus size={17} />} onClick={startNew}>
                  Create first CV
                </Button>
              </div>
            }
          />
        ) : records.length === 0 ? (
          <EmptyState
            icon={<FilePlus2 />}
            title="No CVs yet"
            text={
              serverMode
                ? dataIsLocal
                  ? "Create your first candidate CV. Drafts are saved in the local SQLite database."
                  : "Create your first candidate CV. Drafts are saved in the backend's hosted database."
                : "Create your first candidate CV. Drafts are saved locally in this browser."
            }
            action={
              <Button icon={<Plus size={17} />} onClick={startNew}>
                Create first CV
              </Button>
            }
          />
        ) : (
          <RecentTable
            records={filteredRecords}
            serverMode={serverMode}
            openRecord={openRecord}
            duplicate={duplicate}
            deleteRecord={deleteRecord}
            showMatchingStatus
            liveJobIds={liveJobIds}
          />
        )}
      </Card>
    </div>
  );
}

function RecentTable({
  records,
  serverMode,
  openRecord,
  duplicate,
  deleteRecord,
  selecting = false,
  selected = [],
  onSelect,
  onSelectAll,
  allSelected = false,
  showMatchingStatus = false,
  liveJobIds,
}: {
  records: Candidate[];
  serverMode: boolean;
  openRecord: (r: Candidate) => void;
  duplicate: (r: Candidate) => void;
  deleteRecord: (id: string) => void;
  selecting?: boolean;
  selected?: string[];
  onSelect?: (id: string) => void;
  onSelectAll?: () => void;
  allSelected?: boolean;
  showMatchingStatus?: boolean;
  liveJobIds?: ReadonlySet<string>;
}) {
  return (
    <div className="table-scroll">
      <table className={`data-table ${selecting ? "is-selecting" : ""}`}>
        <thead>
          <tr>
            {selecting && (
              <th className="select-cell">
                <input
                  type="checkbox"
                  checked={allSelected}
                  aria-label="Select every CV in this list"
                  onChange={onSelectAll}
                />
              </th>
            )}
            <th>Candidate</th>
            <th>Position applied for</th>
            <th>Last updated</th>
            <th>Status</th>
            {showMatchingStatus && <th>Matching status</th>}
            <th>Actions</th>
          </tr>
        </thead>
        <tbody>
          {records.map((record) => {
            const canManage = !serverMode || record.canEdit === true;
            const canSelect = selecting && canManage;
            const matchStatus = liveJobIds
              ? getCvMatchingStatus(record, liveJobIds)
              : "notEligible";
            const matchLabel =
              matchStatus === "matched"
                ? "Matched"
                : matchStatus === "notMatched"
                  ? "Not matched yet"
                  : record.status === "Draft"
                    ? "Draft · not scored"
                    : record.isDemo
                      ? "DEMO · not scored"
                      : "Not scored";
            return (
              <tr
                key={record.id}
                className={selected.includes(record.id) ? "is-selected" : ""}
                onClick={() => canSelect && onSelect?.(record.id)}
              >
                {canSelect && (
                  <td className="select-cell">
                    <input
                      type="checkbox"
                      checked={selected.includes(record.id)}
                      aria-label={`Select ${record.nameEn || record.nameKm || "unnamed candidate"}`}
                      onClick={(event) => event.stopPropagation()}
                      onChange={() => onSelect?.(record.id)}
                    />
                  </td>
                )}
                <td>
                  <div className="candidate-cell">
                    <div className="table-avatar">
                      {record.photo ? (
                        <img
                          src={record.photo}
                          style={{
                            objectPosition: `${record.photoPositionX ?? 50}% ${record.photoPosition}%`,
                            transform: `scale(${record.photoZoom ?? 1})`,
                          }}
                        />
                      ) : (
                        <PhotoPlaceholder name={record.nameEn} />
                      )}
                    </div>
                    <div>
                      <b>{record.nameEn || record.nameKm || "Unnamed candidate"}</b>
                      <small>
                        {record.isDemo
                          ? "DEMO · fictional data"
                          : [record.phone, record.ownerEmail && `Owner · ${record.ownerEmail}`]
                              .filter(Boolean)
                              .join(" · ") || "No phone added"}
                      </small>
                    </div>
                  </div>
                </td>
                <td>{record.positionEn || record.positionKm || "Not specified"}</td>
                <td>
                  <div className="date-cell">
                    <span>{formatSavedAt(record.updatedAt)}</span>
                    <small>{relativeDate(record.updatedAt)}</small>
                  </div>
                </td>
                <td>
                  <div className="record-badges">
                    {record.isDemo && <Badge tone="blue">DEMO</Badge>}
                    <Badge tone={record.status === "Completed" ? "success" : "warning"}>
                      {record.status}
                    </Badge>
                  </div>
                </td>
                {showMatchingStatus && (
                  <td>
                    <Badge
                      tone={
                        matchStatus === "matched"
                          ? "success"
                          : matchStatus === "notMatched"
                            ? "warning"
                            : "neutral"
                      }
                    >
                      {matchLabel}
                    </Badge>
                  </td>
                )}
                <td onClick={(event) => event.stopPropagation()}>
                  <div className="row-actions">
                    <Button variant="secondary" onClick={() => openRecord(record)}>
                      {serverMode && record.canEdit !== true
                        ? "View"
                        : record.status === "Draft"
                          ? "Continue editing"
                          : "View"}
                    </Button>
                    {(!serverMode || record.canEdit === true) && (
                      <>
                        <button
                          className="icon-btn"
                          title="Duplicate"
                          onClick={() => duplicate(record)}
                        >
                          <Copy size={17} />
                        </button>
                        <button
                          className="icon-btn danger"
                          title={serverMode ? "Archive (recoverable)" : "Delete"}
                          onClick={() => deleteRecord(record.id)}
                        >
                          <Trash2 size={17} />
                        </button>
                      </>
                    )}
                  </div>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function ReadOnlyCVView({
  candidate,
  onBack,
  onViewSource,
}: {
  candidate: Candidate;
  onBack: () => void;
  onViewSource?: () => void;
}) {
  return (
    <section className="content-page shared-cv-view">
      <div className="page-heading">
        <div>
          <span className="eyebrow">READ-ONLY CV</span>
          <h2>{candidate.nameEn || candidate.nameKm || "Candidate CV"}</h2>
          <p>You can view this CV, but only its owner or an administrator can make changes.</p>
        </div>
        <div className="shared-cv-actions">
          {onViewSource && (
            <Button variant="secondary" onClick={onViewSource}>
              View original CV
            </Button>
          )}
          <Button variant="secondary" onClick={onBack}>
            Back to CV library
          </Button>
        </div>
      </div>
      <Card className="shared-cv-preview">
        <CVPreview candidate={candidate} fitWidth />
      </Card>
    </section>
  );
}

function SourceCVPreview({
  candidate,
  canEdit,
  onBack,
  onEdit,
}: {
  candidate: Candidate;
  canEdit: boolean;
  onBack: () => void;
  onEdit: () => void;
}) {
  const [sourceUrl, setSourceUrl] = useState("");
  const [sourceError, setSourceError] = useState("");
  const [loading, setLoading] = useState(true);
  const isPdf = candidate.sourceFileName?.toLowerCase().endsWith(".pdf") ?? false;
  const nameMissing = !candidate.nameEn.trim() && !candidate.nameKm.trim();
  const unnamedScans = candidate.certificates.filter(
    (item) => item.fileId && !item.name.trim(),
  ).length;

  useEffect(() => {
    let active = true;
    let objectUrl = "";
    setLoading(true);
    setSourceError("");
    setSourceUrl("");
    void api
      .getCvSourceFile(candidate.id)
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setSourceUrl(objectUrl);
      })
      .catch((error: unknown) => {
        if (active) {
          setSourceError(
            error instanceof ApiError ? error.message : "The original CV could not be loaded.",
          );
        }
      })
      .finally(() => {
        if (active) setLoading(false);
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [candidate.id]);

  return (
    <section className="source-cv-preview">
      <div className="source-cv-heading">
        <div>
          <Badge tone={nameMissing ? "warning" : "success"}>
            {nameMissing
              ? "AI SCAN COMPLETE · CHECK THE NAME"
              : "AI SCAN COMPLETE · ORIGINAL PRESERVED"}
          </Badge>
          <h2>{candidate.nameEn || candidate.nameKm || "Uploaded CV"}</h2>
          <p>
            This is the original file you uploaded. The website’s CV design has not replaced it.
            {canEdit
              ? " Choose Edit only when you want to work with the extracted details."
              : " This CV is view-only because it belongs to another account."}
          </p>
          {canEdit && nameMissing && (
            <p className="source-cv-note">
              AI could not read the name from this file. Add it in Edit; nothing was invented.
            </p>
          )}
          {canEdit && unnamedScans > 0 && (
            <p className="source-cv-note">
              {unnamedScans} scanned certificate page{unnamedScans === 1 ? " is" : "s are"} attached
              to this CV. Open Certificates and type each name so it also prints as text.
            </p>
          )}
        </div>
        <div className="source-cv-actions">
          <Button variant="secondary" onClick={onBack}>
            Back
          </Button>
          {canEdit && (
            <Button icon={<Pencil size={17} />} onClick={onEdit}>
              Edit extracted details
            </Button>
          )}
        </div>
      </div>
      <Card className="source-cv-file-card">
        <div className="source-cv-file-meta">
          <FileText size={18} />
          <b>{candidate.sourceFileName || "Original CV"}</b>
          {sourceUrl && (
            <a
              className="btn btn-secondary source-cv-download"
              href={sourceUrl}
              download={candidate.sourceFileName}
            >
              <ArrowDownToLine size={16} />
              <span>Download original</span>
            </a>
          )}
        </div>
        {loading ? (
          <div className="source-cv-placeholder" role="status">
            <LoaderCircle className="spin" size={24} />
            <span>Loading your original CV…</span>
          </div>
        ) : sourceError ? (
          <div className="source-cv-placeholder is-error" role="alert">
            {sourceError}
          </div>
        ) : isPdf && sourceUrl ? (
          <iframe
            className="source-cv-frame"
            src={sourceUrl}
            title={`Original CV: ${candidate.sourceFileName || "uploaded PDF"}`}
          />
        ) : (
          <div className="source-cv-placeholder">
            <FileCheck2 size={28} />
            <span>
              The original file is saved exactly as uploaded. Use Download original to view this
              {candidate.sourceFileName?.toLowerCase().endsWith(".docx")
                ? " Word"
                : " PowerPoint"}{" "}
              document.
            </span>
          </div>
        )}
      </Card>
      <div className="source-cv-facts">
        <span>{candidate.experiences.length} work entries</span>
        <span>{candidate.education.length} education entries</span>
        <span>{candidate.skillsKm.length + candidate.skillsEn.length} skills</span>
        <span>{candidate.certificates.length} certificates</span>
      </div>
    </section>
  );
}

/** A batch upload is one AI scan per file, so keep it to a size a person can watch. */
const MAX_BATCH_FILES = 20;

/** One file that did not import, kept whole so the page can retry just that one. */
type ImportFailure = { file: File; name: string; token: string; message: string };

/** How long to wait before retrying, or null when a retry would be pointless. */
function retryDelay(error: unknown): number | null {
  if (!(error instanceof ApiError)) return null;
  if (
    error.status === 503 ||
    error.code === "request_timeout" ||
    error.code === "connection_failed"
  ) {
    return 1500;
  }
  return null;
}

function CreateLanding({
  startNew,
  loadDemo,
  hasDemo,
  serverMode,
  importRow,
  importDocument,
  importDocuments,
}: {
  startNew: () => void;
  loadDemo: () => void;
  hasDemo: boolean;
  serverMode: boolean;
  /** Returns an error message, or null on success. */
  importRow: (row: string, detail: DetailLevel) => Promise<string | null>;
  /** Uploads an existing CV and creates an editable draft in the account library. */
  importDocument: (file: File, detail: DetailLevel) => Promise<string | null>;
  /** Uploads several CVs one after another and reports each failure by name. */
  importDocuments: (
    files: File[],
    detail: DetailLevel,
    onProgress?: (done: number, total: number) => void,
    knownTokens?: Map<File, string>,
    openLast?: boolean,
  ) => Promise<{ imported: number; failures: ImportFailure[] }>;
}) {
  const [row, setRow] = useState("");
  const [importing, setImporting] = useState(false);
  const [error, setError] = useState("");
  const [detail, setDetail] = useState<DetailLevel>("low");
  const [documentFiles, setDocumentFiles] = useState<File[]>([]);
  const [documentConsent, setDocumentConsent] = useState(false);
  const [documentError, setDocumentError] = useState("");
  const [documentBusy, setDocumentBusy] = useState(false);
  const [documentProgress, setDocumentProgress] = useState({ done: 0, total: 0 });
  const [documentDetail, setDocumentDetail] = useState<DetailLevel>("medium");
  // A batch keeps every failed file, so the page can retry one without asking
  // the volunteer to pick the whole selection again.
  const [documentOutcome, setDocumentOutcome] = useState<{
    total: number;
    imported: number;
    failures: ImportFailure[];
  } | null>(null);

  const chooseDocuments = (files?: FileList | null) => {
    if (!files?.length) return;
    setDocumentConsent(false);
    setDocumentFiles([]);
    setDocumentError("");
    const accepted: File[] = [];
    const rejected: string[] = [];
    for (const file of Array.from(files)) {
      const extension = file.name.split(".").pop()?.toLowerCase();
      if (!["pdf", "docx", "pptx"].includes(extension ?? "")) {
        rejected.push(`${file.name}: not a PDF, Word (.docx), or PowerPoint (.pptx) file`);
        continue;
      }
      if (file.size > MAX_CV_IMPORT_BYTES) {
        rejected.push(`${file.name}: larger than ${MAX_CV_IMPORT_MB} MB`);
        continue;
      }
      accepted.push(file);
    }
    const kept = accepted.slice(0, MAX_BATCH_FILES);
    if (accepted.length > kept.length) {
      rejected.push(
        `${accepted.length - kept.length} more file${accepted.length - kept.length === 1 ? "" : "s"}: only ${MAX_BATCH_FILES} CVs at a time`,
      );
    }
    setDocumentFiles(kept);
    if (rejected.length) setDocumentError(rejected.join(" · "));
  };

  const uploadDocument = async () => {
    if (!documentFiles.length || !documentConsent || documentBusy || !serverMode) return;
    setDocumentBusy(true);
    setDocumentError("");
    setDocumentOutcome(null);
    if (documentFiles.length === 1) {
      // One file keeps the original path: open it immediately with the richer toast.
      const message = await importDocument(documentFiles[0], documentDetail);
      setDocumentBusy(false);
      setDocumentFiles([]);
      if (message) setDocumentError(message);
      return;
    }
    setDocumentProgress({ done: 0, total: documentFiles.length });
    const { imported, failures } = await importDocuments(
      documentFiles,
      documentDetail,
      (done, total) => setDocumentProgress({ done, total }),
    );
    setDocumentBusy(false);
    setDocumentFiles([]);
    setDocumentOutcome({ total: documentFiles.length, imported, failures });
  };

  /** Try one file from a finished batch again, leaving the others alone. */
  const retryFailedDocument = async (failure: ImportFailure) => {
    if (documentBusy || !serverMode || !documentOutcome) return;
    setDocumentBusy(true);
    setDocumentProgress({ done: 0, total: 1 });
    // Re-send the file's own token and stay on this page: navigating into the
    // CV would unmount the list, losing the failures that still need a retry.
    const { imported, failures } = await importDocuments(
      [failure.file],
      documentDetail,
      (done, total) => setDocumentProgress({ done, total }),
      new Map([[failure.file, failure.token]]),
      false,
    );
    setDocumentBusy(false);
    setDocumentOutcome((current) => {
      if (!current) return current;
      const stillFailing =
        failures.length > 0
          ? [...current.failures.filter((item) => item.file !== failure.file), ...failures]
          : current.failures.filter((item) => item.file !== failure.file);
      return { ...current, imported: current.imported + imported, failures: stillFailing };
    });
  };

  const scan = async () => {
    if (!row.trim() || importing) return;
    setImporting(true);
    setError("");
    const message = await importRow(row, detail);
    setImporting(false);
    if (message) setError(message);
    else setRow("");
  };

  return (
    <div className="create-landing">
      <div className="landing-grid">
        <Card>
          <div className="landing-icon">
            <FilePlus2 />
          </div>
          <Badge tone="blue">{hasDemo ? "FICTIONAL DEMO AVAILABLE" : "NEW CANDIDATE"}</Badge>
          <h2>Start a candidate CV</h2>
          <p>
            {hasDemo
              ? "Begin with a clean form, or open the fictional SOKHA CHAN demo to explore the complete workflow. Demo details are not real candidate information."
              : "Begin with a clean form. Only your own account can see the CV you create here."}
          </p>
          <div>
            <Button icon={<Plus size={18} />} onClick={startNew}>
              Start blank CV
            </Button>
            {hasDemo && (
              <Button variant="secondary" icon={<Sparkles size={18} />} onClick={loadDemo}>
                Open demo candidate
              </Button>
            )}
          </div>
        </Card>

        <Card className="import-card">
          <div className="landing-icon">
            <Sparkles />
          </div>
          <Badge tone="success">IMPORT FROM SHEET</Badge>
          <h2>Paste a spreadsheet row</h2>
          <p>
            Copy the header row and one person's row from the HRCC sheet. The AI fills every field —
            jobs, schools, courses, languages, references — and you edit anything before exporting.
          </p>
          <textarea
            className="input textarea import-paste"
            rows={6}
            value={row}
            disabled={!serverMode || importing}
            onChange={(event) => setRow(event.target.value)}
            placeholder={"១- ឈ្មោះពេញ …\nSeng Hour\tMale\t08.07.1987\t0883364466\t…"}
          />
          <div className="detail-level">
            <b>How much should AI write?</b>
            <div className="segmented">
              {(["low", "medium", "high"] as const).map((level) => (
                <button
                  type="button"
                  key={level}
                  className={detail === level ? "active" : ""}
                  onClick={() => setDetail(level)}
                  title={
                    level === "low"
                      ? "Only what the sheet says"
                      : level === "medium"
                        ? "AI adds a short About me and a skills note"
                        : "AI writes a fuller About me and a skills note"
                  }
                >
                  {level === "low" ? "Low" : level === "medium" ? "Medium" : "High"}
                </button>
              ))}
            </div>
            <small>
              {detail === "low"
                ? "Default. Translate and clean only — no new sentences."
                : detail === "medium"
                  ? "Adds a two-sentence About me and one skills note after import."
                  : "Adds a fuller About me and a two-sentence skills note after import."}
            </small>
          </div>
          <div>
            <Button
              icon={<Sparkles size={18} />}
              loading={importing}
              disabled={!serverMode || !row.trim()}
              onClick={scan}
              title={
                serverMode
                  ? "Read this row and create a draft CV"
                  : "Importing needs the server and a connected AI provider"
              }
            >
              Scan with AI
            </Button>
          </div>
          {!serverMode && (
            <small className="import-hint">
              Importing needs the server and a connected AI provider. Switch to server storage in
              Settings to use it.
            </small>
          )}
          {error && (
            <small className="export-download-note is-error" role="alert">
              {error}
            </small>
          )}
        </Card>

        <Card className="import-card document-import-card">
          <div className="landing-icon">
            <FileUp />
          </div>
          <Badge tone="blue">IMPORT EXISTING CV</Badge>
          <h2>Upload a CV to edit</h2>
          <p>
            AI scans the document, then shows the original upload first. Choose Edit when you want
            to open the extracted details in the CV editor.
          </p>
          <label className="document-import-picker">
            <span>
              {documentFiles.length
                ? `${documentFiles.length} CV${documentFiles.length === 1 ? "" : "s"} chosen`
                : "Choose PDF, DOCX, or PPTX CVs — you can pick several"}
            </span>
            <input
              type="file"
              multiple
              accept=".pdf,.docx,.pptx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation"
              disabled={!serverMode || documentBusy}
              onClick={(event) => {
                event.currentTarget.value = "";
              }}
              onChange={(event) => chooseDocuments(event.currentTarget.files)}
            />
          </label>
          {documentFiles.length > 0 && (
            <small className="import-hint">
              {(documentFiles.reduce((total, file) => total + file.size, 0) / 1024 / 1024).toFixed(
                2,
              )}{" "}
              MB · any size up to {MAX_CV_IMPORT_MB} MB per file ·{" "}
              {documentFiles
                .slice(0, 3)
                .map((file) => file.name)
                .join(", ")}
              {documentFiles.length > 3 ? ` and ${documentFiles.length - 3} more` : ""}
            </small>
          )}
          <div className="detail-level document-detail-level">
            <b>About me for the website CV</b>
            <div className="segmented">
              {(["low", "medium", "high"] as const).map((level) => (
                <button
                  type="button"
                  key={level}
                  className={documentDetail === level ? "active" : ""}
                  disabled={documentBusy}
                  onClick={() => setDocumentDetail(level)}
                  title={
                    level === "low"
                      ? "Do not generate an About me paragraph"
                      : level === "medium"
                        ? "Draft a short About me using extracted facts"
                        : "Draft a fuller About me using extracted facts"
                  }
                >
                  {level === "low" ? "Off" : level === "medium" ? "Short" : "Detailed"}
                </button>
              ))}
            </div>
            <small>
              {documentDetail === "low"
                ? "No profile text is generated."
                : "AI writes from extracted CV facts only. It remains unapproved until the volunteer reviews it."}
            </small>
          </div>
          <label className="document-import-consent">
            <input
              type="checkbox"
              checked={documentConsent}
              disabled={documentBusy}
              onChange={(event) => setDocumentConsent(event.currentTarget.checked)}
            />
            <span>
              I have permission to upload and process this CV. Its text will be sent to the
              configured AI provider, including the optional About me draft if selected. The
              extracted draft and original file will be saved privately in my account.
            </span>
          </label>
          <Button
            icon={<FileUp size={18} />}
            loading={documentBusy}
            disabled={!serverMode || !documentFiles.length || !documentConsent || documentBusy}
            onClick={() => void uploadDocument()}
          >
            {documentBusy
              ? `Importing ${Math.min(documentProgress.done + 1, Math.max(documentProgress.total, 1))} of ${Math.max(documentProgress.total, 1)}…`
              : documentFiles.length > 1
                ? `Upload ${documentFiles.length} CVs, scan, and preview`
                : "Upload, scan, and preview"}
          </Button>
          {!serverMode && (
            <small className="import-hint">
              File import requires server storage and the configured AI provider.
            </small>
          )}
          {documentError && (
            <small className="export-download-note is-error" role="alert">
              {documentError}
            </small>
          )}
          {documentOutcome && (
            <div className="import-outcome" role="status">
              <b>
                {documentOutcome.imported} of {documentOutcome.total} imported
              </b>
              {documentOutcome.failures.length > 0 && (
                <ul>
                  {documentOutcome.failures.map((failure, index) => (
                    // Index-keyed: two selected files can share a name and size
                    // and are still different documents.
                    <li key={`${index}-${failure.token}`}>
                      <span>
                        <b>{failure.name}</b>
                        <small>{failure.message}</small>
                      </span>
                      <Button
                        variant="secondary"
                        disabled={documentBusy}
                        onClick={() => void retryFailedDocument(failure)}
                      >
                        Retry
                      </Button>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          )}
        </Card>
      </div>
    </div>
  );
}

function MyCVs({
  records: allRecords,
  serverMode,
  loading,
  dataIsLocal,
  archived: allArchived,
  onRestore,
  startNew,
  openRecord,
  duplicate,
  deleteRecord,
  exportRecord,
  onBulkArchive,
  onBulkRestore,
  onBulkDelete,
  ownerScope,
  onOwnerScope,
}: {
  records: Candidate[];
  serverMode: boolean;
  /** Backend records are still loading: show card placeholders. */
  loading: boolean;
  dataIsLocal: boolean;
  archived: Candidate[];
  onRestore: (record: Candidate) => void;
  startNew: () => void;
  openRecord: (r: Candidate) => void;
  duplicate: (r: Candidate) => void;
  deleteRecord: (id: string) => void;
  exportRecord: (r: Candidate) => void;
  onBulkArchive: (ids: string[]) => void;
  onBulkRestore: (ids: string[]) => void;
  onBulkDelete: (ids: string[]) => void;
  ownerScope: string;
  onOwnerScope: (value: string) => void;
}) {
  // The owner dropdown scopes both the active library and the archive, so the
  // two lists never disagree about whose CVs are on screen.
  const records = useMemo(
    () => allRecords.filter((record) => matchesOwnerScope(record, ownerScope)),
    [allRecords, ownerScope],
  );
  const archived = useMemo(
    () => allArchived.filter((record) => matchesOwnerScope(record, ownerScope)),
    [allArchived, ownerScope],
  );
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("All");
  const [view, setView] = useState<"grid" | "table">("grid");
  const [sort, setSort] = useState("recent");
  const [selecting, setSelecting] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const [archivedSelecting, setArchivedSelecting] = useState(false);
  const [archivedSelected, setArchivedSelected] = useState<string[]>([]);
  const filtered = useMemo(
    () =>
      records
        .filter(
          (r) =>
            matchesCandidateQuery(r, query) &&
            (status === "All" ||
              (status === "Candidate records" && !r.isDemo) ||
              (status === "Demo records" && r.isDemo) ||
              r.status === status),
        )
        .sort((a, b) =>
          sort === "recent"
            ? +new Date(b.updatedAt) - +new Date(a.updatedAt)
            : (a.nameEn || a.nameKm).localeCompare(b.nameEn || b.nameKm),
        ),
    [records, query, status, sort],
  );

  // Acting on rows the volunteer can no longer see would be a nasty surprise.
  useEffect(() => {
    setSelected([]);
  }, [query, status]);
  // After an archive/restore the moved ids are gone from their list; drop them
  // from the selection so the count never promises rows that no longer exist.
  useEffect(() => {
    setSelected((current) => current.filter((id) => records.some((record) => record.id === id)));
  }, [records]);
  useEffect(() => {
    setArchivedSelected((current) =>
      current.filter((id) => archived.some((record) => record.id === id)),
    );
  }, [archived]);
  // Nothing left to select: leave selection mode instead of showing "0 selected".
  useEffect(() => {
    if (selecting && records.length === 0) {
      setSelecting(false);
      setSelected([]);
    }
  }, [records.length, selecting]);
  useEffect(() => {
    if (archivedSelecting && archived.length === 0) {
      setArchivedSelecting(false);
      setArchivedSelected([]);
    }
  }, [archived.length, archivedSelecting]);

  const toggleId = (ids: string[], id: string) =>
    ids.includes(id) ? ids.filter((item) => item !== id) : [...ids, id];
  const toggleAll = (visible: string[], current: string[]) =>
    visible.every((id) => current.includes(id)) ? [] : [...visible];
  const visibleIds = filtered
    .filter((record) => !serverMode || record.canEdit === true)
    .map((record) => record.id);
  const archivedIds = archived
    .filter((record) => !serverMode || record.canEdit === true)
    .map((record) => record.id);
  const allVisible = visibleIds.length > 0 && visibleIds.every((id) => selected.includes(id));
  const allArchivedSelected =
    archivedIds.length > 0 && archivedIds.every((id) => archivedSelected.includes(id));
  const hasFilters = Boolean(query) || status !== "All" || ownerScope !== ALL_OWNERS;

  return (
    <div className="content-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">
            {serverMode
              ? LOCAL_API
                ? "LOCAL SERVER LIBRARY"
                : "ACCOUNT LIBRARY"
              : "BROWSER-LOCAL LIBRARY"}
          </span>
          <h2>
            CV របស់ខ្ញុំ <span>/ CV Library</span>
          </h2>
          <p>
            {serverMode
              ? dataIsLocal
                ? "Drafts are stored in the local SQLite database on this computer. Nothing is synchronized to the internet."
                : "Drafts are stored in the backend's hosted database, not in this browser. Volunteers can view every CV, but only edit their own."
              : "Drafts are stored only in this browser and are not synchronized. Clearing browser data may remove them."}
          </p>
        </div>
        <Button icon={<Plus size={18} />} onClick={startNew}>
          Create New CV
        </Button>
      </div>
      <div className="privacy-strip">
        <ShieldCheck />
        <span>
          {serverMode ? (
            <>
              <b>Read-only sharing</b> Volunteers can view every candidate CV but can change only
              their own. Administrators can manage every record.
            </>
          ) : (
            <>
              <b>Local storage only</b> This prototype does not use secure cloud storage or user
              accounts.
            </>
          )}
        </span>
      </div>
      <Card className="library-toolbar">
        <div className="search-field">
          <Search />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search by name, position, or owner email..."
          />
        </div>
        <OwnerFilter
          records={[...allRecords, ...allArchived]}
          value={ownerScope}
          onChange={onOwnerScope}
        />
        <Select value={status} onChange={(e) => setStatus(e.target.value)}>
          <option>All</option>
          <option>Candidate records</option>
          <option>Demo records</option>
          <option>Draft</option>
          <option>Completed</option>
        </Select>
        <Select value={sort} onChange={(e) => setSort(e.target.value)}>
          <option value="recent">Most recently updated</option>
          <option value="name">Candidate name</option>
        </Select>
        <div className="view-toggle">
          <button
            className={view === "grid" ? "active" : ""}
            aria-label="Card view"
            aria-pressed={view === "grid"}
            onClick={() => setView("grid")}
          >
            <Grid2X2 />
          </button>
          <button
            className={view === "table" ? "active" : ""}
            aria-label="Table view"
            aria-pressed={view === "table"}
            onClick={() => setView("table")}
          >
            <LayoutList />
          </button>
        </div>
      </Card>
      {(records.length > 0 || selecting) && (
        <div className={`selection-bar ${selecting ? "is-active" : ""}`}>
          <Button
            variant={selecting ? "secondary" : "ghost"}
            icon={<ListChecks size={16} />}
            onClick={() => {
              setSelecting(!selecting);
              setSelected([]);
            }}
          >
            {selecting ? "Done selecting" : "Select CVs"}
          </Button>
          {selecting && (
            <>
              <label className="select-all">
                <input
                  type="checkbox"
                  checked={allVisible}
                  onChange={() => setSelected(toggleAll(visibleIds, selected))}
                />
                <span>
                  {allVisible ? "Clear all" : "Select all"} ({visibleIds.length})
                </span>
              </label>
              <span className="selection-count">
                <b>{selected.length}</b> selected
              </span>
              <div className="selection-actions">
                <Button
                  variant="danger"
                  icon={<Trash2 size={16} />}
                  disabled={selected.length === 0}
                  onClick={() => (serverMode ? onBulkArchive(selected) : onBulkDelete(selected))}
                >
                  {serverMode ? "Remove to Archive" : "Remove"}
                </Button>
                <Button
                  variant="ghost"
                  disabled={selected.length === 0}
                  onClick={() => setSelected([])}
                >
                  Clear
                </Button>
              </div>
            </>
          )}
        </div>
      )}
      {loading ? (
        <div className="skeleton-cv-grid" role="status" aria-label="Loading CV library">
          {Array.from({ length: 6 }).map((_, index) => (
            <div className="card skeleton-cv-card" key={`cv-skeleton-${index}`}>
              <div className="skeleton-person">
                <Skeleton width={52} height={52} radius={12} />
                <div className="skeleton-stat-lines">
                  <Skeleton width="65%" height={13} />
                  <Skeleton width="40%" height={9} />
                </div>
              </div>
              <Skeleton height={10} />
              <Skeleton width="80%" height={10} />
              <div className="skeleton-person">
                <Skeleton width={72} height={24} radius={999} />
                <Skeleton width={72} height={24} radius={999} />
              </div>
              <div className="skeleton-person">
                <Skeleton width={92} height={32} radius={9} />
                <Skeleton width={92} height={32} radius={9} />
              </div>
            </div>
          ))}
        </div>
      ) : filtered.length === 0 ? (
        <Card>
          <EmptyState
            icon={<Search />}
            title={
              hasFilters
                ? "No CVs found"
                : records.length === 0 && archived.length > 0
                  ? "No active CVs"
                  : "No CVs yet"
            }
            text={
              hasFilters
                ? "No CV matches this owner, name, or status filter. Clear the filters to see the whole library."
                : records.length === 0 && archived.length > 0
                  ? `${archived.length} archived ${archived.length === 1 ? "CV is" : "CVs are"} listed below and can be restored at any time.`
                  : "Create a candidate CV to start building a volunteer record."
            }
            action={
              hasFilters ? (
                <Button
                  variant="secondary"
                  onClick={() => {
                    setQuery("");
                    setStatus("All");
                    onOwnerScope(ALL_OWNERS);
                  }}
                >
                  Clear filters
                </Button>
              ) : (
                <Button icon={<Plus size={17} />} onClick={startNew}>
                  Create New CV
                </Button>
              )
            }
          />
        </Card>
      ) : view === "table" ? (
        <Card>
          <RecentTable
            records={filtered}
            serverMode={serverMode}
            openRecord={openRecord}
            duplicate={duplicate}
            deleteRecord={deleteRecord}
            selecting={selecting}
            selected={selected}
            onSelect={(id) => setSelected(toggleId(selected, id))}
            onSelectAll={() => setSelected(toggleAll(visibleIds, selected))}
            allSelected={allVisible}
          />
        </Card>
      ) : (
        <div className="cv-card-grid">
          {filtered.map((record) => (
            <CandidateCard
              key={record.id}
              record={record}
              archiveMode={serverMode}
              selecting={selecting && (!serverMode || record.canEdit === true)}
              selected={selected.includes(record.id)}
              onSelect={() => setSelected(toggleId(selected, record.id))}
              open={() => openRecord(record)}
              duplicate={() => duplicate(record)}
              remove={() => deleteRecord(record.id)}
              exportRecord={() => exportRecord(record)}
            />
          ))}
        </div>
      )}
      {serverMode && archived.length > 0 && (
        <Card className="archive-card">
          <div className="card-title-row">
            <div>
              <h2>
                ប័ណ្ណសារ <span>/ Archived CVs</span>
              </h2>
              <p>
                Archived CVs are hidden from the library but kept in the local database. Restore one
                to work on it again.
              </p>
            </div>
            <Badge tone="neutral">{archived.length} archived</Badge>
          </div>
          <div
            className={`selection-bar archive-selection ${archivedSelecting ? "is-active" : ""}`}
          >
            <Button
              variant={archivedSelecting ? "secondary" : "ghost"}
              icon={<ListChecks size={16} />}
              onClick={() => {
                setArchivedSelecting(!archivedSelecting);
                setArchivedSelected([]);
              }}
            >
              {archivedSelecting ? "Done selecting" : "Select archived"}
            </Button>
            {archivedSelecting && (
              <>
                <label className="select-all">
                  <input
                    type="checkbox"
                    checked={allArchivedSelected}
                    onChange={() => setArchivedSelected(toggleAll(archivedIds, archivedSelected))}
                  />
                  <span>
                    {allArchivedSelected ? "Clear all" : "Select all"} ({archivedIds.length})
                  </span>
                </label>
                <span className="selection-count">
                  <b>{archivedSelected.length}</b> selected
                </span>
                <div className="selection-actions">
                  <Button
                    variant="secondary"
                    icon={<RotateCcw size={16} />}
                    disabled={archivedSelected.length === 0}
                    onClick={() => onBulkRestore(archivedSelected)}
                  >
                    Restore
                  </Button>
                  <Button
                    variant="danger"
                    icon={<Trash2 size={16} />}
                    disabled={archivedSelected.length === 0}
                    onClick={() => onBulkDelete(archivedSelected)}
                  >
                    Delete permanently
                  </Button>
                </div>
              </>
            )}
          </div>
          <div className="archive-list">
            {archived.map((record) => (
              <div
                className={`archive-row ${
                  archivedSelected.includes(record.id) ? "is-selected" : ""
                }`}
                key={record.id}
                onClick={() =>
                  archivedSelecting &&
                  record.canEdit === true &&
                  setArchivedSelected(toggleId(archivedSelected, record.id))
                }
              >
                {archivedSelecting && record.canEdit === true && (
                  <input
                    type="checkbox"
                    className="card-select"
                    checked={archivedSelected.includes(record.id)}
                    aria-label={`Select archived ${
                      record.nameEn || record.nameKm || "unnamed candidate"
                    }`}
                    onClick={(event) => event.stopPropagation()}
                    onChange={() => setArchivedSelected(toggleId(archivedSelected, record.id))}
                  />
                )}
                <div className="archive-identity">
                  <b>{record.nameEn || record.nameKm || "Unnamed candidate"}</b>
                  <small>
                    {record.isDemo && "DEMO · fictional data"}
                    {record.isDemo && " · "}
                    Archived {formatSavedAt(record.archivedAt ?? record.updatedAt)}
                  </small>
                </div>
                <div className="archive-actions" onClick={(event) => event.stopPropagation()}>
                  <Badge tone={record.status === "Completed" ? "success" : "warning"}>
                    {record.status}
                  </Badge>
                  {record.canEdit === true && (
                    <Button
                      variant="secondary"
                      icon={<RotateCcw size={15} />}
                      onClick={() => onRestore(record)}
                      aria-label={`Restore ${record.nameEn || record.nameKm || "this CV"}`}
                    >
                      Restore
                    </Button>
                  )}
                </div>
              </div>
            ))}
          </div>
        </Card>
      )}
    </div>
  );
}

function CandidateCard({
  record,
  archiveMode,
  selecting = false,
  selected = false,
  onSelect,
  open,
  duplicate,
  remove,
  exportRecord,
}: {
  record: Candidate;
  archiveMode: boolean;
  selecting?: boolean;
  selected?: boolean;
  onSelect?: () => void;
  open: () => void;
  duplicate: () => void;
  remove: () => void;
  exportRecord: () => void;
}) {
  return (
    <Card
      className={`candidate-card ${selecting ? "is-selecting" : ""} ${
        selected ? "is-selected" : ""
      }`}
      onClick={selecting ? onSelect : undefined}
    >
      <div className="candidate-card-head">
        <div className="candidate-photo">
          {record.photo ? (
            <img
              src={record.photo}
              style={{
                objectPosition: `${record.photoPositionX ?? 50}% ${record.photoPosition}%`,
                transform: `scale(${record.photoZoom ?? 1})`,
              }}
            />
          ) : (
            <PhotoPlaceholder name={record.nameEn} />
          )}
        </div>
        <div className="record-badges">
          {selecting && (
            <input
              type="checkbox"
              className="card-select"
              checked={selected}
              aria-label={`Select ${record.nameEn || record.nameKm || "unnamed candidate"}`}
              onClick={(event) => event.stopPropagation()}
              onChange={() => onSelect?.()}
            />
          )}
          {record.isDemo && <Badge tone="blue">DEMO</Badge>}
          <Badge tone={record.status === "Completed" ? "success" : "warning"}>
            {record.status}
          </Badge>
        </div>
      </div>
      <div className="candidate-card-body">
        <h3>{record.nameEn || record.nameKm || "Unnamed candidate"}</h3>
        <p>
          <BriefcaseBusiness size={16} />
          {record.positionEn || record.positionKm || "Position not entered"}
        </p>
        <small title={`Saved ${formatSavedAt(record.updatedAt)}`}>
          Saved {formatSavedAt(record.updatedAt)}
        </small>
        {record.ownerEmail && <small className="owner-line">Owner · {record.ownerEmail}</small>}
      </div>
      <div className="candidate-card-actions" onClick={(event) => event.stopPropagation()}>
        <Button
          onClick={open}
          icon={archiveMode && record.canEdit !== true ? undefined : <Pencil size={15} />}
        >
          {archiveMode && record.canEdit !== true
            ? "View"
            : record.status === "Draft"
              ? "Continue"
              : "Open"}
        </Button>
        {(!archiveMode || record.canEdit === true) && (
          <button className="icon-btn" title="Export" onClick={exportRecord}>
            <ArrowDownToLine />
          </button>
        )}
        {(!archiveMode || record.canEdit === true) && (
          <>
            <button className="icon-btn" title="Duplicate" onClick={duplicate}>
              <Copy />
            </button>
            <button
              className="icon-btn danger"
              title={archiveMode ? "Archive (recoverable)" : "Delete"}
              onClick={remove}
            >
              <Trash2 />
            </button>
          </>
        )}
      </div>
    </Card>
  );
}

function Templates({
  selected,
  onSelect,
  candidate,
  startNew,
}: {
  selected: TemplateId;
  onSelect: (id: TemplateId) => void;
  candidate: Candidate;
  startNew: () => void;
}) {
  return (
    <div className="content-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">A4 PROFESSIONAL LAYOUTS</span>
          <h2>
            ជ្រើសរើសគំរូ CV <span>/ CV Templates</span>
          </h2>
          <p>
            Every template preserves candidate content. Longer CVs can continue onto a second page.
          </p>
        </div>
        <Button icon={<Plus size={18} />} onClick={startNew}>
          Create with default
        </Button>
      </div>
      <div className="demo-preview-banner">
        <Badge tone="blue">DEMO</Badge>
        <span>
          Template previews use fictional SOKHA CHAN data only. Saved candidate records are never
          shown here.
        </span>
      </div>
      <div className="template-gallery">
        {TEMPLATES.map((template) => (
          <Card
            className={`template-card ${selected === template.id ? "selected" : ""}`}
            key={template.id}
          >
            <div className="template-preview-frame">
              <CVPreview
                candidate={{ ...candidate, template: template.id }}
                template={template.id}
                fitWidth
              />
            </div>
            <div className="template-info">
              <div>
                <Badge tone="blue">{template.tag}</Badge>
                <h3>{template.name}</h3>
                <p>{template.description}</p>
              </div>
              <Button
                variant={selected === template.id ? "success" : "secondary"}
                icon={selected === template.id ? <Check size={16} /> : undefined}
                onClick={() => onSelect(template.id)}
              >
                {selected === template.id ? "Selected" : "Select template"}
              </Button>
            </div>
          </Card>
        ))}
      </div>
    </div>
  );
}

function SettingsPage({
  settings,
  updateSettings,
  serverMode,
  serverStatus,
  serverError,
  dataIsLocal,
  onSwitchStorage,
  storageLocked,
  demoCount,
  clearDemoData,
}: {
  settings: Settings;
  updateSettings: (u: Partial<Settings>) => void;
  serverMode: boolean;
  serverStatus: "idle" | "loading" | "ready" | "error";
  serverError: string;
  dataIsLocal: boolean;
  onSwitchStorage: (mode: Settings["storageMode"]) => void;
  /** True when VITE_STORAGE_MODE fixes the mode for this deployment. */
  storageLocked: boolean;
  demoCount: number;
  clearDemoData: () => void;
}) {
  const [confirmClear, setConfirmClear] = useState(false);
  // Canva keys are deployment secrets; the browser can only ever see a masked
  // client ID and the redirect URI, which is exactly what a mismatch needs.
  const [canva, setCanva] = useState<{
    loading: boolean;
    ok: boolean | null;
    message: string;
    clientId: string;
    redirectUri: string;
    copied: boolean;
    /** One connected account for everyone: the only mode a draft app allows. */
    shared: boolean;
    /** A token exists, so an export can actually start. */
    connected: boolean;
    /** Pre-flight notes about the two values, and Canva's own words, when it answered. */
    warnings: string[];
    canvaCode: string;
    canvaMessage: string;
  }>({
    loading: false,
    ok: null,
    message: "",
    clientId: "",
    redirectUri: "",
    copied: false,
    shared: false,
    connected: false,
    warnings: [],
    canvaCode: "",
    canvaMessage: "",
  });
  useEffect(() => {
    if (!serverMode) return;
    let cancelled = false;
    api
      .canvaStatus()
      .then((status) => {
        if (cancelled) return;
        setCanva((current) => ({
          ...current,
          clientId: status.client_id,
          redirectUri: status.redirect_uri,
          shared: Boolean(status.shared),
          connected: Boolean(status.connected),
          message: status.configured ? current.message : status.message,
        }));
      })
      .catch(() => {
        /* card stays inert when the API is unreachable */
      });
    return () => {
      cancelled = true;
    };
  }, [serverMode]);
  // The Canva tab hands control back by the browser, not by a callback, so the
  // card re-reads the status whenever this window regains focus.
  useEffect(() => {
    if (!serverMode) return;
    const refresh = () => {
      api
        .canvaStatus()
        .then((status) => {
          setCanva((current) => ({
            ...current,
            connected: Boolean(status.connected),
            clientId: status.client_id || current.clientId,
            redirectUri: status.redirect_uri || current.redirectUri,
            shared: Boolean(status.shared),
          }));
        })
        .catch(() => {
          /* an unreachable API leaves the last known state in place */
        });
    };
    window.addEventListener("focus", refresh);
    return () => window.removeEventListener("focus", refresh);
  }, [serverMode]);
  const connectCanva = async () => {
    // Reserved inside the click, or the browser blocks the tab the same way it
    // did for the export flow.
    const tab = window.open("about:blank", "_blank");
    if (tab) {
      tab.opener = null;
      try {
        tab.document.title = "Connecting Canva…";
        if (tab.document.body) tab.document.body.textContent = "Connecting Canva…";
      } catch {
        /* the tab is same-origin; never fail the connection over a title */
      }
    }
    setCanva((current) => ({ ...current, loading: true, ok: null, message: "Opening Canva…" }));
    try {
      const { url } = await api.canvaConnectUrl();
      if (tab && !tab.closed) {
        tab.location.replace(url);
        setCanva((current) => ({
          ...current,
          loading: false,
          message:
            "Finish the Canva sign-in in the new tab, then come back — this card updates by itself.",
        }));
        return;
      }
      setCanva((current) => ({
        ...current,
        loading: false,
        ok: false,
        message: `Your browser blocked the Canva tab. Open this link instead: ${url}`,
      }));
    } catch (error) {
      if (tab && !tab.closed) tab.close();
      setCanva((current) => ({
        ...current,
        loading: false,
        ok: false,
        message:
          error instanceof Error && error.message
            ? error.message
            : "The Canva sign-in could not start.",
      }));
    }
  };
  const testCanva = async () => {
    setCanva((current) => ({ ...current, loading: true, ok: null, message: "Contacting Canva…" }));
    try {
      const result = await api.canvaCheck();
      setCanva((current) => ({
        ...current,
        loading: false,
        ok: result.ok,
        message: result.message,
        clientId: result.client_id || current.clientId,
        redirectUri: result.redirect_uri || current.redirectUri,
        warnings: result.warnings ?? [],
        canvaCode: result.canva_code ?? "",
        canvaMessage: result.canva_message ?? "",
      }));
    } catch (error) {
      setCanva((current) => ({
        ...current,
        loading: false,
        ok: false,
        message:
          error instanceof Error && error.message
            ? error.message
            : "The Canva connection test could not run.",
      }));
    }
  };
  const copyRedirect = async () => {
    try {
      await navigator.clipboard.writeText(canva.redirectUri);
      setCanva((current) => ({ ...current, copied: true }));
    } catch {
      setCanva((current) => ({ ...current, copied: false }));
    }
  };
  const serverLabel = {
    idle: "Not connected",
    loading: "Connecting…",
    ready: dataIsLocal ? "Connected · SQLite ready" : "Connected · hosted Postgres",
    error: serverError || "Connection failed",
  }[serverStatus];
  return (
    <div className="settings-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">WORKSPACE PREFERENCES</span>
          <h2>
            ការកំណត់ <span>/ Settings</span>
          </h2>
          <p>Set defaults for this browser and volunteer workstation.</p>
        </div>
      </div>
      <div className="settings-grid">
        <Card>
          <div className="settings-section-title">
            <LanguagesIcon />
            <div>
              <h3>Interface and workflow</h3>
              <p>Choose display language and CV defaults.</p>
            </div>
          </div>
          <div className="settings-fields">
            <Field label="Interface language">
              <Select
                value={settings.language}
                onChange={(e) => updateSettings({ language: e.target.value as Language })}
              >
                <option value="km">ខ្មែរ — Khmer</option>
                <option value="en">English</option>
              </Select>
            </Field>
            <Field label="Default CV template">
              <Select
                value={settings.template}
                onChange={(e) => updateSettings({ template: e.target.value as TemplateId })}
              >
                {TEMPLATES.map((template) => (
                  <option value={template.id} key={template.id}>
                    {template.name}
                  </option>
                ))}
              </Select>
            </Field>
            <Field label="Default AI writing mode">
              <Select
                value={settings.aiMode}
                onChange={(e) => updateSettings({ aiMode: e.target.value as Settings["aiMode"] })}
              >
                <option>Translate Only</option>
                <option>Professional</option>
                <option>Detailed</option>
              </Select>
            </Field>
            <label className="switch-row">
              <div>
                <b>Autosave preference</b>
                <span>
                  {serverMode
                    ? "Server mode saves when you press Save draft; step changes are stored as you move."
                    : "Keep local drafts updated while you work."}
                </span>
              </div>
              <input
                type="checkbox"
                checked={serverMode ? true : settings.autosave}
                disabled={serverMode}
                aria-label="Autosave drafts"
                onChange={(e) => updateSettings({ autosave: e.target.checked })}
              />
            </label>
          </div>
        </Card>
        <Card>
          <div className="settings-section-title">
            <UsersRound />
            <div>
              <h3>Default reference</h3>
              <p>
                Added first to every imported CV, followed by the volunteer's own reference from the
                sheet. Change it here without redeploying.
              </p>
            </div>
          </div>
          <div className="form-grid three">
            <Field label="Name">
              <Input
                value={settings.defaultReference.name}
                onChange={(e) =>
                  updateSettings({
                    defaultReference: { ...settings.defaultReference, name: e.target.value },
                  })
                }
              />
            </Field>
            <Field label="Position / organisation">
              <Input
                value={settings.defaultReference.relationship}
                onChange={(e) =>
                  updateSettings({
                    defaultReference: {
                      ...settings.defaultReference,
                      relationship: e.target.value,
                    },
                  })
                }
              />
            </Field>
            <Field label="Phone">
              <Input
                value={settings.defaultReference.phone}
                onChange={(e) =>
                  updateSettings({
                    defaultReference: { ...settings.defaultReference, phone: e.target.value },
                  })
                }
              />
            </Field>
          </div>
        </Card>
        <Card>
          <div className="settings-section-title">
            <Database />
            <div>
              <h3>Data source</h3>
              <p>Choose where candidate CVs are stored on this workstation.</p>
            </div>
          </div>
          <div className="privacy-copy">
            <p>
              <b>
                {serverMode
                  ? dataIsLocal
                    ? "Local server (SQLite)"
                    : "Server database (hosted)"
                  : "This browser (localStorage)"}
              </b>{" "}
              {serverMode
                ? dataIsLocal
                  ? "CVs, private files, and job listings live in backend/data on this computer. Requests stay on 127.0.0.1."
                  : "CVs, files, and listings are stored in the backend's hosted Postgres database, not on this computer. Every request requires a signed-in account."
                : "CVs stay in this browser's storage, exactly as before."}
            </p>
            <p>
              <b>Backend status:</b> {serverLabel}
            </p>
            <p>
              <b>Switching never migrates.</b> Browser records stay in this browser and server
              records stay on the server. Nothing is copied automatically, and neither side is
              cleared.
            </p>
          </div>
          <div className="row-actions">
            {storageLocked ? (
              <p className="privacy-copy">
                <b>Fixed for this deployment.</b> The storage mode is set by the operator and cannot
                be changed here.
              </p>
            ) : (
              <Button
                variant={serverMode ? "secondary" : "primary"}
                onClick={() => onSwitchStorage(serverMode ? "browser" : "server")}
              >
                {serverMode ? "Switch to browser storage" : "Connect to local server"}
              </Button>
            )}
          </div>
        </Card>
        {serverMode && (
          <Card>
            <div className="settings-section-title">
              <Sparkles />
              <div>
                <h3>Canva connection</h3>
                <p>
                  Sends a finished CV to Canva as an editable design. These are the keys the API is
                  actually running with — a mismatch here is what Canva reports as an invalid client
                  ID.
                </p>
              </div>
            </div>
            <div className="canva-check">
              <p>
                <b>Client ID</b> <code>{canva.clientId || "not set"}</code>
              </p>
              {canva.shared && (
                <p className="canva-shared-note">
                  <b>Shared connection.</b> This account serves every volunteer in the deployment,
                  because Canva only lets the app owner authorise an app that is still a draft.
                  Publish the app to let each volunteer connect their own Canva.
                </p>
              )}
              <p>
                <b>Redirect URI</b> <code>{canva.redirectUri || "not set"}</code>
                <button type="button" className="canva-copy" onClick={copyRedirect}>
                  <Copy size={13} /> {canva.copied ? "Copied" : "Copy"}
                </button>
              </p>
            </div>
            <div className="row-actions">
              <Button
                variant="secondary"
                icon={
                  canva.loading ? (
                    <LoaderCircle size={16} className="spin" />
                  ) : (
                    <ArrowRight size={16} />
                  )
                }
                disabled={canva.loading}
                onClick={connectCanva}
              >
                {canva.connected ? "Reconnect Canva" : "Connect Canva"}
              </Button>
              <Button
                variant="secondary"
                icon={
                  canva.loading ? (
                    <LoaderCircle size={16} className="spin" />
                  ) : (
                    <ShieldCheck size={16} />
                  )
                }
                disabled={canva.loading}
                onClick={testCanva}
              >
                {canva.loading ? "Testing…" : "Test Canva connection"}
              </Button>
            </div>
            {canva.message && (
              <small
                className={`canva-status ${canva.ok === true ? "is-ok" : canva.ok === false ? "is-error" : ""}`}
                role="status"
                aria-live="polite"
              >
                {canva.message}
              </small>
            )}
            {canva.warnings.length > 0 && (
              <ul className="canva-warnings">
                {canva.warnings.map((warning) => (
                  <li key={warning}>{warning}</li>
                ))}
              </ul>
            )}
            {canva.canvaCode && (
              <small className="canva-raw">
                Canva answered <code>{canva.canvaCode}</code>
                {canva.canvaMessage ? `: ${canva.canvaMessage}` : ""}
              </small>
            )}
          </Card>
        )}
        <Card>
          <div className="settings-section-title">
            <ShieldCheck />
            <div>
              <h3>Privacy and local data</h3>
              <p>Understand how this deployment handles candidate information.</p>
            </div>
          </div>
          <div className="privacy-copy">
            <p>
              <b>No third-party synchronization.</b>{" "}
              {serverMode
                ? dataIsLocal
                  ? "Candidate drafts are saved in the SQLite file on this computer only."
                  : "Candidate drafts are saved in the backend's hosted Postgres database only."
                : "Candidate drafts are saved to localStorage in this browser only."}
            </p>
            <p>
              {serverMode ? (
                <>
                  <b>Account-based access.</b> Sign-in is required. Volunteers can view every CV but
                  can edit only their own; administrators can manage every record and account.
                </>
              ) : (
                <>
                  <b>One library per browser.</b> There is no sign-in in browser mode, so anyone
                  using this computer profile can open the CVs saved here.
                </>
              )}
            </p>
            <p>
              <b>AI translation, one field at a time.</b> Only the Khmer text of the field being
              translated is sent to the configured AI provider — never the photo, never the whole
              record. Nothing is translated unless a volunteer asks for it.
            </p>
          </div>
          {serverMode ? (
            <div className="danger-zone">
              <div>
                <b>Browser demo data is untouched</b>
                <span>
                  Server mode never reads or clears browser records. Switch to browser storage to
                  manage them.
                </span>
              </div>
            </div>
          ) : (
            <div className="danger-zone">
              <div>
                <b>Clear local demo data</b>
                <span>
                  Remove {demoCount} demo {demoCount === 1 ? "record" : "records"}. Real candidate
                  records will be preserved.
                </span>
              </div>
              <Button
                variant="danger"
                icon={<Trash2 size={16} />}
                disabled={demoCount === 0}
                onClick={() => setConfirmClear(true)}
              >
                Clear demo data
              </Button>
            </div>
          )}
        </Card>
      </div>
      {confirmClear && (
        <Modal title="Clear local demo data?" onClose={() => setConfirmClear(false)}>
          <div className="dialog-body">
            <div className="warning-illustration">
              <CircleAlert />
            </div>
            <p>
              This removes {demoCount} fictional demo {demoCount === 1 ? "record" : "records"} from
              this browser. Existing candidate records will not be modified or deleted. This action
              cannot be undone.
            </p>
          </div>
          <div className="dialog-actions">
            <Button variant="secondary" onClick={() => setConfirmClear(false)}>
              Cancel
            </Button>
            <Button
              variant="danger"
              onClick={() => {
                clearDemoData();
                setConfirmClear(false);
              }}
            >
              Clear demo records
            </Button>
          </div>
        </Modal>
      )}
    </div>
  );
}

function ExportDialog({
  candidate,
  onClose,
  serverMode,
  onGoToIssue,
}: {
  candidate: Candidate;
  onClose: () => void;
  serverMode: boolean;
  onGoToIssue: (step: number) => void;
}) {
  const [includePhoto, setIncludePhoto] = useState(true);
  const [includeReferences, setIncludeReferences] = useState(true);
  const [includeCertificates, setIncludeCertificates] = useState(
    candidate.certificates.some((item) =>
      Boolean(
        item.fileId || item.preview || item.fileName || item.name || item.date || item.organization,
      ),
    ),
  );
  const [preview, setPreview] = useState(false);
  const [pdfState, setPdfState] = useState<{
    loading: boolean;
    note: string;
    error: string;
  }>({ loading: false, note: "", error: "" });
  const [certMediaLoading, setCertMediaLoading] = useState(false);
  const [pptxLoading, setPptxLoading] = useState(false);
  const [canvaState, setCanvaState] = useState<{
    loading: boolean;
    note: string;
    error: string;
    link: { href: string; label: string } | null;
  }>({ loading: false, note: "", error: "", link: null });
  const previewRef = useRef<HTMLDivElement>(null);
  // Synchronous busy flag: React state is not applied yet inside the same tick,
  // so a real double-click could otherwise start two renders on one stage.
  const pdfBusy = useRef(false);
  // Closing cancels: the capture is abandoned instead of holding the dialog shut.
  const pdfCancelled = useRef(false);
  // The print stylesheet hides every body child except this dialog, which is
  // right for "print the CV" and wrong for Ctrl+P anywhere else (it printed a
  // blank sheet). The body class scopes that rule to the dialog being open.
  useEffect(() => {
    document.body.classList.add("cv-print-ready");
    return () => document.body.classList.remove("cv-print-ready");
  }, []);
  const reviewIssues = getCompletionIssues(candidate);
  const candidateNameReady = Boolean(candidate.nameEn.trim() || candidate.nameKm.trim());
  const contactReady = Boolean(candidate.phone.trim() || candidate.email.trim());
  const exportAvailable = reviewIssues.length === 0 && candidateNameReady && contactReady;

  const downloadPdf = async () => {
    if (pdfBusy.current) return;
    pdfBusy.current = true;
    pdfCancelled.current = false;
    let emptyMessage = "";
    const update = (next: { loading: boolean; note: string; error: string }) => {
      if (!pdfCancelled.current) setPdfState(next);
    };
    // The PDF renderer is ~620 kB and most visits never export, so it is loaded
    // only when a volunteer actually asks for a file.
    update({ loading: true, note: "Preparing the first page…", error: "" });
    try {
      const pdf = await import("./pdf");
      emptyMessage = pdf.PDF_EMPTY_MESSAGE;
      if (pdfCancelled.current) return;
      // On narrow screens the preview panel is collapsed; the snapshot needs a
      // laid-out element with a real width, so reveal it and wait for the frame
      // that makes it measurable (a fixed sleep is not a layout guarantee).
      setPreview(true);
      const stage = await waitForMeasurableStage(previewRef);
      if (pdfCancelled.current) return;
      if (!stage) throw new Error(emptyMessage);
      const pages = await pdf.downloadCvPdf(
        stage,
        pdf.pdfFileName(candidate.nameEn || candidate.nameKm),
        ({ page, total }) =>
          update({
            loading: true,
            note: `Rendering page ${page} of ${total}…`,
            error: "",
          }),
        () => pdfCancelled.current,
      );
      update({
        loading: false,
        note: `${pages === 1 ? "1 page" : `${pages} pages`} ready — check your downloads.`,
        error: "",
      });
    } catch (error) {
      if (pdfCancelled.current) return;
      // Library errors ("Unable to find element in cloned iframe") are not
      // actionable for a volunteer; only our own explanation is passed through.
      const raw = error instanceof Error ? error.message : "";
      update({
        loading: false,
        note: "",
        error: raw && raw === emptyMessage ? raw : PDF_FAILED_MESSAGE,
      });
    } finally {
      pdfBusy.current = false;
    }
  };

  const downloadPptx = async () => {
    if (pptxLoading) return;
    setPptxLoading(true);
    setPdfState({ loading: false, note: "", error: "" });
    try {
      const blob = serverMode ? await api.pptxBlob(candidate.id) : null;
      if (!blob) {
        throw new Error(
          serverMode
            ? "The PowerPoint file could not be created. Nothing was saved."
            : "PowerPoint export needs the server. Switch to server storage in Settings.",
        );
      }
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      const slug = (candidate.nameEn || candidate.nameKm || "KhmerCV")
        .replace(/[^A-Za-z0-9]+/g, "-")
        .replace(/^-+|-+$/g, "");
      link.href = url;
      link.download = `${slug || "KhmerCV"}-CV.pptx`;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setPdfState({
        loading: false,
        note: "PowerPoint downloaded — open it in Canva to edit the design.",
        error: "",
      });
    } catch (error) {
      setPdfState({
        loading: false,
        note: "",
        error: error instanceof Error && error.message ? error.message : PDF_FAILED_MESSAGE,
      });
    } finally {
      setPptxLoading(false);
    }
  };

  const editInCanva = async () => {
    if (canvaState.loading) return;
    // Popup blockers only honour window.open inside the click itself. Waiting
    // for /status, /connect or the import job first is exactly why Windows and
    // Mac browsers closed the tab before Canva appeared, so the tab is reserved
    // synchronously here and navigated once the URL exists.
    const tab = window.open("about:blank", "_blank");
    if (tab) {
      tab.opener = null;
      try {
        tab.document.title = "Opening Canva…";
        if (tab.document.body) tab.document.body.textContent = "Opening Canva…";
      } catch {
        /* about:blank is same-origin; never fail the export over a title */
      }
    }
    setCanvaState({ loading: true, note: "Opening Canva…", error: "", link: null });

    /** Navigate the reserved tab, or leave a real link when the tab was refused. */
    const navigate = (href: string, note: string, label: string) => {
      if (tab && !tab.closed) {
        tab.location.replace(href);
        setCanvaState({ loading: false, note, error: "", link: null });
        return;
      }
      setCanvaState({
        loading: false,
        note: "Your browser blocked the Canva tab. Use the link below — same destination, one click.",
        error: "",
        link: { href, label },
      });
    };
    const stop = (message: string) => {
      if (tab && !tab.closed) tab.close();
      setCanvaState({ loading: false, note: "", error: message, link: null });
    };

    try {
      if (!serverMode) {
        throw new Error("Edit in Canva needs the server. Switch to server storage in Settings.");
      }
      const status = await api.canvaStatus();
      if (!status.configured) {
        throw new Error(status.message || "Canva is not configured on this deployment yet.");
      }
      if (!status.connected) {
        const { url } = await api.canvaConnectUrl();
        navigate(
          url,
          "Finish the Canva sign-in in the new tab, then press Edit in Canva again.",
          "Open the Canva sign-in page",
        );
        return;
      }
      const { edit_url } = await api.canvaImport(candidate.id);
      navigate(
        edit_url,
        "Opened in Canva — edit the design there and download it when you are done.",
        "Open your Canva design",
      );
    } catch (error) {
      stop(error instanceof Error && error.message ? error.message : "Canva export failed.");
    }
  };

  // Closing cancels the capture instead of being refused, so a stalled chunk or
  // font load can never trap the dialog shut.
  const closeDialog = () => {
    pdfCancelled.current = true;
    pdfBusy.current = false;
    onClose();
  };

  return (
    <Modal title="នាំចេញ CV / Export CV" onClose={closeDialog} wide printSolo>
      <div className="export-layout">
        <div className="export-options">
          <div className="export-formats">
            <button className={`active ${exportAvailable ? "" : "locked"}`}>
              <FileText />
              <span>
                <b>PDF Download</b>
                <small>
                  {exportAvailable
                    ? "Downloads an A4 PDF, one page per CV page"
                    : "Resolve final validation issues to enable export"}
                </small>
              </span>
              {exportAvailable ? <Check /> : <CircleAlert />}
            </button>
            <button
              onClick={downloadPptx}
              disabled={!exportAvailable || pptxLoading}
              title={
                serverMode
                  ? "Download an editable .pptx — open it in Canva to edit the design"
                  : "PowerPoint export needs the server"
              }
            >
              <FileText />
              <span>
                <b>Editable PowerPoint</b>
                <small>
                  {pptxLoading
                    ? "Building the .pptx…"
                    : "Opens in Canva, PowerPoint or LibreOffice"}
                </small>
              </span>
              {pptxLoading ? <LoaderCircle className="spin" /> : <ArrowDownToLine />}
            </button>
            <button
              onClick={editInCanva}
              disabled={!exportAvailable || canvaState.loading}
              title={
                serverMode
                  ? "Send this CV to Canva as an editable design"
                  : "Canva export needs the server"
              }
            >
              <Sparkles />
              <span>
                <b>Edit in Canva</b>
                <small>
                  {canvaState.loading
                    ? "Sending to Canva…"
                    : "Imports this CV as an editable Canva design"}
                </small>
              </span>
              {canvaState.loading ? <LoaderCircle className="spin" /> : <ArrowRight />}
            </button>
            {!PPTX_TEMPLATES.has(candidate.template) && (
              <small className="export-template-note">
                PowerPoint and Canva always use the Modern Blue layout. The PDF and print keep{" "}
                {templateName(candidate.template)}.
              </small>
            )}
            <small className="export-template-note">
              If Canva stays on a blank tab, download the Editable PowerPoint and{" "}
              <a
                href="https://www.canva.com/folder/uploads"
                target="_blank"
                rel="noreferrer noopener"
              >
                upload it at canva.com
              </a>{" "}
              — it opens there as an editable design too, on any Canva account.
            </small>
            <button onClick={() => setPreview(!preview)}>
              <Search />
              <span>
                <b>Print preview</b>
                <small>Review the final A4 layout</small>
              </span>
              <ChevronDown />
            </button>
          </div>
          <Field label="Page format">
            <Select value="A4 Portrait" disabled aria-readonly="true">
              <option>A4 Portrait</option>
            </Select>
          </Field>
          <div className="export-checks">
            <label>
              <input
                type="checkbox"
                checked={includePhoto}
                onChange={(e) => setIncludePhoto(e.target.checked)}
              />{" "}
              Include candidate photo
            </label>
            <label>
              <input
                type="checkbox"
                checked={includeReferences}
                onChange={(e) => setIncludeReferences(e.target.checked)}
              />{" "}
              Include references
            </label>
            <label>
              <input
                type="checkbox"
                checked={includeCertificates}
                onChange={(e) => setIncludeCertificates(e.target.checked)}
              />{" "}
              Include certificates and short courses
            </label>
          </div>
          <div className={`validation-list ${exportAvailable ? "" : "has-errors"}`}>
            <h4>Final validation</h4>
            <p className={candidateNameReady ? "validation-ok" : "validation-error"}>
              {candidateNameReady ? <Check /> : <CircleAlert />}{" "}
              {candidateNameReady ? "Candidate name included" : "Candidate name is missing"}
            </p>
            <p className={contactReady ? "validation-ok" : "validation-error"}>
              {contactReady ? <Check /> : <CircleAlert />}{" "}
              {contactReady
                ? "At least one contact method included"
                : "Phone number or email is required"}
            </p>
            {reviewIssues.length === 0 ? (
              <p className="validation-ok">
                <Check /> English content reviewed
              </p>
            ) : (
              <div className="validation-review-errors" role="alert">
                <div>
                  <CircleAlert />
                  <span>
                    <b>English review incomplete</b>
                    <small>Resolve these linked fields before export.</small>
                  </span>
                </div>
                <ul>
                  {reviewIssues.map((issue) => (
                    <li key={`${issue.section}-${issue.field}-${issue.message}`}>
                      <button type="button" onClick={() => onGoToIssue(issue.step)}>
                        <b>{issue.section}</b>
                        <span>
                          {issue.field} — {issue.message}
                        </span>
                        <ArrowRight size={14} />
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            <p>
              <Check /> A4 page layout ready
            </p>
          </div>
          {pdfState.note && (
            <small className="export-download-note" role="status" aria-live="polite">
              {pdfState.note}
            </small>
          )}
          {pdfState.error && (
            <small className="export-download-note is-error" role="alert">
              {pdfState.error}
            </small>
          )}
          {canvaState.note && (
            <small className="export-download-note" role="status">
              {canvaState.note}
            </small>
          )}
          {canvaState.link && (
            <a
              className="export-canva-link"
              href={canvaState.link.href}
              target="_blank"
              rel="noopener noreferrer"
            >
              {canvaState.link.label} <ArrowRight size={14} />
            </a>
          )}
          {canvaState.error && (
            <small className="export-download-note is-error" role="alert">
              {canvaState.error}
            </small>
          )}
          <small className="export-print-hint">
            If you use browser print instead, set <b>Margins: None</b> — any margin shrinks the page
            and splits one CV page into two sheets.
          </small>
          <div className="dialog-actions">
            <Button variant="secondary" onClick={closeDialog}>
              Cancel
            </Button>
            <Button
              variant="secondary"
              icon={<Printer size={17} />}
              disabled={!exportAvailable || pdfState.loading || certMediaLoading}
              title={
                certMediaLoading
                  ? "Certificate images are still loading"
                  : exportAvailable
                    ? "Open the browser print dialog and choose Save as PDF"
                    : "Resolve the final validation issues before export"
              }
              onClick={() => window.print()}
            >
              Open browser print
            </Button>
            <Button
              icon={<ArrowDownToLine size={17} />}
              loading={pdfState.loading}
              disabled={!exportAvailable || certMediaLoading}
              title={
                certMediaLoading
                  ? "Certificate images are still loading"
                  : exportAvailable
                    ? "Download this CV as an A4 PDF"
                    : "Resolve the final validation issues before export"
              }
              onClick={downloadPdf}
            >
              Download PDF
            </Button>
          </div>
        </div>
        <div className={`export-preview ${preview ? "preview-active" : ""}`} ref={previewRef}>
          <CVPreview
            candidate={candidate}
            fitWidth
            includePhoto={includePhoto}
            includeReferences={includeReferences}
            includeTraining={includeCertificates}
            onMediaLoading={setCertMediaLoading}
          />
        </div>
      </div>
    </Modal>
  );
}

function DeleteDialog({
  archive,
  onClose,
  onDelete,
}: {
  archive: boolean;
  onClose: () => void;
  onDelete: () => void;
}) {
  return (
    <Modal title={archive ? "Archive this CV?" : "Delete this CV?"} onClose={onClose}>
      <div className="dialog-body">
        <div className="warning-illustration">
          <Trash2 />
        </div>
        <p>
          {archive
            ? "This moves the CV out of the library but keeps it in the local database. You can restore it any time from Archived CVs in My CVs."
            : "This removes the CV from local browser storage. The action cannot be undone."}
        </p>
        <div className="dialog-actions">
          <Button variant="secondary" onClick={onClose}>
            Cancel
          </Button>
          <Button variant="danger" onClick={onDelete}>
            {archive ? "Archive CV" : "Delete CV"}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function BulkDialog({
  kind,
  count,
  serverMode,
  busy,
  onClose,
  onConfirm,
}: {
  kind: "archive" | "restore" | "delete";
  count: number;
  serverMode: boolean;
  busy: boolean;
  onClose: () => void;
  onConfirm: () => void;
}) {
  const noun = count === 1 ? "CV" : "CVs";
  const copy = {
    archive: {
      title: `Move ${count} ${noun} to Archive?`,
      body: "They leave My CVs but stay in the library's Archived CVs. You can restore them at any time.",
      action: "Move to Archive",
    },
    restore: {
      title: `Restore ${count} ${noun}?`,
      body: "They return to My CVs. Their draft/completed status is unchanged.",
      action: "Restore",
    },
    delete: {
      title: `Permanently delete ${count} ${noun}?`,
      body: serverMode
        ? "This removes them from the database and their stored files. They cannot be recovered."
        : "This removes them from this browser's storage. They cannot be recovered.",
      action: "Delete permanently",
    },
  }[kind];
  return (
    <Modal title={copy.title} onClose={onClose}>
      <div className="dialog-body">
        <div className="warning-illustration">
          {kind === "restore" ? <RotateCcw /> : <Trash2 />}
        </div>
        <p>{copy.body}</p>
        <p className="bulk-dialog-count">
          <b>{count}</b> selected
        </p>
        <div className="dialog-actions">
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button
            variant={kind === "restore" ? "primary" : "danger"}
            loading={busy}
            onClick={onConfirm}
          >
            {copy.action}
          </Button>
        </div>
      </div>
    </Modal>
  );
}

function LanguagesIcon() {
  return <UsersRound />;
}
function templateName(id: TemplateId) {
  // A fallback keeps the UI readable if an id is ever added to the union
  // without a row in the shared list.
  return TEMPLATE_NAMES[id] ?? TEMPLATES[0].name;
}
