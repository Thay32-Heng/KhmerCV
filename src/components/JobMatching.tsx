import {
  AlertCircle,
  ArrowRight,
  BriefcaseBusiness,
  Building2,
  Check,
  CheckCircle2,
  GraduationCap,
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
  UsersRound,
} from "lucide-react";
import { useEffect, useMemo, useState, type CSSProperties } from "react";
import { uid } from "../data";
import { emptyListing } from "../jobs";
import type { Candidate, JobListing } from "../types";
import { Badge, Button, Card, EmptyState, Field, Input, Modal, Select, Textarea } from "./ui";
import { LOCAL_API } from "../env";

type RequirementKey = "skills" | "experience" | "education" | "languages";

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

const normalize = (value: string) =>
  value
    .toLowerCase()
    .replace(/[^a-z0-9\u1780-\u17ff]+/g, " ")
    .trim();

const includesRequirement = (haystack: string, requirement: string) => {
  const normalizedRequirement = normalize(requirement);
  return Boolean(normalizedRequirement) && haystack.includes(normalizedRequirement);
};

const CATEGORY_ORDER: { key: RequirementKey; label: string; weight: number }[] = [
  { key: "skills", label: "Skills", weight: 40 },
  { key: "experience", label: "Work experience", weight: 30 },
  { key: "languages", label: "Languages", weight: 20 },
  { key: "education", label: "Education", weight: 10 },
];

