import datasheetJobsRaw from "./data/datasheetJobs.json";
import type { JobListing } from "./types";

export type DatasheetJobMeta = {
  id: string;
  category?: string;
  salary?: string;
  benefits?: string;
  responsibilities?: string;
  source_file?: string;
  requirements?: {
    education_fields?: string[];
    duty_keywords?: string[];
    inferred_note?: string;
  };
};

export const DATASHEET_BY_ID = new Map<string, DatasheetJobMeta>(
  (datasheetJobsRaw as DatasheetJobMeta[]).map((item) => [item.id, item]),
);

export const normalizeKeyword = (value: string) =>
  value
    .toLowerCase()
    .replace(/[^a-z0-9\u1780-\u17ff]+/g, " ")
    .trim();

/**
 * Phrases that make a requirement a soft skill. Anything else in a listing's
 * skills field is a hard skill and scores inside Work experience.
 * Must stay aligned with SOFT_SKILLS in backend/app/matching.py.
 */
export const SOFT_SKILLS = [
  "communication",
  "collaboration",
  "collaborate",
  "teamwork",
  "team work",
  "team player",
  "team leader",
  "team lead",
  "time management",
  "attention to detail",
  "detail oriented",
  "problem solving",
  "adaptability",
  "flexibility",
  "reliability",
  "responsibility",
  "accountability",
  "follow through",
  "leadership",
  "critical thinking",
  "negotiation",
  "interpersonal",
  "creativity",
  "self motivated",
  "willingness to learn",
  "hardworking",
  "organisation",
  "organization",
  "coaching",
  "mentoring",
  "conflict resolution",
  "proactive",
  "multitasking",
  "patience",
  "work ethic",
];

export const isSoftSkill = (value: string) => {
  const text = normalizeKeyword(value);
  return Boolean(text) && SOFT_SKILLS.some((phrase) => text.includes(phrase));
};

const SOFT_SKILL_RULES: [string, RegExp[]][] = [
  ["Communication", [/\bcommunication\b/i, /\bcommunicate\b/i, /ទំនាក់ទំនង/]],
  ["Collaboration", [/\bcollaborat/i, /\bcross[- ]functional\b/i, /\bacross teams\b/i, /\bsupport teams\b/i, /សហការ/]],
  ["Teamwork", [/\bteamwork\b/i, /\bteam player\b/i, /\bteam\b/i, /សហការជាក្រុម/, /ធ្វើការជាក្រុម/]],
  ["Team Leader", [/\bteam leader\b/i, /\bteam lead\b/i, /ប្រធានក្រុម/]],
  ["Leadership", [/\bleadership\b/i, /\bsupervis/i, /ដឹកនាំ/]],
  ["Problem-Solving", [/\bproblem[- ]solving\b/i, /\btroubleshoot/i, /ដោះស្រាយបញ្ហា/]],
  ["Organization", [/\borganization\b/i, /\borganizing\b/i, /\borganize\b/i, /មានរបៀបរៀបរយ/]],
  ["Time Management", [/\btime management\b/i, /\bdeadline/i, /\bon time\b/i, /\bturnaround\b/i, /គ្រប់គ្រងពេលវេលា/]],
  ["Attention to Detail", [/\battention to detail\b/i, /\baccuracy\b/i, /\baccurate\b/i, /\bdata quality\b/i]],
  ["Adaptability", [/\badaptab/i, /\bflexib/i, /បត់បែន/]],
  ["Accountability", [/\baccountab/i, /\bresponsib/i, /\bfollow[- ]up\b/i, /\bfollow through\b/i, /ទទួលខុសត្រូវ/]],
  ["Interpersonal Skills", [/\binterpersonal\b/i, /ទំនាក់ទំនងល្អ/]],
  ["Coaching & Training", [/\bcoaching\b/i, /\bmentoring\b/i, /\brefresher training\b/i, /បណ្តុះបណ្តាល/]],
  ["Conflict Resolution", [/\bconflict resolution\b/i, /\bde[- ]escalat/i]],
  ["Negotiation", [/\bnegotiat/i, /ចរចា/]],
];

