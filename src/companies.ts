/**
 * One employer, one card.
 *
 * The same company reaches the database under several spellings: a trailing
 * period (`Co., Ltd` / `Co., Ltd.`), a dropped legal form (`Gubic and Partners`
 * / `Gubic and Partners Co., Ltd`), a translated suffix (`ZINUS Cambodia` /
 * `ZINUS (CAMBODIA) CO., LTD`), or a trading name in brackets (`VW&C Co., LTD
 * (VERYWORDS)` / `VERYWORDS`). Each spelling used to become its own company on
 * the Company and Jobs page, so the count overstated the real number.
 *
 * These helpers decide identity from the name alone. Nothing here removes or
 * renames a listing: grouping is a read-time view, so the database keeps the
 * spelling the volunteer submitted.
 */

/** Legal forms and country words that do not identify an employer. */
import type { JobListing, JobStatus } from "./types";

const GENERIC_TOKENS = new Set([
  "co",
  "ltd",
  "limited",
  "plc",
  "inc",
  "corp",
  "corporation",
  "company",
  "companies",
  "fictional",
  "cambodia",
  "kh",
  "khmer",
]);

/** A key shorter than this would merge unrelated employers ("kh", "co ltd"). */
const MIN_KEY_LENGTH = 3;

function tokenise(value: string): string[] {
  return (
    value
      .replace(/[\u200B-\u200D\uFEFF]/g, "")
      .toLowerCase()
      .replace(/&/g, " and ")
      // Keep Khmer letters, Latin letters and digits; everything else separates words.
      .split(/[^a-z0-9\u1780-\u17ff]+/)
      .filter(Boolean)
      .filter((word) => !GENERIC_TOKENS.has(word))
  );
}

function toKey(words: string[]): string {
  return words.join(" ").trim();
}

/** The canonical key for a company name (`"Gubic and Partners Co., Ltd"` → `"gubic and partners"`). */
export function companyKey(name: string): string {
  return toKey(tokenise(name));
}

/**
 * Every key a listing may be filed under: its own name, plus the trading name
 * in brackets when the company wrote one (`VW&C Co., LTD (VERYWORDS)`).
 */
export function companyKeys(name: string, knownCompanyKeys?: ReadonlySet<string>): string[] {
  const cleaned = (name || "").replace(/[\u200B-\u200D\uFEFF]/g, "").trim();
  const keys = new Set<string>();
  const own = companyKey(cleaned);
  if (own.length >= MIN_KEY_LENGTH) keys.add(own);
  const bracketed = cleaned.match(/\(([^)]+)\)/g) ?? [];
  for (const group of bracketed) {
    const alias = companyKey(group.slice(1, -1));
    // "Cambodia" alone is already stripped, so this only fires on real names.
    const isKnownStandaloneName = knownCompanyKeys === undefined || knownCompanyKeys.has(alias);
    if (alias.length >= MIN_KEY_LENGTH && alias !== own && isKnownStandaloneName) {
      keys.add(alias);
    }
  }
  // A title with nothing but legal words keeps its raw form rather than ''.
  if (keys.size === 0) {
    const fallback = cleaned.toLowerCase().replace(/\s+/g, " ");
    if (fallback) keys.add(fallback);
  }
  return [...keys];
}

export interface CompanyGroup<T> {
  /** Longest spelling seen, so the fullest legal name is the one shown. */
  name: string;
  jobs: T[];
  keys: Set<string>;
}

/**
 * Group rows by company identity. Two rows join the same group when any of
 * their keys match, and a match is transitive (A ∪ B, B ∪ C ⇒ A ∪ B ∪ C).
 */
export function groupByCompany<T extends { company: string }>(rows: T[]): CompanyGroup<T>[] {
  const groups: CompanyGroup<T>[] = [];
  const byKey = new Map<string, CompanyGroup<T>>();
  const knownCompanyKeys = new Set(
    rows.map((row) => companyKey(row.company)).filter((key) => key.length >= MIN_KEY_LENGTH),
  );

  for (const row of rows) {
    const keys = companyKeys(row.company, knownCompanyKeys);
    const matched = new Set<CompanyGroup<T>>();
    for (const key of keys) {
      const group = byKey.get(key);
      if (group) matched.add(group);
    }

    let target = matched.values().next().value as CompanyGroup<T> | undefined;
    if (!target) {
      const name = (row.company || "").replace(/[\u200B-\u200D\uFEFF]/g, "").trim();
      target = { name, jobs: [], keys: new Set<string>() };
      groups.push(target);
    }

    // Fold any other group these keys also match into the first one.
    for (const other of matched) {
      if (other === target) continue;
      target.jobs.push(...other.jobs);
      for (const key of other.keys) {
        target.keys.add(key);
        byKey.set(key, target);
      }
      if (displayNameScore(other.name) > displayNameScore(target.name)) {
        target.name = other.name;
      }
      const index = groups.indexOf(other);
      if (index >= 0) groups.splice(index, 1);
    }

    target.jobs.push(row);
    for (const key of keys) {
      target.keys.add(key);
      byKey.set(key, target);
    }
    if (row.company && displayNameScore(row.company) > displayNameScore(target.name)) {
      target.name = row.company.replace(/[\u200B-\u200D\uFEFF]/g, "").trim();
    }
  }

  return groups;
}

function displayNameScore(name: string): number {
  return name
    .replace(/[\u200B-\u200D\uFEFF]/g, "")
    .trim()
    .replace(/\s+/g, " ").length;
}

/* ------------------------------------------------------------ status */

/** Archived wins, then an unpublished listing is a draft, otherwise live. */
export function jobStatus(
  job: Pick<JobListing, "status" | "publishedAt" | "archivedAt">,
): JobStatus {
  if (job.archivedAt) return "archived";
  if (job.status) return job.status;
  // A row with neither field predates publish state (local mode, bundled
  // catalog): it was always visible, so it is live, not a draft.
  if (job.publishedAt === null) return "draft";
  return "live";
}

export interface CompanyStatusCounts {
  total: number;
  live: number;
  draft: number;
  archived: number;
}

/** Count one company's listings so the filter tabs and cards agree. */
export function companyStatusCounts(
  jobs: readonly Pick<JobListing, "status" | "publishedAt" | "archivedAt">[],
): CompanyStatusCounts {
  const counts: CompanyStatusCounts = { total: 0, live: 0, draft: 0, archived: 0 };
  for (const job of jobs) {
    counts.total += 1;
    counts[jobStatus(job)] += 1;
  }
  return counts;
}

/**
 * A company matches a status tab when at least one of its listings is in that
 * state. "live" is what makes it a live employer; "draft" surfaces work still
 * waiting for a publish.
 */
export function companyMatchesStatus(
  company: Pick<CompanyStatusCounts, "live" | "draft" | "archived"> & {
    archivedAt?: string | null;
  },
  status: "all" | JobStatus,
): boolean {
  if (status === "all") return true;
  if (status === "archived") return Boolean(company.archivedAt) || company.archived > 0;
  return company[status] > 0;
}
