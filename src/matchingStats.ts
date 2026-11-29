import type { Candidate, JobListing } from "./types";

type OverviewCandidate = Pick<Candidate, "status" | "isDemo" | "archivedAt" | "suggestedJobIds">;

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
  const completed = candidates.filter(
    (candidate) => candidate.status === "Completed" && !candidate.isDemo && !candidate.archivedAt,
  );
  const matched = completed.filter((candidate) =>
    (candidate.suggestedJobIds ?? []).some((id) => liveJobIds.has(id)),
  ).length;
  return { completed: completed.length, matched, notMatched: completed.length - matched };
}
