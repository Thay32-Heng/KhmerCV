/**
 * One search/owner-filter rule shared by the CV library, the dashboard and Job
 * Matching. Keeping it in one place stops the three screens from disagreeing
 * about which CV belongs to which owner email.
 */

/** Search fields a CV exposes to the list screens. */
export interface CandidateSearchFields {
  nameEn?: string;
  nameKm?: string;
  positionEn?: string;
  positionKm?: string;
  addressEn?: string;
  addressKm?: string;
  ownerEmail?: string | null;
}

/** Owner scope value: every CV, one specific owner email, or no owner. */
export const ALL_OWNERS = "all";
export const UNASSIGNED_OWNER = "__unassigned__";

/** The owner of a CV as a filter key; ownerless rows group together. */
export function ownerKey(ownerEmail: string | null | undefined): string {
  const email = (ownerEmail ?? "").trim().toLowerCase();
  return email || UNASSIGNED_OWNER;
}

export function matchesOwnerScope(
  candidate: { ownerEmail?: string | null },
  scope: string,
): boolean {
  if (scope === ALL_OWNERS) return true;
  const scopeKey = scope === UNASSIGNED_OWNER ? UNASSIGNED_OWNER : ownerKey(scope);
  return ownerKey(candidate.ownerEmail) === scopeKey;
}

/** Distinct owner emails present in the loaded records, with a CV count each. */
export function collectOwnerEmails(
  records: readonly { ownerEmail?: string | null }[],
): { email: string; count: number }[] {
  const byKey = new Map<string, { email: string; count: number }>();
  for (const record of records) {
    const email = (record.ownerEmail ?? "").trim();
    if (!email) continue;
    const key = email.toLowerCase();
    const existing = byKey.get(key);
    if (existing) existing.count += 1;
    else byKey.set(key, { email, count: 1 });
  }
  return [...byKey.values()].sort((a, b) => a.email.localeCompare(b.email));
}

/** Everything a text search may match, lower-cased once. */
export function candidateSearchText(candidate: CandidateSearchFields): string {
  return [
    candidate.nameEn,
    candidate.nameKm,
    candidate.positionEn,
    candidate.positionKm,
    candidate.addressEn,
    candidate.addressKm,
    candidate.ownerEmail,
  ]
    .filter((value): value is string => Boolean(value))
    .join(" ")
    .toLowerCase();
}

/** True when the query is empty or appears in any searchable field. */
export function matchesCandidateQuery(candidate: CandidateSearchFields, query: string): boolean {
  const needle = query.trim().toLowerCase();
  if (!needle) return true;
  return candidateSearchText(candidate).includes(needle);
}
