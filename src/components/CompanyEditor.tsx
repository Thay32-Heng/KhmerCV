import {
  AlertCircle,
  ArrowLeft,
  ArrowRight,
  Building2,
  Check,
  FileText,
  Plus,
  ScanLine,
  Trash2,
  UploadCloud,
  Wand2,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import {
  api,
  ApiError,
  companyDetailFromApi,
  type ApiCompanyDetail,
  type CompanyProfileInput,
} from "../api";
import { jobStatus } from "../companies";
import type { Company, CompanyDetail, JobListing, JobRequirements, Language } from "../types";
import { CompanyLogo, StatusPill } from "./CompanyUI";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, Select, Textarea } from "./ui";

const uid = () => `scan-${Math.random().toString(36).slice(2, 10)}`;

const LEVELS: { value: NonNullable<JobListing["level"]>; label: string }[] = [
  { value: "unclassified", label: "Unclassified" },
  { value: "entry", label: "Entry level" },
  { value: "mid", label: "Mid level" },
  { value: "senior", label: "Senior level" },
];

const emptyRequirements = (): JobRequirements => ({
  skills: [],
  experience: [],
  education: [],
  languages: [],
});

function splitList(value: string): string[] {
  return value
    .split(/[,;\n]+/)
    .map((item) => item.trim())
    .filter(Boolean);
}

function listingFromScan(
  parsed: Awaited<ReturnType<typeof api.parseJobPdf>>["listing"],
  fileName: string,
  companyName: string,
): JobListing {
  return {
    id: uid(),
    isDemo: false,
    source: "company",
    isShared: true,
    sourceFile: fileName,
    title: (parsed.title || fileName.replace(/\.pdf$/i, "")).trim(),
    company: companyName,
    headcount: null,
    location: parsed.location || "",
    workType: parsed.work_type || "",
    summary: parsed.summary || "",
    category: parsed.category || "",
    salary: parsed.salary || "",
    benefits: parsed.benefits || "",
    responsibilities: parsed.responsibilities || "",
    requirements: emptyRequirements(),
    level: "unclassified",
    updatedAt: new Date().toISOString(),
  };
}

type ScanState = {
  file: File;
  status: "waiting" | "scanning" | "done" | "error";
  message?: string;
  listing?: JobListing;
};

/** Scan PDFs one at a time so each file reports its own result. */
async function runScan(
  files: File[],
  companyName: string,
  report: (states: ScanState[]) => void,
): Promise<ScanState[]> {
  let states: ScanState[] = files.map((file) => ({ file, status: "waiting" }));
  report([...states]);
  for (let index = 0; index < states.length; index += 1) {
    states = states.map((state, position) =>
      position === index ? { ...state, status: "scanning" } : state,
    );
    report([...states]);
    try {
      const parsed = await api.parseJobPdf(states[index].file);
      const listing = listingFromScan(parsed.listing, states[index].file.name, companyName);
      states = states.map((state, position) =>
        position === index ? { ...state, status: "done", listing } : state,
      );
    } catch (error) {
      states = states.map((state, position) =>
        position === index
          ? {
              ...state,
              status: "error",
              message: error instanceof ApiError ? error.message : "This PDF could not be read.",
            }
          : state,
      );
    }
    report([...states]);
  }
  return states;
}

function ScanList({ states }: { states: ScanState[] }) {
  if (states.length === 0) return null;
  return (
    <ul className="scan-list">
      {states.map((state, index) => (
        <li key={`${state.file.name}-${index}`} className={`scan-item scan-${state.status}`}>
          <FileText size={16} />
          <span className="scan-name">{state.file.name}</span>
          <span className="scan-state">
            {state.status === "waiting" && "Waiting"}
            {state.status === "scanning" && "Scanning…"}
            {state.status === "done" && <Check size={15} />}
            {state.status === "error" && state.message}
          </span>
        </li>
      ))}
    </ul>
  );
}

