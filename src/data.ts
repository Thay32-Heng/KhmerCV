import type { Candidate, Settings } from "./types";

export const uid = () => Math.random().toString(36).slice(2, 9);

// Demo text is referenced twice (value + binding), so it lives in one place.
const demoNameKm = "ចាន់ សុខា";
const demoNameEn = "SOKHA CHAN";
const demoPositionKm = "ជំនួយការសេវាអតិថិជន";
const demoPositionEn = "Customer Service Assistant";
const demoAddressKm = "អាសយដ្ឋានគំរូ រាជធានីភ្នំពេញ";
const demoAddressEn = "Fictional address, Phnom Penh";
const demoProfileKm =
  "បុគ្គលិកសេវាអតិថិជនដែលយកចិត្តទុកដាក់ និងមានបទពិសោធន៍ក្នុងការទំនាក់ទំនងអតិថិជន។ ចេះរៀបចំឯកសារ និងធ្វើការជាក្រុមបានល្អ។";
const demoProfileEn =
  "Customer service assistant with a calm, careful manner and two years of front-desk experience. Comfortable handling paperwork, answering questions and working in a small team.";

const binding = (sourceSnapshot: string, generatedSample: string) => ({
  sourceSnapshot,
  generatedSample,
  state: "success" as const,
  error: "",
  isDemoOutput: false,
  resultType: "manual" as const,
});

export const demoCandidate: Candidate = {
  id: "demo-sokha-chan",
  isDemo: true,
  nameKm: demoNameKm,
  nameEn: demoNameEn,
  positionKm: demoPositionKm,
  positionEn: demoPositionEn,
  phone: "000 000 000",
  email: "sokha.chan@example.test",
  birthDate: "1995-06-15",
  gender: "Female",
  addressKm: demoAddressKm,
  addressEn: demoAddressEn,
  profileKm: demoProfileKm,
  profileEn: demoProfileEn,
  photoPosition: 50,
  photoPositionX: 50,
  photoZoom: 1,
  experiences: [
    {
      id: "exp-1",
      titleKm: "ជំនួយការសេវាអតិថិជន",
      titleEn: "Customer Service Assistant",
      company: "Tonle Support Center (Fictional)",
      location: "Phnom Penh",
      start: "2023",
      end: "2025",
      current: false,
      descriptionKm:
        "ធ្វើការជាជំនួយការសេវាអតិថិជននៅមជ្ឈមណ្ឌលគាំទ្រទន្លេ។ ទទួលសំណួររបស់ភ្ញៀវ កត់ត្រាព័ត៌មាន និងបញ្ជូនសំណើទៅក្រុមការងារ។",
      descriptionEn:
        "Responded to customer questions.\nRecorded customer information.\nForwarded requests to the appropriate team.",
      approved: true,
      translationState: "success",
      sourceSnapshot:
        "ធ្វើការជាជំនួយការសេវាអតិថិជននៅមជ្ឈមណ្ឌលគាំទ្រទន្លេ។ ទទួលសំណួររបស់ភ្ញៀវ កត់ត្រាព័ត៌មាន និងបញ្ជូនសំណើទៅក្រុមការងារ។",
      generatedSample:
        "Responded to customer questions.\nRecorded customer information.\nForwarded requests to the appropriate team.",
      isDemoOutput: true,
      resultType: "prototype",
    },
    {
      id: "exp-2",
      titleKm: "ជំនួយការរដ្ឋបាល",
      titleEn: "Administrative Assistant",
      company: "Mekong Sample Services (Fictional)",
      location: "Phnom Penh",
      start: "2021",
      end: "2023",
      current: false,
      descriptionKm:
        "ធ្វើការជាជំនួយការរដ្ឋបាលនៅក្រុមហ៊ុនគំរូមេគង្គ។ រៀបចំឯកសារ កំណត់ពេលប្រជុំ និងជួយការងារការិយាល័យប្រចាំថ្ងៃ។",
      descriptionEn:
        "Organized office documents.\nScheduled meetings.\nSupported daily office administration.",
      approved: true,
      translationState: "success",
      sourceSnapshot:
        "ធ្វើការជាជំនួយការរដ្ឋបាលនៅក្រុមហ៊ុនគំរូមេគង្គ។ រៀបចំឯកសារ កំណត់ពេលប្រជុំ និងជួយការងារការិយាល័យប្រចាំថ្ងៃ។",
      generatedSample:
        "Organized office documents.\nScheduled meetings.\nSupported daily office administration.",
      isDemoOutput: true,
      resultType: "prototype",
    },
  ],
  education: [
    {
      id: "edu-1",
      institution: "Phnom Penh Community School (Fictional)",
      level: "Grade 12",
      field: "",
      start: "2012",
      end: "2014",
      description: "Completed Grade 12.",
    },
  ],
  skillsKm: ["ទំនាក់ទំនង", "ការងារជាក្រុម", "ការទទួលខុសត្រូវ"],
  skillsEn: [
    "Communication",
    "Teamwork",
    "Responsibility",
    "Attention to Detail",
    "Time Management",
    "Problem-Solving",
    "Adaptability",
  ],
  languages: [
    { id: "lang-1", name: "Khmer", proficiency: "Native" },
    { id: "lang-2", name: "English", proficiency: "Intermediate" },
  ],
  certificates: [
    {
      id: "cert-1",
      name: "Digital Office Skills",
      organization: "Community Learning Lab (Fictional)",
      date: "2025",
      description: "Completed fictional demo training in basic digital office tools.",
      confirmed: true,
    },
  ],
  references: [
    {
      id: "ref-1",
      name: "Dara Sample",
      relationship: "Demo supervisor",
      organization: "Tonle Support Center (Fictional)",
      phone: "000 000 001",
      email: "dara.sample@example.test",
    },
    {
      id: "ref-2",
      name: "Maly Demo",
      relationship: "Demo trainer",
      organization: "Community Learning Lab (Fictional)",
      phone: "000 000 002",
      email: "maly.demo@example.test",
    },
  ],
  // A binding per contact pair: without one the editor treats the English as
  // unlinked ("not linked to the current Khmer source") even for demo content.
  translations: {
    "contact-name": binding(demoNameKm, demoNameEn),
    "contact-position": binding(demoPositionKm, demoPositionEn),
    "contact-address": binding(demoAddressKm, demoAddressEn),
    "contact-profile": binding(demoProfileKm, demoProfileEn),
  },
  reviewApprovals: {
    "contact-name": true,
    "contact-position": true,
    "contact-address": true,
    "contact-profile": true,
  },
  suggestedJobIds: [],
  template: "modern",
  status: "Completed",
  wizardStep: 0,
  photoCropConfirmed: false,
  updatedAt: new Date().toISOString(),
  createdAt: new Date().toISOString(),
};

