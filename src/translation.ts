import type { Settings } from "./types";

export const normalizeKhmerSource = (value: string) =>
  value
    .trim()
    .replace(/\s+/g, " ")
    .replace(/[។.!]+$/g, "");

/**
 * Predefined prototype samples for Work Experience descriptions. There is no
 * translation service: a result is returned only when the volunteer's exact
 * Khmer text is one of these documented samples.
 */
export function getMatchedSample(source: string, mode: Settings["aiMode"]) {
  const normalized = normalizeKhmerSource(source);
  const samples = [
    {
      matches: ["ធ្វើសន្តិសុខនៅសណ្ឋាគារ ២ឆ្នាំ មើលឡាន និងការពារភ្ញៀវ"],
      translate:
        "Worked in hotel security for two years, monitored vehicles, and protected guests.",
      professional:
        "Worked as a hotel security guard for two years.\nMonitored vehicles and helped protect hotel guests.",
      detailed:
        "Worked as a hotel security guard for two years.\nMonitored vehicles at the hotel.\nHelped protect hotel guests.",
    },
    {
      matches: [
        "ធ្វើការជាជំនួយការសេវាអតិថិជននៅមជ្ឈមណ្ឌលគាំទ្រទន្លេ។ ទទួលសំណួររបស់ភ្ញៀវ កត់ត្រាព័ត៌មាន និងបញ្ជូនសំណើទៅក្រុមការងារ",
      ],
      translate:
        "Worked as a customer service assistant, responded to customer questions, recorded information, and forwarded requests to the team.",
      professional:
        "Responded to customer questions.\nRecorded customer information.\nForwarded requests to the appropriate team.",
      detailed:
        "Responded to customer questions.\nRecorded customer information.\nForwarded customer requests to the appropriate team.",
    },
    {
      matches: ["ធ្វើការជាជំនួយការរដ្ឋបាលនៅក្រុមហ៊ុនគំរូមេគង្គ។ រៀបចំឯកសារ កំណត់ពេលប្រជុំ និងជួយការងារការិយាល័យប្រចាំថ្ងៃ"],
      translate:
        "Worked as an administrative assistant, organized documents, scheduled meetings, and supported daily office work.",
      professional:
        "Organized office documents.\nScheduled meetings.\nSupported daily office administration.",
      detailed:
        "Organized office documents.\nScheduled meetings.\nSupported daily office administration.",
    },
  ];
  const match = samples.find((sample) => sample.matches.includes(normalized));
  if (!match) return null;
  if (mode === "Translate Only") return match.translate;
  if (mode === "Detailed") return match.detailed;
  return match.professional;
}

/**
 * Predefined prototype samples for the two contact fields that may be
 * translated. Candidate names are deliberately excluded: an English spelling
 * must always be confirmed by the volunteer and the candidate.
 */
const contactSamples: Record<string, { matches: string[]; result: string }[]> = {
  "contact-position": [
    {
      matches: ["ជំនួយការសេវាអតិថិជន"],
      result: "Customer Service Assistant",
    },
    {
      matches: ["ជំនួយការរដ្ឋបាល"],
      result: "Administrative Assistant",
    },
  ],
  "contact-address": [
    {
      matches: ["អាសយដ្ឋានគំរូ រាជធានីភ្នំពេញ"],
      result: "Fictional address, Phnom Penh",
    },
  ],
};

export function getMatchedContactSample(fieldKey: string, source: string) {
  const normalized = normalizeKhmerSource(source);
  const samples = contactSamples[fieldKey] ?? [];
  return samples.find((sample) => sample.matches.includes(normalized))?.result ?? null;
}

export const TRANSLATION_UNAVAILABLE_MESSAGE =
  "No English was generated for this exact Khmer text. Enter the English result manually, then approve it.";