export function calculateJobMatch(candidate: Candidate, job: JobListing): MatchResult {
  // Deliberately limited to job-relevant fields. Age, gender, photo, address,
  // contact details and other personal traits are never read here.
  const haystacks: Record<RequirementKey, string> = {
    skills: candidate.skillsEn.map(normalize).join(" "),
    experience: candidate.experiences
      .map((item) => [item.titleEn, item.titleKm, item.descriptionEn, item.descriptionKm].join(" "))
      .map(normalize)
      .join(" "),
    education: candidate.education
      .map((item) => [item.level, item.field, item.description].join(" "))
      .map(normalize)
      .join(" "),
    languages: candidate.languages.map((item) => normalize(item.name)).join(" "),
  };

  const matched: string[] = [];
  const missing: string[] = [];
  let score = 0;
  let availableWeight = 0;

  const categoryScores: CategoryScore[] = CATEGORY_ORDER.map((category) => {
    const requirements = job.requirements[category.key];
    const matchedItems: string[] = [];
    const missingItems: string[] = [];
    requirements.forEach((requirement) => {
      const label = `${category.label}: ${requirement}`;
      if (includesRequirement(haystacks[category.key], requirement)) {
        matchedItems.push(requirement);
        matched.push(label);
      } else {
        missingItems.push(requirement);
        missing.push(label);
      }
    });
    if (requirements.length) {
      availableWeight += category.weight;
      score += category.weight * (matchedItems.length / requirements.length);
    }
    return {
      key: category.key,
      label: category.label,
      weight: category.weight,
      matched: matchedItems.length,
      total: requirements.length,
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
  jobsError,
  onSaveListing,
  onDeleteListing,
  onDismissJobsError,
  onToggleSuggested,
  onOpenCv,
}: {
  candidates: Candidate[];
  listings: JobListing[];
  serverMode: boolean;
  jobsError: string;
  onSaveListing: (listing: JobListing) => boolean | Promise<boolean>;
  onDeleteListing: (id: string) => void;
  onDismissJobsError: () => void;
  onToggleSuggested: (candidate: Candidate, jobId: string) => void;
  /** Opens one candidate's CV in the wizard. */
  onOpenCv: (candidate: Candidate) => void;
}) {
  const [view, setView] = useState<"candidate" | "position">("candidate");
  const [candidateId, setCandidateId] = useState(candidates[0]?.id ?? "");
  const [query, setQuery] = useState("");
  const [suggestedOnly, setSuggestedOnly] = useState(false);
  const [openJobId, setOpenJobId] = useState<string | null>(null);
  const [manageOpen, setManageOpen] = useState(false);
  const [editingListing, setEditingListing] = useState<JobListing | null>(null);
  const [calculating, setCalculating] = useState(true);
  // By-position view: one opening, every CV ranked against it.
  const [positionJobId, setPositionJobId] = useState(listings[0]?.id ?? "");
  const [positionQuery, setPositionQuery] = useState("");
  const [minScore, setMinScore] = useState(0);
  const [everySkill, setEverySkill] = useState(false);
  const [reviewCandidateId, setReviewCandidateId] = useState<string | null>(null);
  const candidate = candidates.find((item) => item.id === candidateId) ?? candidates[0];
  const suggested = candidate?.suggestedJobIds ?? [];
  const volunteerCount = listings.filter((job) => job.source === "volunteer").length;
  const positionJob = listings.find((job) => job.id === positionJobId) ?? listings[0];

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

  const matches = useMemo(() => {
    if (!candidate) return [];
    return listings
      .map((job) => calculateJobMatch(candidate, job))
      .filter(
        (result) =>
          (!query ||
            `${result.job.title} ${result.job.company} ${result.job.location}`
              .toLowerCase()
              .includes(query.toLowerCase())) &&
          (!suggestedOnly || suggested.includes(result.job.id)),
      )
      .sort((a, b) => b.percentage - a.percentage);
  }, [candidate, listings, query, suggestedOnly, suggested]);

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
        if (result.percentage < minScore) return false;
        if (everySkill) {
          const skills = result.categoryScores.find((category) => category.key === "skills");
          // An opening that lists no skills asks for none: it must not empty the
          // list, or the filters look broken and the real cause is never shown.
          if (skills && skills.total > 0 && skills.matched < skills.total) return false;
        }
        return true;
      })
      .sort((a, b) => b.result.percentage - a.result.percentage);
  }, [candidates, positionJob, positionQuery, minScore, everySkill]);

  const reviewedCandidate = candidates.find((item) => item.id === reviewCandidateId) ?? null;
  const reviewedResult =
    reviewedCandidate && positionJob ? calculateJobMatch(reviewedCandidate, positionJob) : null;

  const startNewListing = () => {
    setEditingListing({ ...emptyListing(), id: uid() });
    setManageOpen(true);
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
            candidate. Every listing states whether it is demo data or entered by a volunteer.
          </p>
        </div>
        <div className="matching-heading-actions">
          <Button variant="secondary" icon={<Building2 />} onClick={() => setManageOpen(true)}>
            Company listings ({volunteerCount})
          </Button>
          <Button icon={<Plus size={16} />} onClick={startNewListing}>
            Add real listing
          </Button>
        </div>
      </div>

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
            No AI service or employer integration is connected. Match scores are a rule-based
            comparison you must review; they are not hiring decisions.
          </p>
        </div>
        <Badge tone="blue">NO SERVICE CONNECTED</Badge>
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
                <b>Candidate to review</b>
                <span>Only skills, experience, education, and languages are scored.</span>
              </div>
              <Select
                value={candidate?.id ?? ""}
                onChange={(event) => setCandidateId(event.target.value)}
              >
                {candidates.map((item) => (
                  <option value={item.id} key={item.id}>
                    {item.nameEn || item.nameKm || "Unnamed candidate"}
                    {item.isDemo ? " — DEMO" : ""}
                  </option>
                ))}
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
                <strong>{suggested.length}</strong>
                <span>Marked suggestions</span>
              </div>
            </div>
          </Card>

          <Card className="matching-method">
            <div>
              <Target />
              <span>
                <b>How the percentage is calculated</b>
                <small>
                  Skills 40% · Work experience 30% · Languages 20% · Education 10%. Only categories
                  with listed requirements count. A missing requirement lowers that category, and
                  every missing item is shown — nothing is hidden or inferred.
                </small>
              </span>
            </div>
          </Card>

          <Card className="matching-toolbar">
            <div className="search-field">
              <Search />
              <Input
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Search listings by title, company, or location..."
              />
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
                const isDemo = result.job.isDemo;
                return (
                  <Card className="match-card" key={result.job.id}>
                    <div className="match-card-head">
                      <div
                        className="match-score"
                        style={{ "--match": `${result.percentage}%` } as CSSProperties}
                      >
                        <span>{result.percentage}%</span>
                        <small>match</small>
                      </div>
                      <div>
                        <div className="match-badges">
                          {isDemo ? (
                            <Badge tone="blue">DEMO LISTING · FICTIONAL</Badge>
                          ) : (
                            <Badge tone="success">VOLUNTEER-ENTERED · REAL COMPANY</Badge>
                          )}
                          {isSuggested && <Badge tone="success">Suggested</Badge>}
                        </div>
                        <h3>{result.job.title}</h3>
                        <p>
                          <Building2 /> {result.job.company}
                        </p>
                      </div>
                    </div>
                    <div className="match-meta">
                      <span>
                        <MapPin /> {result.job.location || "Location not stated"}
                      </span>
                      <span>
                        <BriefcaseBusiness /> {result.job.workType || "Work type not stated"}
                      </span>
                    </div>
                    <p className="match-summary-copy">{result.job.summary}</p>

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
                        disabled={!candidate}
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
          listings={listings.filter((job) => job.source === "volunteer")}
          editing={editingListing}
          serverMode={serverMode}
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
              {positionJob.isDemo ? " · DEMO LISTING · FICTIONAL" : ""}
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
                <span className="ranked-rank">{index + 1}</span>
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
                  <strong>{result.percentage}%</strong>
                  <small>match</small>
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
  onToggle,
  onClose,
}: {
  result: MatchResult;
  candidate: Candidate;
  suggested: boolean;
  onToggle: () => void;
  onClose: () => void;
}) {
  return (
    <Modal title="Review suggested job match" onClose={onClose} wide>
      <div className="job-review">
        <div className="job-review-header">
          <div>
            <Badge tone={result.job.isDemo ? "blue" : "success"}>
              {result.job.isDemo ? "DEMO LISTING · FICTIONAL COMPANY" : "VOLUNTEER-ENTERED LISTING"}
            </Badge>
            <h2>{result.job.title}</h2>
            <p>
              {result.job.company}
              {result.job.location ? ` · ${result.job.location}` : ""}
            </p>
          </div>
          <div className="job-review-score">
            <strong>{result.percentage}%</strong>
            <span>qualification match</span>
          </div>
        </div>

        <p className="job-review-summary">{result.job.summary}</p>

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
          <Button
            variant={suggested ? "success" : "primary"}
            icon={suggested ? <Check size={16} /> : <Target size={16} />}
            onClick={onToggle}
          >
            {suggested ? "Suggested match" : "Mark as suggested match"}
          </Button>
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

function ManageListingsDialog({
  listings,
  editing,
  serverMode,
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
  onStartNew: () => void;
  onEdit: (listing: JobListing) => void;
  onCancelEdit: () => void;
  onSave: (listing: JobListing) => boolean | Promise<boolean>;
  onDelete: (id: string) => void;
  onClose: () => void;
}) {
  const [draft, setDraft] = useState(() => (editing ? serializeDraft(editing) : emptyDraft()));
  const [confirmDeleteId, setConfirmDeleteId] = useState("");

  useEffect(() => {
    setDraft(editing ? serializeDraft(editing) : emptyDraft());
    setConfirmDeleteId("");
  }, [editing]);

  const patch = (updates: Partial<typeof draft>) =>
    setDraft((current) => ({ ...current, ...updates }));

  const valid = draft.title.trim() && draft.company.trim();

  return (
    <Modal title="Company job listings" onClose={onClose} wide>
      <div className="manage-listings">
        <div className="studio-notice">
          <ShieldCheck />
          <div>
            <b>
              {serverMode
                ? LOCAL_API
                  ? "These listings are stored in the local SQLite database"
                  : "These listings are stored in this deployment's database"
                : "These listings are stored only in this browser"}
            </b>
            <p>
              {serverMode
                ? "There is no sign-in, so anyone using this computer can edit them. They stay on this machine and are never uploaded."
                : "There is no sign-in and no server, so the app cannot verify who edits a listing. Treat this tab as the volunteer workstation: anyone with access to this browser profile can change these entries."}
            </p>
          </div>
          <Badge tone="blue">{serverMode ? "LOCAL SERVER" : "LOCAL ONLY"}</Badge>
        </div>

        <div className="listing-manager">
          <div className="listing-manager-head">
            <h3>Volunteer-entered listings ({listings.length})</h3>
            <Button variant="secondary" icon={<Plus size={16} />} onClick={onStartNew}>
              Add listing
            </Button>
          </div>
          {listings.length === 0 ? (
            <EmptyState
              icon={<BriefcaseBusiness />}
              title="No real company listings yet"
              text="Only fictional demo listings are available. Add a company listing with its real requirements to match candidates against it."
            />
          ) : (
            <ul className="listing-rows">
              {listings.map((listing) => (
                <li key={listing.id}>
                  <div>
                    <b>{listing.title}</b>
                    <small>
                      {listing.company}
                      {listing.location ? ` · ${listing.location}` : ""} ·{" "}
                      {(() => {
                        const count =
                          listing.requirements.skills.length +
                          listing.requirements.experience.length +
                          listing.requirements.education.length +
                          listing.requirements.languages.length;
                        return `${count} ${count === 1 ? "requirement" : "requirements"}`;
                      })()}
                    </small>
                  </div>
                  <div className="listing-row-actions">
                    <Button
                      variant="ghost"
                      icon={<Pencil size={15} />}
                      onClick={() => onEdit(listing)}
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
                </li>
              ))}
            </ul>
          )}
        </div>

        <div className="listing-editor">
          <div className="listing-manager-head">
            <h3>{editing ? "Edit listing" : "New company listing"}</h3>
            {editing && (
              <Button variant="ghost" onClick={onCancelEdit}>
                Cancel edit
              </Button>
            )}
          </div>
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
            <Field label="Summary">
              <Textarea
                rows={2}
                value={draft.summary}
                onChange={(event) => patch({ summary: event.target.value })}
                placeholder="Short description of the role"
              />
            </Field>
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
                  location: draft.location.trim(),
                  workType: draft.workType.trim(),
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
      </div>
    </Modal>
  );
}

type ListingDraft = {
  title: string;
  company: string;
  location: string;
  workType: string;
  summary: string;
  skills: string;
  experience: string;
  education: string;
  languages: string;
};

const emptyDraft = (): ListingDraft => ({
  title: "",
  company: "",
  location: "",
  workType: "",
  summary: "",
  skills: "",
  experience: "",
  education: "",
  languages: "",
});

const serializeDraft = (listing: JobListing): ListingDraft => ({
  title: listing.title,
  company: listing.company,
  location: listing.location,
  workType: listing.workType,
  summary: listing.summary,
  skills: listing.requirements.skills.join(", "),
  experience: listing.requirements.experience.join(", "),
  education: listing.requirements.education.join(", "),
  languages: listing.requirements.languages.join(", "),
});
