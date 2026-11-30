import {
  AlertCircle,
  ArrowRight,
  BriefcaseBusiness,
  Building2,
  Check,
  CheckCircle2,
  Clock3,
  FileCheck2,
  FileSpreadsheet,
  FileUp,
  GraduationCap,
  Info,
  Languages,
  LoaderCircle,
  MapPin,
  Pencil,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Target,
  Trash2,
  X,
  UsersRound,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { api } from "../api";
import { blankCandidate, uid } from "../data";
import {
  collectJobHardSkills,
  collectJobSoftSkills,
  DATASHEET_BY_ID,
  matchesSynonymOrDefinition,
  normalizeKeyword as normalize,
} from "../jobKeywords";
import { emptyListing } from "../jobs";
import { getMatchingOverview } from "../matchingStats";
import { parseEmployerSheet } from "../jobImport";
import type { Candidate, JobListing, Language, TemporaryMatchProfile } from "../types";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, Select, Textarea } from "./ui";
import { LOCAL_API } from "../env";

type RequirementKey = "skills" | "experience" | "education" | "languages";

/** What the AI provider actually did when this page was opened. */
type AiHealth = {
  badge: string;
  tone: "neutral" | "success" | "warning" | "danger" | "blue";
  text: string;
};

type CategoryScore = {
  key: RequirementKey;
  label: string;
  weight: number;
  matched: number;
  total: number;
  matchedItems: string[];
  missingItems: string[];
};

type MatchResult = {
  job: JobListing;
  percentage: number;
  matched: string[];
  missing: string[];
  categoryScores: CategoryScore[];
};

const CATEGORY_ORDER: { key: RequirementKey; label: string; weight: number }[] = [
  { key: "experience", label: "Work experience & hard skills", weight: 60 },
  { key: "languages", label: "Languages", weight: 20 },
  { key: "education", label: "Education", weight: 15 },
  { key: "skills", label: "Soft skills", weight: 5 },
];

/** Ordered education ladder; a CV rank satisfies a requirement at or below it. */
const EDUCATION_LADDER: [number, string[]][] = [
  [1, ["elementary", "primary"]],
  [2, ["secondary", "grade 9", "lower secondary"]],
  [3, ["high school", "highschool", "grade 12", "upper secondary"]],
  [4, ["short course", "vocational", "certificate", "training"]],
  [5, ["associate", "diploma"]],
  [6, ["bachelor", "degree", "university"]],
  [7, ["master", "mba", "postgraduate"]],
  [8, ["phd", "doctorate", "doctoral"]],
];

const educationRank = (text: string) =>
  EDUCATION_LADDER.reduce(
    (rank, [level, phrases]) =>
      phrases.some((phrase) => text.includes(phrase)) ? Math.max(rank, level) : rank,
    0,
  );

const yearsRequired = (requirement: string): number | null => {
  const match = /(\d{1,2})\s*(?:\+|to|-|–)?\s*(\d{1,2})?\s*\+?\s*years?\b/i.exec(requirement);
  return match ? Number(match[1]) : null;
};

const YEAR_IN_TEXT = /\b(?:19|20)\d{2}\b/;
const STILL_WORKING = /\b(present|current|now|todate)\b/i;

/** Total years of work recorded on the CV, summed from its own dates. */
const experienceYears = (candidate: Candidate): number => {
  const thisYear = new Date().getFullYear();
  const intervals: [number, number][] = [];
  candidate.experiences.forEach((item) => {
    const start = YEAR_IN_TEXT.exec(item.start ?? "");
    if (!start) return;
    const begin = Number(start[0]);
    let finish: number;
    if (item.current || STILL_WORKING.test(item.end ?? "")) {
      finish = thisYear;
    } else {
      const end = YEAR_IN_TEXT.exec(item.end ?? "");
      if (!end) return;
      finish = Number(end[0]);
    }
    if (finish > begin) intervals.push([begin, finish]);
  });
  intervals.sort(([left], [right]) => left - right);
  if (!intervals.length) return 0;
  let [start, end] = intervals[0];
  let totalYears = 0;
  intervals.slice(1).forEach(([nextStart, nextEnd]) => {
    if (nextStart <= end) {
      end = Math.max(end, nextEnd);
    } else {
      totalYears += end - start;
      start = nextStart;
      end = nextEnd;
    }
  });
  return totalYears + end - start;
};

/** A listing with no requirements scores 0% against every CV; say so instead. */
const hasRequirements = (job: JobListing): boolean =>
  Object.values(job.requirements).some((values) => values.length > 0);

const listingBadge = (job: JobListing): { tone: "blue" | "success" | "warning"; label: string } => {
  if (job.isDemo) return { tone: "blue", label: "DEMO LISTING · FICTIONAL" };
  if (job.isShared) return { tone: "success", label: "COMPANY LISTING · SHARED" };
  return { tone: "success", label: "VOLUNTEER-ENTERED · REAL COMPANY" };
};

const levelLabel: Record<NonNullable<JobListing["level"]>, string> = {
  entry: "Entry level",
  mid: "Mid level",
  senior: "Senior",
  unclassified: "Level not reviewed",
};

function makeTemporaryCandidate(profile: TemporaryMatchProfile): Candidate {
  const blank = blankCandidate();
  return {
    ...blank,
    id: `temporary-${uid()}`,
    isTemporary: true,
    isDemo: false,
    nameKm: "",
    nameEn: "Temporary CV",
    positionKm: "",
    positionEn: "",
    experiences: profile.experiences.map((item) => ({
      id: uid(),
      titleKm: item.titleKm,
      titleEn: item.titleEn,
      company: "",
      location: "",
      start: "",
      end: "",
      current: false,
      descriptionKm: item.descriptionKm,
      descriptionEn: item.descriptionEn,
      approved: false,
      resultType: "unavailable",
    })),
    education: profile.education.map((item) => ({
      id: uid(),
      institution: "",
      level: item.level,
      field: item.field,
      start: "",
      end: "",
      description: item.description,
    })),
    skillsKm: [],
    skillsEn: profile.skills,
    languages: profile.languages.map((item) => ({
      id: uid(),
      name: item.name,
      proficiency: item.proficiency,
    })),
    certificates: [],
    references: [],
    suggestedJobIds: [],
  };
}

export function calculateJobMatch(candidate: Candidate, job: JobListing): MatchResult {
  // Deliberately limited to job-relevant fields. Age, gender, photo, address,
  // contact details and other personal traits are never read here.
  // Hard skills and training courses belong to the Work experience layer.
  const haystacks: Record<RequirementKey, string> = {
    skills: candidate.skillsEn.map(normalize).join(" "),
    experience: [
      ...candidate.experiences.map((item) =>
        [item.titleEn, item.titleKm, item.descriptionEn, item.descriptionKm].join(" "),
      ),
      ...candidate.certificates.map((item) =>
        [item.name, item.organization, item.description].join(" "),
      ),
      ...candidate.skillsEn,
    ]
      .map(normalize)
      .join(" "),
    education: candidate.education
      .map((item) => [item.level, item.field, item.description].join(" "))
      .map(normalize)
      .join(" "),
    languages: candidate.languages.map((item) => normalize(item.name)).join(" "),
  };

  const years = experienceYears(candidate);
  const cvEducationRank = educationRank(haystacks.education);

  // A listing's skills field carries hard and soft skills together; split it so
  // hard skills are scored where they belong, inside Work experience.
  // Duty keywords also represent concrete work duties scored in Work experience.
  const softSkills = collectJobSoftSkills(job);
  const hardSkills = collectJobHardSkills(job);
  const dutyKeywords =
    job.requirements.duty_keywords && job.requirements.duty_keywords.length > 0
      ? job.requirements.duty_keywords
      : (DATASHEET_BY_ID.get(job.id)?.requirements?.duty_keywords ?? []);

  const expItems: string[] = [];
  const seenExp = new Set<string>();
  for (const item of [...job.requirements.experience, ...hardSkills, ...dutyKeywords]) {
    const norm = normalize(item);
    if (norm && !seenExp.has(norm)) {
      seenExp.add(norm);
      expItems.push(item);
    }
  }

  const requirements: Record<RequirementKey, string[]> = {
    experience: expItems,
    languages: job.requirements.languages,
    education: job.requirements.education,
    skills: softSkills,
  };

  const checkRequirement = (key: RequirementKey, requirement: string): [boolean, string] => {
    const normalized = normalize(requirement);
    if (!normalized) return [false, requirement];
    if (key === "education") {
      const rank = educationRank(normalized);
      if (rank) return [cvEducationRank >= rank, requirement];
    }
    if (key === "experience") {
      const needed = yearsRequired(requirement);
      if (needed !== null) {
        const found = String(Number(years.toFixed(1)));
        return [years >= needed, `${requirement} (${found} years on CV)`];
      }
    }
    return [matchesSynonymOrDefinition(normalized, haystacks[key]), requirement];
  };

  const matched: string[] = [];
  const missing: string[] = [];
  let score = 0;
  let availableWeight = 0;

  const categoryScores: CategoryScore[] = CATEGORY_ORDER.map((category) => {
    const items = requirements[category.key];
    const matchedItems: string[] = [];
    const missingItems: string[] = [];
    items.forEach((requirement) => {
      const [ok, shown] = checkRequirement(category.key, requirement);
      const label = `${category.label}: ${shown}`;
      if (ok) {
        matchedItems.push(shown);
        matched.push(label);
      } else {
        missingItems.push(shown);
        missing.push(label);
      }
    });
    if (items.length) {
      availableWeight += category.weight;
      score += category.weight * (matchedItems.length / items.length);
    }
    return {
      key: category.key,
      label: category.label,
      weight: category.weight,
      matched: matchedItems.length,
      total: items.length,
      matchedItems,
      missingItems,
    };
  });

  return {
    job,
    percentage: availableWeight ? Math.round((score / availableWeight) * 100) : 0,
    matched,
    missing,
    categoryScores,
  };
}

