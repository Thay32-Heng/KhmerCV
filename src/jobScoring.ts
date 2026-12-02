/**
 * The job-matching scorer, kept free of React so scripts and tests can reuse it.
 *
 * `JobMatching` renders these results; nothing here reads personal traits — only
 * the job-relevant half of a CV (skills, work history, languages, education).
 */

import {
  collectJobHardSkills,
  collectJobSoftSkills,
  DATASHEET_BY_ID,
  matchesSynonymOrDefinition,
  normalizeKeyword as normalize,
} from "./jobKeywords";
import type {
  Candidate,
  EvidenceStatus,
  JobListing,
  RequirementCategory,
  RequirementPriority,
} from "./types";

export type RequirementKey = "skills" | "experience" | "education" | "languages";

export type CategoryScore = {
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

export type MatchResult = {
  job: JobListing;
  percentage: number;
  matched: string[];
  missing: string[];
  categoryScores: CategoryScore[];
};

export const CATEGORY_ORDER: { key: RequirementKey; label: string; weight: number }[] = [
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

export const educationRank = (text: string) =>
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
export const experienceYears = (candidate: Candidate): number => {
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
export const listedRequirements = (job: JobListing): string[] => {
  const requirements = job.requirements;
  // Same duty-keyword fallback the scorer uses, so the list never says "nothing"
  // for a listing that is scored.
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
export const hasRequirements = (job: JobListing): boolean => listedRequirements(job).length > 0;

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