export function CompanyProfileFields({
  value,
  onChange,
}: {
  value: CompanyProfileInput;
  onChange: (next: CompanyProfileInput) => void;
}) {
  return (
    <div className="form-grid">
      <Field label="Company name" required>
        <Input
          value={value.name}
          onChange={(event) => onChange({ ...value, name: event.target.value })}
          placeholder="e.g. VINH & CO., LTD"
          required
        />
      </Field>
      <Field label="Address">
        <Input
          value={value.address}
          onChange={(event) => onChange({ ...value, address: event.target.value })}
          placeholder="Street, district, city"
        />
      </Field>
      <Field label="Recruitment contact">
        <Input
          value={value.contact}
          onChange={(event) => onChange({ ...value, contact: event.target.value })}
          placeholder="Phone, email or contact person"
        />
      </Field>
      <Field label="Working conditions">
        <Input
          value={value.workingConditions}
          onChange={(event) => onChange({ ...value, workingConditions: event.target.value })}
          placeholder="Monday–Friday, 8:00–17:00"
        />
      </Field>
      <Field label="Introduction" hint="One or two sentences shown on the company profile.">
        <Textarea
          rows={3}
          value={value.introduction}
          onChange={(event) => onChange({ ...value, introduction: event.target.value })}
          placeholder="What the company does"
        />
      </Field>
    </div>
  );
}

function RequirementsFields({
  value,
  onChange,
}: {
  value: JobRequirements;
  onChange: (next: JobRequirements) => void;
}) {
  const rows: { key: "skills" | "experience" | "education" | "languages"; label: string }[] = [
    { key: "skills", label: "Skills" },
    { key: "experience", label: "Experience" },
    { key: "education", label: "Education" },
    { key: "languages", label: "Languages" },
  ];
  return (
    <div className="requirements-fields">
      {rows.map((row) => (
        <Field key={row.key} label={row.label} hint="Separate each item with a comma.">
          <Input
            value={value[row.key].join(", ")}
            onChange={(event) => onChange({ ...value, [row.key]: splitList(event.target.value) })}
            placeholder={row.key === "skills" ? "Excel, FIFO, Customer service" : ""}
          />
        </Field>
      ))}
    </div>
  );
}

function JobFields({
  value,
  onChange,
  onSuggest,
  suggesting,
}: {
  value: JobListing;
  onChange: (next: JobListing) => void;
  onSuggest: () => void;
  suggesting: boolean;
}) {
  return (
    <div className="job-fields">
      <div className="form-grid">
        <Field label="Job title" required>
          <Input
            value={value.title}
            onChange={(event) => onChange({ ...value, title: event.target.value })}
            required
          />
        </Field>
        <Field label="Category">
          <Input
            value={value.category ?? ""}
            onChange={(event) => onChange({ ...value, category: event.target.value })}
            placeholder="Sales, Business & Customer Service"
          />
        </Field>
        <Field label="Location">
          <Input
            value={value.location}
            onChange={(event) => onChange({ ...value, location: event.target.value })}
          />
        </Field>
        <Field label="Work type">
          <Input
            value={value.workType}
            onChange={(event) => onChange({ ...value, workType: event.target.value })}
            placeholder="Full-time, Monday–Friday"
          />
        </Field>
        <Field label="Openings">
          <Input
            type="number"
            min={1}
            value={value.headcount ?? ""}
            onChange={(event) =>
              onChange({
                ...value,
                headcount: event.target.value ? Number(event.target.value) : null,
              })
            }
          />
        </Field>
        <Field label="Level">
          <Select
            value={value.level ?? "unclassified"}
            onChange={(event) =>
              onChange({ ...value, level: event.target.value as JobListing["level"] })
            }
          >
            {LEVELS.map((level) => (
              <option key={level.value} value={level.value}>
                {level.label}
              </option>
            ))}
          </Select>
        </Field>
        <Field label="Salary">
          <Input
            value={value.salary ?? ""}
            onChange={(event) => onChange({ ...value, salary: event.target.value })}
            placeholder="$250–$400"
          />
        </Field>
      </div>
      <Field label="Summary">
        <Textarea
          rows={3}
          value={value.summary}
          onChange={(event) => onChange({ ...value, summary: event.target.value })}
        />
      </Field>
      <Field label="Duties & responsibilities">
        <Textarea
          rows={4}
          value={value.responsibilities ?? ""}
          onChange={(event) => onChange({ ...value, responsibilities: event.target.value })}
        />
      </Field>
      <Field label="Benefits">
        <Textarea
          rows={2}
          value={value.benefits ?? ""}
          onChange={(event) => onChange({ ...value, benefits: event.target.value })}
        />
      </Field>
      <div className="requirements-head">
        <h4>Matching requirements</h4>
        <Button
          variant="secondary"
          icon={<Wand2 size={15} />}
          loading={suggesting}
          onClick={onSuggest}
          type="button"
        >
          Suggest with AI
        </Button>
      </div>
      <p className="hint">A position needs at least one requirement before it can be published.</p>
      <RequirementsFields
        value={value.requirements}
        onChange={(requirements) => onChange({ ...value, requirements })}
      />
    </div>
  );
}

