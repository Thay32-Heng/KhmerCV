// `.ts` extension so `node --experimental-strip-types` can resolve it too.
import { groupByCompany } from "./companies.ts";
import type { Candidate, JobListing } from "./types";

type OverviewCandidate = Pick<Candidate, "status" | "isDemo" | "archivedAt" | "suggestedJobIds">;
type CompanyCandidate = Pick<
  Candidate,
  "id" | "nameEn" | "nameKm" | "status" | "isDemo" | "archivedAt" | "suggestedJobIds"
>;
type CompanyJob = Pick<JobListing, "id" | "company">;
type SuggestionCandidate = Pick<Candidate, "status" | "isDemo" | "archivedAt" | "suggestedJobIds">;

export type CvMatchStatus = "matched" | "notMatched" | "notEligible";
export const MAX_SUGGESTIONS_PER_JOB = 5;
/** A CV can be put forward for at most this many positions. */
export const MAX_SUGGESTIONS_PER_CANDIDATE = 5;

/** Count eligible, active CVs already recommended for one job. */
export function countJobSuggestions(
  candidates: readonly SuggestionCandidate[],
  jobId: string,
): number {
  return candidates.filter(
    (candidate) =>
      candidate.status === "Completed" &&
      !candidate.isDemo &&
      !candidate.archivedAt &&
      (candidate.suggestedJobIds ?? []).includes(jobId),
  ).length;
}

/**
 * Count the positions one CV is already suggested for. Stale ids — suggestions
 * pointing at listings that no longer exist — are ignored when `liveJobIds` is
 * given, so a deleted listing cannot use up one of the five slots.
 */
export function countCandidateSuggestions(
  candidate: Pick<Candidate, "suggestedJobIds">,
  liveJobIds?: ReadonlySet<string>,
): number {
  const ids = candidate.suggestedJobIds ?? [];
  return liveJobIds ? ids.filter((id) => liveJobIds.has(id)).length : ids.length;
}

/**
 * Why a CV cannot be marked for a job, or null when the toggle is allowed.
 *
 * Removing an existing suggestion is always allowed, even after a cap was hit —
 * otherwise a CV that already holds five positions could never be trimmed.
 */
export function getSuggestionBlocker(
  candidate: SuggestionCandidate,
  jobId: string,
  allCandidates: readonly SuggestionCandidate[],
  liveJobIds?: ReadonlySet<string>,
): string | null {
  if ((candidate.suggestedJobIds ?? []).includes(jobId)) return null;
  if (candidate.status !== "Completed" || candidate.isDemo || candidate.archivedAt) {
    return "Only active, completed, real CVs can be suggested";
  }
  if (countJobSuggestions(allCandidates, jobId) >= MAX_SUGGESTIONS_PER_JOB) {
    return `This job already has ${MAX_SUGGESTIONS_PER_JOB} suggested CVs`;
  }
  if (countCandidateSuggestions(candidate, liveJobIds) >= MAX_SUGGESTIONS_PER_CANDIDATE) {
    return `This CV already has ${MAX_SUGGESTIONS_PER_CANDIDATE} suggested positions`;
  }
  return null;
}

/**
 * Matching status for one CV. Only completed, real, active CVs are scored;
 * a match requires at least one suggestion pointing at a live listing.
 */
export function getCvMatchingStatus(
  candidate: OverviewCandidate,
  liveJobIds: ReadonlySet<string>,
): CvMatchStatus {
  if (candidate.status !== "Completed" || candidate.isDemo || candidate.archivedAt) {
    return "notEligible";
  }
  return (candidate.suggestedJobIds ?? []).some((id) => liveJobIds.has(id))
    ? "matched"
    : "notMatched";
}

/**
 * Counts the completed, real CVs on the matching page and how many have a job
 * marked for volunteer suggestion. Suggestions pointing at listings that are
 * no longer available are not treated as matches.
 */
export function getMatchingOverview(
  candidates: readonly OverviewCandidate[],
  listings: readonly Pick<JobListing, "id">[],
) {
  const liveJobIds = new Set(listings.map((job) => job.id));
  const statuses = candidates.map((candidate) => getCvMatchingStatus(candidate, liveJobIds));
  const matched = statuses.filter((status) => status === "matched").length;
  const notMatched = statuses.filter((status) => status === "notMatched").length;
  return { completed: matched + notMatched, matched, notMatched };
}

/**
 * Groups live listings by company and lists the distinct CVs suggested for
 * jobs at that company. Draft/demo/archived CVs and stale suggestions are
 * ignored, consistent with the matching overview.
 */
export function getCompanyMatchSummaries<C extends CompanyCandidate, J extends CompanyJob>(
  candidates: readonly C[],
  listings: readonly J[],
) {
  return groupByCompany([...listings])
    .map(({ name, jobs, keys }) => ({
      key: [...keys][0] ?? name.trim().toLowerCase(),
      company: name || "Unnamed company",
      listings: jobs,
    }))
    .map((group) => {
      const liveJobIds = new Set(group.listings.map((job) => job.id));
      const matches = candidates
        .filter((candidate) => getCvMatchingStatus(candidate, liveJobIds) === "matched")
        .map((candidate) => ({
          candidate,
          jobs: group.listings.filter((job) => (candidate.suggestedJobIds ?? []).includes(job.id)),
        }))
        .filter((match) => match.jobs.length > 0);
      return { ...group, matches, count: matches.length };
    })
    .sort((a, b) => a.company.localeCompare(b.company));
}