export function JobMatching({
  candidates,
  listings,
  serverMode,
  language,
  canManageSharedListings,
  jobsError,
  onSaveListing,
  onDeleteListing,
  onDismissJobsError,
  onToggleSuggested,
  onOpenCv,
  targetJobId,
  onClearTargetJob,
}: {
  candidates: Candidate[];
  listings: JobListing[];
  serverMode: boolean;
  language: Language;
  canManageSharedListings: boolean;
  jobsError: string;
  onSaveListing: (listing: JobListing) => boolean | Promise<boolean>;
  onDeleteListing: (id: string) => void;
  onDismissJobsError: () => void;
  onToggleSuggested: (candidate: Candidate, jobId: string) => void;
  /** Opens one candidate's CV in the wizard. */
  onOpenCv: (candidate: Candidate) => void;
  targetJobId?: string | null;
  onClearTargetJob?: () => void;
}) {
  const [view, setView] = useState<"candidate" | "position">("candidate");
  const [candidateId, setCandidateId] = useState(candidates[0]?.id ?? "");
  const [query, setQuery] = useState("");
  const [levelFilter, setLevelFilter] = useState("all");
  const [suggestedOnly, setSuggestedOnly] = useState(false);
  const [openJobId, setOpenJobId] = useState<string | null>(null);
  const [manageOpen, setManageOpen] = useState(false);
  const [editingListing, setEditingListing] = useState<JobListing | null>(null);
  const [calculating, setCalculating] = useState(true);
  const [temporaryCandidate, setTemporaryCandidate] = useState<Candidate | null>(null);
  const [temporaryFile, setTemporaryFile] = useState<File | null>(null);
  const [temporaryConsent, setTemporaryConsent] = useState(false);
  const [temporaryBusy, setTemporaryBusy] = useState(false);
  const [temporaryError, setTemporaryError] = useState("");
  const [temporaryStatus, setTemporaryStatus] = useState("");
  const temporaryFileRef = useRef<HTMLInputElement>(null);
  // By-position view: one opening, every CV ranked against it.
  const [positionJobId, setPositionJobId] = useState(listings[0]?.id ?? "");
  const [positionQuery, setPositionQuery] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [everySkill, setEverySkill] = useState(false);
  const [reviewCandidateId, setReviewCandidateId] = useState<string | null>(null);
  // Configuration check only: entering this page must not spend AI quota.
  const [ai, setAi] = useState<AiHealth>({
    badge: "CHECKING AI SETTINGS",
    tone: "blue",
    text: "Checking whether AI requirement suggestions are configured.",
  });
  const candidate =
    (temporaryCandidate?.id === candidateId ? temporaryCandidate : undefined) ??
    candidates.find((item) => item.id === candidateId) ??
    candidates[0];
  const suggested = candidate?.suggestedJobIds ?? [];
  const positionJob = listings.find((job) => job.id === positionJobId) ?? listings[0];
  const matchingOverview = useMemo(
    () => getMatchingOverview(candidates, listings),
    [candidates, listings],
  );
  const overviewStats = [
    {
      label: "Completed CVs",
      km: "CV រួចរាល់",
      value: matchingOverview.completed,
      icon: FileCheck2,
      tone: "blue",
    },
    {
      label: "Matched CVs",
      km: "CV ផ្គូផ្គងរួច",
      value: matchingOverview.matched,
      icon: CheckCircle2,
      tone: "green",
    },
    {
      label: "Not matched yet",
      km: "CV មិនទាន់ផ្គូផ្គង",
      value: matchingOverview.notMatched,
      icon: Clock3,
      tone: "amber",
    },
  ];

  // Listings can arrive after mount (server mode) or disappear when one is
  // deleted. The resolved `positionJob` already falls back, but the stored id
  // must follow it or the picker and the panel disagree about the opening.
  useEffect(() => {
    const exists = listings.some((job) => job.id === positionJobId);
    if (!exists) setPositionJobId(listings[0]?.id ?? "");
  }, [listings, positionJobId]);

  // Matches are recomputed whenever the candidate, search, or listings change.
  // The pending frame is real work, so the loading state is not decoration.
  // Only the candidate view renders the spinner, so only it pays for the frame.
  useEffect(() => {
    if (view !== "candidate") return;
    setCalculating(true);
    const timeout = window.setTimeout(() => setCalculating(false), 220);
    return () => window.clearTimeout(timeout);
  }, [view, candidateId, query, suggestedOnly, listings]);

  useEffect(() => {
    if (!serverMode) {
      setAi({
        badge: "AI SUGGESTIONS UNAVAILABLE",
        tone: "neutral",
        text: "This browser copy has no API. Matching uses its local rule-based comparison only.",
      });
      return;
    }
    let alive = true;
    api
      .aiStatus()
      .then((status) => {
        if (!alive) return;
        if (!status.configured) {
          setAi({
            badge: "AI SUGGESTIONS NOT CONFIGURED",
            tone: "warning",
            text: "There is no configured AI provider for requirement suggestions. Matching remains rule-based; enter and review requirements manually.",
          });
          return;
        }
        setAi({
          badge: "AI REQUIREMENT SUGGESTIONS AVAILABLE",
          tone: "blue",
          text: `A provider is configured for on-demand requirement suggestions. Match scores themselves are rule-based and use only the reviewed requirements.`,
        });
      })
      .catch(() => {
        if (!alive) return;
        setAi({
          badge: "AI SETTINGS UNKNOWN",
          tone: "neutral",
          text: "Could not check whether AI requirement suggestions are configured.",
        });
      });
    return () => {
      alive = false;
    };
  }, [serverMode]);

  const matches = useMemo(() => {
    if (!candidate) return [];
    return listings
      .map((job) => calculateJobMatch(candidate, job))
      .filter(
        (result) =>
          (!targetJobId || result.job.id === targetJobId) &&
          (!query ||
            `${result.job.title} ${result.job.company} ${result.job.location}`
              .toLowerCase()
              .includes(query.toLowerCase())) &&
          (!suggestedOnly || suggested.includes(result.job.id)) &&
          (levelFilter === "all" || (result.job.level ?? "unclassified") === levelFilter),
      )
      .sort((a, b) => b.percentage - a.percentage);
  }, [candidate, listings, query, levelFilter, suggestedOnly, suggested, targetJobId]);

  useEffect(() => {
    if (targetJobId) {
      setPositionJobId(targetJobId);
      setQuery("");
      setSuggestedOnly(false);
    }
  }, [targetJobId]);

  const openMatch = matches.find((result) => result.job.id === openJobId);
  const topMatch = matches[0]?.percentage ?? 0;

  /**
   * By position: every candidate against one opening. The same
   * `calculateJobMatch` is reused, so a candidate's score cannot differ between
   * the two views — only the axis changes.
   */
  const ranked = useMemo(() => {
    if (!positionJob) return [];
    const needle = positionQuery.trim().toLowerCase();
    const scored = hasRequirements(positionJob);
    return candidates
      .map((item) => ({ candidate: item, result: calculateJobMatch(item, positionJob) }))
      .filter(({ candidate: item, result }) => {
        if (
          needle &&
          ![
            item.nameEn,
            item.nameKm,
            item.positionEn,
            item.positionKm,
            item.addressEn,
            item.addressKm,
          ]
            .filter(Boolean)
            .join(" ")
            .toLowerCase()
            .includes(needle)
        ) {
          return false;
        }
        if (scored && result.percentage < minScore) return false;
        if (scored && everySkill) {
          const skills = result.categoryScores.find((category) => category.key === "skills");
          // An opening that lists no skills asks for none: it must not empty the
          // list, or the filters look broken and the real cause is never shown.
          if (skills && skills.total > 0 && skills.matched < skills.total) return false;
        }
        return true;
      })
      .sort((a, b) =>
        hasRequirements(positionJob)
          ? b.result.percentage - a.result.percentage
          : (a.candidate.nameEn || a.candidate.nameKm).localeCompare(
              b.candidate.nameEn || b.candidate.nameKm,
            ),
      );
  }, [candidates, positionJob, positionQuery, minScore, everySkill]);

  const reviewedCandidate = candidates.find((item) => item.id === reviewCandidateId) ?? null;
  const reviewedResult =
    reviewedCandidate && positionJob ? calculateJobMatch(reviewedCandidate, positionJob) : null;

  const startNewListing = () => {
    setEditingListing({ ...emptyListing(), id: uid() });
    setManageOpen(true);
  };

  const chooseTemporaryFile = (file: File | undefined) => {
    if (!file) return;
    setTemporaryConsent(false);
    setTemporaryError("");
    setTemporaryStatus("");
    setTemporaryFile(null);
    if (temporaryCandidate) {
      setTemporaryCandidate(null);
      if (candidateId === temporaryCandidate.id) setCandidateId(candidates[0]?.id ?? "");
      setSuggestedOnly(false);
      setOpenJobId(null);
    }
    const extension = file.name.split(".").pop()?.toLowerCase();
    if (!["pdf", "docx", "pptx"].includes(extension ?? "")) {
      setTemporaryError("Choose a PDF, Word (.docx), or PowerPoint (.pptx) CV.");
      return;
    }
    if (file.size > 4 * 1024 * 1024) {
      setTemporaryError("CV files must be 4 MB or smaller.");
      return;
    }
    setTemporaryFile(file);
  };

  const matchTemporaryFile = async () => {
    if (!temporaryFile || !temporaryConsent || temporaryBusy || !serverMode) return;
    setTemporaryBusy(true);
    setTemporaryError("");
    setTemporaryStatus("");
    try {
      const profile = await api.matchTemporaryCv(temporaryFile);
      const matchedCandidate = makeTemporaryCandidate(profile);
      setTemporaryCandidate(matchedCandidate);
      setCandidateId(matchedCandidate.id);
      setSuggestedOnly(false);
      setTemporaryFile(null);
      if (temporaryFileRef.current) temporaryFileRef.current.value = "";
      setTemporaryStatus(
        `Temporary qualifications ready · ${profile.skills.length} skills extracted. No CV profile was saved.`,
      );
    } catch (error) {
      setTemporaryError(
        error instanceof Error ? error.message : "The CV could not be analyzed for matching.",
      );
    } finally {
      setTemporaryBusy(false);
    }
  };

  const clearTemporaryCandidate = () => {
    const temporaryId = temporaryCandidate?.id;
    setTemporaryCandidate(null);
    setTemporaryFile(null);
    setTemporaryConsent(false);
    setTemporaryStatus("");
    setTemporaryError("");
    if (temporaryFileRef.current) temporaryFileRef.current.value = "";
    if (candidateId === temporaryId) setCandidateId(candidates[0]?.id ?? "");
    setOpenJobId(null);
  };

  return (
    <div className="matching-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">HUMAN-REVIEWED RECOMMENDATIONS</span>
          <h2>
            ផ្គូផ្គងការងារ <span>/ Job Matching</span>
          </h2>
          <p>
            Compare CV qualifications with job requirements before discussing options with the
            candidate. Listings are labelled as demo, shared company data, or volunteer-entered.
          </p>
        </div>
        <div className="matching-heading-actions">
          <Button variant="secondary" icon={<Building2 />} onClick={() => setManageOpen(true)}>
            Manage listings ({listings.length})
          </Button>
          <Button icon={<Plus size={16} />} onClick={startNewListing}>
            Add real listing
          </Button>
        </div>
      </div>

      <section className="matching-stats" aria-label="Matching overview">
        <div className="stat-grid">
          {overviewStats.map((stat) => {
            const Icon = stat.icon;
            return (
              <Card className="stat-card" key={stat.label}>
                <div className={`stat-icon ${stat.tone}`}>
                  <Icon />
                </div>
                <div>
                  <span>{language === "km" ? stat.km : stat.label}</span>
                  <strong>{stat.value}</strong>
                  <small>{language === "km" ? stat.label : stat.km}</small>
                </div>
              </Card>
            );
          })}
        </div>
        <p className="stat-note">
          <Info size={14} />
          <span>
            {language === "km"
              ? "រាប់តែ CV រួចរាល់ មិនមែន DEMO ឬ CV ដែលបានបិទទុកទេ។ CV ត្រូវបានចាត់ទុកថាផ្គូផ្គងរួច នៅពេលមានការងារដែលនៅបើកដំណើរយ៉ាងតិចមួយត្រូវបានជ្រើសរើសសម្រាប់ការណែនាំ។"
              : "Counts cover completed, non-demo CVs only. A CV is matched when at least one live job has been marked for volunteer suggestion."}
          </span>
        </p>
      </section>

      {/* Two toggle buttons, not an ARIA tablist: a tablist promises arrow-key
          navigation and a labelled tabpanel, and neither exists here. */}
      <div className="matching-view-switch" role="group" aria-label="Matching view">
        <button
          type="button"
          aria-pressed={view === "candidate"}
          className={view === "candidate" ? "is-active" : ""}
          onClick={() => setView("candidate")}
        >
          <UsersRound size={15} /> By candidate
        </button>
        <button
          type="button"
          aria-pressed={view === "position"}
          className={view === "position" ? "is-active" : ""}
          onClick={() => setView("position")}
        >
          <BriefcaseBusiness size={15} /> By position
        </button>
      </div>

      <div className="matching-disclaimer">
        <ShieldCheck />
        <div>
          <b>
            Demo listings are fictional. Volunteer listings are real and stay{" "}
            {serverMode
              ? LOCAL_API
                ? "in the local SQLite database on this computer"
                : "in this deployment's database"
              : "only in this browser"}
            .
          </b>
          <p>
            Match scores are a rule-based comparison of skills, work experience, languages and
            education. Every suggestion is reviewed by a person; a score is never a hiring decision.
          </p>
          <p className={`matching-ai matching-ai-${ai.tone}`}>{ai.text}</p>
        </div>
        <Badge tone={ai.tone}>{ai.badge}</Badge>
      </div>

      {jobsError && (
        <div className="jobs-error" role="alert">
          <AlertCircle />
          <span>
            <b>Saved company listings could not be loaded</b>
            <small>{jobsError}</small>
          </span>
          <Button variant="ghost" onClick={onDismissJobsError}>
            Dismiss
          </Button>
        </div>
      )}

      {view === "candidate" && (
        <>
          <Card className="matching-candidate-panel">
            <div className="matching-candidate-select">
              <div className="matching-panel-icon">
                <UsersRound />
              </div>
              <div>
                <b>{candidate?.isTemporary ? "Temporary CV · not saved" : "Candidate to review"}</b>
                <span>
                  {candidate?.isTemporary
                    ? "Only extracted qualifications are held in this page for matching."
                    : "Only skills, experience, education, and languages are scored."}
                </span>
              </div>
              <Select
                value={candidate?.id ?? ""}
                onChange={(event) => {
                  setCandidateId(event.target.value);
                  if (event.target.value === temporaryCandidate?.id) setSuggestedOnly(false);
                }}
              >
                {candidates.map((item) => (
                  <option value={item.id} key={item.id}>
                    {item.nameEn || item.nameKm || "Unnamed candidate"}
                    {item.isDemo ? " — DEMO" : ""}
                  </option>
                ))}
                {temporaryCandidate && (
                  <option value={temporaryCandidate.id}>Temporary CV · not saved</option>
                )}
              </Select>
            </div>
            <div className="matching-summary">
              <div>
                <strong>{matches.length}</strong>
                <span>Listings reviewed</span>
              </div>
              <div>
                <strong>{topMatch}%</strong>
                <span>Highest current match</span>
              </div>
              <div>
                <strong>{candidate?.isTemporary ? "—" : suggested.length}</strong>
                <span>
                  {candidate?.isTemporary ? "Suggestions not saved" : "Marked suggestions"}
                </span>
              </div>
            </div>
          </Card>

          <Card className="temporary-match-card">
            <div className="temporary-match-heading">
              <div className="matching-panel-icon">
                <FileUp />
              </div>
              <div>
                <b>Match another volunteer’s CV temporarily</b>
                <span>
                  Extract job qualifications and compare them with listings. This does not create a
                  profile in My CVs. AI extraction can miss details, so verify the result against
                  the original CV.
                </span>
              </div>
              <input
                ref={temporaryFileRef}
                className="temporary-match-file-input"
                type="file"
                accept=".pdf,.docx,.pptx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document,application/vnd.openxmlformats-officedocument.presentationml.presentation"
                aria-label="Choose a CV for temporary job matching"
                onChange={(event) => chooseTemporaryFile(event.currentTarget.files?.[0])}
              />
              <Button
                variant="secondary"
                icon={<FileUp size={16} />}
                disabled={!serverMode || temporaryBusy}
                onClick={() => temporaryFileRef.current?.click()}
              >
                Choose CV
              </Button>
            </div>
            <div className="temporary-match-consent-row">
              <label className="temporary-match-consent">
                <input
                  type="checkbox"
                  checked={temporaryConsent}
                  disabled={temporaryBusy}
                  onChange={(event) => setTemporaryConsent(event.currentTarget.checked)}
                />
                <span>
                  I have permission to process this CV. Its text is sent to the configured AI
                  provider; neither the original file nor the extracted profile is saved by this
                  app.
                </span>
              </label>
              {temporaryFile && (
                <span className="temporary-match-file-name">
                  {temporaryFile.name} · {(temporaryFile.size / 1024 / 1024).toFixed(2)} MB
                </span>
              )}
              <Button
                loading={temporaryBusy}
                disabled={!serverMode || !temporaryFile || !temporaryConsent || temporaryBusy}
                onClick={() => void matchTemporaryFile()}
              >
                {temporaryBusy ? "Analyzing CV…" : "Analyze and match"}
              </Button>
            </div>
            {!serverMode && (
              <p className="temporary-match-notice">
                Connect to the server to use temporary CV analysis.
              </p>
            )}
            {temporaryBusy && (
              <p className="temporary-match-notice" role="status" aria-live="polite">
                Extracting job-related qualifications. The original file is not saved.
              </p>
            )}
            {temporaryError && (
              <p className="temporary-match-error" role="alert">
                {temporaryError}
              </p>
            )}
            {temporaryStatus && temporaryCandidate && (
              <div className="temporary-match-result" role="status">
                <span>{temporaryStatus}</span>
                <Button
                  variant="ghost"
                  icon={<Trash2 size={15} />}
                  onClick={clearTemporaryCandidate}
                >
                  Clear temporary CV
                </Button>
              </div>
            )}
          </Card>

          <Card className="matching-method">
            <div>
              <Target />
              <span>
                <b>How the percentage is calculated</b>
                <small>
                  Work experience &amp; hard skills 60% · Languages 20% · Education 15% · Soft
                  skills 5%. Hard skills and training certificates count inside Work experience;
                  only categories with listed requirements count. A missing requirement lowers that
                  category, and every missing item is shown — nothing is hidden or inferred.
                </small>
              </span>
            </div>
          </Card>

          {targetJobId && (() => {
            const focused = listings.find((item) => item.id === targetJobId);
            if (!focused) return null;
            return (
              <Card
                style={{
                  padding: "0.9rem 1.15rem",
                  display: "flex",
                  alignItems: "center",
                  justifyContent: "space-between",
                  gap: "1rem",
                  flexWrap: "wrap",
                  border: "1px solid #BFDBFE",
                  background: "#EFF6FF",
                }}
              >
                <span>
                  <strong>Focused position:</strong> {focused.title} — {focused.company}
                </span>
                {onClearTargetJob && (
                  <Button variant="ghost" onClick={onClearTargetJob}>
                    Show all listings
                  </Button>
                )}
              </Card>
            );
          })()}

          <Card className="matching-toolbar">
            <div className="search-field">
              <Search />
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search listings by title, company, or location..."
              />
            </div>
            <Select
              aria-label="Filter listings by experience level"
              value={levelFilter}
              onChange={(event) => setLevelFilter(event.target.value)}
            >
              <option value="all">All levels</option>
              <option value="entry">Entry level</option>
              <option value="mid">Mid level</option>
              <option value="senior">Senior</option>
              <option value="unclassified">Level not reviewed</option>
            </Select>
            <label>
              <input
                type="checkbox"
                checked={suggestedOnly}
                disabled={Boolean(candidate?.isTemporary)}
                onChange={(event) => setSuggestedOnly(event.target.checked)}
              />
              Show suggested matches only
            </label>
          </Card>

          <div className="matching-grid">
            {calculating && (
              <Card className="matching-empty">
                <div className="matching-loading" aria-live="polite">
                  <LoaderCircle className="spin" />
                  <span>
                    <b>Calculating match scores</b>
                    <small>Comparing {listings.length} listing(s) against this candidate.</small>
                  </span>
                </div>
              </Card>
            )}

            {!calculating && listings.length === 0 && (
              <Card className="matching-empty">
                <EmptyState
                  icon={<BriefcaseBusiness />}
                  title="No job listings available"
                  text="Add a real company listing to start matching, or reopen this page once listings exist."
                  action={
                    <Button icon={<Plus size={16} />} onClick={startNewListing}>
                      Add real listing
                    </Button>
                  }
                />
              </Card>
            )}

            {!calculating && listings.length > 0 && matches.length === 0 && (
              <Card className="matching-empty">
                <EmptyState
                  icon={<Search />}
                  title="No listings match this filter"
                  text="Clear the search or turn off the suggested-only filter to review every listing."
                  action={
                    <Button
                      variant="secondary"
                      onClick={() => {
                        setQuery("");
                        setSuggestedOnly(false);
                      }}
                    >
                      Show all listings
                    </Button>
                  }
                />
              </Card>
            )}

            {!calculating &&
              matches.map((result) => {
                const isSuggested = suggested.includes(result.job.id);
                const badge = listingBadge(result.job);
                const scored = hasRequirements(result.job);
                return (
                  <Card className="match-card" key={result.job.id}>
                    <div className="match-card-head">
                      <div
                        className="match-score"
                        style={{ "--match": `${result.percentage}%` } as CSSProperties}
                      >
                        <span>{scored ? `${result.percentage}%` : "—"}</span>
                        <small>{scored ? "match" : "not scored"}</small>
                      </div>
                      <div>
                        <div className="match-badges">
                          <Badge tone={badge.tone}>{badge.label}</Badge>
                          {result.job.level && result.job.level !== "unclassified" && (
                            <Badge tone={result.job.level === "entry" ? "success" : "neutral"}>
                              {levelLabel[result.job.level]}
                            </Badge>
                          )}
                          {!scored && <Badge tone="warning">NEEDS REQUIREMENTS</Badge>}
                          {isSuggested && <Badge tone="success">Suggested</Badge>}
                        </div>
                        <h3>{result.job.title}</h3>
                        <p>
                          <Building2 /> {result.job.company}
                        </p>
                      </div>
                    </div>
                    <div className="match-meta">
                      {result.job.headcount != null && (
                        <span>
                          <UsersRound /> {result.job.headcount} opening
                          {result.job.headcount === 1 ? "" : "s"}
                        </span>
                      )}
                      <span>
                        <MapPin /> {result.job.location || "Location not stated"}
                      </span>
                      <span>
                        <BriefcaseBusiness /> {result.job.workType || "Work type not stated"}
                      </span>
                    </div>
                    <p className="match-summary-copy" lang="km">{result.job.summary}</p>

                    <div className="match-breakdown">
                      {result.categoryScores
                        .filter((category) => category.total > 0)
                        .map((category) => (
                          <div className="breakdown-row" key={category.key}>
                            <span>{category.label}</span>
                            <div className="breakdown-bar" aria-hidden="true">
                              <i
                                style={
                                  {
                                    "--fill": `${(category.matched / category.total) * 100}%`,
                                  } as CSSProperties
                                }
                              />
                            </div>
                            <b>
                              {category.matched}/{category.total}
                            </b>
                            <small>{category.weight}% weight</small>
                          </div>
                        ))}
                    </div>

                    <div className="match-explanation">
                      <div>
                        <CheckCircle2 />
                        <span>
                          <b>
                            {result.matched.length}{" "}
                            {result.matched.length === 1 ? "requirement" : "requirements"} met
                          </b>
                          <small>
                            {result.matched.slice(0, 2).join(" · ") || "No direct matches yet"}
                          </small>
                        </span>
                      </div>
                      <div className={result.missing.length ? "has-missing" : ""}>
                        <AlertCircle />
                        <span>
                          <b>
                            {result.missing.length}{" "}
                            {result.missing.length === 1
                              ? "requirement missing or unproven"
                              : "requirements missing or unproven"}
                          </b>
                          <small>
                            {result.missing.slice(0, 2).join(" · ") ||
                              "No listed requirements missing"}
                          </small>
                        </span>
                      </div>
                    </div>

                    <div className="match-card-actions">
                      <Button variant="secondary" onClick={() => setOpenJobId(result.job.id)}>
                        Open job <ArrowRight size={15} />
                      </Button>
                      {!candidate?.isTemporary ? (
                        <Button
                          variant={isSuggested ? "success" : "primary"}
                          icon={isSuggested ? <Check size={15} /> : <Target size={15} />}
                          disabled={!candidate}
                          onClick={() => candidate && onToggleSuggested(candidate, result.job.id)}
                        >
                          {isSuggested ? "Suggested match" : "Mark as suggested"}
                        </Button>
                      ) : (
                        <span className="temporary-match-only-label">
                          Temporary result · not saved
                        </span>
                      )}
                    </div>
                  </Card>
                );
              })}
          </div>
        </>
      )}

      {view === "position" && (
        <PositionView
          candidates={candidates}
          listings={listings}
          positionJob={positionJob}
          onPick={(id) => setPositionJobId(id)}
          query={positionQuery}
          onQuery={setPositionQuery}
          minScore={minScore}
          onMinScore={setMinScore}
          everySkill={everySkill}
          onEverySkill={setEverySkill}
          ranked={ranked}
          onAddListing={startNewListing}
          onOpenCv={onOpenCv}
          onReview={(item) => setReviewCandidateId(item.id)}
          onToggleSuggested={onToggleSuggested}
        />
      )}

      {openMatch && candidate && (
        <JobReviewDialog
          result={openMatch}
          candidate={candidate}
          suggested={suggested.includes(openMatch.job.id)}
          allowSuggestion={!candidate.isTemporary}
          onToggle={() => onToggleSuggested(candidate, openMatch.job.id)}
          onClose={() => setOpenJobId(null)}
        />
      )}

      {reviewedCandidate && reviewedResult && positionJob && (
        <JobReviewDialog
          result={reviewedResult}
          candidate={reviewedCandidate}
          suggested={(reviewedCandidate.suggestedJobIds ?? []).includes(positionJob.id)}
          onToggle={() => onToggleSuggested(reviewedCandidate, positionJob.id)}
          onClose={() => setReviewCandidateId(null)}
        />
      )}

      {manageOpen && (
        <ManageListingsDialog
          listings={listings.filter(
            (job) =>
              job.source === "volunteer" || (canManageSharedListings && job.isShared === true),
          )}
          editing={editingListing}
          serverMode={serverMode}
          canManageSharedListings={canManageSharedListings}
          onStartNew={startNewListing}
          onEdit={setEditingListing}
          onCancelEdit={() => setEditingListing(null)}
          onSave={async (listing) => {
            // Keep the typed form open when the storage layer refuses the write.
            if (!(await onSaveListing(listing))) return false;
            setEditingListing(null);
            return true;
          }}
          onDelete={(id) => {
            onDeleteListing(id);
            setEditingListing(null);
          }}
          onClose={() => {
            setManageOpen(false);
            setEditingListing(null);
          }}
        />
      )}
    </div>
  );
}