/* ------------------------------------------------------- add new company */

export function AddCompanyWizard({
  language,
  onClose,
  onSaved,
}: {
  language: Language;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const isKm = language === "km";
  const [step, setStep] = useState(1);
  const [profile, setProfile] = useState<CompanyProfileInput>({
    name: "",
    introduction: "",
    address: "",
    contact: "",
    workingConditions: "",
  });
  const [scanStates, setScanStates] = useState<ScanState[]>([]);
  const [listings, setListings] = useState<JobListing[]>([]);
  const [scanning, setScanning] = useState(false);
  const [saving, setSaving] = useState<"draft" | "publish" | null>(null);
  const [error, setError] = useState("");
  const [suggestingId, setSuggestingId] = useState<string | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);

  const name = profile.name.trim();
  const doneCount = scanStates.filter((state) => state.status === "done").length;
  const failedCount = scanStates.filter((state) => state.status === "error").length;

  const startScan = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const pdfs = Array.from(files).filter((file) => /\.pdf$/i.test(file.name));
    const rejected = Array.from(files).length - pdfs.length;
    setError(
      rejected > 0 ? "Only PDF job descriptions are scanned. Other files were skipped." : "",
    );
    if (pdfs.length === 0) return;
    setScanning(true);
    const states = await runScan(pdfs, name || "Scanned company", setScanStates);
    const scanned = states
      .filter((state) => state.status === "done" && state.listing)
      .map((state) => state.listing as JobListing);
    setListings((current) => {
      const known = new Set(current.map((listing) => listing.sourceFile));
      return [...current, ...scanned.filter((listing) => !known.has(listing.sourceFile))];
    });
    setScanning(false);
  };

  const updateListing = (id: string, next: JobListing) =>
    setListings((current) => current.map((item) => (item.id === id ? next : item)));

  const suggest = async (listing: JobListing) => {
    setSuggestingId(listing.id);
    setError("");
    try {
      const requirements = await api.suggestJobRequirements({
        title: listing.title,
        company: name,
        workType: listing.workType,
        summary: listing.summary,
      });
      updateListing(listing.id, { ...listing, requirements });
    } catch (caught) {
      setError(
        caught instanceof ApiError
          ? caught.message
          : "Requirements could not be suggested. Enter them manually.",
      );
    } finally {
      setSuggestingId(null);
    }
  };

  const save = async (publish: boolean) => {
    if (!name) {
      setError("A company needs a name.");
      setStep(1);
      return;
    }
    if (listings.some((listing) => !listing.title.trim())) {
      setError("Every position needs a job title.");
      setStep(3);
      return;
    }
    setSaving(publish ? "publish" : "draft");
    setError("");
    try {
      const created = companyDetailFromApi(
        await api.createCompany({
          ...profile,
          name,
          listings: listings.map((listing) => ({ ...listing, company: name })),
        }),
      );
      let message = `${created.name} saved as a draft`;
      if (publish) {
        try {
          await api.publishCompany(created.id);
          message = `${created.name} is LIVE`;
        } catch (caught) {
          message =
            `${created.name} was saved as a draft. ` +
            (caught instanceof ApiError ? caught.message : "It could not be published yet.");
        }
      }
      onSaved(message);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "The company could not be saved.");
      setSaving(null);
    }
  };

  const title = ["New company", "Scan job descriptions", "Review positions"][step - 1];

  return (
    <Modal title={title} onClose={onClose} wide>
      <div className="company-editor">
        <ol className="wizard-steps" aria-label="Progress">
          {["Details", "Scan", "Review"].map((label, index) => (
            <li
              key={label}
              className={step === index + 1 ? "is-current" : step > index + 1 ? "is-done" : ""}
            >
              <span>{index + 1}</span> {label}
            </li>
          ))}
        </ol>

        {step === 1 && (
          <>
            <p className="hint">
              {isKm
                ? "បំពេញព័ត៌មានក្រុមហ៊ុន បន្ទាប់មកស្កេនឯកសារការងារ។"
                : "Start with the employer profile. The scanned documents will be added to this company as draft positions."}
            </p>
            <CompanyProfileFields value={profile} onChange={setProfile} />
            <div className="company-editor-actions">
              <Button variant="ghost" onClick={onClose}>
                Cancel
              </Button>
              <Button
                variant="primary"
                disabled={!name}
                onClick={() => setStep(2)}
                icon={<ArrowRight size={16} />}
              >
                Continue
              </Button>
            </div>
          </>
        )}

        {step === 2 && (
          <>
            <div
              className="scan-dropzone"
              role="button"
              tabIndex={0}
              onClick={() => inputRef.current?.click()}
              onKeyDown={(event) => {
                if (event.key === "Enter" || event.key === " ") inputRef.current?.click();
              }}
            >
              <ScanLine size={28} />
              <strong>Drop PDF job descriptions here</strong>
              <span>or click to choose several files at once</span>
              <small>Each PDF can contain one or more positions. Only PDF is scanned.</small>
            </div>
            <input
              ref={inputRef}
              type="file"
              accept="application/pdf,.pdf"
              multiple
              hidden
              onChange={(event) => {
                void startScan(event.target.files);
                event.target.value = "";
              }}
            />
            <ScanList states={scanStates} />
            {scanStates.length > 0 && (
              <p className="hint">
                {doneCount} scanned · {failedCount} failed
              </p>
            )}
            <div className="company-editor-actions">
              <Button variant="ghost" onClick={() => setStep(1)}>
                <ArrowLeft size={16} /> Back
              </Button>
              <div className="company-editor-actions-right">
                <Button variant="secondary" onClick={() => setStep(3)} disabled={scanning}>
                  {listings.length > 0 ? `Review ${listings.length} positions` : "Skip scanning"}
                </Button>
              </div>
            </div>
          </>
        )}

        {step === 3 && (
          <>
            <p className="hint">
              Check the scanned details. Nothing is visible to matching until you publish it.
            </p>
            {listings.length === 0 ? (
              <EmptyState
                icon={<Building2 />}
                title="No positions yet"
                text="Go back and scan job-description PDFs, or save the company profile on its own."
              />
            ) : (
              <div className="scan-review-list">
                {listings.map((listing, index) => (
                  <Card className="scan-review-card" key={listing.id}>
                    <div className="scan-review-head">
                      <span className="scan-review-index">{index + 1}</span>
                      <strong>{listing.title || "Untitled position"}</strong>
                      <Button
                        variant="ghost"
                        icon={<Trash2 size={15} />}
                        aria-label={`Remove ${listing.title || "position"}`}
                        onClick={() =>
                          setListings((current) => current.filter((item) => item.id !== listing.id))
                        }
                      >
                        Remove
                      </Button>
                    </div>
                    <JobFields
                      value={listing}
                      onChange={(next) => updateListing(listing.id, next)}
                      onSuggest={() => void suggest(listing)}
                      suggesting={suggestingId === listing.id}
                    />
                  </Card>
                ))}
              </div>
            )}
            <div className="company-editor-actions">
              <Button variant="ghost" onClick={() => setStep(2)}>
                <ArrowLeft size={16} /> Back
              </Button>
              <div className="company-editor-actions-right">
                <Button
                  variant="secondary"
                  loading={saving === "draft"}
                  disabled={saving !== null}
                  onClick={() => void save(false)}
                >
                  Save as draft
                </Button>
                <Button
                  variant="primary"
                  icon={<UploadCloud size={16} />}
                  loading={saving === "publish"}
                  disabled={saving !== null}
                  onClick={() => void save(true)}
                >
                  Save & publish
                </Button>
              </div>
            </div>
          </>
        )}

        {error && (
          <p className="form-error" role="alert">
            <AlertCircle size={15} /> {error}
          </p>
        )}
      </div>
    </Modal>
  );
}