const HARD_SKILL_RULES: [string, RegExp[]][] = [
  ["Excel", [/\bexcel\b/i, /អ៊ិចសែល/]],
  ["Word", [/\bms\s*word\b/i, /\bmicrosoft\s*word\b/i]],
  ["PowerPoint", [/\bpowerpoint\b/i]],
  ["Spreadsheets", [/\bspreadsheet/i]],
  ["CRM", [/\bcrm\b/i]],
  ["CMS", [/\bcms\b/i]],
  ["ERP", [/\berp\b/i, /\bmrp\b/i]],
  ["AutoCAD", [/\bautocad\b/i, /\bauto cad\b/i]],
  ["QuickBooks", [/\bquickbooks\b/i]],
  ["B2B Sales", [/\bb2b\b/i, /\bcorporate sales\b/i]],
  ["Business Development", [/\bbusiness development\b/i, /\bnew business\b/i]],
  ["Account Management", [/\baccount management\b/i, /\bkey[- ]account\b/i, /\bkey clients\b/i]],
  ["Sales Planning", [/\bsales plan/i, /\bsales action plans?\b/i]],
  ["Pipeline Tracking", [/\bpipeline\b/i, /\btrack prospects\b/i, /\bdeal stage\b/i]],
  ["Revenue Forecasting", [/\brevenue forecast/i, /\bsales forecast/i]],
  ["Proposals & Quotations", [/\bproposals?\b/i, /\bquotations?\b/i]],
  ["Presentations", [/\bpresentations?\b/i]],
  ["Market Research", [/\bmarket research\b/i, /\bcompetitor\b/i]],
  ["Lead Generation", [/\blead generation\b/i, /\bqualified leads\b/i, /\bprospecting\b/i]],
  ["Client Acquisition", [/\bclient acquisition\b/i, /\bnew clients?\b/i, /\bacquisition targets?\b/i]],
  ["Client Follow-Up", [/\bclient follow[- ]up\b/i, /\bregular follow[- ]up\b/i]],
  ["Data Entry", [/\bdata entry\b/i, /បញ្ចូលទិន្នន័យ/]],
  ["Report Writing", [/\breport\s*writing\b/i, /\bkpi reporting\b/i, /\bweekly sales activity\b/i, /របាយការណ៍/]],
  ["Documentation", [/\bdocumentation\b/i, /\bdocumenting\b/i, /ឯកសារ/]],
  ["Customer Service", [/\bcustomer service\b/i, /\bcustomer support\b/i, /សេវាអតិថិជន/]],
  ["Sales", [/\bsales\b/i, /លក់/]],
  ["Marketing", [/\bmarketing\b/i, /ទីផ្សារ/]],
];

/** Detect hard skills from job summary and duties text, merged with any already on the job. */
export function collectJobHardSkills(job: JobListing): string[] {
  const existing = job.requirements.skills.filter((s) => !isSoftSkill(s));
  const meta = DATASHEET_BY_ID.get(job.id);
  const fullText = [
    job.title,
    job.summary,
    job.responsibilities || meta?.responsibilities || "",
  ]
    .filter(Boolean)
    .join("\n");

  const result = [...existing];
  const seen = new Set(result.map(normalizeKeyword));
  for (const [label, patterns] of HARD_SKILL_RULES) {
    if (seen.has(normalizeKeyword(label))) continue;
    if (patterns.some((pat) => pat.test(fullText))) {
      seen.add(normalizeKeyword(label));
      result.push(label);
    }
  }
  return result;
}

/** Detect soft skills from job summary and duties text, merged with any already on the job. */
export function collectJobSoftSkills(job: JobListing): string[] {
  const existing = job.requirements.skills.filter(isSoftSkill);
  const meta = DATASHEET_BY_ID.get(job.id);
  const fullText = [
    job.title,
    job.summary,
    job.responsibilities || meta?.responsibilities || "",
  ]
    .filter(Boolean)
    .join("\n");

  const result = [...existing];
  const seen = new Set(result.map(normalizeKeyword));
  for (const [label, patterns] of SOFT_SKILL_RULES) {
    if (seen.has(normalizeKeyword(label))) continue;
    if (patterns.some((pat) => pat.test(fullText))) {
      seen.add(normalizeKeyword(label));
      result.push(label);
    }
  }
  return result;
}

/**
 * Equivalent terms / definitions so CVs written with different wording still match.
 * Must stay aligned with SYNONYM_GROUPS in backend/app/matching.py.
 */
