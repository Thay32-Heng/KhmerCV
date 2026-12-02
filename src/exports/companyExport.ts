/**
 * Row builders for the Job Matching exports.
 *
 * Pure functions only — no React, no DOM, no Excel library — so the exact sheet
 * shape the volunteer receives can be unit-tested without opening a spreadsheet.
 * `workbook.ts` turns these rows into a real .xlsx file.
 */

import { MAX_SUGGESTIONS_PER_CANDIDATE } from "../matchingStats.ts";

/** A migration worker sheet lists at most five suggested positions per person. */
export const MAX_POSITIONS_PER_CANDIDATE = MAX_SUGGESTIONS_PER_CANDIDATE;

/** Column headers, exactly as agreed with the volunteer centre. */
export const COMPANY_HEADER = ["Name", "Position", "Head-Count"] as const;
export const CANDIDATE_HEADER = ["Company_Name", "Position"] as const;

/** Written when a candidate has no suggestion yet, so the sheet is never blank. */
export const NO_POSITIONS_TEXT = "No suggested positions yet";

export type SheetRow = (string | number)[];

/** One person inside a company sheet: their name and the openings they suit. */
export interface CompanyPerson {
  name: string;
  positions: readonly string[];
}

/** One suggested opening for the migration-worker sheet. */
export interface CandidatePosition {
  company: string;
  position: string;
  /** Match percentage, used only to keep the best five positions. */
  score: number;
}

const clean = (value: string | null | undefined): string =>
  (value ?? "").replace(/\s+/g, " ").trim();

/**
 * Company sheet: one row per person, never one row per opening.
 *
 * Head-Count is the number of people listed in the sheet, repeated on every row
 * so the column can be read without scrolling to a total. `Total` repeats it at
 * the bottom.
 */
export function companySheetRows(people: readonly CompanyPerson[]): SheetRow[] {
  const rows = people.map((person) => [
    clean(person.name),
    person.positions.map(clean).filter(Boolean).join(" / "),
  ]);
  const headCount = rows.length;
  return [[...COMPANY_HEADER], ...rows.map((row) => [...row, headCount]), ["Total", "", headCount]];
}

/**
 * Migration-worker sheet: company + position, best five by match score.
 *
 * Ties keep a stable order (company, then position) so two exports of the same
 * data are byte-identical.
 */
export function candidateSheetRows(positions: readonly CandidatePosition[]): SheetRow[] {
  const rows = positions
    .map((entry) => ({
      company: clean(entry.company),
      position: clean(entry.position),
      score: Number.isFinite(entry.score) ? entry.score : 0,
    }))
    .filter((entry) => entry.position)
    .sort(
      (a, b) =>
        b.score - a.score ||
        a.company.localeCompare(b.company) ||
        a.position.localeCompare(b.position),
    )
    .slice(0, MAX_POSITIONS_PER_CANDIDATE)
    .map((entry) => [entry.company, entry.position]);

  return [[...CANDIDATE_HEADER], ...(rows.length > 0 ? rows : [[NO_POSITIONS_TEXT, ""]])];
}

/** Characters Excel refuses inside a sheet name. */
const INVALID_SHEET_CHARS = /[:\\/?*[\]]/g;

/**
 * Excel sheet name: no `: \ / ? * [ ]`, at most 31 characters, unique.
 *
 * `used` is lower-cased because Excel treats sheet names case-insensitively:
 * "ACME" and "Acme" cannot both exist in one workbook.
 */
export function sheetName(raw: string, used: Set<string> = new Set()): string {
  const base =
    clean(raw)
      .replace(INVALID_SHEET_CHARS, " ")
      // Excel also refuses a name that starts or ends with an apostrophe.
      .replace(/^'+|'+$/g, "")
      .replace(/\s+/g, " ")
      .trim()
      .slice(0, 31)
      .trim() || "Sheet";

  let name = base;
  let suffixIndex = 2;
  // "History" is reserved by Excel and refuses to be used as a tab name.
  while (used.has(name.toLowerCase()) || name.toLowerCase() === "history") {
    const suffix = ` (${suffixIndex})`;
    name = `${base.slice(0, 31 - suffix.length).trim()}${suffix}`;
    suffixIndex += 1;
  }
  used.add(name.toLowerCase());
  return name;
}

/** Characters Windows, macOS and Linux refuse inside a file name. */
const INVALID_FILE_CHARS = /[\\/:*?"<>|]/g;

export function safeFileLabel(raw: string): string {
  return (
    clean(raw)
      .replace(INVALID_FILE_CHARS, "-")
      .replace(/-+/g, "-")
      .replace(/^[-. ]+|[-. ]+$/g, "")
      .slice(0, 80) || "Untitled"
  );
}

/** `Company_<Name>(<people>).xlsx` — the pattern the centre asked for. */
export function companyFileName(company: string, people: number): string {
  return `Company_${safeFileLabel(company)}(${people}).xlsx`;
}

/** `Company_All(<companies>).xlsx` */
export function allCompaniesFileName(companies: number): string {
  return `Company_All(${companies}).xlsx`;
}

/** `Candidate_<NAME>(<positions>).xlsx` */
export function candidateFileName(name: string, positions: number): string {
  return `Candidate_${safeFileLabel(name)}(${positions}).xlsx`;
}

/** `Candidate_All(<candidates>).xlsx` */
export function allCandidatesFileName(candidates: number): string {
  return `Candidate_All(${candidates}).xlsx`;
}