/* ------------------------------------------------------- edit one listing */

export function JobEditorDialog({
  listing,
  language,
  onClose,
  onSaved,
}: {
  listing: JobListing;
  language: Language;
  onClose: () => void;
  onSaved: (message: string) => void;
}) {
  const [draft, setDraft] = useState<JobListing>(listing);
  const [saving, setSaving] = useState<"save" | "publish" | null>(null);
  const [suggesting, setSuggesting] = useState(false);
  const [error, setError] = useState("");

  const suggest = async () => {
    setSuggesting(true);
    setError("");
    try {
      const requirements = await api.suggestJobRequirements({
        title: draft.title,
        company: draft.company,
        workType: draft.workType,
        summary: draft.summary,
      });
      setDraft((current) => ({ ...current, requirements }));
    } catch (caught) {
      setError(
        caught instanceof ApiError ? caught.message : "Requirements could not be suggested.",
      );
    } finally {
      setSuggesting(false);
    }
  };

  const save = async (publish: boolean) => {
    if (!draft.title.trim()) {
      setError("A position needs a title.");
      return;
    }
    setSaving(publish ? "publish" : "save");
    setError("");
    try {
      const updated = await api.updateJob(draft);
      let saved: JobListing = {
        ...draft,
        status: updated.status,
        publishedAt: updated.published_at,
      };
      if (publish) {
        const live = await api.publishJob(draft.id);
        saved = { ...saved, status: live.status, publishedAt: live.published_at };
      }
      onSaved(publish ? `${saved.title} is LIVE` : `${saved.title} saved`);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "The position could not be saved.");
      setSaving(null);
    }
  };

  return (
    <Modal title={`Edit ${listing.title}`} onClose={onClose} wide>
      <div className="company-editor">
        <JobFields
          value={draft}
          onChange={setDraft}
          onSuggest={() => void suggest()}
          suggesting={suggesting}
        />
        <div className="company-editor-actions">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <div className="company-editor-actions-right">
            <Button
              variant="secondary"
              loading={saving === "save"}
              disabled={saving !== null}
              onClick={() => void save(false)}
            >
              Save changes
            </Button>
            {listing.status !== "live" && listing.status !== "archived" && (
              <Button
                variant="primary"
                loading={saving === "publish"}
                disabled={saving !== null}
                onClick={() => void save(true)}
              >
                Save & publish
              </Button>
            )}
          </div>
        </div>
        {error && (
          <p className="form-error" role="alert">
            <AlertCircle size={15} /> {error}
          </p>
        )}
      </div>
    </Modal>
  );
}