export const blankCandidate = (): Candidate => ({
  ...structuredClone(demoCandidate),
  id: uid(),
  isDemo: false,
  nameKm: "",
  nameEn: "",
  positionKm: "",
  positionEn: "",
  phone: "",
  email: "",
  birthDate: "",
  gender: "",
  addressKm: "",
  addressEn: "",
  profileKm: "",
  profileEn: "",
  profileEnabled: true,
  skillsNoteEn: "",
  detailLevel: "low",
  photoPosition: 50,
  photoPositionX: 50,
  photoZoom: 1,
  experiences: [
    {
      id: uid(),
      titleKm: "",
      titleEn: "",
      company: "",
      location: "",
      start: "",
      end: "",
      current: false,
      descriptionKm: "",
      descriptionEn: "",
      approved: false,
      translationState: "idle",
      sourceSnapshot: "",
      generatedSample: "",
      translationError: "",
      isDemoOutput: false,
      resultType: "manual",
    },
  ],
  education: [],
  skillsKm: [],
  skillsEn: [],
  languages: [{ id: uid(), name: "Khmer", proficiency: "Native" }],
  certificates: [],
  references: [],
  reviewApprovals: {},
  suggestedJobIds: [],
  status: "Draft",
  wizardStep: 0,
  completedAt: undefined,
  photoCropConfirmed: false,
  photoConsent: undefined,
  translations: {},
  updatedAt: new Date().toISOString(),
  createdAt: new Date().toISOString(),
});

export const defaultSettings: Settings = {
  language: "km",
  template: "modern",
  aiMode: "Professional",
  autosave: true,
  defaultReference: { name: "Seang Mengsang", relationship: "HRCC", phone: "092 499 747" },
  storageMode: "browser",
};

export const i18n = {
  km: {
    dashboard: "ផ្ទាំងគ្រប់គ្រង",
    create: "បង្កើត CV ថ្មី",
    cvs: "CV របស់ខ្ញុំ",
    templates: "គំរូ CV",
    settings: "ការកំណត់",
    welcome: "សូមស្វាគមន៍មកកាន់ KhmerCV AI",
    subtitle: "បង្កើត CV ភាសាអង់គ្លេសដែលមានវិជ្ជាជីវៈពីព័ត៌មានជាភាសាខ្មែរ។",
    search: "ស្វែងរកឈ្មោះបេក្ខជន...",
  },
  en: {
    dashboard: "Dashboard",
    create: "Create New CV",
    cvs: "My CVs",
    templates: "CV Templates",
    settings: "Settings",
    welcome: "Welcome to KhmerCV AI",
    subtitle: "Create professional English CVs from Khmer information.",
    search: "Search candidate name...",
  },
};
