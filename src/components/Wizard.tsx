import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Check,
  CircleCheckBig,
  ChevronRight,
  Crop,
  FileImage,
  FileText,
  ImagePlus,
  Languages,
  LoaderCircle,
  Maximize2,
  Minus,
  Pencil,
  Plus,
  RotateCcw,
  Save,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
  WandSparkles,
} from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { uid } from "../data";
import { downscaleImage } from "../images";
import { formatSavedAt } from "../format";
import { api, ApiError, candidateFromApi } from "../api";
import {
  getMatchedContactSample,
  getMatchedSample,
  TRANSLATION_UNAVAILABLE_MESSAGE,
} from "../translation";
import type {
  Candidate,
  Certificate,
  DetailLevel,
  Education,
  Experience,
  Reference,
  Settings,
  TemplateId,
  TranslationBinding,
  TranslationResultType,
} from "../types";
import { getCompletionIssues, type CompletionIssue } from "../validation";
import { CVPreview } from "./CVPreview";
import { CropDialog } from "./CropDialog";
import { Badge, Button, Card, Field, Input, Modal, Select, Textarea } from "./ui";
import { TEMPLATE_NAMES } from "../templates";

const steps = [
  ["ព័ត៌មានផ្ទាល់ខ្លួន", "Personal Information"],
  ["បទពិសោធន៍ការងារ", "Work Experience"],
  ["ការអប់រំ", "Education"],
  ["ជំនាញ និងភាសា", "Skills & Languages"],
  ["វិញ្ញាបនបត្រ", "Certificates & Training"],
  ["អ្នកធានា", "References"],
  ["ពិនិត្យដោយ AI", "AI Review"],
  ["គំរូ និងនាំចេញ", "Template & Export"],
];

/**
 * Where a generation result came from.
 *
 * `ok`       — the backend produced English (AI, or its documented sample).
 * `refused`  — the backend answered and said no; the message is shown verbatim.
 * `offline`  — the request did not reach a backend, so the local sample table runs.
 */
type Generated =
  | {
      kind: "ok";
      text: string;
      resultType: Exclude<TranslationResultType, "manual">;
      message: string;
      /** `/generate` commits server-side, so it returns a new version. */
      version?: number;
      status?: "Draft" | "Completed";
    }
  | { kind: "refused"; message: string }
  | { kind: "offline" };

async function requestEnglish(
  cvId: string,
  fieldKey: string,
  mode: "Translate Only" | "Professional" | "Detailed",
): Promise<Generated> {
  try {
    // allowSample: the backend owns the sample table now, so the offline demo
    // keeps working without the client inventing anything itself.
    const payload = await api.generateTranslation(cvId, fieldKey, mode, true);
    if (payload.available && payload.english && payload.result_type) {
      return {
        kind: "ok",
        text: payload.english,
        resultType: payload.result_type,
        message: payload.message,
        version: payload.cv?.version,
        status: payload.cv?.status,
      };
    }
    return { kind: "refused", message: payload.message };
  } catch (error) {
    if (error instanceof ApiError) {
      const transport = error.code === "connection_failed" || error.code === "request_timeout";
      // A CV or child row that has never been saved cannot be generated for yet.
      // Falling back to the local table is exactly what a brand-new draft needs.
      // Only a row that does not exist yet may fall back. `cv_not_found` also
      // covers "belongs to another account" here, so it must never become a
      // locally invented sample.
      const unsaved = error.code === "field_not_found";
      if (!transport && !unsaved) {
        // 401, 403, 409, 422 … the server gave a definite answer. Never replace it
        // with a locally invented sample.
        return { kind: "refused", message: error.message };
      }
    }
    // Browser-only storage, or a backend that is not running. Falling back keeps
    // the offline demo usable; the result is still labelled as a sample.
    return { kind: "offline" };
  }
}

const emptyExperience = (): Experience => ({
  id: uid(),
  titleKm: "",
  titleEn: "",
  company: "",
  location: "",
  start: "",
  end: "",
  current: false,
  descriptionKm: "",
  descriptionEn: "",
  approved: false,
  translationState: "idle",
  sourceSnapshot: "",
  generatedSample: "",
  translationError: "",
  isDemoOutput: false,
  resultType: "manual",
});
const emptyEducation = (): Education => ({
  id: uid(),
  institution: "",
  level: "",
  field: "",
  start: "",
  end: "",
  description: "",
});
const emptyCertificate = (): Certificate => ({
  id: uid(),
  name: "",
  organization: "",
  date: "",
  description: "",
  confirmed: false,
});
const emptyReference = (): Reference => ({
  id: uid(),
  name: "",
  relationship: "",
  organization: "",
  phone: "",
  email: "",
});

const CONTACT_FIELDS = {
  "contact-name": {
    khmer: "nameKm",
    english: "nameEn",
    label: "Full name (English)",
    placeholder: "AI suggestion — confirm the spelling with the candidate",
    multiline: false,
  },
  "contact-position": {
    khmer: "positionKm",
    english: "positionEn",
    label: "Position in English",
    placeholder: "English position title",
    multiline: false,
  },
  "contact-address": {
    khmer: "addressKm",
    english: "addressEn",
    label: "Address in English",
    placeholder: "English address",
    multiline: true,
  },
  "contact-profile": {
    khmer: "profileKm",
    english: "profileEn",
    label: "About me in English",
    placeholder: "Two or three sentences, written the way the candidate would say them",
    multiline: true,
  },
} as const;

type ContactFieldKey = keyof typeof CONTACT_FIELDS;