/* --------------------------------------------------- manage one company */

export function CompanyAdminPanel({
  company,
  language,
  onClose,
  onChanged,
  onOpenProfile,
}: {
  company: Company;
  language: Language;
  onClose: () => void;
  onChanged: (message: string) => void;
  onOpenProfile: (name: string) => void;
}) {
  const [detail, setDetail] = useState<CompanyDetail | null>(null);
  const [profile, setProfile] = useState<CompanyProfileInput>({
    name: company.name,
    introduction: company.introduction,
    address: company.address,
    contact: company.contact,
    workingConditions: company.workingConditions,
  });
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [editing, setEditing] = useState<JobListing | null>(null);
  const [scanStates, setScanStates] = useState<ScanState[]>([]);
  const [scanning, setScanning] = useState(false);
  const scanRef = useRef<HTMLInputElement>(null);

  const load = async () => {
    setLoading(true);
    try {
      const loaded = companyDetailFromApi(await api.getCompany(company.id));
      setDetail(loaded);
      setProfile({
        name: loaded.name,
        introduction: loaded.introduction,
        address: loaded.address,
        contact: loaded.contact,
        workingConditions: loaded.workingConditions,
      });
      setError("");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "This company could not be loaded.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    void load();
    // The panel is keyed by company.id by its parent.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [company.id]);

  const run = async (label: string, action: () => Promise<ApiCompanyDetail>) => {
    setBusy(label);
    setError("");
    try {
      setDetail(companyDetailFromApi(await action()));
      onChanged("Company updated");
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "That action could not be completed.");
    } finally {
      setBusy(null);
    }
  };

  const runJob = async (label: string, action: () => Promise<unknown>, message: string) => {
    setBusy(label);
    setError("");
    try {
      await action();
      await load();
      onChanged(message);
    } catch (caught) {
      setError(caught instanceof ApiError ? caught.message : "That action could not be completed.");
    } finally {
      setBusy(null);
    }
  };

  const startScan = async (files: FileList | null) => {
    if (!files || files.length === 0) return;
    const pdfs = Array.from(files).filter((file) => /\.pdf$/i.test(file.name));
    if (pdfs.length === 0) {
      setError("Only PDF job descriptions are scanned.");
      return;
    }
    setScanning(true);
    setError("");
    const states = await runScan(pdfs, detail?.name ?? company.name, setScanStates);
    const listings = states
      .filter((state) => state.status === "done" && state.listing)
      .map((state) => state.listing as JobListing);
    if (listings.length > 0) {
      await runJob(
        "scan",
        () => api.addCompanyListings(company.id, listings),
        `${listings.length} position${listings.length === 1 ? "" : "s"} added as drafts`,
      );
    }
    setScanning(false);
  };

  const counts = useMemo(
    () =>
      detail
        ? {
            live: detail.liveCount,
            draft: detail.draftCount,
            archived: detail.archivedCount,
          }
        : { live: company.liveCount, draft: company.draftCount, archived: company.archivedCount },
    [detail, company],
  );

  return (
    <Modal title={detail ? detail.name : company.name} onClose={onClose} wide>
      <div className="company-admin">
        {loading ? (
          <p className="hint">Loading company…</p>
        ) : (
          <>
            <div className="company-admin-head">
              <CompanyLogo name={detail?.name ?? company.name} size={54} />
              <div className="company-admin-identity">
                <strong>{detail?.name ?? company.name}</strong>
                <span>
                  {counts.live} live · {counts.draft} draft · {counts.archived} archived
                </span>
              </div>
              <StatusPill status={detail?.status ?? company.status} />
              <div className="company-admin-actions">
                <Button variant="ghost" onClick={() => onOpenProfile(detail?.name ?? company.name)}>
                  View profile
                </Button>
                {detail?.archivedAt ? (
                  <Button
                    variant="secondary"
                    loading={busy === "restore"}
                    onClick={() => void run("restore", () => api.restoreCompany(company.id))}
                  >
                    Restore company
                  </Button>
                ) : (
                  <>
                    <Button
                      variant="secondary"
                      loading={busy === "publish"}
                      disabled={busy !== null || counts.draft === 0}
                      onClick={() => void run("publish", () => api.publishCompany(company.id))}
                    >
                      Publish all drafts
                    </Button>
                    <Button
                      variant="danger"
                      loading={busy === "archive"}
                      onClick={() => void run("archive", () => api.archiveCompany(company.id))}
                    >
                      Archive company
                    </Button>
                  </>
                )}
              </div>
            </div>

            <Card className="company-admin-section">
              <div className="company-admin-section-head">
                <h4>Company profile</h4>
                <Button
                  variant="primary"
                  loading={busy === "profile"}
                  disabled={busy !== null}
                  onClick={() =>
                    void run("profile", () =>
                      api.updateCompany(company.id, {
                        ...profile,
                        name: profile.name.trim(),
                      }),
                    )
                  }
                >
                  Save profile
                </Button>
              </div>
              <CompanyProfileFields value={profile} onChange={setProfile} />
            </Card>

            <Card className="company-admin-section">
              <div className="company-admin-section-head">
                <h4>Positions</h4>
                <Button
                  variant="secondary"
                  icon={<Plus size={15} />}
                  loading={scanning}
                  onClick={() => scanRef.current?.click()}
                >
                  Scan more PDFs
                </Button>
                <input
                  ref={scanRef}
                  type="file"
                  accept="application/pdf,.pdf"
                  multiple
                  hidden
                  onChange={(event) => {
                    void startScan(event.target.files);
                    event.target.value = "";
                  }}
                />
              </div>
              <ScanList states={scanStates} />
              {!detail || detail.listings.length === 0 ? (
                <EmptyState
                  icon={<FileText />}
                  title="No positions yet"
                  text="Scan a PDF job description, or add positions one at a time."
                />
              ) : (
                <div className="admin-listing-list">
                  {detail.listings.map((listing) => {
                    const status = jobStatus(listing);
                    return (
                      <div className={`admin-listing admin-listing-${status}`} key={listing.id}>
                        <div className="admin-listing-main">
                          <strong>{listing.title}</strong>
                          <span>
                            {listing.location || "Cambodia"} ·{" "}
                            {listing.requirements.skills.length +
                              listing.requirements.experience.length +
                              listing.requirements.education.length +
                              listing.requirements.languages.length}{" "}
                            requirements
                          </span>
                        </div>
                        <StatusPill status={status} />
                        <div className="admin-listing-actions">
                          <Button variant="ghost" onClick={() => setEditing(listing)}>
                            Edit
                          </Button>
                          {detail.archivedAt ? null : status === "archived" ? (
                            <Button
                              variant="secondary"
                              loading={busy === `restore-${listing.id}`}
                              onClick={() =>
                                void runJob(
                                  `restore-${listing.id}`,
                                  () => api.restoreJob(listing.id),
                                  `${listing.title} restored`,
                                )
                              }
                            >
                              Restore
                            </Button>
                          ) : status === "draft" ? (
                            <Button
                              variant="secondary"
                              loading={busy === `publish-${listing.id}`}
                              onClick={() =>
                                void runJob(
                                  `publish-${listing.id}`,
                                  () => api.publishJob(listing.id),
                                  `${listing.title} is LIVE`,
                                )
                              }
                            >
                              Publish
                            </Button>
                          ) : (
                            <Button
                              variant="secondary"
                              loading={busy === `unpublish-${listing.id}`}
                              onClick={() =>
                                void runJob(
                                  `unpublish-${listing.id}`,
                                  () => api.unpublishJob(listing.id),
                                  `${listing.title} moved to draft`,
                                )
                              }
                            >
                              Unpublish
                            </Button>
                          )}
                          {detail.archivedAt ? (
                            <span className="hint">Restore the company to manage positions.</span>
                          ) : (
                            status !== "archived" && (
                              <Button
                                variant="danger"
                                loading={busy === `archive-${listing.id}`}
                                onClick={() =>
                                  void runJob(
                                    `archive-${listing.id}`,
                                    () => api.archiveJob(listing.id),
                                    `${listing.title} archived`,
                                  )
                                }
                              >
                                Archive
                              </Button>
                            )
                          )}
                        </div>
                      </div>
                    );
                  })}
                </div>
              )}
            </Card>

            {detail && detail.listings.length === 0 && !detail.introduction && (
              <p className="hint">
                Tip: the bundled datasheet profile can still fill the About tab until you save one
                here.
              </p>
            )}
          </>
        )}

        {error && (
          <p className="form-error" role="alert">
            <AlertCircle size={15} /> {error}
          </p>
        )}
        {detail && <Badge tone="neutral">{detail.totalListings} positions in total</Badge>}
      </div>

      {editing && (
        <JobEditorDialog
          key={editing.id}
          listing={editing}
          language={language}
          onClose={() => setEditing(null)}
          onSaved={(message) => {
            setEditing(null);
            void load();
            onChanged(message);
          }}
        />
      )}
    </Modal>
  );
}