/**
 * By position: one opening, every CV ranked against it.
 *
 * Same scorer, opposite axis. Filters are the three questions a volunteer
 * actually asks — who scores high enough, who has every listed skill, and where
 * is that one candidate — and each row can open the CV, open the full review, or
 * mark the pair as suggested.
 */
function PositionView({
  candidates,
  listings,
  positionJob,
  onPick,
  query,
  onQuery,
  minScore,
  onMinScore,
  everySkill,
  onEverySkill,
  ranked,
  onAddListing,
  onOpenCv,
  onReview,
  onToggleSuggested,
}: {
  candidates: Candidate[];
  listings: JobListing[];
  positionJob?: JobListing;
  onPick: (id: string) => void;
  query: string;
  onQuery: (value: string) => void;
  minScore: number;
  onMinScore: (value: number) => void;
  everySkill: boolean;
  onEverySkill: (value: boolean) => void;
  ranked: { candidate: Candidate; result: MatchResult }[];
  onAddListing: () => void;
  onOpenCv: (candidate: Candidate) => void;
  onReview: (candidate: Candidate) => void;
  onToggleSuggested: (candidate: Candidate, jobId: string) => void;
}) {
  if (!positionJob) {
    return (
      <Card className="matching-empty">
        <EmptyState
          icon={<BriefcaseBusiness />}
          title="No position to fill yet"
          text="Add a real company listing first, then every CV can be ranked against it."
          action={
            <Button icon={<Plus size={16} />} onClick={onAddListing}>
              Add real listing
            </Button>
          }
        />
      </Card>
    );
  }

  const requiredSkills = positionJob.requirements.skills;
  const scored = hasRequirements(positionJob);

  return (
    <>
      <Card className="position-panel">
        <div className="position-panel-head">
          <div>
            <span className="eyebrow">POSITION TO FILL</span>
            <h3>{positionJob.title}</h3>
            <p>
              <Building2 /> {positionJob.company}
              {positionJob.location ? ` · ${positionJob.location}` : ""}
              {positionJob.headcount != null
                ? ` · ${positionJob.headcount} opening${positionJob.headcount === 1 ? "" : "s"}`
                : ""}
              {positionJob.isDemo ? " · DEMO LISTING · FICTIONAL" : ""}
              {positionJob.isShared ? " · COMPANY LISTING" : ""}
            </p>
          </div>
          <Select
            aria-label="Position to fill"
            value={positionJob.id}
            onChange={(event) => onPick(event.target.value)}
          >
            {listings.map((job) => (
              <option value={job.id} key={job.id}>
                {job.title} — {job.company}
                {job.isDemo ? " (demo)" : ""}
              </option>
            ))}
          </Select>
        </div>
        <p className="position-requirements">
          <b>Listed skills:</b>{" "}
          {requiredSkills.length ? requiredSkills.join(" · ") : "No skills listed on this opening."}
        </p>
        {!scored && (
          <p className="position-requirements" role="status">
            This listing has no reviewed requirements yet. Candidates are shown alphabetically, not
            ranked. Review the job requirements before using matching.
          </p>
        )}
      </Card>

      <Card className="matching-toolbar">
        <div className="search-field">
          <Search />
          <Input
            value={query}
            onChange={(event) => onQuery(event.target.value)}
            placeholder="Search candidates by name, position, or address..."
          />
        </div>
        <div className="position-filters">
          <label>
            Minimum score
            <Input
              type="number"
              min={0}
              max={100}
              disabled={!scored}
              value={minScore}
              onChange={(event) => {
                const next = Number(event.target.value);
                onMinScore(Number.isFinite(next) ? Math.min(100, Math.max(0, next)) : 0);
              }}
            />
            <span>%</span>
          </label>
          <label>
            <input
              type="checkbox"
              disabled={!scored}
              checked={everySkill}
              onChange={(event) => onEverySkill(event.target.checked)}
            />
            Every listed skill
          </label>
        </div>
      </Card>

      <div className="ranked-list">
        {ranked.length === 0 ? (
          <Card className="matching-empty">
            <EmptyState
              icon={<Search />}
              title="No candidate matches this filter"
              text={
                candidates.length === 0
                  ? "There are no CVs in the library yet."
                  : "Lower the minimum score, turn off the skills filter, or clear the search."
              }
              action={
                candidates.length > 0 ? (
                  <Button
                    variant="secondary"
                    onClick={() => {
                      onQuery("");
                      onMinScore(0);
                      onEverySkill(false);
                    }}
                  >
                    Clear filters
                  </Button>
                ) : undefined
              }
            />
          </Card>
        ) : (
          ranked.map(({ candidate: item, result }, index) => {
            const isSuggested = (item.suggestedJobIds ?? []).includes(positionJob.id);
            const skills = result.categoryScores.find((category) => category.key === "skills");
            return (
              <Card className="ranked-row" key={item.id}>
                <span className="ranked-rank">{scored ? index + 1 : "—"}</span>
                <div className="ranked-who">
                  <b>{item.nameEn || item.nameKm || "Unnamed candidate"}</b>
                  <small>
                    {(item.positionEn || item.positionKm || "Position not stated") +
                      (item.addressEn ? ` · ${item.addressEn}` : "")}
                  </small>
                  <div className="ranked-badges">
                    {item.isDemo && <Badge tone="blue">DEMO</Badge>}
                    <Badge tone={item.status === "Completed" ? "success" : "warning"}>
                      {item.status}
                    </Badge>
                    {isSuggested && <Badge tone="success">Suggested</Badge>}
                  </div>
                </div>
                <div className="ranked-score">
                  <strong>{scored ? `${result.percentage}%` : "—"}</strong>
                  <small>{scored ? "match" : "not scored"}</small>
                </div>
                <div className="ranked-skills">
                  {skills && skills.total > 0 ? (
                    <>
                      <b>
                        {skills.matched}/{skills.total} skills
                      </b>
                      <small>{skills.matchedItems.slice(0, 3).join(" · ") || "None matched"}</small>
                    </>
                  ) : (
                    <small>No skills listed on the opening</small>
                  )}
                  <small className={result.missing.length ? "has-missing" : ""}>
                    {result.missing.length} requirement
                    {result.missing.length === 1 ? "" : "s"} missing
                  </small>
                </div>
                <div className="ranked-actions">
                  <Button variant="ghost" onClick={() => onOpenCv(item)}>
                    Open CV
                  </Button>
                  <Button variant="secondary" onClick={() => onReview(item)}>
                    Review
                  </Button>
                  <Button
                    variant={isSuggested ? "success" : "primary"}
                    icon={isSuggested ? <Check size={15} /> : <Target size={15} />}
                    onClick={() => onToggleSuggested(item, positionJob.id)}
                  >
                    {isSuggested ? "Suggested" : "Mark as suggested"}
                  </Button>
                </div>
              </Card>
            );
          })
        )}
      </div>
    </>
  );
}