export function Wizard({
  candidate,
  settings,
  saveState,
  onChange,
  onSaveDraft,
  onComplete,
  onDone,
  onExport,
  onViewSource,
  uploadPhoto,
  uploadCertificate,
  onRemovePhoto,
  onRemoveCertificateFile,
  onStepPersist,
  onPersist,
  onServerCommit,
  onEnrich,
}: {
  candidate: Candidate;
  settings: Settings;
  saveState: { dirty: boolean; lastSavedAt?: string };
  onChange: (candidate: Candidate) => void;
  onSaveDraft: (candidate: Candidate, message?: string) => void | Promise<void>;
  onComplete: (candidate: Candidate) => void | Promise<void>;
  onDone: () => void;
  onExport: () => void;
  /** Imported CVs: reopen the original upload without leaving the editor. */
  onViewSource?: () => void;
  /** Present only in server mode: stores the file in the local backend. */
  uploadPhoto?: (file: File) => Promise<{ dataUrl: string } | null>;
  uploadCertificate?: (
    certificateId: string,
    file: File,
  ) => Promise<{ fileName: string; fileType: string; fileSize: number } | null>;
  /** Server mode: delete the stored photo / attachment. */
  onRemovePhoto?: () => Promise<boolean>;
  onRemoveCertificateFile?: (fileId: string) => Promise<boolean>;
  /** Server mode: persist the step so reopening lands on the same step. */
  onStepPersist?: (candidate: Candidate) => void | Promise<void>;
  /** Server mode: save silently so generation sees the text just typed. */
  onPersist?: (candidate: Candidate) => Promise<void>;
  /** Server mode: adopt a version the server committed behind the UI's back. */
  onServerCommit?: (id: string, version: number, status: Candidate["status"]) => void;
  /** Server mode: write About me / the skills note from the CV facts. */
  onEnrich?: (
    id: string,
    level: DetailLevel,
  ) => Promise<{ ok: boolean; message: string; candidate?: Candidate }>;
}) {
  const [step, setStep] = useState(() => {
    const raw = Number(candidate.wizardStep ?? 0);
    return Number.isFinite(raw) ? Math.min(7, Math.max(0, Math.floor(raw))) : 0;
  });
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [aiMode, setAiMode] = useState(settings.aiMode);
  const [enriching, setEnriching] = useState(false);
  const [enrichMessage, setEnrichMessage] = useState("");

  const writeAboutMe = async () => {
    if (!onEnrich || !candidate.id || enriching) return;
    setEnriching(true);
    setEnrichMessage("");
    const level = (candidate.detailLevel ?? "medium") as DetailLevel;
    const result = await onEnrich(candidate.id, level === "low" ? "medium" : level);
    setEnriching(false);
    setEnrichMessage(result.message);
    if (result.ok && result.candidate) {
      onChange({
        ...candidate,
        profileEn: result.candidate.profileEn,
        skillsNoteEn: result.candidate.skillsNoteEn,
        detailLevel: result.candidate.detailLevel,
        translations: result.candidate.translations,
        reviewApprovals: result.candidate.reviewApprovals,
      });
    }
  };

  const adoptCertificates = (updated: ReturnType<typeof candidateFromApi>) =>
    onChange({
      ...candidate,
      certificates: updated.certificates,
      version: updated.version,
    });

  const cropCertificate = uploadCertificate
    ? async (certificateId: string, blob: Blob) => {
        try {
          const file = new File([blob], "certificate-crop.jpg", { type: "image/jpeg" });
          const { cv, message } = await api.cropCertificate(candidate.id, certificateId, file);
          adoptCertificates(candidateFromApi(cv));
          return message;
        } catch (error) {
          return error instanceof ApiError ? error.message : "The crop could not be saved.";
        }
      }
    : undefined;

  const restoreCertificate = uploadCertificate
    ? async (certificateId: string) => {
        try {
          const { cv, message } = await api.restoreCertificate(candidate.id, certificateId);
          adoptCertificates(candidateFromApi(cv));
          return message;
        } catch (error) {
          return error instanceof ApiError ? error.message : "The original could not be restored.";
        }
      }
    : undefined;
  const [aiProvider, setAiProvider] = useState<{ provider: string; configured: boolean } | null>(
    null,
  );

  useEffect(() => {
    let alive = true;
    api
      .aiStatus()
      .then((status) => {
        if (alive) setAiProvider({ provider: status.provider, configured: status.configured });
      })
      .catch(() => {
        // Browser-only storage, signed out, or no backend: the copy stays neutral.
        if (alive) setAiProvider(null);
      });
    return () => {
      alive = false;
    };
  }, []);

  const aiNote =
    aiProvider === null
      ? ""
      : aiProvider.configured
        ? `AI connected · ${aiProvider.provider}`
        : "No AI provider configured · documented samples only";
  const [loadingIds, setLoadingIds] = useState<Record<string, boolean>>({});
  const [completionIssues, setCompletionIssues] = useState<CompletionIssue[]>([]);
  const [fontScale, setFontScale] = useState(1);
  const [spacing, setSpacing] = useState(1);
  const [zoom, setZoom] = useState(0.8);
  const [cropOpen, setCropOpen] = useState(false);
  const [includeReferences, setIncludeReferences] = useState(true);
  const [includeTraining, setIncludeTraining] = useState(true);
  const candidateRef = useRef(candidate);
  candidateRef.current = candidate;
  // StrictMode runs effects twice in development: reset on mount, clear on
  // unmount, otherwise the guard would disable every async continuation.
  const aliveRef = useRef(true);
  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  // The export dialog can ask for a specific step ("fix this field") while the
  // builder is already mounted with the same CV, so follow the prop when it
  // names a different step instead of only reading it on mount.
  useEffect(() => {
    const raw = Number(candidate.wizardStep ?? 0);
    if (!Number.isFinite(raw)) return;
    const next = Math.min(7, Math.max(0, Math.floor(raw)));
    setStep((current) => (current === next ? current : next));
  }, [candidate.wizardStep]);

  const patch = (updates: Partial<Candidate>) =>
    onChange({ ...candidateRef.current, ...updates, updatedAt: new Date().toISOString() });
  const goToStep = (next: number) => {
    const bounded = Math.min(7, Math.max(0, next));
    setStep(bounded);
    const updated = {
      ...candidateRef.current,
      wizardStep: bounded,
      updatedAt: new Date().toISOString(),
    };
    patch({ wizardStep: bounded });
    // Step changes never alter CV content, so a Completed CV keeps its status.
    void onStepPersist?.(updated);
  };
  const updateList = <
    K extends "experiences" | "education" | "certificates" | "references" | "languages",
  >(
    key: K,
    id: string,
    updates: Partial<Candidate[K][number]>,
  ) =>
    patch({
      [key]: candidateRef.current[key].map((item) =>
        item.id === id ? { ...item, ...updates } : item,
      ),
    } as Partial<Candidate>);
  const removeItem = (
    key: "experiences" | "education" | "certificates" | "references" | "languages",
    id: string,
  ) =>
    patch({
      [key]: candidateRef.current[key].filter((item) => item.id !== id),
    } as Partial<Candidate>);

  /**
   * Education and short-course fields are single-language: the English replaces
   * the Khmer in the same box, so the Khmer original is kept as the binding
   * snapshot and saved with the CV. Without that snapshot the volunteer's own
   * words would be gone after the next reload.
   */
  const [educationState, setEducationState] = useState<
    Record<string, { loading: boolean; error: string }>
  >({});

  const withEducationValue = (item: Education, kind: EducationKind, value: string): Education => {
    if (kind === "institution") return { ...item, institution: value };
    if (kind === "field") return { ...item, field: value };
    return { ...item, description: value };
  };

  const translateEducation = async (educationId: string, kind: EducationKind) => {
    const key = educationBindingKey(educationId, kind);
    const latest = candidateRef.current;
    const row = latest.education.find((item) => item.id === educationId);
    const source = String(row?.[kind] ?? "").trim();
    if (!row || !source || educationState[key]?.loading) return;
    if (!aiProvider?.configured) {
      setEducationState((current) => ({
        ...current,
        [key]: {
          loading: false,
          error: "No AI provider is configured on this deployment. Type the English yourself.",
        },
      }));
      return;
    }

    setEducationState((current) => ({ ...current, [key]: { loading: true, error: "" } }));
    const requestedId = latest.id;
    try {
      const result = await api.translateText(source, `education-${kind}`);
      if (!aliveRef.current) return;
      const now = candidateRef.current;
      // Another CV may have been opened, or the value retyped, while the
      // request was in flight; neither may receive this answer.
      if (now.id !== requestedId) return;
      const current = now.education.find((item) => item.id === educationId);
      if (!current || String(current[kind] ?? "").trim() !== source) {
        setEducationState((state) => ({ ...state, [key]: { loading: false, error: "" } }));
        return;
      }
      if (!result.available || !result.english.trim()) {
        setEducationState((state) => ({
          ...state,
          [key]: {
            loading: false,
            error: result.message || "Nothing was generated for this text.",
          },
        }));
        return;
      }
      const english = result.english.trim();
      patch({
        education: now.education.map((item) =>
          item.id === educationId ? withEducationValue(item, kind, english) : item,
        ),
        translations: {
          ...(now.translations ?? {}),
          [key]: {
            sourceSnapshot: source,
            generatedSample: "",
            state: "success",
            error: "",
            isDemoOutput: false,
            resultType: "ai",
          },
        },
      });
      setEducationState((state) => ({ ...state, [key]: { loading: false, error: "" } }));
    } catch (error) {
      if (!aliveRef.current) return;
      setEducationState((state) => ({
        ...state,
        [key]: {
          loading: false,
          error:
            error instanceof Error && error.message
              ? error.message
              : "The translation request failed.",
        },
      }));
    }
  };

  const restoreEducation = (educationId: string, kind: EducationKind) => {
    const key = educationBindingKey(educationId, kind);
    const latest = candidateRef.current;
    const binding = (latest.translations ?? {})[key];
    if (!binding?.sourceSnapshot) return;
    const translations = { ...(latest.translations ?? {}) };
    delete translations[key];
    patch({
      education: latest.education.map((item) =>
        item.id === educationId ? withEducationValue(item, kind, binding.sourceSnapshot) : item,
      ),
      translations,
    });
    setEducationState((state) => ({ ...state, [key]: { loading: false, error: "" } }));
  };

  const validate = () => {
    if (step !== 0) return true;
    const nextErrors: Record<string, string> = {};
    if (!candidate.nameKm.trim())
      nextErrors.nameKm = "សូមបញ្ចូលឈ្មោះជាភាសាខ្មែរ។ / Khmer name is required.";
    if (!candidate.phone.trim() && !candidate.email.trim())
      nextErrors.phone = "សូមបញ្ចូលលេខទូរស័ព្ទ ឬអ៊ីមែល។ / Add a phone number or an email address.";
    setErrors(nextErrors);
    return !Object.keys(nextErrors).length;
  };
  const next = () => {
    if (!validate()) return;
    if (step < 7) goToStep(step + 1);
  };
  const skip = () => {
    if (step < 7) goToStep(step + 1);
  };
  const finish = () => {
    const issues = getCompletionIssues(candidate);
    setCompletionIssues(issues);
    if (!issues.length) onComplete(candidate);
  };
  useEffect(() => {
    if (step === 7 && completionIssues.length) setCompletionIssues(getCompletionIssues(candidate));
  }, [candidate, step, completionIssues.length]);
  const enhance = async (experience: Experience) => {
    const source = experience.descriptionKm.trim();
    if (!source) {
      updateList("experiences", experience.id, {
        descriptionEn: "",
        approved: false,
        translationState: "error",
        sourceSnapshot: "",
        generatedSample: "",
        translationError: "Enter a Khmer description before generating English.",
        isDemoOutput: false,
        resultType: "manual",
      });
      return;
    }
    setLoadingIds((current) => ({ ...current, [experience.id]: true }));
    // Deliberately not clearing `approved` yet: if this attempt fails, the
    // result the volunteer already approved must survive unchanged.
    updateList("experiences", experience.id, { translationError: "" });

    const generated = await (async () => {
      await onPersist?.(candidateRef.current);
      return requestEnglish(candidate.id, `experience:${experience.id}`, aiMode);
    })();
    // The server already committed its version bump; a panel that unmounts now
    // must not leave the client holding a stale If-Match.
    if (generated.kind === "ok" && typeof generated.version === "number") {
      onServerCommit?.(candidate.id, generated.version, generated.status ?? candidate.status);
    }
    if (!aliveRef.current) return;

    const latestCandidate = candidateRef.current;
    const latestExperience = latestCandidate.experiences.find((item) => item.id === experience.id);
    if (
      !latestExperience ||
      latestExperience.descriptionKm.trim() !== source ||
      // English typed while the request was in flight must not be replaced.
      latestExperience.descriptionEn !== experience.descriptionEn
    ) {
      setLoadingIds((current) => ({ ...current, [experience.id]: false }));
      return;
    }

    // `offline` keeps the old local sample table; `refused` is a real answer from
    // the backend and must be shown, never papered over with a guess.
    const fallback = generated.kind === "offline" ? getMatchedSample(source, aiMode) : null;
    const text =
      generated.kind === "ok" ? generated.text : generated.kind === "offline" ? fallback : null;
    const resultType: TranslationResultType =
      generated.kind === "ok"
        ? generated.resultType
        : fallback
          ? "prototype"
          : generated.kind === "refused"
            ? "unavailable"
            : "manual";
    const errorMessage =
      generated.kind === "refused"
        ? generated.message
        : text
          ? ""
          : TRANSLATION_UNAVAILABLE_MESSAGE;

    onChange({
      ...latestCandidate,
      // `/generate` bumped the version on the server. Saving with the old one would
      // be rejected as a conflict the volunteer never caused.
      // Two overlapping generations can answer out of order; never move back.
      version:
        generated.kind === "ok" && generated.version !== undefined
          ? Math.max(generated.version, latestCandidate.version ?? 0)
          : latestCandidate.version,
      status:
        generated.kind === "ok"
          ? (generated.status ?? latestCandidate.status)
          : latestCandidate.status,
      experiences: latestCandidate.experiences.map((item) => {
        if (item.id !== experience.id) return item;
        if (!text) {
          // A failed generation must never erase English the volunteer already
          // wrote, and must not unlink an approved result either.
          return {
            ...item,
            translationState: "error" as const,
            translationError: errorMessage,
          };
        }
        return {
          ...item,
          descriptionEn: text,
          approved: false,
          translationState: "success" as const,
          sourceSnapshot: source,
          // Whatever was matched before belongs to a different sentence now.
          generatedSample: resultType === "prototype" ? text : "",
          translationError: "",
          isDemoOutput: resultType === "prototype",
          resultType,
        };
      }),
      updatedAt: new Date().toISOString(),
    });
    setLoadingIds((current) => ({ ...current, [experience.id]: false }));
  };

  const completionNeverStored =
    !candidate.completedAt && !saveState.lastSavedAt && candidate.isDemo;
  const saveChip =
    candidate.status === "Completed" && !saveState.dirty
      ? completionNeverStored
        ? {
            tone: "warning" as const,
            text: "DEMO record · completed, not saved in this browser",
          }
        : {
            tone: "success" as const,
            text: `Completed · ${formatSavedAt(candidate.completedAt ?? saveState.lastSavedAt)}`,
          }
      : saveState.dirty
        ? {
            tone: "warning" as const,
            text: candidate.isDemo
              ? saveState.lastSavedAt
                ? "Unsaved changes · DEMO record, not saved in this browser"
                : "DEMO record · not saved in this browser"
              : "Unsaved changes",
          }
        : !saveState.lastSavedAt
          ? { tone: "warning" as const, text: "DEMO record · not saved in this browser" }
          : {
              tone: "success" as const,
              text: `Draft saved · ${formatSavedAt(saveState.lastSavedAt)}`,
            };

  return (
    <div className="wizard-page">
      <div className="wizard-top">
        <div>
          <span className="eyebrow">GUIDED CV BUILDER</span>
          <h2>
            បង្កើត CV ថ្មី <span>/ Create New CV</span>
          </h2>
          {candidate.isDemo && (
            <div className="wizard-demo-label">
              <Badge tone="blue">DEMO</Badge>
              <span>Fictional candidate data · safe for prototype testing</span>
            </div>
          )}
          <p>បញ្ចូលព័ត៌មានតាមជំហាន។ ទិន្នន័យរបស់អ្នកនឹងត្រូវបានរក្សាទុកក្នុងកម្មវិធីរុករកនេះ។</p>
        </div>
        <div className="wizard-save-cluster">
          <span className={`save-chip save-chip-${saveChip.tone}`} aria-live="polite">
            {saveChip.tone === "success" ? <Check size={14} /> : <AlertCircle size={14} />}
            {saveChip.text}
          </span>
          {onViewSource && (
            <Button
              variant="secondary"
              icon={<FileText size={17} />}
              onClick={onViewSource}
              title="Open the file you uploaded; it is kept exactly as uploaded"
            >
              View original
            </Button>
          )}
          <Button
            variant="secondary"
            icon={<Save size={17} />}
            onClick={() => onSaveDraft(candidate)}
            disabled={candidate.status === "Completed" && !saveState.dirty}
            title={
              candidate.status === "Completed" && !saveState.dirty
                ? "This CV is already completed and has no unsaved changes"
                : "Save the current values as a draft"
            }
          >
            Save draft
          </Button>
        </div>
      </div>

      <div className="stepper-shell">
        <div className="stepper">
          {steps.map(([km, en], index) => (
            <button
              key={en}
              className={`${index === step ? "active" : ""} ${index < step ? "complete" : ""}`}
              onClick={() => goToStep(index)}
            >
              <span>{index < step ? <Check size={15} /> : index + 1}</span>
              <div>
                <b>{km}</b>
                <small>{en}</small>
              </div>
            </button>
          ))}
        </div>
      </div>

      <div className={step === 7 ? "wizard-content editor-wide" : "wizard-content"}>
        <Card className="wizard-card">
          <div className="section-heading">
            <div className="step-number">{step + 1}</div>
            <div>
              <h2>{steps[step][0]}</h2>
              <p>{steps[step][1]}</p>
            </div>
          </div>

          {step === 0 && (
            <PersonalStep
              candidate={candidate}
              patch={patch}
              errors={errors}
              uploadPhoto={uploadPhoto}
              onRemovePhoto={onRemovePhoto}
              aiMode={aiMode}
              aiNote={aiNote}
              aiReady={Boolean(aiProvider?.configured)}
              onPersist={onPersist}
              onServerCommit={onServerCommit}
              onEnrich={onEnrich}
              onWriteAboutMe={writeAboutMe}
              enriching={enriching}
              enrichMessage={enrichMessage}
            />
          )}
          {step === 1 && (
            <div className="stack">
              <div className="ai-mode-row">
                <div>
                  <b>Prototype writing mode</b>
                  <small>
                    Sample outputs are predefined and matched to the current Khmer source.
                  </small>
                </div>
                <div className="segmented">
                  {(["Translate Only", "Professional", "Detailed"] as const).map((mode) => (
                    <button
                      className={aiMode === mode ? "active" : ""}
                      onClick={() => setAiMode(mode)}
                      key={mode}
                    >
                      {mode}
                    </button>
                  ))}
                </div>
              </div>
              <div className="prototype-notice">
                <AlertCircle />
                <span>
                  <b>{aiNote || "Generated English always needs volunteer review."}</b>
                  <small>
                    Unmatched Khmer text stays empty for manual English entry. Nothing is invented
                    to fill a gap.
                  </small>
                </span>
              </div>
              {candidate.experiences.map((experience, index) => (
                <ExperienceCard
                  key={experience.id}
                  experience={experience}
                  index={index}
                  loading={Boolean(loadingIds[experience.id])}
                  onUpdate={(updates: Partial<Experience>) =>
                    updateList("experiences", experience.id, updates)
                  }
                  onSourceChange={() => {
                    if (loadingIds[experience.id])
                      setLoadingIds((current) => ({ ...current, [experience.id]: false }));
                  }}
                  onRemove={() => removeItem("experiences", experience.id)}
                  onEnhance={() => enhance(experience)}
                  autoTranslate={Boolean(aiProvider?.configured)}
                />
              ))}
              <Button
                variant="secondary"
                icon={<Plus size={17} />}
                onClick={() =>
                  patch({ experiences: [...candidate.experiences, emptyExperience()] })
                }
              >
                Add another experience
              </Button>
            </div>
          )}
          {step === 2 && (
            <div className="stack">
              <InfoNote
                title="Education is flexible"
                text="Grade 9, Grade 12, primary school, vocational training, and university records are all supported. A degree is not assumed."
              />
              {candidate.education.map((education, index) => (
                <EducationCard
                  key={education.id}
                  education={education}
                  index={index}
                  onUpdate={(updates: Partial<Education>) =>
                    updateList("education", education.id, updates)
                  }
                  onRemove={() => removeItem("education", education.id)}
                  bindings={candidate.translations ?? {}}
                  aiReady={Boolean(aiProvider?.configured)}
                  state={educationState}
                  onTranslate={(kind: EducationKind) => translateEducation(education.id, kind)}
                  onRestore={(kind: EducationKind) => restoreEducation(education.id, kind)}
                />
              ))}
              <Button
                variant="secondary"
                icon={<Plus size={17} />}
                onClick={() => patch({ education: [...candidate.education, emptyEducation()] })}
              >
                Add education record
              </Button>
            </div>
          )}
          {step === 3 && (
            <SkillsStep
              candidate={candidate}
              patch={patch}
              updateList={updateList}
              removeItem={removeItem}
              onWriteAboutMe={writeAboutMe}
              enriching={enriching}
              enrichMessage={enrichMessage}
              canEnrich={Boolean(onEnrich)}
            />
          )}
          {step === 4 && (
            <div className="stack">
              <InfoNote
                title="Certificates and short courses"
                text="Each certificate prints a Short courses line (name, date, provider) and, when a file is attached, four scans per sheet."
              />
              {candidate.certificates.map((certificate, index) => (
                <CertificateCard
                  key={certificate.id}
                  certificate={certificate}
                  index={index}
                  onUpdate={(updates: Partial<Certificate>) =>
                    updateList("certificates", certificate.id, updates)
                  }
                  onRemove={() => removeItem("certificates", certificate.id)}
                  uploadCertificate={uploadCertificate}
                  onRemoveCertificateFile={onRemoveCertificateFile}
                  onRestoreCertificate={restoreCertificate}
                  onCropCertificate={cropCertificate}
                  candidateId={candidate.id}
                />
              ))}
              <Button
                variant="secondary"
                icon={<Plus size={17} />}
                onClick={() =>
                  patch({ certificates: [...candidate.certificates, emptyCertificate()] })
                }
              >
                Add certificate
              </Button>
            </div>
          )}
          {step === 5 && (
            <div className="stack">
              <InfoNote
                title="Only enter known contacts"
                text="Reference names and contact details are never generated or inferred."
              />
              {candidate.references.map((reference, index) => (
                <ReferenceCard
                  key={reference.id}
                  reference={reference}
                  index={index}
                  onUpdate={(updates: Partial<Reference>) =>
                    updateList("references", reference.id, updates)
                  }
                  onRemove={() => removeItem("references", reference.id)}
                />
              ))}
              <Button
                variant="secondary"
                icon={<Plus size={17} />}
                onClick={() => patch({ references: [...candidate.references, emptyReference()] })}
              >
                Add another reference
              </Button>
            </div>
          )}
          {step === 6 && <ReviewStep candidate={candidate} patch={patch} aiNote={aiNote} />}
          {step === 7 && (
            <EditorStep
              candidate={candidate}
              patch={patch}
              zoom={zoom}
              setZoom={setZoom}
              fontScale={fontScale}
              setFontScale={setFontScale}
              spacing={spacing}
              setSpacing={setSpacing}
              includeReferences={includeReferences}
              setIncludeReferences={setIncludeReferences}
              includeTraining={includeTraining}
              setIncludeTraining={setIncludeTraining}
              onEditProfile={() => goToStep(0)}
              onEditPhoto={() => setCropOpen(true)}
              onExport={onExport}
            />
          )}

          {/* The crop lives on step 1, but the template page is where the photo
              is judged, so it can reopen the same studio without going back. */}
          {cropOpen && candidate.photo && (
            <ProfilePhotoStudio
              photo={candidate.photo}
              fileName={candidate.photoName || "Candidate photo"}
              initialX={candidate.photoPositionX ?? 50}
              initialY={candidate.photoPosition}
              initialZoom={candidate.photoZoom ?? 1}
              cropConfirmed={Boolean(candidate.photoCropConfirmed)}
              consentGiven={Boolean(candidate.photoConsent?.given)}
              onConsentChange={(given) =>
                patch({
                  photoConsent: given
                    ? { given: true, at: new Date().toISOString() }
                    : { given: false, at: "" },
                })
              }
              onClose={() => setCropOpen(false)}
              onApply={(crop) => {
                patch({
                  photoPositionX: crop.x,
                  photoPosition: crop.y,
                  photoZoom: crop.zoom,
                  photoCropConfirmed: true,
                });
                setCropOpen(false);
              }}
            />
          )}

          {completionIssues.length > 0 && (
            <div className="completion-panel" role="alert" aria-live="assertive">
              <div className="completion-panel-head">
                <AlertCircle />
                <div>
                  <b>This CV cannot be marked Completed yet</b>
                  <small>
                    {completionIssues.length} required{" "}
                    {completionIssues.length === 1 ? "item needs" : "items need"} review. Finish CV
                    stays blocked until they are resolved.
                  </small>
                </div>
              </div>
              <ul>
                {completionIssues.map((issue) => (
                  <li key={`${issue.section}-${issue.field}-${issue.message}`}>
                    <span>
                      <b>{issue.section}</b>
                      <small>
                        {issue.field} — {issue.message}
                      </small>
                    </span>
                    <Button variant="ghost" onClick={() => goToStep(issue.step)}>
                      Open step
                    </Button>
                  </li>
                ))}
              </ul>
              <Button variant="secondary" onClick={finish}>
                Re-check requirements
              </Button>
            </div>
          )}

          <div className="wizard-actions">
            <Button
              variant="ghost"
              icon={<ArrowLeft size={17} />}
              onClick={() => (step === 0 ? onDone() : goToStep(step - 1))}
            >
              {step === 0 ? "Exit builder" : "Back"}
            </Button>
            <div>
              {step > 0 && step < 6 && (
                <Button variant="secondary" onClick={skip}>
                  Skip section
                </Button>
              )}
              {step < 7 ? (
                <Button icon={<ArrowRight size={17} />} onClick={next}>
                  Next step
                </Button>
              ) : (
                <Button
                  variant="success"
                  icon={<Check size={17} />}
                  onClick={finish}
                  title={
                    completionIssues.length
                      ? "Resolve the required validation items before finishing"
                      : "Validate and mark this CV as Completed"
                  }
                >
                  Finish CV
                </Button>
              )}
            </div>
          </div>
        </Card>
      </div>
    </div>
  );
}

