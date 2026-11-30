import type { JobListing, JobRequirements } from "./types";
import datasheetJobsRaw from "./data/datasheetJobs.json";

interface DatasheetJob {
  id: string;
  company: string;
  title: string;
  location: string;
  work_type: string;
  summary: string;
  category?: string;
  salary?: string;
  benefits?: string;
  responsibilities?: string;
  source_file?: string;
  requirements?: JobRequirements;
}

const DATASHEET_BY_ID = new Map<string, DatasheetJob>(
  (datasheetJobsRaw as DatasheetJob[]).map((item) => [item.id, item]),
);

function catalogListing(item: DatasheetJob): JobListing {
  const filename = item.source_file
    ?.split("/")
    .at(-1)
    ?.replace(/\.[^.]+$/, "")
    .replace(/[_-]+/g, " ");
  return {
    id: item.id,
    isDemo: false,
    source: "company",
    isShared: true,
    level: "unclassified",
    sourceFile: item.source_file || "",
    title: item.title.trim() || filename || "Untitled position",
    company: item.company,
    headcount: null,
    location: item.location || "",
    workType: item.work_type || "",
    summary: item.summary || item.responsibilities || "",
    category: item.category || "Hospitality, F&B & Services",
    salary: item.salary || "",
    benefits: item.benefits || "",
    responsibilities: item.responsibilities || "",
    requirements: item.requirements || {
      skills: [],
      experience: [],
      education: [],
      languages: [],
    },
    updatedAt: "2026-01-01T00:00:00.000Z",
  };
}

/** Keep the bundled job catalog available for discovery and matching on every branch. */
export function mergeDatasheetCatalog(listings: JobListing[]): JobListing[] {
  const mapped = listings.map((job) => {
    const meta = DATASHEET_BY_ID.get(job.id);
    if (!meta) return job;
    return {
      ...job,
      category: job.category || meta.category || "Hospitality, F&B & Services",
      salary: job.salary || meta.salary || "",
      benefits: job.benefits || meta.benefits || "",
      responsibilities: job.responsibilities || meta.responsibilities || "",
      sourceFile: job.sourceFile || meta.source_file || "",
    };
  });
  const knownIds = new Set(mapped.map((job) => job.id));
  return [
    ...mapped,
    ...(datasheetJobsRaw as DatasheetJob[])
      .filter((item) => !knownIds.has(item.id))
      .map(catalogListing),
  ];
}

export const JOBS_STORAGE_KEY = "khmercv-jobs-v1";

const demoJob = (
  id: string,
  title: string,
  company: string,
  location: string,
  workType: string,
  summary: string,
  requirements: JobRequirements,
): JobListing => ({
  id,
  isDemo: true,
  source: "demo",
  title,
  company,
  headcount: null,
  location,
  workType,
  summary,
  requirements,
  updatedAt: "2026-01-01T00:00:00.000Z",
});

export const demoJobs: JobListing[] = [
  demoJob(
    "demo-job-customer-support",
    "Customer Support Assistant",
    "Tonle Digital Support Co. (Fictional)",
    "Phnom Penh",
    "Full-time · Demo listing",
    "Support customer questions, record service requests, and coordinate follow-up with an internal team.",
    {
      skills: ["Communication", "Teamwork", "Time Management"],
      experience: ["Customer Service"],
      education: ["Grade 12"],
      languages: ["Khmer", "English"],
    },
  ),
  demoJob(
    "demo-job-admin-assistant",
    "Administrative Assistant",
    "Mekong Office Works (Fictional)",
    "Phnom Penh",
    "Full-time · Demo listing",
    "Organize documents, schedule meetings, and provide practical support for daily office administration.",
    {
      skills: ["Attention to Detail", "Time Management", "Responsibility"],
      experience: ["Administrative"],
      education: ["Grade 12"],
      languages: ["Khmer"],
    },
  ),
  demoJob(
    "demo-job-operations",
    "Operations Support Assistant",
    "Angkor Community Logistics (Fictional)",
    "Siem Reap",
    "Full-time · Demo listing",
    "Help maintain daily records, communicate with team members, and support basic logistics coordination.",
    {
      skills: ["Teamwork", "Problem-Solving", "Adaptability"],
      experience: ["Operations", "Logistics"],
      education: ["Grade 12"],
      languages: ["Khmer", "English"],
    },
  ),
  demoJob(
    "demo-job-language-support",
    "Korean Language Support Assistant",
    "Lotus Language Services (Fictional)",
    "Phnom Penh",
    "Contract · Demo listing",
    "Assist with basic Korean-language communication and help organize translated office information.",
    {
      skills: ["Communication", "Attention to Detail"],
      experience: ["Translation", "Customer Service"],
      education: ["Short Course"],
      languages: ["Khmer", "Korean"],
    },
  ),
];

const isStringList = (value: unknown): value is string[] =>
  Array.isArray(value) && value.every((item) => typeof item === "string");

function parseListing(value: unknown): JobListing | null {
  if (!value || typeof value !== "object") return null;
  const record = value as Record<string, unknown>;
  const requirements = record.requirements as Record<string, unknown> | undefined;
  if (
    typeof record.id !== "string" ||
    typeof record.title !== "string" ||
    typeof record.company !== "string" ||
    !requirements ||
    !isStringList(requirements.skills) ||
    !isStringList(requirements.experience) ||
    !isStringList(requirements.education) ||
    !isStringList(requirements.languages)
  ) {
    return null;
  }
  return {
    id: record.id,
    isDemo: false,
    source: "volunteer",
    level: "unclassified",
    title: record.title,
    company: record.company,
    headcount:
      typeof record.headcount === "number" &&
      Number.isInteger(record.headcount) &&
      record.headcount > 0
        ? record.headcount
        : null,
    location: typeof record.location === "string" ? record.location : "",
    workType: typeof record.workType === "string" ? record.workType : "",
    summary: typeof record.summary === "string" ? record.summary : "",
    requirements: {
      skills: requirements.skills,
      experience: requirements.experience,
      education: requirements.education,
      languages: requirements.languages,
    },
    updatedAt: typeof record.updatedAt === "string" ? record.updatedAt : new Date().toISOString(),
  };
}

export function readVolunteerJobs(): { jobs: JobListing[]; error: string } {
  try {
    const saved = localStorage.getItem(JOBS_STORAGE_KEY);
    if (!saved) return { jobs: [], error: "" };
    const parsed: unknown = JSON.parse(saved);
    if (!Array.isArray(parsed)) {
      return {
        jobs: [],
        error: "Saved listings could not be read because the stored value is not a list.",
      };
    }
    const jobs = parsed.map(parseListing).filter((item): item is JobListing => Boolean(item));
    return {
      jobs,
      error:
        jobs.length === parsed.length
          ? ""
          : `${parsed.length - jobs.length} saved listing(s) were skipped because they were incomplete.`,
    };
  } catch {
    return {
      jobs: [],
      error:
        "Saved volunteer listings could not be read from this browser. Demo listings still work.",
    };
  }
}

export function writeVolunteerJobs(jobs: JobListing[]) {
  localStorage.setItem(JOBS_STORAGE_KEY, JSON.stringify(jobs));
}

export function emptyListing(): JobListing {
  return {
    id: "",
    isDemo: false,
    source: "volunteer",
    level: "unclassified",
    title: "",
    company: "",
    headcount: null,
    location: "",
    workType: "",
    summary: "",
    requirements: { skills: [], experience: [], education: [], languages: [] },
    updatedAt: new Date().toISOString(),
  };
}
