import type { Candidate } from "./types";

export interface CompletionIssue {
  /** Wizard step that owns the field, so the UI can jump straight to it. */
  step: number;
  section: string;
  field: string;
  message: string;
}

const clean = (value?: string) => value?.trim() ?? "";

/**
 * The single completion contract for the app: used by both "Finish CV" and the
 * export dialog. A CV can only become Completed when this returns an empty list.
 */
export function getCompletionIssues(candidate: Candidate): CompletionIssue[] {
  const issues: CompletionIssue[] = [];
  const approvals = candidate.reviewApprovals ?? {};

  const nameKm = clean(candidate.nameKm);
  const nameEn = clean(candidate.nameEn);
  const positionKm = clean(candidate.positionKm);
  const positionEn = clean(candidate.positionEn);
  const addressKm = clean(candidate.addressKm);
  const addressEn = clean(candidate.addressEn);

  if (!nameKm) {
    issues.push({
      step: 0,
      section: "Personal Information",
      field: "Khmer name",
      message: "Khmer name is required.",
    });
  }
  if (!positionKm) {
    // Position is optional: a volunteer often learns it after the first contact.
    // The CV simply omits the line until it is filled in.
  }
  if (!clean(candidate.phone) && !clean(candidate.email)) {
    issues.push({
      step: 0,
      section: "Personal Information",
      field: "Contact method",
      message: "Add a phone number or email address.",
    });
  }

  const checkPair = (
    field: string,
    approvalKey: string,
    source: string,
    result: string,
    step = 0,
    section = "Personal Information",
  ) => {
    if (!source) return;
    if (!result) {
      issues.push({ step, section, field, message: "English result is missing." });
      return;
    }
    if (!approvals[approvalKey]) {
      issues.push({ step, section, field, message: "English result needs volunteer review." });
    }
  };

  checkPair("Candidate name", "contact-name", nameKm, nameEn);
  checkPair("Position applied for", "contact-position", positionKm, positionEn);
  checkPair("Address", "contact-address", addressKm, addressEn);
  // Optional, but once there is Khmer text the English must be reviewed too.
  checkPair("About me", "contact-profile", clean(candidate.profileKm), clean(candidate.profileEn));

  candidate.experiences.forEach((experience, index) => {
    const source = clean(experience.descriptionKm);
    if (!source) return;
    const field =
      clean(experience.titleEn) || clean(experience.titleKm) || `Experience ${index + 1}`;
    if (!clean(experience.descriptionEn)) {
      issues.push({
        step: 1,
        section: "Work Experience",
        field,
        message: "English result is missing.",
      });
      return;
    }
    if (clean(experience.sourceSnapshot) !== source) {
      issues.push({
        step: 1,
        section: "Work Experience",
        field,
        message: "English result is not linked to the current Khmer source.",
      });
      return;
    }
    if (!experience.approved) {
      issues.push({
        step: 1,
        section: "Work Experience",
        field,
        message: "English result needs volunteer review.",
      });
    }
  });

  return issues;
}

export const isCandidateComplete = (candidate: Candidate) =>
  getCompletionIssues(candidate).length === 0;