export const SYNONYM_GROUPS: string[][] = [
  ["leadership", "team leader", "team lead", "lead a team", "led a team", "supervise", "supervisor", "staff supervision"],
  ["collaboration", "collaborate", "teamwork", "team work", "team player", "across teams", "cross functional", "partner coordination"],
  ["communication", "communicate", "interpersonal", "interpersonal skills", "ទំនាក់ទំនង"],
  ["organization", "organisation", "organizing", "organize", "file management", "operational files"],
  ["time management", "deadline", "deadlines", "on time", "turnaround", "punctual"],
  ["attention to detail", "detail oriented", "accuracy", "accurate", "data quality"],
  ["problem solving", "troubleshoot", "troubleshooting", "corrective actions", "corrective action", "resolve issues"],
  ["accountability", "responsibility", "follow through", "follow up"],
  ["spreadsheets", "spreadsheet", "excel", "microsoft excel", "ms excel", "google sheets"],
  ["word", "ms word", "microsoft word"],
  ["powerpoint", "ms powerpoint"],
  ["data entry", "enter data", "input data", "record keeping"],
  ["documentation", "documenting", "document control", "maintain records", "maintaining records", "compliance records"],
  ["report writing", "kpi reporting", "kpi summaries", "daily qc reporting", "weekly report"],
  ["kpi data collection", "kpi reporting", "kpi data", "kpi", "performance verification", "performance figures"],
  ["incident logging", "fault tracking", "fault logs", "faults and incidents", "log faults", "issue tracking", "cms"],
  ["complaint handling", "customer complaints", "customer feedback", "complaint closures"],
  ["sop compliance", "sop audits", "sop", "sops", "standard operating procedure", "safety checks"],
  ["roster attendance", "scheduling", "duty rosters", "attendance tracking", "shift schedule"],
  ["refresher training", "coaching training", "coaching", "mentoring", "train staff"],
  ["station readiness", "station operations", "pre dispatch checks", "technician dispatch", "dispatch"],
  ["operations coordination", "coordinate", "service delivery", "administrative support"],
  ["khmer", "ខ្មែរ"],
  ["english", "អង់គ្លេស"],
  ["chinese", "mandarin", "ចិន"],
];

const STOP_WORDS = new Set(["and", "or", "the", "of", "in", "for", "to", "with", "from", "skills", "skill"]);

export function matchesSynonymOrDefinition(normalized: string, haystack: string): boolean {
  if (haystack.includes(normalized)) return true;
  for (const group of SYNONYM_GROUPS) {
    if (group.some((term) => term === normalized || normalized.includes(term) || term.includes(normalized))) {
      if (group.some((term) => haystack.includes(term))) {
        return true;
      }
    }
  }
  const tokens = normalized.split(" ").filter((t) => t.length >= 4 && !STOP_WORDS.has(t));
  if (tokens.length >= 2 && tokens.every((t) => haystack.includes(t))) {
    return true;
  }
  return false;
}

const KHMER_TO_ENGLISH_TERMS: [RegExp, string][] = [
  [/ផ្នែកវិស្វកម្ម\s*សំណង់\s*និងបច្ចេកទេស/, "Engineering, Construction & Technical"],
  [/ផ្នែកដឹកជញ្ជូន\s*ឃ្លាំង\s*និងអ្នកបើកបរ/, "Logistics, Warehouse & Driver"],
  [/ផ្នែកព័ត៌មានវិទ្យា\s*និងហិរញ្ញវត្ថុ/, "IT, CSE & Finance"],
  [/ផ្នែកលក់\s*ធុរកិច្ច\s*និងសេវាអតិថិជន/, "Sales, Business & Customer Service"],
  [/ផ្នែកទីផ្សារ\s*ប្រព័ន្ធផ្សព្វផ្សាយ\s*និងរចនា/, "Marketing, Media & Design"],
  [/ផ្នែកធនធានមនុស្ស\s*និងរដ្ឋបាល/, "HR & Administration"],
  [/ផ្នែកបដិសណ្ឋារកិច្ច\s*ម្ហូបអាហារ\s*និងសេវាកម្ម/, "Hospitality, F&B & Services"],
  [/ខ្មែរ/, "Khmer"],
  [/អង់គ្លេស/, "English"],
  [/ចិន/, "Chinese"],
  [/បរិញ្ញាបត្រជាន់ខ្ពស់|អនុបណ្ឌិត/, "Master's Degree"],
  [/បរិញ្ញាបត្រ(?!រង)/, "Bachelor's Degree"],
  [/បរិញ្ញាបត្ររង/, "Associate Degree / Diploma"],
  [/ទុតិយភូមិ|បាក់ឌុប|ថ្នាក់ទី\s*១២|ថ្នាក់ទី\s*12/, "High School / Vocational"],
  [/អនុវិទ្យាល័យ|ថ្នាក់ទី\s*៩|ថ្នាក់ទី\s*9/, "Secondary School"],
  [/បឋមសិក្សា|ថ្នាក់ទី\s*៦|ថ្នាក់ទី\s*6/, "Primary School"],
];

/** Ensure any Khmer category/requirement token is displayed in English for Job Matching. */
export function toEnglishRequirement(value: string): string {
  const trimmed = value.trim();
  if (!/[\u1780-\u17ff]/.test(trimmed)) return trimmed;
  for (const [pat, en] of KHMER_TO_ENGLISH_TERMS) {
    if (pat.test(trimmed)) return en;
  }
  return trimmed;
}