const PHOTO_FILE_TYPES = ["image/jpeg", "image/png", "image/webp"];
const CERTIFICATE_FILE_TYPES = [...PHOTO_FILE_TYPES, "application/pdf"];
// Local storage is about 5 MB for the whole library, and base64 inflates a file by
// roughly a third, so a photo must stay well under that budget.
// The source may be a phone photo; it is downscaled before it is stored.
const PHOTO_MAX_BYTES = 20 * 1024 * 1024;
const CERTIFICATE_MAX_BYTES = 4 * 1024 * 1024;

const formatFileSize = (bytes?: number) => {
  if (!bytes) return "Size unavailable";
  if (bytes < 1024 * 1024) return `${Math.ceil(bytes / 1024)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
};

/** Longest edge of a stored certificate preview; browser storage is only ~5 MB. */
const CERTIFICATE_PREVIEW_MAX_EDGE = 900;

/**
 * Read a certificate into a data URL, downscaled, for browser-only storage.
 *
 * Server storage uploads the original file instead, so this is only the local
 * mode. A PDF has no raster preview: the card shows a file icon for it.
 */
async function readCertificatePreview(file: File): Promise<string | null> {
  if (file.type === "application/pdf") return null;

  const dataUrl = await new Promise<string | null>((resolve) => {
    const reader = new FileReader();
    reader.onload = () => resolve(typeof reader.result === "string" ? reader.result : null);
    reader.onerror = () => resolve(null);
    reader.readAsDataURL(file);
  });
  if (!dataUrl) return null;

  const image = await new Promise<HTMLImageElement | null>((resolve) => {
    const element = new Image();
    element.onload = () => resolve(element);
    element.onerror = () => resolve(null);
    element.src = dataUrl;
  });
  if (!image) return null;

  const longestSide = Math.max(image.width, image.height);
  // Never return the original data URL: a small PNG is still larger than the JPEG
  // re-encode, and browser storage is only ~5 MB for the whole library.
  const scale = Math.min(1, CERTIFICATE_PREVIEW_MAX_EDGE / longestSide);

  const canvas = document.createElement("canvas");
  canvas.width = Math.round(image.width * scale);
  canvas.height = Math.round(image.height * scale);
  const context = canvas.getContext("2d");
  if (!context) return dataUrl;
  context.drawImage(image, 0, 0, canvas.width, canvas.height);
  try {
    return canvas.toDataURL("image/jpeg", 0.82);
  } catch {
    // A tainted canvas cannot happen for a local file, but never lose the upload.
    return dataUrl;
  }
}

const formatFileType = (type?: string) => {
  const labels: Record<string, string> = {
    "image/jpeg": "JPG image",
    "image/png": "PNG image",
    "image/webp": "WebP image",
    "application/pdf": "PDF document",
  };
  return type ? labels[type] || type : "File type unavailable";
};

function PersonalStep({
  candidate,
  patch,
  errors,
  uploadPhoto,
  onRemovePhoto,
  aiMode,
  aiNote,
  aiReady,
  onPersist,
  onServerCommit,
  onEnrich,
  onWriteAboutMe,
  enriching,
  enrichMessage,
}: any) {
  const latestRef = useRef<Candidate>(candidate);
  latestRef.current = candidate;
  // StrictMode runs effects twice in development: reset on mount, clear on
  // unmount, otherwise the guard would disable every async continuation.
  const aliveRef = useRef(true);
  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);
  const photoRef = useRef<HTMLInputElement>(null);
  const [studioOpen, setStudioOpen] = useState(false);
  const [cropSrc, setCropSrc] = useState("");
  const [cropApplying, setCropApplying] = useState(false);
  const [uploadError, setUploadError] = useState("");
  const [uploadStatus, setUploadStatus] = useState<"idle" | "reading" | "ready">(
    candidate.photo ? "ready" : "idle",
  );
  const [contactLoading, setContactLoading] = useState<Record<string, boolean>>({});

  const updateLinkedField = (updates: Partial<Candidate>, approvalKey: ContactFieldKey) =>
    patch({
      ...updates,
      reviewApprovals: {
        ...(candidate.reviewApprovals ?? {}),
        [approvalKey]: false,
      },
    });

  const contactSource = (key: ContactFieldKey) =>
    String(latestRef.current[CONTACT_FIELDS[key].khmer] ?? "").trim();

  /**
   * Auto-suggestion on blur: only when a provider is actually connected, only
   * for an empty English field, so a volunteer's own words are never replaced
   * and an unconfigured backend does not spray red "no provider" boxes.
   */
  const autoTranslate = (key: ContactFieldKey) => {
    if (!aiReady || contactLoading[key]) return;
    const english = String(latestRef.current[CONTACT_FIELDS[key].english] ?? "").trim();
    if (english) return;
    if (!contactSource(key)) return;
    void translateContact(key);
  };

  const translateContact = async (key: ContactFieldKey) => {
    const field = CONTACT_FIELDS[key];
    const source = contactSource(key);
    if (!source) return;
    setContactLoading((current) => ({ ...current, [key]: true }));

    const requestedId = latestRef.current.id;
    const englishBefore = String(latestRef.current[field.english] ?? "");
    await onPersist?.(latestRef.current);
    const generated = await requestEnglish(requestedId, key, aiMode ?? "Professional");
    if (generated.kind === "ok" && typeof generated.version === "number") {
      onServerCommit?.(
        requestedId,
        generated.version,
        generated.status ?? latestRef.current.status,
      );
    }
    if (!aliveRef.current) return;
    setContactLoading((current) => ({ ...current, [key]: false }));

    const latest = latestRef.current;
    // Another CV may have been opened while this request was in flight; the same
    // Khmer string in a different record must not receive this answer.
    if (latest.id !== requestedId) return;
    if (String(latest[field.khmer] ?? "").trim() !== source) return;
    // Typing the spelling yourself while the request was in flight wins.
    if (String(latest[field.english] ?? "") !== englishBefore) return;

    const fallback = generated.kind === "offline" ? getMatchedContactSample(key, source) : null;
    const text =
      generated.kind === "ok" ? generated.text : generated.kind === "offline" ? fallback : null;

    if (!text) {
      // Nothing was produced. Keep the existing English, its binding and its
      // approval; only report why this attempt failed.
      const existing = (latest.translations ?? {})[key];
      patch({
        translations: {
          ...(latest.translations ?? {}),
          [key]: {
            sourceSnapshot: existing?.sourceSnapshot ?? "",
            generatedSample: existing?.generatedSample ?? "",
            state: "error" as const,
            error:
              generated.kind === "refused" ? generated.message : TRANSLATION_UNAVAILABLE_MESSAGE,
            isDemoOutput: Boolean(existing?.isDemoOutput),
            resultType: existing?.resultType ?? "manual",
          },
        },
      });
      return;
    }

    const resultType = generated.kind === "ok" ? generated.resultType : "prototype";
    const binding: TranslationBinding = {
      sourceSnapshot: source,
      generatedSample: resultType === "prototype" ? text : "",
      state: "success",
      error: "",
      isDemoOutput: resultType === "prototype",
      resultType,
    };
    patch({
      [field.english]: text,
      // `/generate` already committed and bumped the server version. Highest wins
      // when two generations overlap.
      version:
        generated.kind === "ok" && generated.version !== undefined
          ? Math.max(generated.version, latest.version ?? 0)
          : latest.version,
      status: generated.kind === "ok" ? (generated.status ?? latest.status) : latest.status,
      translations: { ...(latest.translations ?? {}), [key]: binding },
      reviewApprovals: { ...(latest.reviewApprovals ?? {}), [key]: false },
    });
  };

  const changeContactEnglish = (key: ContactFieldKey, value: string) => {
    const field = CONTACT_FIELDS[key];
    const latest = latestRef.current;
    const existing = (latest.translations ?? {})[key];
    const binding: TranslationBinding = {
      sourceSnapshot: contactSource(key),
      generatedSample: existing?.generatedSample ?? "",
      state: value.trim() ? "success" : "idle",
      error: "",
      isDemoOutput: false,
      // Typing by hand really does replace the provenance: it is now the
      // volunteer's own English, not a sample and not a model's output.
      resultType: "manual",
    };
    patch({
      [field.english]: value,
      translations: { ...(latest.translations ?? {}), [key]: binding },
      reviewApprovals: { ...(latest.reviewApprovals ?? {}), [key]: false },
    });
  };

  const approveContact = (key: "contact-name" | ContactFieldKey) => {
    const latest = latestRef.current;
    if (key === "contact-name") {
      patch({ reviewApprovals: { ...(latest.reviewApprovals ?? {}), "contact-name": true } });
      return;
    }
    const field = CONTACT_FIELDS[key];
    const source = String(latest[field.khmer] ?? "").trim();
    const value = String(latest[field.english] ?? "");
    if (!value.trim()) return;
    const existing = (latest.translations ?? {})[key];
    // Keep the binding's own provenance. Approving says "a human checked this",
    // it does not make a model's sentence the volunteer's own writing.
    const resultType: TranslationResultType =
      existing?.resultType ??
      (existing?.isDemoOutput && value === existing?.generatedSample ? "prototype" : "manual");
    // Approving records the exact Khmer source the volunteer just reviewed,
    // otherwise the field would stay "not linked" and block completion.
    patch({
      translations: {
        ...(latest.translations ?? {}),
        [key]: {
          sourceSnapshot: source,
          generatedSample: existing?.generatedSample ?? "",
          state: "success",
          error: "",
          isDemoOutput: Boolean(existing?.generatedSample) && value === existing?.generatedSample,
          resultType,
        },
      },
      reviewApprovals: { ...(latest.reviewApprovals ?? {}), [key]: true },
    });
  };

  const selectPhoto = async (file?: File) => {
    if (!file) return;
    setUploadError("");
    if (!PHOTO_FILE_TYPES.includes(file.type)) {
      setUploadStatus(candidate.photo ? "ready" : "idle");
      setUploadError(`“${file.name}” is not supported. Choose a JPG, PNG, or WebP image.`);
      return;
    }
    if (file.size > PHOTO_MAX_BYTES) {
      setUploadStatus(candidate.photo ? "ready" : "idle");
      setUploadError(
        `“${file.name}” is ${formatFileSize(file.size)}. Choose a photo no larger than 20 MB.`,
      );
      return;
    }
    if (uploadPhoto) {
      setUploadStatus("reading");
      const prepared = await downscaleImage(file);
      const result = await uploadPhoto(prepared);
      if (!aliveRef.current) return;
      setUploadStatus(result ? "ready" : candidate.photo ? "ready" : "idle");
      if (!result) {
        setUploadError(
          "The photo was not stored on the local server. Nothing changed — see the message at the top of the screen.",
        );
      }
      // On success the server response is adopted by the App; patching a photo
      // field here would spread a stale candidate and drop the fresh data URL.
      return;
    }
    setUploadStatus("reading");
    const prepared = await downscaleImage(file);
    const reader = new FileReader();
    reader.onload = () => {
      if (!aliveRef.current) return;
      patch({
        photo: String(reader.result),
        photoName: prepared.name,
        photoType: prepared.type,
        photoSize: prepared.size,
        photoPosition: 50,
        photoPositionX: 50,
        photoZoom: 1,
        // A newly uploaded original is accepted at its default framing; the studio
        // only replaces it when the volunteer confirms an adjusted crop.
        photoCropConfirmed: true,
        // Consent was for the previous image and does not carry over.
        photoConsent: undefined,
      });
      setUploadStatus("ready");
    };
    reader.onerror = () => {
      setUploadStatus(candidate.photo ? "ready" : "idle");
      setUploadError("The photo could not be read. Try selecting the file again.");
    };
    reader.readAsDataURL(prepared);
  };

  const removePhoto = async () => {
    if (onRemovePhoto) {
      const removed = await onRemovePhoto();
      if (!removed) return;
      setUploadError("");
      setUploadStatus("idle");
      if (photoRef.current) photoRef.current.value = "";
      return;
    }
    patch({
      photo: undefined,
      photoName: undefined,
      photoType: undefined,
      photoSize: undefined,
      photoPosition: 50,
      photoPositionX: 50,
      photoZoom: 1,
      photoCropConfirmed: false,
      photoConsent: undefined,
    });
    setUploadError("");
    setUploadStatus("idle");
    if (photoRef.current) photoRef.current.value = "";
  };

  return (
    <div className="personal-layout">
      <div className="photo-uploader">
        <input
          ref={photoRef}
          hidden
          type="file"
          accept="image/png,image/jpeg,image/webp"
          onChange={(event) => {
            const file = event.target.files?.[0];
            selectPhoto(file);
            event.currentTarget.value = "";
          }}
        />
        <button
          type="button"
          className={`upload-preview upload-dropzone ${uploadError ? "has-error" : ""}`}
          onClick={() => photoRef.current?.click()}
          aria-label={candidate.photo ? "Replace candidate photo" : "Choose candidate photo"}
        >
          {uploadStatus === "reading" ? (
            <div className="upload-placeholder">
              <LoaderCircle className="spin" />
              <b>Reading photo…</b>
              <span>Processing locally in this browser</span>
            </div>
          ) : candidate.photo ? (
            <>
              <img
                src={candidate.photo}
                alt="Selected candidate"
                style={{
                  objectPosition: `${candidate.photoPositionX ?? 50}% ${candidate.photoPosition}%`,
                  transform: `scale(${candidate.photoZoom ?? 1})`,
                }}
              />
              <span className="preview-overlay">Click to replace</span>
            </>
          ) : (
            <div className="upload-placeholder">
              <ImagePlus />
              <b>Choose candidate photo</b>
              <span>Click to browse files</span>
            </div>
          )}
        </button>
        {candidate.photo && (
          <div className="selected-file">
            <div className="selected-file-icon">
              <FileImage />
            </div>
            <div>
              <b>{candidate.photoName || "Candidate photo"}</b>
              <span>
                {formatFileType(candidate.photoType)} · {formatFileSize(candidate.photoSize)}
              </span>
            </div>
            <Badge tone="success">
              <CircleCheckBig /> {uploadPhoto ? "Uploaded" : "Ready locally"}
            </Badge>
          </div>
        )}
        {uploadError && (
          <div className="upload-error" role="alert">
            <AlertCircle />
            <span>{uploadError}</span>
          </div>
        )}
        <div className="upload-requirements">
          <b>Accepted files</b>
          <span>
            JPG, PNG, or WebP · Maximum 20 MB, resized to 1600 px ·{" "}
            {uploadPhoto ? "uploaded to this deployment only" : "stored only in this browser"}
          </span>
          <small>Original proportions are preserved. Facial appearance is not modified.</small>
        </div>
        {candidate.photo && (
          <>
            <div className="upload-actions">
              <Button
                variant="secondary"
                icon={<Crop size={16} />}
                onClick={() => setCropSrc(candidate.photo ?? "")}
                disabled={!candidate.photo}
              >
                Crop
              </Button>
              <Button
                variant="secondary"
                icon={<Upload size={16} />}
                onClick={() => photoRef.current?.click()}
              >
                Replace
              </Button>
              <Button variant="ghost" icon={<Trash2 size={16} />} onClick={removePhoto}>
                Remove
              </Button>
            </div>
            <Button
              className="photo-studio-launch"
              variant="secondary"
              icon={<Sparkles size={16} />}
              onClick={() => setStudioOpen(true)}
            >
              Open Profile Photo Studio
            </Button>
            <small className="photo-crop-state">
              {candidate.photoCropConfirmed
                ? `CV uses the confirmed crop · position ${Math.round(
                    candidate.photoPositionX ?? 50,
                  )}% / ${Math.round(candidate.photoPosition)}% · zoom ${Math.round(
                    (candidate.photoZoom ?? 1) * 100,
                  )}%`
                : "No crop has been confirmed yet, so the CV preview hides this photo."}
            </small>
          </>
        )}
      </div>
      <div className="form-grid">
        <Field required label="ឈ្មោះពេញ (ខ្មែរ) / Full name in Khmer" error={errors.nameKm}>
          <Input
            value={candidate.nameKm}
            onChange={(e) => updateLinkedField({ nameKm: e.target.value }, "contact-name")}
            onBlur={() => autoTranslate("contact-name")}
            placeholder="ឧ. ចាន់ សុខា"
          />
        </Field>
        <Field
          label="Full name (English)"
          hint="AI can suggest a romanised spelling; only the volunteer confirms it."
        >
          <Input
            value={candidate.nameEn}
            onChange={(e) => updateLinkedField({ nameEn: e.target.value }, "contact-name")}
            placeholder="Confirm official English spelling"
          />
        </Field>
        <div className="translate-toolbar name-approval">
          <Button
            variant="secondary"
            icon={<Languages size={15} />}
            loading={Boolean(contactLoading["contact-name"])}
            disabled={!candidate.nameKm.trim() || Boolean(contactLoading["contact-name"])}
            onClick={() => translateContact("contact-name")}
            title="Ask the connected AI provider to romanise this Khmer name"
          >
            Translate name
          </Button>
          <Button
            variant="secondary"
            icon={<Check size={15} />}
            disabled={!candidate.nameEn.trim()}
            onClick={() => approveContact("contact-name")}
          >
            Confirm English spelling
          </Button>
          {(candidate.reviewApprovals ?? {})["contact-name"] ? (
            <Badge tone="success">Approved</Badge>
          ) : (
            <Badge tone="warning">Needs review</Badge>
          )}
          <small>
            A completed CV requires the volunteer to confirm this spelling. Nothing is invented.
          </small>
        </div>
        <Field
          label="មុខតំណែងដាក់ពាក្យ / Position applied for"
          hint="Leave blank until the volunteer confirms it; the CV then omits the line."
          error={errors.positionKm}
        >
          <Input
            value={candidate.positionKm}
            onChange={(e) => updateLinkedField({ positionKm: e.target.value }, "contact-position")}
            onBlur={() => autoTranslate("contact-position")}
          />
        </Field>
        <ContactEnglishField
          fieldKey="contact-position"
          source={contactSource("contact-position")}
          value={candidate.positionEn}
          binding={(candidate.translations ?? {})["contact-position"]}
          approved={Boolean((candidate.reviewApprovals ?? {})["contact-position"])}
          loading={Boolean(contactLoading["contact-position"])}
          multiline={false}
          onChange={(value) => changeContactEnglish("contact-position", value)}
          onTranslate={() => translateContact("contact-position")}
          onApprove={() => approveContact("contact-position")}
        />
        <Field required label="លេខទូរស័ព្ទ / Phone number" error={errors.phone}>
          <Input value={candidate.phone} onChange={(e) => patch({ phone: e.target.value })} />
        </Field>
        <label className="check-field">
          <input
            type="checkbox"
            checked={Boolean(candidate.phoneTelegram)}
            onChange={(e) => patch({ phoneTelegram: e.target.checked })}
          />
          <span>
            <b>This number is on Telegram</b>
            <small>Prints "(Telegram)" under the phone, like the HRCC CVs.</small>
          </span>
        </label>
        <Field label="Email (optional)">
          <Input
            type="email"
            value={candidate.email}
            onChange={(e) => patch({ email: e.target.value })}
          />
        </Field>
        <Field
          label="ថ្ងៃខែឆ្នាំកំណើត / Date of birth"
          hint="As written on the sheet: 08.07.1987 or 8 July 1987. The CV prints it in full."
        >
          {/* Deliberately not type="date": the sheet supplies "08.07.1987", and a
              native date input silently blanks anything that is not yyyy-mm-dd,
              so the volunteer could not see or confirm what was imported. */}
          <Input
            value={candidate.birthDate}
            placeholder="08.07.1987"
            inputMode="numeric"
            onChange={(e) => patch({ birthDate: e.target.value })}
          />
        </Field>
        <Field label="Gender (optional)">
          <Select value={candidate.gender} onChange={(e) => patch({ gender: e.target.value })}>
            <option value="">Select</option>
            <option>Female</option>
            <option>Male</option>
            <option>Prefer not to say</option>
          </Select>
        </Field>
        <Field label="អាសយដ្ឋាន (ខ្មែរ) / Address in Khmer">
          <Textarea
            value={candidate.addressKm}
            onChange={(e) => updateLinkedField({ addressKm: e.target.value }, "contact-address")}
            onBlur={() => autoTranslate("contact-address")}
          />
        </Field>
        <ContactEnglishField
          fieldKey="contact-address"
          source={contactSource("contact-address")}
          value={candidate.addressEn}
          binding={(candidate.translations ?? {})["contact-address"]}
          approved={Boolean((candidate.reviewApprovals ?? {})["contact-address"])}
          loading={Boolean(contactLoading["contact-address"])}
          multiline
          onChange={(value) => changeContactEnglish("contact-address", value)}
          onTranslate={() => translateContact("contact-address")}
          onApprove={() => approveContact("contact-address")}
        />
        <Field
          label="អំពីខ្ញុំ (ខ្មែរ) / About me in Khmer"
          hint="Optional: two or three sentences in the candidate's own words. The CV shows this as an About me block."
        >
          <Textarea
            value={candidate.profileKm}
            onChange={(e) => updateLinkedField({ profileKm: e.target.value }, "contact-profile")}
            onBlur={() => autoTranslate("contact-profile")}
            rows={4}
          />
        </Field>
        <ContactEnglishField
          fieldKey="contact-profile"
          source={contactSource("contact-profile")}
          value={candidate.profileEn}
          binding={(candidate.translations ?? {})["contact-profile"]}
          approved={Boolean((candidate.reviewApprovals ?? {})["contact-profile"])}
          loading={Boolean(contactLoading["contact-profile"])}
          multiline
          onChange={(value) => changeContactEnglish("contact-profile", value)}
          onTranslate={() => translateContact("contact-profile")}
          onApprove={() => approveContact("contact-profile")}
        />
        <div className="about-ai">
          <div className="about-ai-head">
            <label className="check-row">
              <input
                type="checkbox"
                checked={candidate.profileEnabled !== false}
                onChange={(event) => patch({ profileEnabled: event.target.checked })}
              />
              Show About me on the CV
            </label>
            <div className="segmented" aria-label="CV detail level">
              {(["low", "medium", "high"] as const).map((level) => (
                <button
                  type="button"
                  key={level}
                  className={(candidate.detailLevel ?? "low") === level ? "active" : ""}
                  onClick={() => patch({ detailLevel: level })}
                >
                  {level === "low" ? "Low" : level === "medium" ? "Medium" : "High"}
                </button>
              ))}
            </div>
          </div>
          {candidate.profileEnabled === false &&
            Boolean((candidate.profileEn ?? "").trim() || (candidate.profileKm ?? "").trim()) && (
              <p className="about-hidden-note">
                <AlertCircle size={14} />
                <span>
                  This About me is written but hidden. Tick “Show About me on the CV”, or it will
                  not print and will not appear in the Canva or PowerPoint export.
                </span>
              </p>
            )}
          <Button
            variant="secondary"
            icon={<Sparkles size={15} />}
            loading={enriching}
            disabled={!onEnrich || enriching}
            onClick={onWriteAboutMe}
            title={
              onEnrich
                ? "Write About me from the jobs, schools and skills already on this CV"
                : "Save to the server first — AI writing needs the backend"
            }
          >
            Write About me with AI
          </Button>
          <small className="about-ai-hint">
            Low writes nothing new. Medium writes 2–3 sentences; High writes a fuller paragraph.
            Every result still needs your review.
          </small>
          {enrichMessage && (
            <small className="export-download-note" role="status">
              {enrichMessage}
            </small>
          )}
        </div>
      </div>
      <CropDialog
        open={Boolean(cropSrc)}
        src={cropSrc}
        title="Crop candidate photo"
        applying={cropApplying}
        onCancel={() => {
          setCropSrc("");
          setCropApplying(false);
        }}
        onApply={async ({ blob }) => {
          setCropApplying(true);
          await selectPhoto(new File([blob], "photo-crop.jpg", { type: "image/jpeg" }));
          setCropApplying(false);
          setCropSrc("");
        }}
      />
      {studioOpen && candidate.photo && (
        <ProfilePhotoStudio
          photo={candidate.photo}
          fileName={candidate.photoName || "Candidate photo"}
          initialX={candidate.photoPositionX ?? 50}
          initialY={candidate.photoPosition}
          initialZoom={candidate.photoZoom ?? 1}
          cropConfirmed={Boolean(candidate.photoCropConfirmed)}
          consentGiven={Boolean(candidate.photoConsent?.given)}
          onConsentChange={(given) =>
            patch({
              photoConsent: given
                ? { given: true, at: new Date().toISOString() }
                : { given: false, at: "" },
            })
          }
          onReplace={() => photoRef.current?.click()}
          onRemove={() => {
            removePhoto();
            setStudioOpen(false);
          }}
          onClose={() => setStudioOpen(false)}
          onApply={(crop) => {
            patch({
              photoPositionX: crop.x,
              photoPosition: crop.y,
              photoZoom: crop.zoom,
              photoCropConfirmed: true,
            });
            setStudioOpen(false);
          }}
        />
      )}
    </div>
  );
}

function ContactEnglishField({
  fieldKey,
  source,
  value,
  binding,
  approved,
  loading,
  multiline,
  onChange,
  onTranslate,
  onApprove,
}: {
  fieldKey: ContactFieldKey;
  source: string;
  value: string;
  binding?: TranslationBinding;
  approved: boolean;
  loading: boolean;
  multiline: boolean;
  onChange: (value: string) => void;
  onTranslate: () => void;
  onApprove: () => void;
}) {
  const field = CONTACT_FIELDS[fieldKey];
  const bound = Boolean(binding) && binding?.sourceSnapshot === source;
  const state = loading
    ? "loading"
    : !value.trim()
      ? bound && binding?.state === "error"
        ? "error"
        : "empty"
      : !bound
        ? "stale"
        : approved
          ? "approved"
          : "review";

  return (
    <div className="field-translation">
      <Field
        label={field.label}
        hint="Paired only with the Khmer field directly above. Never reused from another field."
      >
        {multiline ? (
          <Textarea
            value={value}
            rows={3}
            onChange={(event) => onChange(event.target.value)}
            placeholder={field.placeholder}
          />
        ) : (
          <Input
            value={value}
            onChange={(event) => onChange(event.target.value)}
            placeholder={field.placeholder}
          />
        )}
      </Field>
      <div className="translate-toolbar">
        <Button
          variant="secondary"
          icon={<Languages size={15} />}
          loading={loading}
          disabled={!source || loading}
          onClick={onTranslate}
          title={
            source ? "Generate English for this exact Khmer text" : "Enter the Khmer text first"
          }
        >
          Generate English
        </Button>
        {state === "loading" ? (
          <Badge tone="blue">Generating</Badge>
        ) : state === "error" ? (
          <Badge tone="danger">No sample</Badge>
        ) : state === "stale" ? (
          <Badge tone="warning">Needs review</Badge>
        ) : state === "approved" ? (
          <Badge tone="success">Approved</Badge>
        ) : state === "review" ? (
          <Badge tone="warning">Needs review</Badge>
        ) : (
          <Badge>Empty</Badge>
        )}
      </div>
      {state === "loading" && (
        <div className="ai-state ai-state-loading" aria-live="polite">
          <LoaderCircle className="spin" />
          <span>
            <b>Generating English</b>
            <small>Nothing is saved unless the result passes every check.</small>
          </span>
        </div>
      )}
      {state === "error" && (
        <div className="ai-state ai-state-error" role="alert">
          <AlertCircle />
          <span>
            <b>Sample output unavailable</b>
            <small>{binding?.error || TRANSLATION_UNAVAILABLE_MESSAGE}</small>
          </span>
        </div>
      )}
      {state === "stale" && (
        <div className="ai-state ai-state-error" role="alert">
          <AlertCircle />
          <span>
            <b>This English text is not linked to the current Khmer source</b>
            <small>Review the English result again and approve it for this exact Khmer text.</small>
          </span>
          <Button variant="secondary" icon={<Check size={15} />} onClick={onApprove}>
            Approve for this Khmer text
          </Button>
        </div>
      )}
      {state === "review" && (
        <div className="ai-state ai-state-review">
          <AlertCircle />
          <span>
            <b>Needs volunteer review</b>
            <small>
              {binding?.resultType === "ai"
                ? "AI generated for this exact Khmer source. Verify every fact before use."
                : binding?.isDemoOutput
                  ? "Prototype sample matched to this exact Khmer source. Confirm before use."
                  : "Manually entered English. Confirm before use."}
            </small>
          </span>
          <Button
            variant="secondary"
            icon={<Check size={15} />}
            onClick={onApprove}
            aria-label={`Confirm ${field.label}`}
          >
            Confirm English
          </Button>
        </div>
      )}
      {state === "approved" && (
        <div className="ai-state ai-state-approved">
          <CircleCheckBig />
          <span>
            <b>Approved by volunteer</b>
            <small>This English result is linked to the Khmer source above.</small>
          </span>
        </div>
      )}
    </div>
  );
}

const IMAGE_EDITING_SERVICE_CONNECTED = false;

function ProfilePhotoStudio({
  photo,
  fileName,
  initialX,
  initialY,
  initialZoom,
  cropConfirmed,
  consentGiven,
  onConsentChange,
  onReplace,
  onRemove,
  onClose,
  onApply,
}: {
  photo: string;
  fileName: string;
  initialX: number;
  initialY: number;
  initialZoom: number;
  cropConfirmed: boolean;
  consentGiven: boolean;
  onConsentChange: (given: boolean) => void;
  /** Omitted when the studio is opened away from the upload field. */
  onReplace?: () => void;
  onRemove?: () => void;
  onClose: () => void;
  onApply: (crop: { x: number; y: number; zoom: number }) => void;
}) {
  const [view, setView] = useState<"original" | "edited">("edited");
  const [x, setX] = useState(initialX);
  const [y, setY] = useState(initialY);
  const [zoom, setZoom] = useState(initialZoom);
  const [outfit, setOutfit] = useState<"none" | "navy" | "charcoal">("navy");
  const [consent, setConsent] = useState(consentGiven);

  useEffect(() => {
    setX(initialX);
    setY(initialY);
    setZoom(initialZoom);
  }, [photo, initialX, initialY, initialZoom]);
  useEffect(() => setConsent(consentGiven), [consentGiven]);

  const pending = x !== initialX || y !== initialY || zoom !== initialZoom;

  const requestClose = () => {
    if (
      pending &&
      !window.confirm("You have a crop that is not applied yet. Discard it and close the studio?")
    )
      return;
    onClose();
  };

  const revertCrop = () => {
    setX(initialX);
    setY(initialY);
    setZoom(initialZoom);
    setOutfit("none");
    setView("original");
  };

  return (
    <Modal title="Profile Photo Studio" onClose={requestClose} wide>
      <div className="photo-studio">
        <div className="studio-notice">
          <Sparkles />
          <div>
            <b>Two separate things happen here — one is real, one is only a demo</b>
            <p>
              Crop and position are really saved to this CV and exported. The blazer is a visual
              demo overlay only. The candidate’s identity, face, skin tone, and facial features are
              never changed by either.
            </p>
          </div>
          <Badge tone="blue">NO AI SERVICE CONNECTED</Badge>
        </div>

        <div className="studio-layout">
          <div className="studio-viewer">
            <div className="studio-tabs" role="tablist">
              <button
                className={view === "original" ? "active" : ""}
                onClick={() => setView("original")}
                role="tab"
                aria-selected={view === "original"}
              >
                Original
              </button>
              <button
                className={view === "edited" ? "active" : ""}
                onClick={() => setView("edited")}
                role="tab"
                aria-selected={view === "edited"}
              >
                Edited preview
              </button>
            </div>

            <div className={`studio-canvas studio-${view === "original" ? "original" : "preview"}`}>
              <img
                src={photo}
                alt={
                  view === "original"
                    ? "Original candidate photo"
                    : "Edited crop preview of the candidate"
                }
                style={
                  view === "edited"
                    ? {
                        objectPosition: `${x}% ${y}%`,
                        transform: `scale(${zoom})`,
                      }
                    : undefined
                }
              />
              {view === "edited" && outfit !== "none" && (
                <div className={`blazer-preview blazer-${outfit}`} aria-hidden="true">
                  <span className="blazer-left" />
                  <span className="blazer-shirt" />
                  <span className="blazer-right" />
                </div>
              )}
              {view === "edited" && (
                <div className="crop-guide" aria-hidden="true">
                  <span />
                  <span />
                  <span />
                  <span />
                </div>
              )}
              <div className="studio-canvas-label">
                {view === "original"
                  ? "Original upload · never modified"
                  : outfit === "none"
                    ? "Crop preview · real"
                    : "Crop preview + demo outfit overlay (not exported)"}
              </div>
            </div>
            <p className="studio-file-name">{fileName}</p>
            <div className={`studio-apply-state ${pending ? "is-pending" : "is-applied"}`}>
              {pending ? (
                <>
                  <AlertCircle />
                  <span>
                    <b>Not applied yet</b>
                    <small>The CV still uses the last confirmed crop.</small>
                  </span>
                </>
              ) : (
                <>
                  <CircleCheckBig />
                  <span>
                    <b>{cropConfirmed ? "Crop confirmed for the CV" : "Original framing ready"}</b>
                    <small>The CV preview uses exactly this crop.</small>
                  </span>
                </>
              )}
            </div>
          </div>

          <aside className="studio-controls">
            <div className="studio-mode studio-mode-real">
              <div className="studio-mode-head">
                <Badge tone="success">REAL · SAVED TO CV</Badge>
                <h4>Crop &amp; position</h4>
              </div>
              <p>
                Position the original image inside the CV frame. Only these crop values are saved.
              </p>
              <div className="crop-controls">
                <Field label={`Horizontal position · ${Math.round(x)}%`}>
                  <input
                    type="range"
                    min="0"
                    max="100"
                    value={x}
                    onChange={(event) => {
                      setX(Number(event.target.value));
                      setView("edited");
                    }}
                  />
                </Field>
                <Field label={`Vertical position · ${Math.round(y)}%`}>
                  <input
                    type="range"
                    min="0"
                    max="100"
                    value={y}
                    onChange={(event) => {
                      setY(Number(event.target.value));
                      setView("edited");
                    }}
                  />
                </Field>
                <Field label={`Zoom · ${Math.round(zoom * 100)}%`}>
                  <input
                    type="range"
                    min="1"
                    max="1.6"
                    step=".05"
                    value={zoom}
                    onChange={(event) => {
                      setZoom(Number(event.target.value));
                      setView("edited");
                    }}
                  />
                </Field>
              </div>
              <div className="studio-safety">
                <CircleCheckBig />
                <span>
                  <b>Identity-safe workflow</b>
                  <small>The source image pixels remain unchanged.</small>
                </span>
              </div>
            </div>

            <div className="studio-mode studio-mode-demo">
              <div className="studio-mode-head">
                <Badge tone="blue">DEMO OVERLAY · NEVER SAVED</Badge>
                <h4>Professional outfit preview</h4>
              </div>
              <div className="outfit-options">
                <div>
                  <button
                    className={outfit === "none" ? "active" : ""}
                    onClick={() => {
                      setOutfit("none");
                      setView("edited");
                    }}
                  >
                    Original outfit
                  </button>
                  <button
                    className={outfit === "navy" ? "active" : ""}
                    onClick={() => {
                      setOutfit("navy");
                      setView("edited");
                    }}
                  >
                    Navy blazer
                  </button>
                  <button
                    className={outfit === "charcoal" ? "active" : ""}
                    onClick={() => {
                      setOutfit("charcoal");
                      setView("edited");
                    }}
                  >
                    Charcoal blazer
                  </button>
                </div>
                <small>
                  This is a CSS overlay, not AI image editing. It is never saved to the candidate
                  record or exported CV.
                </small>
              </div>
            </div>

            <div className="studio-consent">
              <div className="studio-mode-head">
                <Badge tone="warning">CONSENT REQUIRED</Badge>
                <h4>Sending a photo to an image-editing service</h4>
              </div>
              <label>
                <input
                  type="checkbox"
                  checked={consent}
                  onChange={(event) => {
                    setConsent(event.target.checked);
                    onConsentChange(event.target.checked);
                  }}
                />
                <span>
                  <b>The candidate has given consent</b>
                  <small>
                    I confirm this candidate agreed to have their photo sent to an external
                    image-editing service for CV preparation.
                  </small>
                </span>
              </label>
              <Button
                variant="secondary"
                icon={<WandSparkles size={16} />}
                disabled={!consent || !IMAGE_EDITING_SERVICE_CONNECTED}
                title={
                  IMAGE_EDITING_SERVICE_CONNECTED
                    ? consent
                      ? "Send to the connected image service"
                      : "Record the candidate's consent first"
                    : "No image-editing service is connected in this prototype"
                }
              >
                Send photo for AI editing
              </Button>
              <small className="studio-consent-note">
                {IMAGE_EDITING_SERVICE_CONNECTED
                  ? "This action is only available after consent is recorded."
                  : "No AI image-editing service is connected, so this action is disabled and cannot send the photo anywhere."}
              </small>
            </div>
          </aside>
        </div>

        <div className="studio-actions">
          <div>
            {onReplace && (
              <Button variant="secondary" icon={<Upload size={16} />} onClick={onReplace}>
                Replace photo
              </Button>
            )}
            {onRemove && (
              <Button variant="ghost" icon={<Trash2 size={16} />} onClick={onRemove}>
                Remove photo
              </Button>
            )}
            <Button variant="ghost" icon={<RotateCcw size={16} />} onClick={revertCrop}>
              Revert crop
            </Button>
          </div>
          <div className="studio-use-action">
            <small>
              Only a confirmed crop reaches the CV preview and export. The demo outfit is excluded.
            </small>
            <Button
              variant="success"
              icon={<Check size={16} />}
              onClick={() => onApply({ x, y, zoom })}
            >
              Confirm edited photo
            </Button>
          </div>
        </div>
      </div>
    </Modal>
  );
}

function ExperienceCard({
  experience,
  index,
  onUpdate,
  onSourceChange,
  onRemove,
  onEnhance,
  loading,
  autoTranslate,
}: any) {
  const currentSource = experience.descriptionKm.trim();
  const resultIsBound = Boolean(currentSource) && experience.sourceSnapshot === currentSource;
  const visibleResult = resultIsBound ? experience.descriptionEn : "";
  const hasUnlinkedResult = Boolean(experience.descriptionEn.trim()) && !resultIsBound;
  const state = loading
    ? "loading"
    : hasUnlinkedResult
      ? "unlinked"
      : experience.translationState === "error"
        ? "error"
        : visibleResult
          ? experience.approved
            ? "approved"
            : "success"
          : "empty";

  const updateSource = (descriptionKm: string) => {
    onSourceChange();
    onUpdate({
      descriptionKm,
      // Editing the Khmer source unlinks any English result but must never delete
      // work the volunteer typed — the unlinked panel offers Link or Discard.
      approved: false,
      translationState: experience.descriptionEn.trim() ? experience.translationState : "idle",
      sourceSnapshot: "",
      translationError: "",
      isDemoOutput: false,
      resultType: experience.resultType,
    });
  };

  return (
    <div className="repeat-card">
      <div className="repeat-head">
        <div>
          <span>EXPERIENCE {index + 1}</span>
          <h3>{experience.titleEn || experience.titleKm || "Untitled experience"}</h3>
        </div>
        <button className="icon-btn danger" onClick={onRemove} aria-label="Remove">
          <Trash2 size={17} />
        </button>
      </div>
      <div className="form-grid three">
        <Field label="Job title in Khmer">
          <Input
            value={experience.titleKm}
            onChange={(e) => onUpdate({ titleKm: e.target.value })}
          />
        </Field>
        <Field label="Company name">
          <Input
            value={experience.company}
            onChange={(e) => onUpdate({ company: e.target.value })}
          />
        </Field>
        <Field label="Location">
          <Input
            value={experience.location}
            onChange={(e) => onUpdate({ location: e.target.value })}
          />
        </Field>
        <Field label="Start month / year">
          <Input
            value={experience.start}
            onChange={(e) => onUpdate({ start: e.target.value })}
            placeholder="2024 or Jan 2024"
          />
        </Field>
        <Field label="End month / year">
          <Input
            disabled={experience.current}
            value={experience.current ? "Present" : experience.end}
            onChange={(e) => onUpdate({ end: e.target.value })}
          />
        </Field>
        <label className="check-field">
          <input
            type="checkbox"
            checked={experience.current}
            onChange={(e) => onUpdate({ current: e.target.checked })}
          />
          <span>
            <b>Currently working</b>
            <small>កំពុងធ្វើការបច្ចុប្បន្ន</small>
          </span>
        </label>
      </div>
      <div className="translation-workspace">
        <div>
          <Field label="Original Khmer description">
            <Textarea
              rows={5}
              value={experience.descriptionKm}
              onChange={(e) => updateSource(e.target.value)}
              onBlur={() => {
                if (
                  autoTranslate &&
                  experience.descriptionKm.trim() &&
                  !experience.descriptionEn.trim()
                )
                  onEnhance();
              }}
              placeholder="សរសេរពិពណ៌នាខ្លីៗជាភាសាខ្មែរ..."
            />
          </Field>
          <small className="source-binding-note">
            This source is linked only to Experience {index + 1}.
          </small>
        </div>
        <div className="translate-arrow">
          <ChevronRight />
        </div>
        <div>
          <div className="ai-result-label">
            <span>
              <Sparkles size={15} /> English result for Experience {index + 1}
            </span>
            {state === "approved" ? (
              <Badge tone="success">Approved</Badge>
            ) : state === "loading" ? (
              <Badge tone="blue">Generating</Badge>
            ) : state === "unlinked" ? (
              <Badge tone="warning">Not linked</Badge>
            ) : state === "error" ? (
              <Badge tone="danger">Sample unavailable</Badge>
            ) : state === "success" ? (
              <Badge tone="warning">Needs review</Badge>
            ) : (
              <Badge>Empty</Badge>
            )}
          </div>
          {state === "loading" ? (
            <div className="ai-state ai-state-loading" aria-live="polite">
              <LoaderCircle className="spin" />
              <span>
                <b>Generating English</b>
                <small>Nothing is written until the result passes every check.</small>
              </span>
            </div>
          ) : state === "unlinked" ? (
            <div className="ai-result-stack">
              <div className="ai-state ai-state-error" role="alert">
                <AlertCircle />
                <span>
                  <b>This English text is not linked to the current Khmer source</b>
                  <small>
                    It is stored but hidden from the CV preview and export until a volunteer links
                    it to this exact Khmer description.
                  </small>
                </span>
              </div>
              <blockquote className="legacy-result">{experience.descriptionEn}</blockquote>
              <div className="legacy-actions">
                <Button
                  variant="secondary"
                  icon={<Check size={15} />}
                  onClick={() =>
                    onUpdate({
                      sourceSnapshot: currentSource,
                      approved: false,
                      translationState: "success",
                      translationError: "",
                      isDemoOutput:
                        Boolean(experience.generatedSample) &&
                        experience.descriptionEn === experience.generatedSample,
                      resultType: experience.isDemoOutput ? "prototype" : experience.resultType,
                    })
                  }
                >
                  Link to current Khmer source
                </Button>
                <Button
                  variant="ghost"
                  icon={<Trash2 size={15} />}
                  onClick={() =>
                    onUpdate({
                      descriptionEn: "",
                      approved: false,
                      translationState: "idle",
                      sourceSnapshot: "",
                      generatedSample: "",
                      translationError: "",
                      isDemoOutput: false,
                      resultType: "manual",
                    })
                  }
                >
                  Discard English
                </Button>
              </div>
            </div>
          ) : state === "error" ? (
            <div className="ai-result-stack">
              <div className="ai-state ai-state-error" role="alert">
                <AlertCircle />
                <span>
                  <b>Sample output unavailable</b>
                  <small>{experience.translationError}</small>
                </span>
              </div>
              <Field label="Manual English result">
                <Textarea
                  rows={4}
                  value={visibleResult}
                  placeholder="Enter an English result that matches only the Khmer source shown on the left."
                  onChange={(e) =>
                    onUpdate({
                      descriptionEn: e.target.value,
                      approved: false,
                      translationState: "success",
                      sourceSnapshot: currentSource,
                      translationError: "",
                      isDemoOutput: false,
                      resultType: "manual",
                    })
                  }
                />
              </Field>
            </div>
          ) : visibleResult ? (
            <div className="ai-result-stack">
              <div
                className={`ai-provenance ${
                  experience.resultType === "ai"
                    ? "ai"
                    : experience.isDemoOutput
                      ? "sample"
                      : "manual"
                }`}
              >
                {experience.resultType === "ai" ? (
                  <>
                    <Sparkles /> AI generated · verify every fact before approving
                  </>
                ) : experience.isDemoOutput ? (
                  <>
                    <Sparkles /> Prototype sample output · matched to this Khmer source
                  </>
                ) : (
                  <>
                    <Pencil /> Volunteer-edited English
                  </>
                )}
              </div>
              <Textarea
                rows={5}
                value={visibleResult}
                onChange={(e) =>
                  onUpdate({
                    descriptionEn: e.target.value,
                    approved: false,
                    translationState: "success",
                    sourceSnapshot: currentSource,
                    translationError: "",
                    isDemoOutput: false,
                    resultType: "manual",
                  })
                }
              />
              {state === "approved" ? (
                <div className="ai-state ai-state-approved">
                  <CircleCheckBig />
                  <span>
                    <b>Approved by volunteer</b>
                    <small>This English result is ready for the CV preview.</small>
                  </span>
                </div>
              ) : (
                <div className="ai-state ai-state-review">
                  <AlertCircle />
                  <span>
                    <b>Needs volunteer review</b>
                    <small>Check accuracy before approving this result.</small>
                  </span>
                </div>
              )}
            </div>
          ) : (
            <>
              <div className="ai-empty">
                <WandSparkles />
                <span>
                  {currentSource
                    ? "Ready to generate English for this exact Khmer source. Any result is labelled until a volunteer approves it."
                    : "Enter a Khmer description first. No English result is attached yet."}
                </span>
              </div>
              {currentSource && (
                <Field label="Manual English result (optional)">
                  <Textarea
                    rows={4}
                    value={visibleResult}
                    placeholder="Type the English yourself if no sample is needed. It must be approved before use."
                    onChange={(e) =>
                      onUpdate({
                        descriptionEn: e.target.value,
                        approved: false,
                        translationState: "success",
                        sourceSnapshot: currentSource,
                        translationError: "",
                        isDemoOutput: false,
                        resultType: "manual",
                      })
                    }
                  />
                </Field>
              )}
            </>
          )}
        </div>
      </div>
      <div className="ai-actions">
        <Button loading={loading} icon={<WandSparkles size={16} />} onClick={onEnhance}>
          {visibleResult ? "Generate again" : "Generate English"}
        </Button>
        <Button
          variant="ghost"
          icon={<RotateCcw size={16} />}
          disabled={
            !experience.generatedSample || experience.sourceSnapshot !== currentSource || loading
          }
          onClick={() =>
            onUpdate({
              descriptionEn: experience.generatedSample,
              approved: false,
              translationState: "success",
              translationError: "",
              isDemoOutput: true,
              resultType: "prototype",
            })
          }
        >
          Restore matched sample
        </Button>
        <Button
          variant={experience.approved ? "success" : "secondary"}
          icon={<Check size={16} />}
          disabled={!visibleResult || loading}
          onClick={() => onUpdate({ approved: true })}
        >
          {experience.approved ? "Approved" : "Approve result"}
        </Button>
      </div>
    </div>
  );
}

/** Khmer script (letters and symbols): the trigger for in-place translation. */
const KHMER_TEXT = /[\u1780-\u17ff\u19e0-\u19ff]/;

type EducationKind = "institution" | "field" | "description";

const educationBindingKey = (educationId: string, kind: EducationKind) =>
  `education:${educationId}:${kind}`;

/**
 * One single-language education field with its translation row.
 *
 * The box holds whatever the volunteer typed — Khmer first, then the English
 * that replaced it. A saved binding means the Khmer original still exists, so
 * "Show original" and "Restore Khmer" can always bring it back.
 */
function EducationField({
  kind,
  label,
  value,
  binding,
  aiReady,
  loading,
  error,
  onChange,
  onTranslate,
  onRestore,
}: {
  kind: EducationKind;
  label: string;
  value: string;
  binding?: TranslationBinding;
  aiReady: boolean;
  loading: boolean;
  error: string;
  onChange: (value: string) => void;
  onTranslate: (kind: EducationKind) => void;
  onRestore: (kind: EducationKind) => void;
}) {
  const [showOriginal, setShowOriginal] = useState(false);
  const snapshot = binding?.sourceSnapshot ?? "";
  const hasKhmer = KHMER_TEXT.test(value);
  return (
    <div className="edu-field">
      <Field label={label}>
        <Input
          value={value}
          onChange={(event) => onChange(event.target.value)}
          onBlur={() => {
            // Same rule as the contact fields: an empty gap is filled, a typed
            // English value and a linked field are never overwritten.
            if (!aiReady || loading || snapshot || !hasKhmer) return;
            onTranslate(kind);
          }}
        />
      </Field>
      <div className="edu-translate">
        {loading ? (
          <span className="edu-translate-note">
            <LoaderCircle size={12} className="spin" /> Translating…
          </span>
        ) : snapshot ? (
          <>
            <span className="edu-translate-note is-ok">English saved</span>
            <button
              type="button"
              className="edu-link"
              onClick={() => setShowOriginal(!showOriginal)}
            >
              {showOriginal ? "Hide original" : "Show original"}
            </button>
            <button type="button" className="edu-link" onClick={() => onRestore(kind)}>
              Restore Khmer
            </button>
          </>
        ) : hasKhmer && aiReady ? (
          <button type="button" className="edu-link" onClick={() => onTranslate(kind)}>
            <Languages size={13} /> Translate to English
          </button>
        ) : null}
        {showOriginal && snapshot && <span className="edu-original">{snapshot}</span>}
        {error && <span className="edu-translate-note is-error">{error}</span>}
      </div>
    </div>
  );
}

function EducationCard({
  education,
  index,
  onUpdate,
  onRemove,
  bindings,
  aiReady,
  state,
  onTranslate,
  onRestore,
}: any) {
  const bindingFor = (kind: EducationKind): TranslationBinding | undefined =>
    bindings?.[educationBindingKey(education.id, kind)];
  const loadingFor = (kind: EducationKind) =>
    Boolean(state?.[educationBindingKey(education.id, kind)]?.loading);
  const errorFor = (kind: EducationKind) =>
    String(state?.[educationBindingKey(education.id, kind)]?.error ?? "");
  return (
    <div className="repeat-card">
      <div className="repeat-head">
        <div>
          <span>EDUCATION {index + 1}</span>
          <h3>{education.institution || "New education record"}</h3>
        </div>
        <button className="icon-btn danger" onClick={onRemove}>
          <Trash2 size={17} />
        </button>
      </div>
      <div className="form-grid three">
        <EducationField
          kind="institution"
          label="School or institution"
          value={education.institution}
          binding={bindingFor("institution")}
          aiReady={aiReady}
          loading={loadingFor("institution")}
          error={errorFor("institution")}
          onChange={(value: string) => onUpdate({ institution: value })}
          onTranslate={onTranslate}
          onRestore={onRestore}
        />
        <div className="edu-field">
          <Field label="Education level">
            <Select value={education.level} onChange={(e) => onUpdate({ level: e.target.value })}>
              <option value="">Select level</option>
              <option>Primary School</option>
              <option>Grade 9</option>
              <option>Grade 12</option>
              <option>Vocational Training</option>
              <option>University</option>
              <option>Short Course</option>
            </Select>
          </Field>
        </div>
        <EducationField
          kind="field"
          label="Field of study (optional)"
          value={education.field}
          binding={bindingFor("field")}
          aiReady={aiReady}
          loading={loadingFor("field")}
          error={errorFor("field")}
          onChange={(value: string) => onUpdate({ field: value })}
          onTranslate={onTranslate}
          onRestore={onRestore}
        />
        <Field label="Start year">
          <Input value={education.start} onChange={(e) => onUpdate({ start: e.target.value })} />
        </Field>
        <Field label="End year">
          <Input value={education.end} onChange={(e) => onUpdate({ end: e.target.value })} />
        </Field>
        <EducationField
          kind="description"
          label="Description (optional)"
          value={education.description}
          binding={bindingFor("description")}
          aiReady={aiReady}
          loading={loadingFor("description")}
          error={errorFor("description")}
          onChange={(value: string) => onUpdate({ description: value })}
          onTranslate={onTranslate}
          onRestore={onRestore}
        />
      </div>
    </div>
  );
}

function SkillsStep({
  candidate,
  patch,
  updateList,
  removeItem,
  onWriteAboutMe,
  enriching,
  enrichMessage,
  canEnrich,
}: any) {
  const [custom, setCustom] = useState("");
  const suggested = [
    "Communication",
    "Teamwork",
    "Responsibility",
    "Time Management",
    "Problem-Solving",
    "Attention to Detail",
    "Adaptability",
  ];
  const addSkill = (skill: string) => {
    if (skill && !candidate.skillsEn.includes(skill))
      patch({ skillsEn: [...candidate.skillsEn, skill] });
    setCustom("");
  };
  return (
    <div className="stack">
      <div className="skill-builder">
        <h3>ជំនាញ / Skills</h3>
        <p>Select suggested skills or add only skills confirmed by the candidate.</p>
        <div className="chips">
          {suggested.map((skill) => (
            <button
              className={candidate.skillsEn.includes(skill) ? "selected" : ""}
              onClick={() =>
                candidate.skillsEn.includes(skill)
                  ? patch({ skillsEn: candidate.skillsEn.filter((s: string) => s !== skill) })
                  : addSkill(skill)
              }
              key={skill}
            >
              {candidate.skillsEn.includes(skill) && <Check size={14} />}
              {skill}
            </button>
          ))}
        </div>
        <div className="inline-add">
          <Input
            value={custom}
            onChange={(e) => setCustom(e.target.value)}
            placeholder="English skill, confirmed with the candidate"
          />
          <Button
            variant="secondary"
            icon={<Plus size={16} />}
            onClick={() => addSkill(custom.trim())}
            disabled={!custom.trim()}
          >
            Add English skill
          </Button>
        </div>
        <small className="source-binding-note">
          Keywords are typed or imported. The sentence below them may be written by AI from the jobs
          above, then edited by hand.
        </small>
        <div className="selected-skills">
          {candidate.skillsEn.map((skill: string) => (
            <Badge key={skill} tone="blue">
              {skill}
              <button
                onClick={() =>
                  patch({ skillsEn: candidate.skillsEn.filter((s: string) => s !== skill) })
                }
              >
                ×
              </button>
            </Badge>
          ))}
        </div>
        <Field
          label="How these skills were used (optional)"
          hint="One sentence under the keyword list. Medium/High can write it from the jobs above; edit it freely."
        >
          <Textarea
            value={candidate.skillsNoteEn ?? ""}
            rows={2}
            onChange={(event) => patch({ skillsNoteEn: event.target.value })}
            placeholder="Worked in a team of eight on a factory line and kept the daily record accurate."
          />
        </Field>
        <div className="about-ai-head">
          <Button
            variant="secondary"
            icon={<Sparkles size={15} />}
            loading={enriching}
            disabled={!canEnrich || enriching}
            onClick={onWriteAboutMe}
            title="Writes About me and this sentence from the CV facts"
          >
            Write with AI
          </Button>
          <div className="segmented" aria-label="CV detail level">
            {(["low", "medium", "high"] as const).map((level) => (
              <button
                type="button"
                key={level}
                className={(candidate.detailLevel ?? "low") === level ? "active" : ""}
                onClick={() => patch({ detailLevel: level })}
              >
                {level === "low" ? "Low" : level === "medium" ? "Medium" : "High"}
              </button>
            ))}
          </div>
        </div>
        {enrichMessage && (
          <small className="export-download-note" role="status">
            {enrichMessage}
          </small>
        )}
      </div>
      <div className="skill-builder">
        <div className="repeat-head">
          <div>
            <h3>ភាសា / Languages</h3>
            <p>Never infer proficiency from nationality or work history.</p>
          </div>
          <Button
            variant="secondary"
            icon={<Plus size={16} />}
            onClick={() =>
              patch({
                languages: [...candidate.languages, { id: uid(), name: "", proficiency: "Basic" }],
              })
            }
          >
            Add language
          </Button>
        </div>
        {candidate.languages.map((language: any) => (
          <div className="language-row" key={language.id}>
            <Input
              value={language.name}
              onChange={(e) => updateList("languages", language.id, { name: e.target.value })}
              placeholder="Language"
            />
            <Select
              value={language.proficiency}
              onChange={(e) =>
                updateList("languages", language.id, { proficiency: e.target.value })
              }
            >
              {["Native", "Basic", "Intermediate", "Advanced", "Fluent"].map((level) => (
                <option key={level}>{level}</option>
              ))}
            </Select>
            <button
              className="icon-btn danger"
              onClick={() => removeItem("languages", language.id)}
            >
              <Trash2 size={17} />
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

function CertificateCard({
  certificate,
  index,
  onUpdate,
  onRemove,
  uploadCertificate,
  onRemoveCertificateFile,
  onRestoreCertificate,
  onCropCertificate,
  candidateId,
}: any) {
  const fileRef = useRef<HTMLInputElement>(null);
  const [uploadError, setUploadError] = useState("");
  const [cropMessage, setCleanMessage] = useState("");
  const [cleaning, setCleaning] = useState(false);
  const [cropSrc, setCropSrc] = useState("");
  const [cropApplying, setCropApplying] = useState(false);
  const [showOriginal, setShowOriginal] = useState(false);
  const [remotePreview, setRemotePreview] = useState("");

  // Server files have no data URL on the candidate, so the card fetches the
  // current (cleaned) image — and the saved original — to show what changed.
  useEffect(() => {
    let alive = true;
    const fileId = showOriginal ? certificate.originalFileId : certificate.fileId;
    if (!candidateId || !fileId || certificate.preview) {
      setRemotePreview("");
      return;
    }
    api
      .fileDataUrl(candidateId, fileId)
      .then((url) => {
        if (alive) setRemotePreview(url ?? "");
      })
      .catch(() => {
        if (alive) setRemotePreview("");
      });
    return () => {
      alive = false;
    };
  }, [
    candidateId,
    certificate.fileId,
    certificate.originalFileId,
    certificate.preview,
    showOriginal,
  ]);

  const preview = certificate.preview || remotePreview;
  const canCompare = Boolean(certificate.originalFileId);
  const [uploadStatus, setUploadStatus] = useState<"idle" | "reading" | "ready">(
    certificate.fileName ? "ready" : "idle",
  );

  const selectCertificate = async (file?: File) => {
    if (!file) return;
    setUploadError("");
    if (!CERTIFICATE_FILE_TYPES.includes(file.type)) {
      setUploadStatus(certificate.fileName ? "ready" : "idle");
      setUploadError(`“${file.name}” is not supported. Choose a JPG, PNG, WebP, or PDF file.`);
      return;
    }
    if (file.size > CERTIFICATE_MAX_BYTES) {
      setUploadStatus(certificate.fileName ? "ready" : "idle");
      setUploadError(
        `“${file.name}” is ${formatFileSize(file.size)}. Choose a certificate no larger than 4 MB.`,
      );
      return;
    }
    if (uploadCertificate) {
      setUploadStatus("reading");
      const result = await uploadCertificate(certificate.id, file);
      setUploadStatus(result ? "ready" : certificate.fileName ? "ready" : "idle");
      if (!result) {
        setUploadError(
          "The file was not stored on the local server. The CV text was saved, but no file was attached.",
        );
      }
      return;
    }
    setUploadStatus("reading");
    // Downscaled on purpose: six certificates now live inside browser storage,
    // which has a ~5 MB budget.
    const preview = await readCertificatePreview(file);
    onUpdate({
      fileName: file.name,
      fileType: file.type,
      fileSize: file.size,
      preview: preview ?? undefined,
      confirmed: true,
    });
    setUploadStatus("ready");
  };

  const removeCertificateFile = async () => {
    if (onRemoveCertificateFile && certificate.fileId) {
      const removed = await onRemoveCertificateFile(certificate.fileId);
      if (!removed) return;
      setUploadError("");
      setUploadStatus("idle");
      if (fileRef.current) fileRef.current.value = "";
      return;
    }
    onUpdate({
      fileName: undefined,
      fileType: undefined,
      fileSize: undefined,
      preview: undefined,
      confirmed: false,
    });
    setUploadError("");
    setUploadStatus("idle");
    if (fileRef.current) fileRef.current.value = "";
  };

  return (
    <div className="repeat-card">
      <div className="repeat-head">
        <div>
          <span>CERTIFICATE {index + 1}</span>
          <h3>{certificate.name || certificate.fileName || "New certificate"}</h3>
        </div>
        <button className="icon-btn danger" onClick={onRemove}>
          <Trash2 size={17} />
        </button>
      </div>
      <div className="certificate-layout">
        <div className="certificate-upload">
          <input
            ref={fileRef}
            hidden
            type="file"
            accept="image/png,image/jpeg,image/webp,application/pdf"
            onChange={(event) => {
              selectCertificate(event.target.files?.[0]);
              event.currentTarget.value = "";
            }}
          />
          <button
            type="button"
            className={`file-drop ${uploadError ? "has-error" : ""}`}
            onClick={() => fileRef.current?.click()}
            aria-label={
              certificate.fileName ? "Replace certificate file" : "Choose certificate file"
            }
          >
            {uploadStatus === "reading" ? (
              <div className="upload-placeholder">
                <LoaderCircle className="spin" />
                <b>Reading document…</b>
                <span>Preparing a local preview</span>
              </div>
            ) : preview ? (
              <>
                <img src={preview} alt="Selected certificate preview" />
                <span className="preview-overlay">
                  {showOriginal ? "Original scan" : "Click to replace"}
                </span>
              </>
            ) : certificate.fileName ? (
              <div className="document-preview">
                {certificate.fileType === "application/pdf" ? <FileText /> : <FileImage />}
                <b>
                  {certificate.fileType === "application/pdf"
                    ? "PDF document"
                    : "No preview available"}
                </b>
                <span>Click to replace</span>
              </div>
            ) : (
              <div className="upload-placeholder">
                <FileImage />
                <b>Choose certificate</b>
                <span>Click to browse files</span>
              </div>
            )}
          </button>

          {canCompare && certificate.fileName && (
            <div className="certificate-compare">
              <span>{showOriginal ? "Showing the original scan" : "Showing the cropped scan"}</span>
              <div className="segmented">
                <button
                  type="button"
                  className={showOriginal ? "active" : ""}
                  onClick={() => setShowOriginal(true)}
                >
                  Original
                </button>
                <button
                  type="button"
                  className={!showOriginal ? "active" : ""}
                  onClick={() => setShowOriginal(false)}
                >
                  Cleaned
                </button>
              </div>
            </div>
          )}
          {cropMessage && (
            <div className="clean-message" role="status">
              <CircleCheckBig />
              <span>{cropMessage}</span>
            </div>
          )}
          {certificate.fileName && (
            <div className="selected-file certificate-file-meta">
              <div className="selected-file-icon">
                {certificate.fileType === "application/pdf" ? <FileText /> : <FileImage />}
              </div>
              <div>
                <b>{certificate.fileName}</b>
                <span>
                  {formatFileType(certificate.fileType)} · {formatFileSize(certificate.fileSize)}
                </span>
              </div>
              <Badge tone="success">
                <CircleCheckBig /> Attached
              </Badge>
            </div>
          )}

          {uploadError && (
            <div className="upload-error" role="alert">
              <AlertCircle />
              <span>{uploadError}</span>
            </div>
          )}

          <div className="upload-requirements">
            <b>Accepted files</b>
            <span>JPG, PNG, WebP, or PDF · Maximum 4 MB · four per page</span>
          </div>

          {certificate.fileName && (
            <div className="upload-actions">
              <Button
                variant="secondary"
                icon={<Upload size={15} />}
                onClick={() => fileRef.current?.click()}
              >
                Replace
              </Button>
              <Button variant="ghost" icon={<Trash2 size={15} />} onClick={removeCertificateFile}>
                Remove
              </Button>
              {onRestoreCertificate && certificate.originalFileId && (
                <Button
                  variant="ghost"
                  icon={<RotateCcw size={15} />}
                  disabled={cleaning}
                  onClick={async () => {
                    setCleaning(true);
                    setUploadError("");
                    setCleanMessage("");
                    const message = await onRestoreCertificate(certificate.id);
                    setCleaning(false);
                    setCleanMessage(message || "");
                    setShowOriginal(false);
                  }}
                  title="Put the uploaded scan back"
                >
                  Restore original
                </Button>
              )}
              {certificate.fileType !== "application/pdf" && (
                <Button
                  variant="secondary"
                  icon={<Crop size={15} />}
                  disabled={cleaning}
                  onClick={async () => {
                    if (preview) {
                      setCropSrc(preview);
                      return;
                    }
                    if (candidateId && certificate.fileId) {
                      const url = await api.fileDataUrl(candidateId, certificate.fileId);
                      if (url) setCropSrc(url);
                    }
                  }}
                  title="Drag a free crop around the certificate"
                >
                  Crop
                </Button>
              )}
            </div>
          )}
        </div>
        <div className="form-grid">
          <Field label="Course / certificate name" hint="Prints as one line under Short courses.">
            <Input
              value={certificate.name}
              onChange={(e) => onUpdate({ name: e.target.value, confirmed: false })}
              placeholder="Example: Basic Microsoft Word and Excel"
            />
          </Field>
          <Field label="Date">
            <Input
              value={certificate.date}
              onChange={(e) => onUpdate({ date: e.target.value, confirmed: false })}
              placeholder="2023 or 12 October 2014"
            />
          </Field>
          <Field label="Provider / school">
            <Input
              value={certificate.organization}
              onChange={(e) => onUpdate({ organization: e.target.value, confirmed: false })}
              placeholder="HRCC, ITI, Hangang School…"
            />
          </Field>
          <div className="extraction-demo-note">
            <FileImage />
            <span>
              <b>The image is not the text</b>
              <small>
                Name, date and provider print in the CV's Short courses list. The uploaded file
                appears on its own certificate page, four per sheet.
              </small>
            </span>
          </div>
        </div>
      </div>
      <CropDialog
        open={Boolean(cropSrc)}
        src={cropSrc}
        title="Crop certificate"
        applying={cropApplying}
        onCancel={() => setCropSrc("")}
        onApply={async ({ blob, dataUrl }) => {
          setCropApplying(true);
          if (onCropCertificate) {
            const message = await onCropCertificate(certificate.id, blob);
            setCleanMessage(message || "");
          } else {
            onUpdate({
              preview: dataUrl,
              fileName: `${certificate.name || "certificate"}-crop.jpg`,
              fileType: "image/jpeg",
              fileSize: blob.size,
              confirmed: true,
            });
          }
          setCropApplying(false);
          setCropSrc("");
          setShowOriginal(false);
        }}
      />
    </div>
  );
}

function ReferenceCard({ reference, index, onUpdate, onRemove }: any) {
  return (
    <div className="repeat-card">
      <div className="repeat-head">
        <div>
          <span>REFERENCE {index + 1}</span>
          <h3>{reference.name || "New reference"}</h3>
        </div>
        <button className="icon-btn danger" onClick={onRemove}>
          <Trash2 size={17} />
        </button>
      </div>
      <div className="form-grid">
        <Field label="Reference name">
          <Input value={reference.name} onChange={(e) => onUpdate({ name: e.target.value })} />
        </Field>
        <Field
          label="Position / organization / relationship"
          hint="One line: job title, employer, and how they know the candidate."
        >
          <Input
            value={reference.relationship}
            onChange={(e) =>
              // The organization lives in the same line now, so the legacy column
              // must not survive and keep printing an old employer.
              onUpdate({ relationship: e.target.value, organization: "" })
            }
            placeholder="Example: Supervisor, Tonle Support Center"
          />
        </Field>
        <Field label="Phone number">
          <Input value={reference.phone} onChange={(e) => onUpdate({ phone: e.target.value })} />
        </Field>
        <Field label="Email (optional)">
          <Input value={reference.email} onChange={(e) => onUpdate({ email: e.target.value })} />
        </Field>
      </div>
    </div>
  );
}

function ReviewStep({ candidate, patch, aiNote }: any) {
  const approvals = candidate.reviewApprovals ?? {};
  const readyExperiences = candidate.experiences.filter(
    (experience: Experience) =>
      experience.descriptionEn && experience.sourceSnapshot === experience.descriptionKm.trim(),
  );
  const contactPairs = [
    {
      key: "contact-name",
      label: "Candidate name",
      source: candidate.nameKm,
      result: candidate.nameEn,
      restore: candidate.nameEn,
      // The name policy is owned by the backend seam: a name may be romanised,
      // but the spelling is always the candidate's to confirm.
      note:
        candidate.translations?.["contact-name"]?.resultType === "ai"
          ? "AI romanised · confirm the spelling with the candidate"
          : candidate.translations?.["contact-name"]?.resultType === "prototype"
            ? "Prototype spelling · confirm with the candidate"
            : "Typed by the volunteer · confirm the spelling",
      field: "nameEn",
    },
    {
      key: "contact-position",
      label: "Position applied for",
      source: candidate.positionKm,
      result: candidate.positionEn,
      restore: candidate.positionEn,
      note:
        candidate.translations?.["contact-position"]?.resultType === "ai"
          ? "AI generated · verify every fact"
          : candidate.translations?.["contact-position"]?.isDemoOutput
            ? "Prototype sample matched only to this Khmer source"
            : "Volunteer-entered English",
      field: "positionEn",
    },
    {
      key: "contact-address",
      label: "Address",
      source: candidate.addressKm,
      result: candidate.addressEn,
      restore: candidate.addressEn,
      note:
        candidate.translations?.["contact-address"]?.resultType === "ai"
          ? "AI generated · verify every fact"
          : candidate.translations?.["contact-address"]?.isDemoOutput
            ? "Prototype sample matched only to this Khmer source"
            : "Volunteer-entered English",
      field: "addressEn",
    },
    {
      key: "contact-profile",
      label: "About me",
      source: candidate.profileKm,
      result: candidate.profileEn,
      restore: candidate.profileEn,
      note:
        candidate.translations?.["contact-profile"]?.resultType === "ai"
          ? "AI generated · verify every fact"
          : candidate.translations?.["contact-profile"]?.isDemoOutput
            ? "Prototype sample matched only to this Khmer source"
            : "Volunteer-entered English",
      field: "profileEn",
    },
  ];

  const contactReady = (pair: (typeof contactPairs)[number]) =>
    Boolean(pair.source && pair.result) &&
    candidate.translations?.[pair.key]?.sourceSnapshot === pair.source.trim();

  const approveReady = () =>
    patch({
      experiences: candidate.experiences.map((experience: Experience) => ({
        ...experience,
        approved:
          experience.descriptionEn && experience.sourceSnapshot === experience.descriptionKm.trim()
            ? true
            : experience.approved,
      })),
      reviewApprovals: {
        ...approvals,
        ...Object.fromEntries(
          contactPairs.filter((pair) => contactReady(pair)).map((pair) => [pair.key, true]),
        ),
      },
    });

  return (
    <div className="review">
      <div className="disclaimer">
        <AlertCircle />
        <div>
          <b>{aiNote || "Every generated result needs volunteer review."}</b>
          <p>
            Each English result below is bound to the Khmer source beside it. Generated samples
            remain “Needs review” until a volunteer approves them.
          </p>
        </div>
        <Button
          variant="primary"
          onClick={approveReady}
          icon={<Check size={16} />}
          disabled={!readyExperiences.length && !contactPairs.some((pair) => pair.result)}
        >
          Approve all ready
        </Button>
      </div>

      <ReviewSection
        title="Contact"
        subtitle="Names use volunteer-confirmed spelling and are never automatically translated."
      >
        {contactPairs.map((pair) => (
          <ReviewPair
            key={pair.key}
            pairKey={pair.key}
            label={pair.label}
            source={pair.source}
            result={pair.result}
            restoreValue={pair.restore}
            approved={Boolean(approvals[pair.key])}
            provenance={pair.note}
            onCommit={(value, approved) =>
              patch({
                [pair.field]: value,
                translations: {
                  ...(candidate.translations ?? {}),
                  [pair.key]: {
                    sourceSnapshot: pair.source.trim(),
                    generatedSample: candidate.translations?.[pair.key]?.generatedSample ?? "",
                    state: value.trim() ? "success" : "idle",
                    error: "",
                    isDemoOutput:
                      Boolean(candidate.translations?.[pair.key]?.isDemoOutput) &&
                      value === candidate.translations?.[pair.key]?.generatedSample,
                    // Approving in the review screen is not an edit: keep the
                    // provenance the field already had instead of defaulting to
                    // "manual" and erasing that this text came from a model.
                    resultType:
                      value === pair.result
                        ? (candidate.translations?.[pair.key]?.resultType ?? "manual")
                        : Boolean(value) &&
                            value === candidate.translations?.[pair.key]?.generatedSample
                          ? "prototype"
                          : "manual",
                  },
                },
                reviewApprovals: { ...approvals, [pair.key]: approved },
              })
            }
          />
        ))}
      </ReviewSection>

      <ReviewSection
        title="Work Experience"
        subtitle="Every experience keeps its own source, result, and approval state."
      >
        {candidate.experiences.length ? (
          candidate.experiences.map((experience: Experience, index: number) => {
            const source = experience.descriptionKm.trim();
            const isBound = Boolean(source) && experience.sourceSnapshot === source;
            return (
              <ReviewPair
                key={experience.id}
                pairKey={experience.id}
                label={`Experience ${index + 1} · ${experience.titleEn || experience.titleKm || "Untitled"}`}
                source={source}
                result={isBound ? experience.descriptionEn : ""}
                restoreValue={isBound ? experience.generatedSample || experience.descriptionEn : ""}
                approved={isBound && experience.approved}
                error={
                  experience.translationState === "error"
                    ? experience.translationError
                    : !isBound && experience.descriptionEn
                      ? "This English text is not linked to the current Khmer source and is hidden."
                      : ""
                }
                provenance={
                  experience.resultType === "ai"
                    ? "AI generated · verify every fact"
                    : experience.isDemoOutput
                      ? "Matched prototype sample"
                      : "Volunteer-edited English"
                }
                onCommit={(value, approved) =>
                  patch({
                    experiences: candidate.experiences.map((item: Experience) =>
                      item.id === experience.id
                        ? {
                            ...item,
                            descriptionEn: value,
                            approved,
                            translationState: value ? "success" : "idle",
                            sourceSnapshot: value ? source : "",
                            translationError: "",
                            isDemoOutput: Boolean(value) && value === experience.generatedSample,
                            // Approving without editing keeps the real provenance;
                            // only an actual edit makes it the volunteer's own text.
                            resultType:
                              value === experience.descriptionEn
                                ? experience.resultType
                                : Boolean(value) && value === experience.generatedSample
                                  ? "prototype"
                                  : "manual",
                          }
                        : item,
                    ),
                  })
                }
              />
            );
          })
        ) : (
          <ReviewEmpty text="No work experience has been entered." />
        )}
      </ReviewSection>

      <ReviewSection
        title="Education"
        subtitle="Entered directly by the volunteer — not AI-generated."
      >
        <DirectReviewList
          items={candidate.education.map(
            (item: Education) =>
              `${item.level || "Education"} · ${item.institution || "Institution not entered"}`,
          )}
          empty="No education records entered."
        />
      </ReviewSection>

      <ReviewSection
        title="Skills & Languages"
        subtitle="Direct-entry English content; no automatic proficiency inference."
      >
        <DirectReviewList
          items={[
            ...candidate.skillsEn.map((skill: string) => `Skill · ${skill}`),
            ...candidate.languages.map(
              (language: { name: string; proficiency: string }) =>
                `Language · ${language.name}: ${language.proficiency}`,
            ),
          ]}
          empty="No skills or languages entered."
        />
      </ReviewSection>

      <ReviewSection
        title="Training & References"
        subtitle="Direct-entry supporting information — never generated."
      >
        <DirectReviewList
          items={[
            ...candidate.certificates.map(
              (item: Certificate) => `Certificate · ${item.fileName || "Attached document"}`,
            ),
            ...candidate.references.map(
              (item: Reference) =>
                `Reference · ${item.name || "Name not entered"}${item.phone ? ` — ${item.phone}` : ""}`,
            ),
          ]}
          empty="No training or references entered."
        />
      </ReviewSection>
    </div>
  );
}

function ReviewSection({
  title,
  subtitle,
  children,
}: {
  title: string;
  subtitle: string;
  children: ReactNode;
}) {
  return (
    <section className="review-section">
      <header>
        <div>
          <h3>{title}</h3>
          <p>{subtitle}</p>
        </div>
      </header>
      <div className="review-pairs">{children}</div>
    </section>
  );
}

function ReviewPair({
  pairKey,
  label,
  source,
  result,
  restoreValue,
  approved,
  provenance,
  error,
  onCommit,
}: {
  pairKey: string;
  label: string;
  source: string;
  result: string;
  restoreValue: string;
  approved: boolean;
  provenance: string;
  error?: string;
  onCommit: (value: string, approved: boolean) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(result);

  useEffect(() => {
    if (!editing) setDraft(result);
  }, [editing, pairKey, result]);

  const status = error
    ? "error"
    : !source
      ? "missing"
      : !result
        ? "empty"
        : approved
          ? "approved"
          : "review";
  return (
    <article className={`review-pair review-pair-${status}`}>
      <div className="review-pair-head">
        <div>
          <span>LINKED FIELD</span>
          <h4>{label}</h4>
        </div>
        {status === "approved" ? (
          <Badge tone="success">Approved</Badge>
        ) : status === "review" ? (
          <Badge tone="warning">Needs review</Badge>
        ) : status === "error" ? (
          <Badge tone="danger">Error</Badge>
        ) : status === "missing" ? (
          <Badge>Missing source</Badge>
        ) : (
          <Badge>Empty result</Badge>
        )}
      </div>
      <div className="review-pair-body">
        <div className="review-source">
          <small>ព័ត៌មានខ្មែរដើម / Khmer source</small>
          <p>{source || "No Khmer source entered."}</p>
        </div>
        <div className="review-link" aria-hidden="true">
          <ChevronRight />
        </div>
        <div className="review-result">
          <small>English result · paired only with this source</small>
          {error && (
            <div className="review-inline-error">
              <AlertCircle />
              <span>{error}</span>
            </div>
          )}
          {editing ? (
            <Textarea
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              rows={4}
              placeholder="Enter English for this Khmer source only."
            />
          ) : (
            <p>{result || "No English result is linked to this source."}</p>
          )}
          {result && <em>{provenance}</em>}
        </div>
      </div>
      <div className="review-actions">
        <Button
          variant="ghost"
          icon={<RotateCcw size={15} />}
          disabled={!restoreValue}
          onClick={() => {
            setDraft(restoreValue);
            onCommit(restoreValue, false);
          }}
        >
          Restore linked result
        </Button>
        <Button
          variant="secondary"
          icon={<Pencil size={15} />}
          disabled={!source}
          onClick={() => {
            if (editing) onCommit(draft, false);
            setEditing(!editing);
          }}
        >
          {editing ? "Save edit" : "Edit English"}
        </Button>
        <Button
          variant={approved ? "success" : "primary"}
          icon={<Check size={15} />}
          disabled={!source || !(editing ? draft : result)}
          onClick={() => {
            onCommit(editing ? draft : result, true);
            setEditing(false);
          }}
        >
          {approved ? "Approved" : "Approve"}
        </Button>
      </div>
    </article>
  );
}

function DirectReviewList({ items, empty }: { items: string[]; empty: string }) {
  return items.length ? (
    <div className="direct-review-list">
      {items.map((item, index) => (
        <div key={`${item}-${index}`}>
          <Check />
          <span>{item}</span>
          <Badge>Direct entry</Badge>
        </div>
      ))}
    </div>
  ) : (
    <ReviewEmpty text={empty} />
  );
}

function ReviewEmpty({ text }: { text: string }) {
  return (
    <div className="review-empty">
      <FileText />
      <span>{text}</span>
    </div>
  );
}

function EditorStep({
  candidate,
  patch,
  zoom,
  setZoom,
  fontScale,
  setFontScale,
  spacing,
  setSpacing,
  includeReferences,
  setIncludeReferences,
  includeTraining,
  setIncludeTraining,
  onEditProfile,
  onEditPhoto,
  onExport,
}: any) {
  const [fitWidth, setFitWidth] = useState(true);
  const templateNames = TEMPLATE_NAMES;
  return (
    <div className="live-editor">
      <aside className="editor-controls">
        <div>
          <h3>Choose a CV template</h3>
          <p>Candidate content stays consistent when switching.</p>
        </div>
        {!candidate.profileEn?.trim() &&
          !candidate.profileKm?.trim() &&
          candidate.profileEnabled !== false && (
            <div className="editor-profile-missing" role="status">
              <b>About me is empty</b>
              <span>
                No profile can appear in the preview until one is written. Add it from Personal
                details, or choose AI to draft one from these CV facts.
              </span>
              <Button variant="secondary" onClick={onEditProfile}>
                Add About me
              </Button>
            </div>
          )}
        <div className="mini-templates">
          {(Object.keys(templateNames) as TemplateId[]).map((id) => (
            <button
              key={id}
              className={`${candidate.template === id ? "selected" : ""} mini-template mini-${id}`}
              onClick={() => patch({ template: id })}
            >
              <span>
                <i />
                <i />
                <i />
              </span>
              <b>{templateNames[id]}</b>
              {candidate.template === id && <Check />}
            </button>
          ))}
        </div>
        <div className="control-group">
          <Field label={`Font size · ${Math.round(fontScale * 100)}%`}>
            <input
              type="range"
              min=".88"
              max="1.08"
              step=".02"
              value={fontScale}
              onChange={(e) => setFontScale(Number(e.target.value))}
            />
          </Field>
          <Field label={`Section spacing · ${Math.round(spacing * 100)}%`}>
            <input
              type="range"
              min=".8"
              max="1.2"
              step=".05"
              value={spacing}
              onChange={(e) => setSpacing(Number(e.target.value))}
            />
          </Field>
          <Field label={`Preview zoom · ${Math.round(zoom * 100)}%`}>
            <input
              type="range"
              min=".55"
              max="1"
              step=".05"
              value={zoom}
              onChange={(e) => {
                setFitWidth(false);
                setZoom(Number(e.target.value));
              }}
            />
          </Field>
        </div>
        {candidate.photo && (
          <div className="control-group">
            <Field label="Photo crop">
              <Button variant="secondary" icon={<Crop size={16} />} onClick={onEditPhoto}>
                Edit photo crop
              </Button>
            </Field>
            <small className="photo-crop-state">
              {candidate.photoCropConfirmed
                ? `Position ${Math.round(candidate.photoPositionX ?? 50)}% / ${Math.round(
                    candidate.photoPosition,
                  )}% · zoom ${Math.round((candidate.photoZoom ?? 1) * 100)}%`
                : "No crop confirmed yet, so the preview hides this photo."}
            </small>
          </div>
        )}
        <div className="visibility-options">
          <h4>Optional sections</h4>
          <label>
            <input
              type="checkbox"
              checked={includeReferences}
              onChange={(e) => setIncludeReferences(e.target.checked)}
            />{" "}
            Show references
          </label>
          <label>
            <input
              type="checkbox"
              checked={includeTraining}
              onChange={(e) => setIncludeTraining(e.target.checked)}
            />{" "}
            Show certificates & courses
          </label>
        </div>
        <Button className="editor-export-action" icon={<FileText size={17} />} onClick={onExport}>
          Export CV
        </Button>
      </aside>
      <div className="preview-pane">
        <div className="preview-toolbar">
          <div>
            <span>A4 portrait · Multi-page preview</span>
            <Badge tone="blue">{templateNames[candidate.template as TemplateId]}</Badge>
          </div>
          <div className="preview-zoom-controls">
            <button
              className={fitWidth ? "active" : ""}
              onClick={() => setFitWidth(true)}
              aria-label="Fit CV to preview width"
            >
              <Maximize2 /> Fit width
            </button>
            <button
              onClick={() => {
                setFitWidth(false);
                setZoom(Math.max(0.35, Number((zoom - 0.1).toFixed(2))));
              }}
              aria-label="Zoom out"
            >
              <Minus />
            </button>
            <span>{fitWidth ? "Fit" : `${Math.round(zoom * 100)}%`}</span>
            <button
              onClick={() => {
                setFitWidth(false);
                setZoom(Math.min(1, Number((zoom + 0.1).toFixed(2))));
              }}
              aria-label="Zoom in"
            >
              <Plus />
            </button>
          </div>
        </div>
        <CVPreview
          candidate={candidate}
          scale={zoom}
          fitWidth={fitWidth}
          fontScale={fontScale}
          spacing={spacing}
          includeReferences={includeReferences}
          includeTraining={includeTraining}
        />
      </div>
    </div>
  );
}

function InfoNote({ title, text }: { title: string; text: string }) {
  return (
    <div className="info-note">
      <Sparkles />
      <div>
        <b>{title}</b>
        <p>{text}</p>
      </div>
    </div>
  );
}
