import {
  AlertCircle,
  ArrowRight,
  BriefcaseBusiness,
  Building2,
  Check,
  CheckCircle2,
  ChevronDown,
  FileSpreadsheet,
  GraduationCap,
  Languages,
  MapPin,
  Search,
  ShieldCheck,
  Sparkles,
  Target,
  UsersRound,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import {
  collectJobHardSkills,
  collectJobSoftSkills,
  DATASHEET_BY_ID,
  matchesSynonymOrDefinition,
  normalizeKeyword as normalize,
} from "../jobKeywords";
import {
  countJobSuggestions,
  getCompanyMatchSummaries,
  getMatchingOverview,
  MAX_SUGGESTIONS_PER_JOB,
} from "../matchingStats";
import { matchesCandidateQuery } from "../candidateSearch";
import {
  allCandidatesFileName,
  allCompaniesFileName,
  candidateFileName,
  candidateSheetRows,
  companyFileName,
  companySheetRows,
  MAX_POSITIONS_PER_CANDIDATE,
  sheetName,
  type CandidatePosition,
  type SheetRow,
} from "../exports/companyExport";
import { downloadWorkbook, type ExportSheet } from "../exports/workbook";
import type {
  Candidate,
  EvidenceStatus,
  JobListing,
  Language,
  RequirementCategory,
  RequirementPriority,
} from "../types";
import { Badge, Button, Card, EmptyState, Input, Modal, OwnerFilter, Select, Skeleton } from "./ui";

/** Which export is running, so each button can show its own spinner. */
type ExportTarget = "company" | "allCompanies" | "candidate" | "allCandidates";

const COMPANY_COLUMN_WIDTHS = [34, 46, 12];
const CANDIDATE_COLUMN_WIDTHS = [42, 46];

/** The name a volunteer sees on screen, used as the sheet and file label. */
const personName = (item: Candidate): string =>
  (item.nameEn || item.nameKm || "Unnamed candidate").trim();

type RequirementKey = "skills" | "experience" | "education" | "languages";

type CategoryScore = {
  key: RequirementKey;
  label: string;
  weight: number;
  matched: number;
  total: number;
  matchedItems: string[];
  missingItems: string[];
  items: {
    requirement: string;
    matched: boolean;
    priority: RequirementPriority;
    evidence: EvidenceStatus;
  }[];
};

type MatchResult = {
  job: JobListing;
  percentage: number;
  matched: string[];
  missing: string[];
  categoryScores: CategoryScore[];
};

type CandidateOption = Pick<Candidate, "id" | "nameEn" | "nameKm" | "isDemo" | "ownerEmail">;

const candidateOptionLabel = (candidate: CandidateOption) => {
  const name = candidate.nameEn || candidate.nameKm || "Unnamed candidate";
  return candidate.isDemo ? `${name} — DEMO` : name;
};

/** A native <select> cannot host a search field, so use an ARIA combobox instead. */
function CandidatePicker({
  candidates,
  value,
  onChange,
}: {
  candidates: readonly CandidateOption[];
  value: string;
  onChange: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const selected = candidates.find((item) => item.id === value);
  const filtered = useMemo(() => {
    return candidates.filter((item) => matchesCandidateQuery(item, search));
  }, [candidates, search]);
  const active = Math.min(activeIndex, Math.max(filtered.length - 1, 0));

  useEffect(() => setActiveIndex(0), [search]);

  useEffect(() => {
    if (!open) return;
    searchRef.current?.focus();
    const onPointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  const close = () => {
    setOpen(false);
    setSearch("");
    triggerRef.current?.focus();
  };
  const pick = (id: string) => {
    onChange(id);
    setOpen(false);
    setSearch("");
    triggerRef.current?.focus();
  };

  return (
    <div className="candidate-picker" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="input candidate-picker-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => {
          setSearch("");
          setActiveIndex(0);
          setOpen((current) => !current);
        }}
      >
        <span>
          {selected ? (
            <>
              {candidateOptionLabel(selected)}
              {selected.ownerEmail && (
                <small className="owner-line">Owner · {selected.ownerEmail}</small>
              )}
            </>
          ) : (
            "Select a candidate"
          )}
        </span>
        <ChevronDown size={16} />
      </button>
      {open && (
        <div className="candidate-picker-popover">
          <div className="candidate-picker-search">
            <Search size={15} />
            <input
              ref={searchRef}
              className="input"
              type="search"
              role="combobox"
              aria-label="Search candidate name or owner email"
              aria-expanded="true"
              aria-controls={filtered.length ? "candidate-picker-options" : undefined}
              aria-activedescendant={
                filtered.length ? `candidate-picker-option-${active}` : undefined
              }
              autoComplete="off"
              placeholder="Search name or owner email…"
              value={search}
              onChange={(event) => setSearch(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown") {
                  event.preventDefault();
                  setActiveIndex((current) =>
                    Math.min(current + 1, Math.max(filtered.length - 1, 0)),
                  );
                } else if (event.key === "ArrowUp") {
                  event.preventDefault();
                  setActiveIndex((current) => Math.max(current - 1, 0));
                } else if (event.key === "Enter") {
                  event.preventDefault();
                  if (filtered[active]) pick(filtered[active].id);
                } else if (event.key === "Escape") {
                  event.preventDefault();
                  close();
                }
              }}
            />
          </div>
          {filtered.length === 0 ? (
            <p className="candidate-picker-empty">No candidates found</p>
          ) : (
            <ul className="candidate-picker-options" id="candidate-picker-options" role="listbox">
              {filtered.map((item, index) => (
                <li
                  key={item.id}
                  id={`candidate-picker-option-${index}`}
                  role="option"
                  aria-selected={item.id === value}
                  className={`candidate-picker-option ${index === active ? "is-active" : ""}`}
                  onMouseEnter={() => setActiveIndex(index)}
                  onClick={() => pick(item.id)}
                >
                  <span>{candidateOptionLabel(item)}</span>
                  {item.ownerEmail && (
                    <small className="owner-line">Owner · {item.ownerEmail}</small>
                  )}
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

type PositionOption = Pick<JobListing, "id" | "title" | "company" | "location" | "isDemo">;

const positionOptionLabel = (job: PositionOption) =>
  `${job.title}${job.company ? ` — ${job.company}` : ""}${job.isDemo ? " (demo)" : ""}`;

/** A native <select> cannot host a search field, so use an ARIA combobox instead. */
function PositionPicker({
  positions,
  value,
  onChange,
}: {
  positions: readonly PositionOption[];
  value: string;
  onChange: (id: string) => void;
}) {
  const [open, setOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [activeIndex, setActiveIndex] = useState(0);
  const rootRef = useRef<HTMLDivElement>(null);
  const triggerRef = useRef<HTMLButtonElement>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const selected = positions.find((item) => item.id === value);
  const filtered = useMemo(() => {
    const needle = search.trim().toLowerCase();
    if (!needle) return positions;
    return positions.filter((item) =>
      [item.title, item.company, item.location].some((text) =>
        (text || "").toLowerCase().includes(needle),
      ),
    );
  }, [positions, search]);
  const active = Math.min(activeIndex, Math.max(filtered.length - 1, 0));

  useEffect(() => setActiveIndex(0), [search]);

  useEffect(() => {
    if (!open) return;
    searchRef.current?.focus();
    const onPointerDown = (event: PointerEvent) => {
      if (!rootRef.current?.contains(event.target as Node)) setOpen(false);
    };
    document.addEventListener("pointerdown", onPointerDown);
    return () => document.removeEventListener("pointerdown", onPointerDown);
  }, [open]);

  const close = () => {
    setOpen(false);
    setSearch("");
    triggerRef.current?.focus();
  };
  const pick = (id: string) => {
    onChange(id);
    setOpen(false);
    setSearch("");
    triggerRef.current?.focus();
  };

  return (
    <div className="position-picker" ref={rootRef}>
      <button
        ref={triggerRef}
        type="button"
        className="input position-picker-trigger"
        aria-haspopup="listbox"
        aria-expanded={open}
        onClick={() => {
          setSearch("");
          setActiveIndex(0);
          setOpen((current) => !current);
        }}
      >
        <span>{selected ? positionOptionLabel(selected) : "Select a position"}</span>
        <ChevronDown size={16} />
      </button>
      {open && (
        <div className="position-picker-popover">
          <div className="position-picker-search">
            <Search size={15} />
            <input
              ref={searchRef}
              className="input"
              type="search"
              role="combobox"
              aria-label="Search positions"
              aria-expanded="true"
              aria-controls={filtered.length ? "position-picker-options" : undefined}
              aria-activedescendant={
                filtered.length ? `position-picker-option-${active}` : undefined
              }
              autoComplete="off"
              placeholder="Search position, company, or location…"
              value={search}
              onChange={(event) => setSearch(event.currentTarget.value)}
              onKeyDown={(event) => {
                if (event.key === "ArrowDown") {
                  event.preventDefault();
                  setActiveIndex((current) =>
                    Math.min(current + 1, Math.max(filtered.length - 1, 0)),
                  );
                } else if (event.key === "ArrowUp") {
                  event.preventDefault();
                  setActiveIndex((current) => Math.max(current - 1, 0));
                } else if (event.key === "Enter") {
                  event.preventDefault();
                  if (filtered[active]) pick(filtered[active].id);
                } else if (event.key === "Escape") {
                  event.preventDefault();
                  close();
                }
              }}
            />
          </div>
          {filtered.length === 0 ? (
            <p className="position-picker-empty">No positions found</p>
          ) : (
            <ul className="position-picker-options" id="position-picker-options" role="listbox">
              {filtered.map((item, index) => (
                <li
                  key={item.id}
                  id={`position-picker-option-${index}`}
                  role="option"
                  aria-selected={item.id === value}
                  className={`position-picker-option ${index === active ? "is-active" : ""}`}
                  onMouseEnter={() => setActiveIndex(index)}
                  onClick={() => pick(item.id)}
                >
                  <b>{positionOptionLabel(item)}</b>
                  <small>{item.location || "Location not stated"}</small>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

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

/**
 * The printable requirement lines: the string categories only.
 *
 * `JobRequirements.priorities` holds `{category, value, priority}` objects, so it
 * must never be flattened into a badge child — flattening every key is what threw
 * React error #31 ("objects are not valid as a React child").
 */
const listedRequirements = (job: JobListing): string[] => {
  const requirements = job.requirements;
  // Same duty-keyword fallback the scorer uses (calculateJobMatch), so the dialog
  // never lists "nothing" for a listing it scores.
  const dutyKeywords =
    requirements.duty_keywords && requirements.duty_keywords.length > 0
      ? requirements.duty_keywords
      : (DATASHEET_BY_ID.get(job.id)?.requirements?.duty_keywords ?? []);
  const seen = new Set<string>();
  const listed: string[] = [];
  for (const raw of [
    ...requirements.skills,
    ...requirements.experience,
    ...requirements.education,
    ...requirements.languages,
    ...dutyKeywords,
    ...(requirements.education_fields ?? []),
  ]) {
    const text = raw.trim();
    const key = text.toLowerCase();
    if (!text || seen.has(key)) continue;
    seen.add(key);
    listed.push(text);
  }
  return listed;
};

/** A listing with no requirements scores 0% against every CV; say so instead. */
const hasRequirements = (job: JobListing): boolean => listedRequirements(job).length > 0;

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

  const checkRequirement = (
    key: RequirementKey,
    requirement: string,
  ): [boolean, string, EvidenceStatus] => {
    const normalized = normalize(requirement);
    if (!normalized) return [false, requirement, "not_shown"];
    if (key === "education") {
      const rank = educationRank(normalized);
      if (rank) {
        const met = cvEducationRank >= rank;
        return [met, requirement, met ? "direct" : "does_not_meet_minimum"];
      }
    }
    if (key === "experience") {
      const needed = yearsRequired(requirement);
      if (needed !== null) {
        const found = String(Number(years.toFixed(1)));
        const met = years >= needed;
        return [
          met,
          `${requirement} (${found} years on CV)`,
          met ? "direct" : "does_not_meet_minimum",
        ];
      }
    }
    const matched = matchesSynonymOrDefinition(normalized, haystacks[key]);
    if (!matched) return [false, requirement, "not_shown"];
    return [
      true,
      requirement,
      ` ${haystacks[key]} `.includes(` ${normalized} `) ? "direct" : "transferable",
    ];
  };

  const matched: string[] = [];
  const missing: string[] = [];
  let score = 0;
  let availableWeight = 0;

  const categoryScores: CategoryScore[] = CATEGORY_ORDER.map((category) => {
    const items = requirements[category.key];
    const matchedItems: string[] = [];
    const missingItems: string[] = [];
    const scoredItems: CategoryScore["items"] = [];
    items.forEach((requirement) => {
      const [ok, shown, evidence] = checkRequirement(category.key, requirement);
      const priorityCategories: RequirementCategory[] =
        category.key === "experience" ? ["experience", "skills", "duty_keywords"] : [category.key];
      const priority =
        priorityCategories
          .map(
            (sourceCategory) =>
              job.requirements.priorities?.find(
                (item) =>
                  item.category === sourceCategory &&
                  normalize(item.value) === normalize(requirement),
              )?.priority,
          )
          .find((value): value is RequirementPriority => value !== undefined) ?? "preferred";
      scoredItems.push({ requirement: shown, matched: ok, priority, evidence });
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
      items: scoredItems,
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
  allCandidates,
  listings,
  serverMode,
  language,
  loading = false,
  onToggleSuggested,
  onOpenCv,
  ownerRecords,
  ownerScope,
  onOwnerScope,
  targetJobId,
  onClearTargetJob,
}: {
  candidates: Candidate[];
  /** Unfiltered pool preserves the cross-owner per-job suggestion cap. */
  allCandidates: Candidate[];
  listings: JobListing[];
  serverMode: boolean;
  language: Language;
  /** The backend's CV and listing feeds are still arriving. */
  loading?: boolean;
  onToggleSuggested: (candidate: Candidate, jobId: string) => void;
  /** Opens one candidate's CV in the wizard. */
  onOpenCv: (candidate: Candidate) => void;
  ownerRecords: Candidate[];
  ownerScope: string;
  onOwnerScope: (value: string) => void;
  targetJobId?: string | null;
  onClearTargetJob?: () => void;
}) {
  // Only completed CVs can be reviewed by candidate. Records arrive after
  // mount in server mode, so the selected id is repaired below as they load.
  const reviewableCandidates = useMemo(
    () => candidates.filter((item) => item.status === "Completed" && !item.archivedAt),
    [candidates],
  );
  // The demo CV is a sample, not a person: it stays reviewable in the picker but
  // never reaches a workbook and never inflates the tab count, which then agrees
  // with the "Completed CVs" tile.
  const exportableCandidates = useMemo(
    () => reviewableCandidates.filter((item) => !item.isDemo),
    [reviewableCandidates],
  );
  const isSuggestionEligible = (item: Candidate) =>
    item.status === "Completed" && !item.isDemo && !item.archivedAt;
  const isSuggestionLimitReached = (item: Candidate, jobId: string) =>
    isSuggestionEligible(item) &&
    !(item.suggestedJobIds ?? []).includes(jobId) &&
    countJobSuggestions(allCandidates, jobId) >= MAX_SUGGESTIONS_PER_JOB;
  const canToggleSuggestion = (item: Candidate, jobId: string) =>
    (item.suggestedJobIds ?? []).includes(jobId) ||
    (isSuggestionEligible(item) &&
      countJobSuggestions(allCandidates, jobId) < MAX_SUGGESTIONS_PER_JOB);
  const [view, setView] = useState<"candidate" | "position" | "company">("candidate");
  const [candidateId, setCandidateId] = useState(reviewableCandidates[0]?.id ?? "");
  const [query, setQuery] = useState("");
  const [levelFilter, setLevelFilter] = useState("all");
  const [suggestedOnly, setSuggestedOnly] = useState(false);
  const [openJobId, setOpenJobId] = useState<string | null>(null);
  const [calculating, setCalculating] = useState(true);
  // By-position view: one opening, every CV ranked against it.
  const [positionJobId, setPositionJobId] = useState(listings[0]?.id ?? "");
  const [positionQuery, setPositionQuery] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [everySkill, setEverySkill] = useState(false);
  const [reviewCandidateId, setReviewCandidateId] = useState<string | null>(null);
  // By-company view: one company, only the CVs suggested for its live jobs.
  const [companyQuery, setCompanyQuery] = useState("");
  const [selectedCompanyKey, setSelectedCompanyKey] = useState<string | null>(null);
  const [companyReview, setCompanyReview] = useState<{
    candidateId: string;
    jobId: string;
  } | null>(null);
  const [exporting, setExporting] = useState<ExportTarget | null>(null);
  const [exportNote, setExportNote] = useState<{ tone: "ok" | "error"; text: string } | null>(null);
  const candidate =
    reviewableCandidates.find((item) => item.id === candidateId) ?? reviewableCandidates[0];
  const suggested = candidate?.suggestedJobIds ?? [];
  const positionJob = listings.find((job) => job.id === positionJobId) ?? listings[0];
  const matchingOverview = useMemo(
    () => getMatchingOverview(candidates, listings),
    [candidates, listings],
  );
  const companySummaries = useMemo(
    () => getCompanyMatchSummaries(candidates, listings),
    [candidates, listings],
  );
  const selectedCompany =
    companySummaries.find((group) => group.key === selectedCompanyKey) ??
    companySummaries[0] ??
    null;
  const companyReviewCandidate = companyReview
    ? (candidates.find((item) => item.id === companyReview.candidateId) ?? null)
    : null;
  const companyReviewJob = companyReview
    ? (listings.find((job) => job.id === companyReview.jobId) ?? null)
    : null;
  const companyReviewResult =
    companyReviewCandidate && companyReviewJob
      ? calculateJobMatch(companyReviewCandidate, companyReviewJob)
      : null;

  /**
   * Every opening this person is suggested for, with the score the screen shows.
   * The worker sheet keeps the five best, so the order here only has to be total.
   */
  const positionsForCandidate = (item: Candidate): CandidatePosition[] =>
    companySummaries.flatMap((group) =>
      group.listings
        .filter((job) => (item.suggestedJobIds ?? []).includes(job.id))
        .map((job) => ({
          // `job.company`, not the grouped key: the sheet must say what the job
          // card says, and grouping keeps the longest spelling seen.
          company: job.company,
          position: job.title,
          score: calculateJobMatch(item, job).percentage,
        })),
    );

  const peopleIn = (group: CompanyViewSummary) =>
    group.matches.map(({ candidate: item, jobs }) => ({
      name: personName(item),
      positions: jobs.map((job) => job.title),
    }));

  /** One place for the busy flag, the error message and the file name. */
  // Each export takes a ticket: a slow one that finishes after the volunteer has
  // switched view or candidate must not write its message into the new context.
  const exportTicket = useRef(0);

  const runExport = async (
    target: ExportTarget,
    build: () => { sheets: ExportSheet[]; fileName: string; message: string },
  ) => {
    const ticket = exportTicket.current + 1;
    exportTicket.current = ticket;
    setExporting(target);
    setExportNote(null);
    try {
      // The sheet data is built here, after the spinner is on screen and inside
      // the guard: 200 candidate sheets and their scoring is real work, and a
      // throw inside an event handler would otherwise leave the screen silent.
      const { sheets, fileName, message } = build();
      const saved = await downloadWorkbook(fileName, sheets);
      if (exportTicket.current === ticket) {
        setExportNote({ tone: "ok", text: `${message} · ${saved}` });
      }
    } catch (error) {
      if (exportTicket.current === ticket) {
        setExportNote({
          tone: "error",
          text: error instanceof Error ? error.message : "The export could not be created.",
        });
      }
    } finally {
      if (exportTicket.current === ticket) setExporting(null);
    }
  };

  const exportCompany = () => {
    if (!selectedCompany) return;
    return runExport("company", () => {
      const people = peopleIn(selectedCompany);
      return {
        sheets: [
          {
            name: sheetName(selectedCompany.company),
            rows: companySheetRows(people),
            widths: COMPANY_COLUMN_WIDTHS,
          },
        ],
        fileName: companyFileName(selectedCompany.company, people.length),
        message: `Exported ${people.length} ${people.length === 1 ? "person" : "people"}`,
      };
    });
  };

  const exportAllCompanies = () => {
    if (companySummaries.length === 0) return;
    // "All" means every company in the current owner scope, not every company
    // left after the search box: the button label promises the whole set.
    return runExport("allCompanies", () => {
      // Reserve the index tab first so a company literally called "All Companies"
      // cannot take its name and break the workbook.
      const used = new Set<string>(["all companies"]);
      const indexRows: SheetRow[] = [
        ["Company", "Positions", "Head-Count"],
        ...companySummaries.map((group) => [
          group.company,
          group.listings.length,
          group.matches.length,
        ]),
      ];
      const sheets: ExportSheet[] = [
        { name: "All Companies", rows: indexRows, widths: [46, 12, 12] },
        ...companySummaries.map((group) => ({
          name: sheetName(group.company, used),
          rows: companySheetRows(peopleIn(group)),
          widths: COMPANY_COLUMN_WIDTHS,
        })),
      ];
      return {
        sheets,
        fileName: allCompaniesFileName(companySummaries.length),
        message: `Exported ${companySummaries.length} company sheets`,
      };
    });
  };

  const exportCandidate = () => {
    if (!candidate) return;
    return runExport("candidate", () => {
      const positions = positionsForCandidate(candidate);
      const kept = Math.min(positions.length, MAX_POSITIONS_PER_CANDIDATE);
      return {
        sheets: [
          {
            name: sheetName(personName(candidate)),
            rows: candidateSheetRows(positions),
            widths: CANDIDATE_COLUMN_WIDTHS,
          },
        ],
        fileName: candidateFileName(personName(candidate), kept),
        message:
          kept === 0 ? "Exported with no suggested positions yet" : `Exported ${kept} positions`,
      };
    });
  };

  /** The message describes one export; any new subject makes it stale. */
  const changeView = (next: "candidate" | "position" | "company") => {
    setView(next);
    setExportNote(null);
  };

  const pickCandidate = (id: string) => {
    setCandidateId(id);
    setExportNote(null);
  };

  const pickCompany = (key: string) => {
    setSelectedCompanyKey(key);
    setExportNote(null);
  };

  const exportAllCandidates = () => {
    if (exportableCandidates.length === 0) return;
    return runExport("allCandidates", () => {
      const used = new Set<string>();
      const sheets: ExportSheet[] = exportableCandidates.map((item) => ({
        name: sheetName(personName(item), used),
        rows: candidateSheetRows(positionsForCandidate(item)),
        widths: CANDIDATE_COLUMN_WIDTHS,
      }));
      return {
        sheets,
        fileName: allCandidatesFileName(sheets.length),
        message: `Exported ${sheets.length} candidate sheets`,
      };
    });
  };

  const overviewStats = [
    {
      label: "Completed CVs",
      km: "CV រួចរាល់",
      value: matchingOverview.completed,
    },
    {
      label: "Matched CVs",
      km: "CV ផ្គូផ្គងរួច",
      value: matchingOverview.matched,
    },
    {
      label: "Not matched yet",
      km: "CV មិនទាន់ផ្គូផ្គង",
      value: matchingOverview.notMatched,
    },
  ];

  // The three matching axes are navigation, not statistics, so they own the
  // large card treatment that used to belong to the counters above them.
  const viewOptions = [
    {
      id: "candidate" as const,
      label: "By candidate",
      km: "តាមបេក្ខជន",
      icon: UsersRound,
      count: exportableCandidates.length,
      tone: "blue",
    },
    {
      id: "position" as const,
      label: "By position",
      km: "តាមមុខតំណែង",
      icon: BriefcaseBusiness,
      count: listings.length,
      tone: "green",
    },
    {
      id: "company" as const,
      label: "By company",
      km: "តាមក្រុមហ៊ុន",
      icon: Building2,
      count: companySummaries.length,
      tone: "purple",
    },
  ];

  // Listings can arrive after mount (server mode) or disappear when one is
  // deleted. The resolved `positionJob` already falls back, but the stored id
  // must follow it or the picker and the panel disagree about the opening.
  useEffect(() => {
    const exists = listings.some((job) => job.id === positionJobId);
    if (!exists) setPositionJobId(listings[0]?.id ?? "");
  }, [listings, positionJobId]);

  // A draft can be finished or a selected CV archived while this page is open.
  useEffect(() => {
    if (!reviewableCandidates.some((item) => item.id === candidateId)) {
      setCandidateId(reviewableCandidates[0]?.id ?? "");
    }
  }, [reviewableCandidates, candidateId]);

  // Matches are recomputed whenever the candidate, search, or listings change.
  // The pending frame is real work, so the loading state is not decoration.
  // Only the candidate view renders the spinner, so only it pays for the frame.
  useEffect(() => {
    if (view !== "candidate") return;
    setCalculating(true);
    const timeout = window.setTimeout(() => setCalculating(false), 220);
    return () => window.clearTimeout(timeout);
  }, [view, candidateId, query, suggestedOnly, listings]);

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

  // Read the open job from the full list, not from `matches`. The match list is
  // filtered by search text, level and suggestions, so typing in the search box
  // while a review is open used to drop the row and close the dialog mid-edit.
  const openJob = openJobId ? listings.find((job) => job.id === openJobId) : undefined;
  const openMatch = candidate && openJob ? calculateJobMatch(candidate, openJob) : undefined;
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
        if (needle && !matchesCandidateQuery(item, needle)) return false;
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
            candidate.
          </p>
        </div>
        <div className="matching-heading-aside">
          <OwnerFilter
            records={ownerRecords}
            value={ownerScope}
            onChange={onOwnerScope}
            ariaLabel="Filter job matching by CV owner email"
          />
          <div className="matching-stat-strip" role="list" aria-label="Matching overview">
            {overviewStats.map((stat) => (
              <div className="matching-stat-chip" role="listitem" key={stat.label}>
                <span>{language === "km" ? stat.km : stat.label}</span>
                {loading ? <Skeleton width={22} height={14} radius={999} /> : <b>{stat.value}</b>}
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Three buttons, not an ARIA tablist: a tablist promises arrow-key
          navigation and a labelled tabpanel, and neither exists here. */}
      <div className="matching-view-switch" role="group" aria-label="Matching view">
        {viewOptions.map((option) => {
          const Icon = option.icon;
          const active = view === option.id;
          return (
            <button
              type="button"
              key={option.id}
              aria-pressed={active}
              className={`${option.tone}${active ? " is-active" : ""}`}
              onClick={() => changeView(option.id)}
            >
              <span className="view-icon">
                <Icon aria-hidden="true" />
              </span>
              <span className="view-label">
                <b>{language === "km" ? option.km : option.label}</b>
                <small>{language === "km" ? option.label : option.km}</small>
              </span>
              {loading ? (
                <Skeleton width={34} height={26} radius={7} />
              ) : (
                <strong className="view-count">{option.count}</strong>
              )}
            </button>
          );
        })}
      </div>

      {/* First paint after sign-in: CVs and listings are still arriving, so the
          page shows the shape of the data instead of zeros and empty states. */}
      {loading && (
        <div className="matching-grid" role="status" aria-label="Loading matching data">
          {Array.from({ length: 4 }).map((_, index) => (
            <Card className="skeleton-match-card" key={index}>
              <div className="skeleton-person">
                <Skeleton width={54} height={54} radius={12} />
                <div className="skeleton-stat-lines">
                  <Skeleton width="70%" height={14} />
                  <Skeleton width="45%" height={10} />
                </div>
              </div>
              <Skeleton height={10} />
              <Skeleton height={10} />
              <Skeleton width="70%" height={10} />
              <div className="skeleton-person">
                <Skeleton width={96} height={32} radius={9} />
                <Skeleton width={120} height={32} radius={9} />
              </div>
            </Card>
          ))}
        </div>
      )}

      {!loading && view === "candidate" && (
        <>
          <Card className="matching-candidate-panel">
            <div className="matching-candidate-select">
              <div className="matching-panel-icon">
                <UsersRound />
              </div>
              <CandidatePicker
                candidates={reviewableCandidates}
                value={candidate?.id ?? ""}
                onChange={pickCandidate}
              />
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
                <strong>{suggested.length}</strong>
                <span>Marked suggestions</span>
              </div>
            </div>
            <div className="matching-export">
              <Button
                variant="secondary"
                icon={<FileSpreadsheet size={15} />}
                loading={exporting === "candidate"}
                disabled={!candidate || exporting !== null}
                onClick={() => void exportCandidate()}
                title="Download this candidate's suggested positions as an Excel sheet"
              >
                Export candidate
              </Button>
              <Button
                variant="secondary"
                icon={<FileSpreadsheet size={15} />}
                loading={exporting === "allCandidates"}
                disabled={exportableCandidates.length === 0 || exporting !== null}
                onClick={() => void exportAllCandidates()}
                title="One sheet per candidate, each with up to five suggested positions"
              >
                Export all ({exportableCandidates.length})
              </Button>
              {/* Mounted even when empty: a live region inserted together with
                  its text is not reliably announced. */}
              <small
                className={`export-note${exportNote?.tone === "error" ? " is-error" : ""}`}
                role="status"
                aria-live="polite"
              >
                {exportNote?.text ?? ""}
              </small>
            </div>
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

          {targetJobId &&
            (() => {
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
            <div className="matching-level-select">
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
              <ChevronDown size={15} aria-hidden="true" />
            </div>
            <label>
              <input
                type="checkbox"
                checked={suggestedOnly}
                onChange={(event) => setSuggestedOnly(event.target.checked)}
              />
              Show suggested matches only
            </label>
          </Card>

          <div className="matching-grid" aria-busy={calculating || undefined}>
            {calculating &&
              Array.from({ length: 4 }).map((_, index) => (
                <Card className="skeleton-match-card" key={`skeleton-${index}`}>
                  <div className="skeleton-person">
                    <Skeleton width={54} height={54} radius={12} />
                    <div className="skeleton-stat-lines">
                      <Skeleton width="70%" height={14} />
                      <Skeleton width="45%" height={10} />
                    </div>
                  </div>
                  <Skeleton height={10} />
                  <Skeleton height={10} />
                  <Skeleton width="70%" height={10} />
                  <div className="skeleton-person">
                    <Skeleton width={96} height={32} radius={9} />
                    <Skeleton width={120} height={32} radius={9} />
                  </div>
                </Card>
              ))}

            {!calculating && listings.length === 0 && (
              <Card className="matching-empty">
                <EmptyState
                  icon={<BriefcaseBusiness />}
                  title="No job listings available"
                  text="Company listings are loaded from the backend. Reopen this page once listings exist."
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
                        <h3 lang="km" style={{ fontFamily: '"Noto Sans Khmer", var(--font-sans)' }}>
                          {result.job.title}
                        </h3>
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
                      <Button
                        variant={isSuggested ? "success" : "primary"}
                        icon={isSuggested ? <Check size={15} /> : <Target size={15} />}
                        disabled={!candidate || !canToggleSuggestion(candidate, result.job.id)}
                        title={
                          candidate && !canToggleSuggestion(candidate, result.job.id)
                            ? candidate.status !== "Completed" ||
                              candidate.isDemo ||
                              candidate.archivedAt
                              ? "Only active, completed, real CVs can be suggested"
                              : `This job already has ${MAX_SUGGESTIONS_PER_JOB} suggested CVs`
                            : undefined
                        }
                        onClick={() => candidate && onToggleSuggested(candidate, result.job.id)}
                      >
                        {isSuggested ? "Suggested match" : "Mark as suggested"}
                      </Button>
                    </div>
                  </Card>
                );
              })}
          </div>
        </>
      )}

      {!loading && view === "position" && (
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
          canToggleSuggestion={canToggleSuggestion}
          onOpenCv={onOpenCv}
          onReview={(item) => setReviewCandidateId(item.id)}
          onToggleSuggested={onToggleSuggested}
        />
      )}

      {!loading && view === "company" && (
        <CompanyView
          summaries={companySummaries}
          selected={selectedCompany}
          canToggleSuggestion={canToggleSuggestion}
          query={companyQuery}
          onQuery={setCompanyQuery}
          onPick={pickCompany}
          onOpenCv={onOpenCv}
          onReview={(item, job) => setCompanyReview({ candidateId: item.id, jobId: job.id })}
          onToggleSuggested={onToggleSuggested}
          onExportCompany={() => void exportCompany()}
          onExportAll={() => void exportAllCompanies()}
          exporting={exporting}
          exportNote={exportNote}
        />
      )}

      {openMatch && candidate && (
        <JobReviewDialog
          result={openMatch}
          candidate={candidate}
          suggested={suggested.includes(openMatch.job.id)}
          canToggle={canToggleSuggestion(candidate, openMatch.job.id)}
          limitReached={isSuggestionLimitReached(candidate, openMatch.job.id)}
          onToggle={() => onToggleSuggested(candidate, openMatch.job.id)}
          onClose={() => setOpenJobId(null)}
        />
      )}

      {reviewedCandidate && reviewedResult && positionJob && (
        <JobReviewDialog
          result={reviewedResult}
          candidate={reviewedCandidate}
          suggested={(reviewedCandidate.suggestedJobIds ?? []).includes(positionJob.id)}
          canToggle={canToggleSuggestion(reviewedCandidate, positionJob.id)}
          limitReached={isSuggestionLimitReached(reviewedCandidate, positionJob.id)}
          onToggle={() => onToggleSuggested(reviewedCandidate, positionJob.id)}
          onClose={() => setReviewCandidateId(null)}
        />
      )}

      {companyReviewCandidate && companyReviewJob && companyReviewResult && (
        <JobReviewDialog
          result={companyReviewResult}
          candidate={companyReviewCandidate}
          suggested={(companyReviewCandidate.suggestedJobIds ?? []).includes(companyReviewJob.id)}
          canToggle={canToggleSuggestion(companyReviewCandidate, companyReviewJob.id)}
          limitReached={isSuggestionLimitReached(companyReviewCandidate, companyReviewJob.id)}
          onToggle={() => onToggleSuggested(companyReviewCandidate, companyReviewJob.id)}
          onClose={() => setCompanyReview(null)}
        />
      )}
    </div>
  );
}

type CompanyViewSummary = {
  key: string;
  company: string;
  listings: JobListing[];
  matches: { candidate: Candidate; jobs: JobListing[] }[];
  count: number;
};

/** By company: only CVs already suggested for one of this company's live jobs. */
function CompanyView({
  summaries,
  selected,
  canToggleSuggestion,
  query,
  onQuery,
  onPick,
  onOpenCv,
  onReview,
  onToggleSuggested,
  onExportCompany,
  onExportAll,
  exporting,
  exportNote,
}: {
  summaries: CompanyViewSummary[];
  selected: CompanyViewSummary | null;
  canToggleSuggestion: (candidate: Candidate, jobId: string) => boolean;
  query: string;
  onQuery: (value: string) => void;
  onPick: (key: string) => void;
  onOpenCv: (candidate: Candidate) => void;
  onReview: (candidate: Candidate, job: JobListing) => void;
  onToggleSuggested: (candidate: Candidate, jobId: string) => void;
  onExportCompany: () => void;
  onExportAll: () => void;
  exporting: ExportTarget | null;
  exportNote: { tone: "ok" | "error"; text: string } | null;
}) {
  const needle = query.trim().toLowerCase();
  const visible = needle
    ? summaries.filter((group) => group.company.toLowerCase().includes(needle))
    : summaries;

  if (summaries.length === 0) {
    return (
      <Card className="matching-empty">
        <EmptyState
          icon={<Building2 />}
          title="No companies available"
          text="Company listings are loaded from the backend. Reopen this page once listings exist."
        />
      </Card>
    );
  }

  return (
    <div className="company-match-view">
      {/* Search and the two exports share one row: the volunteer exports exactly
          the list they are looking at, and both actions stay in sight. */}
      <Card className="company-export-bar">
        <div className="search-field">
          <Search />
          <Input
            value={query}
            onChange={(event) => onQuery(event.target.value)}
            placeholder="Search companies..."
            aria-label="Search companies"
          />
        </div>
        <div className="company-export-actions">
          <Button
            variant="secondary"
            icon={<FileSpreadsheet size={15} />}
            loading={exporting === "company"}
            disabled={!selected || exporting !== null}
            onClick={onExportCompany}
            title={
              selected ? `Download ${selected.company} as an Excel sheet` : "Select a company first"
            }
          >
            Export company
          </Button>
          <Button
            variant="primary"
            icon={<FileSpreadsheet size={15} />}
            loading={exporting === "allCompanies"}
            disabled={exporting !== null}
            onClick={onExportAll}
            title="One sheet per company in a single workbook"
          >
            Export all companies ({summaries.length})
          </Button>
        </div>
        <small
          className={`export-note${exportNote?.tone === "error" ? " is-error" : ""}`}
          role="status"
          aria-live="polite"
        >
          {exportNote?.text ?? ""}
        </small>
      </Card>

      <div className="company-match-layout">
        <Card className="company-match-list-card">
          {visible.length === 0 ? (
            <p className="company-match-empty">No company matches this search.</p>
          ) : (
            <ul className="company-match-list">
              {visible.map((group) => (
                <li key={group.key}>
                  <button
                    type="button"
                    className={`company-match-item${selected?.key === group.key ? " is-active" : ""}`}
                    aria-pressed={selected?.key === group.key}
                    onClick={() => onPick(group.key)}
                  >
                    <span className="company-match-name">
                      <Building2 size={15} />
                      <span>
                        <b>{group.company}</b>
                        <small>
                          {group.listings.length} position
                          {group.listings.length === 1 ? "" : "s"}
                        </small>
                      </span>
                    </span>
                    <span className="company-match-count">
                      <strong>{group.count}</strong>
                      <small>CV{group.count === 1 ? "" : "s"}</small>
                    </span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card className="company-match-detail">
          {!selected ? (
            <EmptyState
              icon={<UsersRound />}
              title="Select a company"
              text="Choose a company to review the CVs recommended for its openings."
            />
          ) : (
            <>
              <div className="company-match-detail-head">
                <div>
                  <span className="eyebrow">RECOMMENDED CVS</span>
                  <h3>{selected.company}</h3>
                  <p>
                    {selected.count} recommended CV{selected.count === 1 ? "" : "s"} across{" "}
                    {selected.listings.length} live position
                    {selected.listings.length === 1 ? "" : "s"}
                  </p>
                </div>
                <Badge tone="success">{selected.count} recommended</Badge>
              </div>

              {selected.matches.length === 0 ? (
                <EmptyState
                  icon={<Target />}
                  title="No recommended CVs yet"
                  text="Mark a job as suggested from By candidate or By position and it will appear here."
                />
              ) : (
                <div className="company-match-rows">
                  {[...selected.matches]
                    .sort((a, b) =>
                      (a.candidate.nameEn || a.candidate.nameKm).localeCompare(
                        b.candidate.nameEn || b.candidate.nameKm,
                      ),
                    )
                    .map(({ candidate: item, jobs }) => {
                      const job = jobs[0];
                      const result = calculateJobMatch(item, job);
                      const scored = hasRequirements(job);
                      return (
                        <Card className="company-match-row" key={item.id}>
                          <div className="company-match-who">
                            <b>{item.nameEn || item.nameKm || "Unnamed candidate"}</b>
                            <small>
                              {item.positionEn || item.positionKm || "Position not stated"}
                              {item.addressEn ? ` · ${item.addressEn}` : ""}
                            </small>
                            {item.ownerEmail && (
                              <small className="owner-line">Owner · {item.ownerEmail}</small>
                            )}
                            <div className="ranked-badges">
                              <Badge tone="success">{item.status}</Badge>
                              <Badge tone="success">Suggested</Badge>
                            </div>
                          </div>
                          <div className="company-match-score">
                            <strong>{scored ? `${result.percentage}%` : "—"}</strong>
                            <small>{scored ? "match" : "not scored"}</small>
                          </div>
                          <div className="company-match-jobs">
                            <small>Suggested for</small>
                            {jobs.map((opening) => (
                              <span key={opening.id}>{opening.title}</span>
                            ))}
                          </div>
                          <div className="company-match-actions">
                            <Button variant="ghost" onClick={() => onOpenCv(item)}>
                              Open CV
                            </Button>
                            <Button variant="secondary" onClick={() => onReview(item, job)}>
                              Review
                            </Button>
                            <Button
                              variant="success"
                              icon={<Check size={15} />}
                              disabled={!canToggleSuggestion(item, job.id)}
                              onClick={() => onToggleSuggested(item, job.id)}
                              title={
                                canToggleSuggestion(item, job.id)
                                  ? "Remove this suggestion"
                                  : `This job already has ${MAX_SUGGESTIONS_PER_JOB} suggested CVs`
                              }
                            >
                              Suggested
                            </Button>
                          </div>
                        </Card>
                      );
                    })}
                </div>
              )}
            </>
          )}
        </Card>
      </div>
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
  canToggleSuggestion,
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
  canToggleSuggestion: (candidate: Candidate, jobId: string) => boolean;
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
          text="Company listings are loaded from the backend. Reopen this page once listings exist."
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
          <PositionPicker positions={listings} value={positionJob.id} onChange={onPick} />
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
                  {item.ownerEmail && (
                    <small className="owner-line">Owner · {item.ownerEmail}</small>
                  )}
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
                    disabled={!canToggleSuggestion(item, positionJob.id)}
                    onClick={() => onToggleSuggested(item, positionJob.id)}
                    title={
                      canToggleSuggestion(item, positionJob.id)
                        ? undefined
                        : `This job already has ${MAX_SUGGESTIONS_PER_JOB} suggested CVs`
                    }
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
  canToggle = true,
  allowSuggestion = true,
  limitReached = false,
  onToggle,
  onClose,
}: {
  result: MatchResult;
  candidate: Candidate;
  suggested: boolean;
  canToggle?: boolean;
  allowSuggestion?: boolean;
  limitReached?: boolean;
  onToggle: () => void;
  onClose: () => void;
}) {
  const listed = listedRequirements(result.job);

  return (
    <Modal title="Review suggested job match" onClose={onClose} wide>
      <div className="job-review">
        <div className="job-review-header">
          <div>
            <Badge tone={listingBadge(result.job).tone}>{listingBadge(result.job).label}</Badge>
            <p className="job-review-candidate">
              Candidate: <b>{candidate.nameEn || candidate.nameKm || "Unnamed candidate"}</b>
              {candidate.ownerEmail && (
                <span className="owner-line">Owner · {candidate.ownerEmail}</span>
              )}
            </p>
            <h2 lang="km" style={{ fontFamily: '"Noto Sans Khmer", var(--font-sans)' }}>
              {result.job.title}
            </h2>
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

        <details className="job-review-full-jd">
          <summary>
            <ChevronDown size={16} /> JD detail
          </summary>
          <div className="job-review-full-jd-body">
            <section>
              <h4>Duty &amp; Responsibility</h4>
              <p>
                {result.job.responsibilities?.trim() ||
                  result.job.summary?.trim() ||
                  "No full job description was provided for this listing."}
              </p>
            </section>
            {result.job.summary?.trim() &&
              result.job.summary.trim() !== result.job.responsibilities?.trim() && (
                <section>
                  <h4>Qualification &amp; Requirements</h4>
                  <p>{result.job.summary}</p>
                </section>
              )}
            <dl className="job-review-detail-list">
              {[
                ["Location", result.job.location],
                ["Work type", result.job.workType],
                ["Category", result.job.category],
                ["Salary", result.job.salary],
                ["Benefits", result.job.benefits],
                ["Openings", result.job.headcount == null ? null : String(result.job.headcount)],
                ["Level", levelLabel[result.job.level ?? "unclassified"]],
                ["Source document", result.job.sourceFile],
              ]
                .filter((entry): entry is [string, string] => Boolean(entry[1]))
                .map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value}</dd>
                  </div>
                ))}
            </dl>
            <section>
              <h4>Listed requirements</h4>
              <div className="job-review-requirement-tags">
                {listed.length === 0 ? (
                  <span>No structured requirements were recorded for this listing.</span>
                ) : (
                  listed.map((requirement, index) => (
                    <Badge tone="neutral" key={`${requirement}-${index}`}>
                      {requirement}
                    </Badge>
                  ))
                )}
              </div>
            </section>
          </div>
        </details>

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
                    {category.items.map(({ requirement, matched, priority, evidence }) => {
                      const matches = matched;
                      const evidenceLabel: Record<EvidenceStatus, string> = {
                        direct: "Direct",
                        transferable: "Transferable",
                        not_shown: "Not shown in CV",
                        does_not_meet_minimum: "Does not meet stated minimum",
                      };
                      return (
                        <li className={matches ? "matched" : "missing"} key={requirement}>
                          {matches ? <Check /> : <AlertCircle />}
                          {requirement}
                          <Badge tone={matches ? "success" : "warning"}>
                            {evidenceLabel[evidence]}
                          </Badge>
                          <Badge tone={priority === "essential" ? "warning" : "neutral"}>
                            {priority === "essential" ? "Essential" : "Preferred"}
                          </Badge>
                          {evidence === "not_shown" && (
                            <small>Absence from this CV is not proof the candidate lacks it.</small>
                          )}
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
              disabled={!canToggle}
              title={
                !canToggle
                  ? limitReached
                    ? `This job already has ${MAX_SUGGESTIONS_PER_JOB} suggested CVs`
                    : "Only active, completed, real CVs can be suggested"
                  : undefined
              }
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
