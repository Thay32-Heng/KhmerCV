import type { Candidate, JobListing } from "./types";

type OverviewCandidate = Pick<Candidate, "status" | "isDemo" | "archivedAt" | "suggestedJobIds">;

export type CvMatchStatus = "matched" | "notMatched" | "notEligible";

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
