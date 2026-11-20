/**
 * Small, pure formatting rules shared by the CV templates.
 *
 * They live in one module so a new template cannot invent its own idea of when
 * an English translation may be printed, or how a reference line is joined.
 */

import type { Experience, Reference } from "./types";

export const clean = (value?: string) => value?.trim() ?? "";

export const hasText = (...values: (string | undefined)[]) => values.some((value) => clean(value));

export const compact = <T>(values: (T | "" | null | undefined | false)[]) =>
  values.filter(Boolean) as T[];

/** One reference line: older records still carry a separate organisation. */
export const referenceLine = (reference: Reference) => {
  const relationship = clean(reference.relationship);
  const organization = clean(reference.organization);
  if (!organization) return relationship;
  if (!relationship) return organization;
  // Case- and punctuation-insensitive, compared on word boundaries so a short
  // organisation ("IT") is not "found" inside an unrelated word ("Editor").
  const normalize = (value: string) =>
    value
      .toLowerCase()
      .replace(/[^\p{L}\p{N}]+/gu, " ")
      .trim();
  const haystack = ` ${normalize(relationship)} `;
  if (normalize(organization) && haystack.includes(` ${normalize(organization)} `))
    return relationship;
  return `${relationship} · ${organization}`;
};

/** One short-course entry, printed as "Name — Provider". The year is a second
 *  line under it, never a prefix, so both the preview and the exports agree. */
export const courseLine = (item: { name?: string; organization?: string }) => {
  const name = clean(item.name);
  const provider = clean(item.organization);
  if (!name) return provider;
  if (!provider || provider === name) return name;
  return `${name} — ${provider}`;
};

/** "A, B and C." — skills read as a sentence, not a dump of comma-separated
 *  points. The exports use the same rule so every copy prints identically. */
export const sentenceList = (items: string[]) => {
  const values = items.map((item) => item.trim()).filter(Boolean);
  if (values.length === 0) return "";
  if (values.length === 1) return `${values[0]}.`;
  return `${values.slice(0, -1).join(", ")} and ${values[values.length - 1]}.`;
};

/**
 * English that may be printed: bound to the exact Khmer source it was reviewed
 * against, or written directly when there is no Khmer source at all.
 */
export function approvedEnglish(experience: Experience) {
  const source = clean(experience.descriptionKm);
  const english = clean(experience.descriptionEn);
  if (!source) return english;
  return clean(experience.sourceSnapshot) === source ? english : "";
}