function JobReviewDialog({
  result,
  candidate,
  suggested,
  allowSuggestion = true,
  onToggle,
  onClose,
}: {
  result: MatchResult;
  candidate: Candidate;
  suggested: boolean;
  allowSuggestion?: boolean;
  onToggle: () => void;
  onClose: () => void;
}) {
  return (
    <Modal title="Review suggested job match" onClose={onClose} wide>
      <div className="job-review">
        <div className="job-review-header">
          <div>
            <Badge tone={listingBadge(result.job).tone}>{listingBadge(result.job).label}</Badge>
            <h2 lang="km" style={{ fontFamily: '"Noto Sans Khmer", var(--font-sans)' }}>{result.job.title}</h2>
            <p>
              {result.job.company}
              {result.job.location ? ` · ${result.job.location}` : ""}
            </p>
          </div>
          <div className="job-review-score">
            <strong>{hasRequirements(result.job) ? `${result.percentage}%` : "—"}</strong>
            <span>{hasRequirements(result.job) ? "qualification match" : "not scored yet"}</span>
          </div>
        </div>

        <p
          className="job-review-summary"
          lang="km"
          style={{ fontFamily: '"Noto Sans Khmer", var(--font-sans)', lineHeight: 1.8, whiteSpace: "pre-line" }}
        >
          {result.job.summary}
        </p>
        {result.job.sourceFile && (
          <p className="job-review-summary">
            Source document: <code>{result.job.sourceFile}</code>
          </p>
        )}

        <div className="job-review-notice">
          <ShieldCheck />
          <span>
            This recommendation does not use age, gender, photo, address, contact details, or other
            personal traits. A volunteer must review the context before suggesting it.
          </span>
        </div>

        <div className="job-review-grid">
          <section>
            <h3>Requirement breakdown</h3>
            {result.categoryScores
              .filter((category) => category.total > 0)
              .map((category) => (
                <div className="requirement-group" key={category.key}>
                  <div>
                    <b>
                      {category.label} · {category.weight}% weight
                    </b>
                    <Badge tone={category.matched === category.total ? "success" : "warning"}>
                      {category.matched}/{category.total} matched
                    </Badge>
                  </div>
                  <ul>
                    {result.job.requirements[category.key].map((requirement) => {
                      const matches = category.matchedItems.includes(requirement);
                      return (
                        <li className={matches ? "matched" : "missing"} key={requirement}>
                          {matches ? <Check /> : <AlertCircle />}
                          {requirement}
                          {!matches && <small>not shown in this CV</small>}
                        </li>
                      );
                    })}
                  </ul>
                </div>
              ))}
            {result.categoryScores.every((category) => category.total === 0) && (
              <p className="job-review-empty">
                This listing has no recorded requirements, so no score breakdown is possible.
              </p>
            )}
          </section>

          <section>
            <h3>Candidate qualifications reviewed</h3>
            <div className="candidate-evidence">
              <div>
                <Sparkles />
                <span>
                  <b>Skills</b>
                  <small>{candidate.skillsEn.join(", ") || "No skills entered"}</small>
                </span>
              </div>
              <div>
                <BriefcaseBusiness />
                <span>
                  <b>Work experience</b>
                  <small>
                    {candidate.experiences
                      .map((item) => item.titleEn || item.titleKm)
                      .filter(Boolean)
                      .join(", ") || "No work experience entered"}
                  </small>
                </span>
              </div>
              <div>
                <GraduationCap />
                <span>
                  <b>Education</b>
                  <small>
                    {candidate.education
                      .map((item) => item.field || item.level)
                      .filter(Boolean)
                      .join(", ") || "No education entered"}
                  </small>
                </span>
              </div>
              <div>
                <Languages />
                <span>
                  <b>Languages</b>
                  <small>
                    {candidate.languages
                      .map(
                        (item) => `${item.name}${item.proficiency ? ` (${item.proficiency})` : ""}`,
                      )
                      .join(", ") || "No languages entered"}
                  </small>
                </span>
              </div>
            </div>
          </section>
        </div>

        <div className="job-review-actions">
          <Button variant="secondary" onClick={onClose}>
            Close
          </Button>
          {allowSuggestion && (
            <Button
              variant={suggested ? "success" : "primary"}
              icon={suggested ? <Check size={16} /> : <Target size={16} />}
              onClick={onToggle}
            >
              {suggested ? "Suggested match" : "Mark as suggested match"}
            </Button>
          )}
        </div>
      </div>
    </Modal>
  );
}

const splitList = (value: string) =>
  value
    .split(/[\n,]/)
    .map((item) => item.trim())
    .filter(Boolean);

const mergeRequirementText = (current: string, suggested: string[]) => {
  const values = [...splitList(current), ...suggested];
  const seen = new Set<string>();
  return values
    .filter((value) => {
      const key = value.toLocaleLowerCase();
      if (seen.has(key)) return false;
      seen.add(key);
      return true;
    })
    .join(", ");
};

function ManageListingsDialog({
  listings,
  editing,
  serverMode,
  canManageSharedListings,
  onStartNew,
  onEdit,
  onCancelEdit,
  onSave,
  onDelete,
  onClose,
}: {
  listings: JobListing[];
  editing: JobListing | null;
  serverMode: boolean;
  canManageSharedListings: boolean;
  onStartNew: () => void;
  onEdit: (listing: JobListing) => void;
  onCancelEdit: () => void;
  onSave: (listing: JobListing) => boolean | Promise<boolean>;
  onDelete: (id: string) => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState(() => (editing ? serializeDraft(editing) : emptyDraft()));
  const [confirmDeleteId, setConfirmDeleteId] = useState("");
  const [sheetImportOpen, setSheetImportOpen] = useState(false);
  const [importBusy, setImportBusy] = useState(false);
  const [suggesting, setSuggesting] = useState(false);
  const [pdfParsing, setPdfParsing] = useState(false);
  const [pdfError, setPdfError] = useState("");
  const pdfInputRef = useRef<HTMLInputElement | null>(null);
  const [suggestionMessage, setSuggestionMessage] = useState("");
  const [suggestionError, setSuggestionError] = useState("");
  const suggestionGeneration = useRef(0);

  useEffect(() => {
    suggestionGeneration.current += 1;
    setDraft(editing ? serializeDraft(editing) : emptyDraft());
    setConfirmDeleteId("");
    setSuggesting(false);
    setSuggestionMessage("");
    setSuggestionError("");
  }, [editing]);

  const patch = (updates: Partial<typeof draft>) =>
    setDraft((current) => ({ ...current, ...updates }));

  const handlePdfUpload = async (file: File | undefined) => {
    if (!file) return;
    setPdfError("");
    setPdfParsing(true);
    try {
      const { listing, needs_review: needsReview, warnings } = await api.parseJobPdf(file);
      const combined = [listing.title, listing.responsibilities, listing.summary, listing.benefits]
        .filter(Boolean)
        .join("\n");
      const clientGarbled =
        /(?:^|[\s•\-\(\[\{"'/,.;:!?])[\u17b6-\u17d3\u17dd]/.test(combined) ||
        /\u17d2(?![\u1780-\u17a2])/.test(combined);
      if (needsReview || (warnings && warnings.length > 0) || clientGarbled) {
        const detail = warnings && warnings.length > 0 ? warnings.join("; ") : "Garbled Khmer marks or missing Khmer detected.";
        setPdfError(
          `Needs manual review: ${detail} The form was not auto-filled.`,
        );
        return;
      }
      patch({
        title: listing.title || draft.title,
        company: listing.company || draft.company,
        location: listing.location || draft.location,
        workType: listing.work_type || draft.workType,
        responsibilities: listing.responsibilities || draft.responsibilities,
        summary: listing.summary || draft.summary,
      });
      setSuggestionMessage("PDF imported via Vision AI. Review and edit the fields before saving.");
    } catch (error) {
      setPdfError(error instanceof Error ? error.message : "Could not parse the PDF.");
    } finally {
      setPdfParsing(false);
      if (pdfInputRef.current) pdfInputRef.current.value = "";
    }
  };

  const suggestRequirements = async () => {
    const generation = ++suggestionGeneration.current;
    setSuggestionError("");
    setSuggestionMessage("");
    setSuggesting(true);
    try {
      const result = await api.suggestJobRequirements({
        title: draft.title,
        company: draft.company,
        workType: draft.workType,
        summary: draft.summary,
      });
      if (suggestionGeneration.current !== generation) return;
      setDraft((current) => ({
        ...current,
        skills: mergeRequirementText(current.skills, result.skills),
        experience: mergeRequirementText(current.experience, result.experience),
        education: mergeRequirementText(current.education, result.education),
        languages: mergeRequirementText(current.languages, result.languages),
      }));
      setSuggestionMessage(
        "Suggestions added to the editable fields. Review and correct them before saving.",
      );
    } catch (error) {
      if (suggestionGeneration.current !== generation) return;
      setSuggestionError(
        error instanceof Error
          ? error.message
          : "AI could not suggest requirements. You can enter them manually.",
      );
    } finally {
      if (suggestionGeneration.current === generation) setSuggesting(false);
    }
  };

  const headcountValid =
    !draft.headcount ||
    (Number.isInteger(Number(draft.headcount)) &&
      Number(draft.headcount) >= 1 &&
      Number(draft.headcount) <= 100_000);
  const valid = Boolean(draft.title.trim() && draft.company.trim() && headcountValid);
  const listingGroups = listings.reduce<Array<{ company: string; jobs: JobListing[] }>>(
    (groups, listing) => {
      const key = listing.company.trim().toLocaleLowerCase();
      const group = groups.find((item) => item.company.trim().toLocaleLowerCase() === key);
      if (group) group.jobs.push(listing);
      else groups.push({ company: listing.company, jobs: [listing] });
      return groups;
    },
    [],
  );

  return (
    <Modal
      title="Company job listings"
      onClose={() => {
        if (!importBusy) onClose();
      }}
      wide
    >
      <div className="manage-listings">
        <div className="studio-notice">
          <ShieldCheck />
          <div>
            <b>
              {serverMode
                ? LOCAL_API
                  ? "These listings are stored in the local server database"
                  : "These listings are stored in the hosted database for this account"
                : "These listings are stored only in this browser"}
            </b>
            <p>
              {serverMode
                ? LOCAL_API
                  ? "This local development server stores listings outside browser storage."
                  : "The signed-in account owns these listings. Administrators can review account listings."
                : "There is no sign-in and no server, so the app cannot verify who edits a listing. Treat this tab as the volunteer workstation: anyone with access to this browser profile can change these entries."}
            </p>
          </div>
          <Badge tone="blue">
            {serverMode ? (LOCAL_API ? "LOCAL SERVER" : "ACCOUNT DATABASE") : "LOCAL ONLY"}
          </Badge>
        </div>

        <div className="listing-manager">
          <div className="listing-manager-head">
            <h3>Manageable positions ({listings.length})</h3>
            <div className="listing-manager-actions">
              <Button
                variant="secondary"
                icon={<FileSpreadsheet size={16} />}
                disabled={importBusy}
                onClick={() => {
                  onCancelEdit();
                  setSheetImportOpen(true);
                }}
              >
                Import from sheet
              </Button>
              <Button
                variant="secondary"
                icon={<Plus size={16} />}
                disabled={importBusy}
                onClick={() => {
                  setSheetImportOpen(false);
                  onStartNew();
                }}
              >
                Add one position
              </Button>
            </div>
          </div>
          {listings.length === 0 ? (
            <EmptyState
              icon={<BriefcaseBusiness />}
              title="No real company listings yet"
              text="Only fictional demo listings are available. Add positions one at a time or import one company per spreadsheet row."
            />
          ) : (
            <ul className="listing-company-groups">
              {listingGroups.map((group) => (
                <li key={group.company.toLocaleLowerCase()}>
                  <div className="listing-company-heading">
                    <Building2 size={15} />
                    <b>{group.company}</b>
                    <small>
                      {group.jobs.length} position{group.jobs.length === 1 ? "" : "s"}
                    </small>
                  </div>
                  <ul className="listing-rows">
                    {group.jobs.map((listing) => (
                      <li key={listing.id}>
                        <div>
                          <b>{listing.title}</b>
                          <small>
                            {listing.headcount != null
                              ? `${listing.headcount} opening${listing.headcount === 1 ? "" : "s"}`
                              : "Headcount not specified"}
                            {listing.location ? ` · ${listing.location}` : ""}
                            {(() => {
                              const count =
                                listing.requirements.skills.length +
                                listing.requirements.experience.length +
                                listing.requirements.education.length +
                                listing.requirements.languages.length;
                              return ` · ${count} ${count === 1 ? "requirement" : "requirements"}`;
                            })()}
                          </small>
                        </div>
                        {(!listing.isShared || canManageSharedListings) && (
                          <div className="listing-row-actions">
                            <Button
                              variant="ghost"
                              icon={<Pencil size={15} />}
                              onClick={() => {
                                setSheetImportOpen(false);
                                onEdit(listing);
                              }}
                            >
                              Edit
                            </Button>
                            {confirmDeleteId === listing.id ? (
                              <>
                                <Button
                                  variant="secondary"
                                  onClick={() => {
                                    onDelete(listing.id);
                                    setConfirmDeleteId("");
                                  }}
                                >
                                  Confirm delete
                                </Button>
                                <Button variant="ghost" onClick={() => setConfirmDeleteId("")}>
                                  Keep
                                </Button>
                              </>
                            ) : (
                              <Button
                                variant="ghost"
                                icon={<Trash2 size={15} />}
                                onClick={() => setConfirmDeleteId(listing.id)}
                              >
                                Delete
                              </Button>
                            )}
                          </div>
                        )}
                      </li>
                    ))}
                  </ul>
                </li>
              ))}
            </ul>
          )}
        </div>

        {sheetImportOpen ? (
          <EmployerSheetImport
            onSave={onSave}
            onCancel={() => setSheetImportOpen(false)}
            onBusyChange={setImportBusy}
          />
        ) : (
          <div className="listing-editor">
            <div className="listing-manager-head">
              <h3>{editing ? "Edit listing" : "New company listing"}</h3>
              <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
                <input
                  ref={pdfInputRef}
                  type="file"
                  accept=".pdf,application/pdf"
                  style={{ display: "none" }}
                  onChange={(event) => void handlePdfUpload(event.target.files?.[0])}
                />
                <Button
                  variant="secondary"
                  disabled={!serverMode || pdfParsing}
                  loading={pdfParsing}
                  onClick={() => pdfInputRef.current?.click()}
                  title="Convert PDF pages to images and extract Khmer/English job details with Vision AI"
                >
                  {pdfParsing ? "Reading PDF..." : "Import from PDF"}
                </Button>
                {editing && (
                  <Button variant="ghost" onClick={onCancelEdit}>
                    Cancel edit
                  </Button>
                )}
              </div>
            </div>
            {pdfError && (
              <p className="field-error" style={{ marginBottom: 8 }}>
                {pdfError}
              </p>
            )}
            <div className="listing-form">
              <Field required label="Job title">
                <Input
                  value={draft.title}
                  onChange={(event) => patch({ title: event.target.value })}
                  placeholder="e.g. Customer Support Assistant"
                />
              </Field>
              <Field required label="Company">
                <Input
                  value={draft.company}
                  onChange={(event) => patch({ company: event.target.value })}
                  placeholder="Real company name"
                />
              </Field>
              <Field
                label="Experience level"
                hint="Review this classification against the source JD."
              >
                <Select
                  aria-label="Experience level"
                  value={draft.level}
                  onChange={(event) =>
                    patch({
                      level: event.target.value as NonNullable<JobListing["level"]>,
                    })
                  }
                >
                  <option value="unclassified">Not reviewed</option>
                  <option value="entry">Entry level</option>
                  <option value="mid">Mid level</option>
                  <option value="senior">Senior</option>
                </Select>
              </Field>
              <Field
                label="Openings (headcount)"
                hint="Leave blank if the source did not specify a count."
              >
                <Input
                  type="number"
                  min={1}
                  max={100000}
                  step={1}
                  value={draft.headcount}
                  onChange={(event) => patch({ headcount: event.target.value })}
                  placeholder="Not specified"
                />
              </Field>
              <Field label="Location">
                <Input
                  value={draft.location}
                  onChange={(event) => patch({ location: event.target.value })}
                  placeholder="City or province"
                />
              </Field>
              <Field label="Work type">
                <Input
                  value={draft.workType}
                  onChange={(event) => patch({ workType: event.target.value })}
                  placeholder="Full-time, part-time, contract..."
                />
              </Field>
              <Field label="Duty & Responsibility">
                <Textarea
                  rows={4}
                  lang="km"
                  value={draft.responsibilities}
                  onChange={(event) => patch({ responsibilities: event.target.value })}
                  placeholder="One bullet per line"
                />
              </Field>
              <Field label="Qualification & Requirements">
                <Textarea
                  rows={3}
                  lang="km"
                  value={draft.summary}
                  onChange={(event) => patch({ summary: event.target.value })}
                  placeholder="Qualifications and requirements, one bullet per line"
                />
              </Field>
              <div className="requirement-suggestion">
                <Button
                  variant="secondary"
                  icon={
                    suggesting ? (
                      <LoaderCircle className="spin" size={15} />
                    ) : (
                      <Sparkles size={15} />
                    )
                  }
                  loading={suggesting}
                  disabled={
                    !serverMode || suggesting || (!draft.summary.trim() && !draft.workType.trim())
                  }
                  onClick={() => void suggestRequirements()}
                  title="Suggest only explicit requirements from the job description and work conditions"
                >
                  Suggest requirements with AI
                </Button>
                <small>
                  AI suggestions are not saved or scored until you review them and save this
                  listing.
                </small>
                {suggestionMessage && <small role="status">{suggestionMessage}</small>}
                {suggestionError && (
                  <small className="is-error" role="alert">
                    {suggestionError}
                  </small>
                )}
              </div>
              <Field label="Required skills" hint="One per line or comma-separated.">
                <Textarea
                  rows={2}
                  value={draft.skills}
                  onChange={(event) => patch({ skills: event.target.value })}
                  placeholder="Communication, Teamwork"
                />
              </Field>
              <Field label="Required experience" hint="One per line or comma-separated.">
                <Textarea
                  rows={2}
                  value={draft.experience}
                  onChange={(event) => patch({ experience: event.target.value })}
                  placeholder="Customer Service"
                />
              </Field>
              <Field label="Required education" hint="One per line or comma-separated.">
                <Textarea
                  rows={2}
                  value={draft.education}
                  onChange={(event) => patch({ education: event.target.value })}
                  placeholder="Grade 12"
                />
              </Field>
              <Field label="Required languages" hint="One per line or comma-separated.">
                <Textarea
                  rows={2}
                  value={draft.languages}
                  onChange={(event) => patch({ languages: event.target.value })}
                  placeholder="Khmer, English"
                />
              </Field>
            </div>
            <div className="listing-editor-actions">
              <small>
                {valid
                  ? "Only job-relevant requirements are used for matching."
                  : !headcountValid
                    ? "Openings must be a whole number from 1 to 100,000, or left blank."
                    : "Job title and company are required before saving."}
              </small>
              <Button
                variant="success"
                icon={<Check size={16} />}
                disabled={!valid}
                onClick={async () => {
                  // "Company listings" opens the manager with no listing selected, so
                  // the editor still works: a fresh id is created on save.
                  const base = editing ?? { ...emptyListing(), id: uid() };
                  const saved = await onSave({
                    ...base,
                    title: draft.title.trim(),
                    company: draft.company.trim(),
                    level: draft.level,
                    headcount: draft.headcount ? Number(draft.headcount) : null,
                    location: draft.location.trim(),
                    workType: draft.workType.trim(),
                    responsibilities: draft.responsibilities.trim(),
                    summary: draft.summary.trim(),
                    requirements: {
                      skills: splitList(draft.skills),
                      experience: splitList(draft.experience),
                      education: splitList(draft.education),
                      languages: splitList(draft.languages),
                    },
                  });
                  // Clear the form only after the write succeeded, and only when it
                  // was a new listing (an edit already reloads from `editing`).
                  if (saved && !editing) setDraft(emptyDraft());
                }}
              >
                Save company listing
              </Button>
            </div>
          </div>
        )}
      </div>
    </Modal>
  );
}

type SheetImportItem = {
  key: string;
  sourceRow: number;
  sourceKey: string;
  warnings: string[];
  listing: JobListing;
  saved: boolean;
};

function EmployerSheetImport({
  onSave,
  onCancel,
  onBusyChange,
}: {
  onSave: (listing: JobListing) => boolean | Promise<boolean>;
  onCancel: () => void;
  onBusyChange: (busy: boolean) => void;
}) {
  const [source, setSource] = useState("");
  const [items, setItems] = useState<SheetImportItem[]>([]);
  const [globalWarnings, setGlobalWarnings] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [parsed, setParsed] = useState(false);

  const preview = () => {
    const result = parseEmployerSheet(source);
    setError(result.error);
    setGlobalWarnings(result.warnings);
    setItems((current) => {
      const previous = new Map(current.map((item) => [item.sourceKey, item]));
      return result.listings.map((item) => {
        const existing = previous.get(item.sourceKey);
        return {
          key: item.sourceKey,
          sourceRow: item.sourceRow,
          sourceKey: item.sourceKey,
          warnings: item.warnings,
          saved: existing?.saved ?? false,
          listing: existing?.listing ?? {
            ...emptyListing(),
            id: uid(),
            title: item.title,
            company: item.company,
            headcount: item.headcount,
            location: item.location,
            workType: item.workType,
            summary: item.summary,
            requirements: item.requirements,
          },
        };
      });
    });
    setParsed(true);
  };

  const patchItem = (key: string, changes: Partial<JobListing>) =>
    setItems((current) =>
      current.map((item) =>
        item.key === key ? { ...item, listing: { ...item.listing, ...changes } } : item,
      ),
    );

  const removeItem = (key: string) =>
    setItems((current) => current.filter((item) => item.key !== key));

  const importAll = async () => {
    const pending = items.filter((item) => !item.saved);
    if (!pending.length) return;
    const invalid = pending.find(
      (item) => !item.listing.title.trim() || !item.listing.company.trim(),
    );
    if (invalid) {
      setError("Every position needs a title and company name before importing.");
      return;
    }
    const invalidCount = pending.find(
      (item) =>
        item.listing.headcount != null &&
        (!Number.isInteger(item.listing.headcount) ||
          item.listing.headcount < 1 ||
          item.listing.headcount > 100_000),
    );
    if (invalidCount) {
      setError("Headcount must be a whole number from 1 to 100,000, or left blank.");
      return;
    }

    setBusy(true);
    onBusyChange(true);
    setError("");
    let savedNow = 0;
    try {
      for (const item of pending) {
        const success = await onSave({
          ...item.listing,
          title: item.listing.title.trim(),
          company: item.listing.company.trim(),
        });
        if (!success) {
          setError(
            `Saved ${savedNow} position(s) in this attempt. The remaining drafts are still here; fix the save problem and retry.`,
          );
          return;
        }
        savedNow += 1;
        setItems((current) =>
          current.map((candidate) =>
            candidate.key === item.key ? { ...candidate, saved: true } : candidate,
          ),
        );
      }
    } catch {
      setError(
        `Saved ${savedNow} position(s) in this attempt. The remaining drafts are still here; retry after checking the server.`,
      );
      return;
    } finally {
      setBusy(false);
      onBusyChange(false);
    }
  };

  const remaining = items.filter((item) => !item.saved).length;

  return (
    <section className="listing-editor sheet-import">
      <div className="listing-manager-head">
        <div>
          <h3>Import company responses</h3>
          <p className="sheet-import-subtitle">
            Paste the Google Forms response header and company rows from the spreadsheet.
          </p>
        </div>
        <Button variant="ghost" icon={<X size={15} />} disabled={busy} onClick={onCancel}>
          Back to listings
        </Button>
      </div>

      <div className="sheet-import-notice">
        <b>One company row can create several position listings.</b>
        <p>
          Each line in “Positions (Headcount)” becomes its own listing. Separate comma-separated
          roles are split when each includes an explicit count. Recruitment contact details are not
          imported. Pasted Drive links are not opened, so add structured requirements manually
          before relying on match scores.
        </p>
      </div>

      <Field
        label="Spreadsheet rows"
        hint="Copy the header row and company response rows. Tabs or comma-separated CSV are supported."
      >
        <Textarea
          rows={7}
          value={source}
          disabled={busy}
          onChange={(event) => {
            setSource(event.target.value);
            if (parsed) setParsed(false);
            setError("");
          }}
          placeholder="Timestamp    Company Name    Company Introduction    Address    Positions (Headcount)    Working Conditions    Job Description ..."
          aria-label="Paste company spreadsheet rows"
        />
      </Field>

      <div className="sheet-import-actions">
        <small>Source rows are previewed first; nothing is saved until you choose Import.</small>
        <Button
          variant="secondary"
          icon={<FileSpreadsheet size={15} />}
          disabled={!source.trim() || busy}
          onClick={preview}
        >
          Preview positions
        </Button>
      </div>

      {error && (
        <div className="sheet-import-error" role="alert">
          {error}
        </div>
      )}
      {globalWarnings.map((warning) => (
        <div className="sheet-import-warning" role="status" key={warning}>
          {warning}
        </div>
      ))}

      {parsed && items.length > 0 && (
        <>
          <div className="sheet-import-summary">
            <b>
              {items.length} position draft{items.length === 1 ? "" : "s"}
            </b>
            <span>
              from {new Set(items.map((item) => item.sourceRow)).size} company response row(s)
            </span>
          </div>
          <div className="sheet-import-preview-list">
            {items.map((item, index) => (
              <article
                className={`sheet-import-card${item.saved ? " is-saved" : ""}`}
                key={item.key}
              >
                <div className="sheet-import-card-head">
                  <div>
                    <b>Position {index + 1}</b>
                    <small>Spreadsheet row {item.sourceRow}</small>
                  </div>
                  {item.saved ? (
                    <Badge tone="success">IMPORTED</Badge>
                  ) : (
                    <Button
                      variant="ghost"
                      disabled={busy}
                      onClick={() => removeItem(item.key)}
                      aria-label={`Remove position draft ${item.listing.title}`}
                    >
                      <X size={15} />
                    </Button>
                  )}
                </div>
                <div className="sheet-import-fields">
                  <Field required label="Position title">
                    <Input
                      value={item.listing.title}
                      disabled={item.saved || busy}
                      onChange={(event) => patchItem(item.key, { title: event.target.value })}
                    />
                  </Field>
                  <Field required label="Company">
                    <Input
                      value={item.listing.company}
                      disabled={item.saved || busy}
                      onChange={(event) => patchItem(item.key, { company: event.target.value })}
                    />
                  </Field>
                  <Field label="Headcount" hint="Blank means the form did not specify it.">
                    <Input
                      type="number"
                      min={1}
                      max={100000}
                      step={1}
                      value={item.listing.headcount ?? ""}
                      disabled={item.saved || busy}
                      onChange={(event) =>
                        patchItem(item.key, {
                          headcount: event.target.value ? Number(event.target.value) : null,
                        })
                      }
                      placeholder="Not specified"
                    />
                  </Field>
                  <Field label="Location">
                    <Input
                      value={item.listing.location}
                      disabled={item.saved || busy}
                      onChange={(event) => patchItem(item.key, { location: event.target.value })}
                    />
                  </Field>
                  <Field label="Work conditions">
                    <Textarea
                      rows={2}
                      value={item.listing.workType}
                      disabled={item.saved || busy}
                      onChange={(event) => patchItem(item.key, { workType: event.target.value })}
                    />
                  </Field>
                  <Field label="Summary">
                    <Textarea
                      rows={3}
                      value={item.listing.summary}
                      disabled={item.saved || busy}
                      onChange={(event) => patchItem(item.key, { summary: event.target.value })}
                    />
                  </Field>
                  <Field
                    label="Required skills"
                    hint="Soft skills score in the 5% layer; tools and technical skills count as hard skills in Work experience. One per line or comma-separated."
                  >
                    <Textarea
                      rows={2}
                      value={item.listing.requirements.skills.join(", ")}
                      disabled={item.saved || busy}
                      onChange={(event) =>
                        patchItem(item.key, {
                          requirements: {
                            ...item.listing.requirements,
                            skills: splitList(event.target.value),
                          },
                        })
                      }
                    />
                  </Field>
                  <Field
                    label="Required experience or hard skills"
                    hint="Years, roles, or technical skills. A stated number of years is checked against the CV's own dates. One per line or comma-separated."
                  >
                    <Textarea
                      rows={2}
                      value={item.listing.requirements.experience.join(", ")}
                      disabled={item.saved || busy}
                      onChange={(event) =>
                        patchItem(item.key, {
                          requirements: {
                            ...item.listing.requirements,
                            experience: splitList(event.target.value),
                          },
                        })
                      }
                    />
                  </Field>
                  <Field label="Required education" hint="One per line or comma-separated.">
                    <Textarea
                      rows={2}
                      value={item.listing.requirements.education.join(", ")}
                      disabled={item.saved || busy}
                      onChange={(event) =>
                        patchItem(item.key, {
                          requirements: {
                            ...item.listing.requirements,
                            education: splitList(event.target.value),
                          },
                        })
                      }
                    />
                  </Field>
                  <Field label="Required languages" hint="One per line or comma-separated.">
                    <Textarea
                      rows={2}
                      value={item.listing.requirements.languages.join(", ")}
                      disabled={item.saved || busy}
                      onChange={(event) =>
                        patchItem(item.key, {
                          requirements: {
                            ...item.listing.requirements,
                            languages: splitList(event.target.value),
                          },
                        })
                      }
                    />
                  </Field>
                </div>
                <div className="sheet-import-warning">{item.warnings.join(" ")}</div>
              </article>
            ))}
          </div>
          <div className="sheet-import-footer">
            <small>
              {remaining
                ? `${remaining} position(s) are ready to import. You can edit structured requirements after import.`
                : "All reviewed positions have been imported."}
            </small>
            {remaining > 0 ? (
              <Button variant="success" disabled={busy} onClick={() => void importAll()}>
                {busy
                  ? "Importing positions…"
                  : `Import ${remaining} position${remaining === 1 ? "" : "s"}`}
              </Button>
            ) : (
              <Button variant="success" onClick={onCancel}>
                Done
              </Button>
            )}
          </div>
        </>
      )}
    </section>
  );
}

type ListingDraft = {
  title: string;
  company: string;
  level: NonNullable<JobListing["level"]>;
  headcount: string;
  location: string;
  workType: string;
  responsibilities: string;
  summary: string;
  skills: string;
  experience: string;
  education: string;
  languages: string;
};

const emptyDraft = (): ListingDraft => ({
  title: "",
  company: "",
  level: "unclassified",
  headcount: "",
  location: "",
  workType: "",
  responsibilities: "",
  summary: "",
  skills: "",
  experience: "",
  education: "",
  languages: "",
});

const serializeDraft = (listing: JobListing): ListingDraft => ({
  title: listing.title,
  company: listing.company,
  level: listing.level ?? "unclassified",
  headcount: listing.headcount == null ? "" : String(listing.headcount),
  location: listing.location,
  workType: listing.workType,
  responsibilities: listing.responsibilities ?? "",
  summary: listing.summary,
  skills: listing.requirements.skills.join(", "),
  experience: listing.requirements.experience.join(", "),
  education: listing.requirements.education.join(", "),
  languages: listing.requirements.languages.join(", "),
});
