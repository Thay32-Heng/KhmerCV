import type { JobListing } from "./types";

const MAX_PASTE_CHARS = 1_000_000;
const MAX_ROWS = 250;
const MAX_LISTINGS = 500;

type EmployerColumns = {
  company: number;
  intro: number;
  address: number;
  positions: number;
  conditions: number[];
  descriptions: number[];
};

export type EmployerImportPreview = {
  listings: Array<
    Pick<
      JobListing,
      "title" | "company" | "headcount" | "location" | "workType" | "summary" | "requirements"
    > & {
      sourceRow: number;
      sourcePosition: number;
      sourceKey: string;
      warnings: string[];
    }
  >;
  warnings: string[];
  error: string;
  companyRows: number;
};

function delimiterFor(text: string): "\t" | "," {
  let tabs = 0;
  let commas = 0;
  let quoted = false;
  const firstLine = text.split(/\r?\n/, 1)[0] ?? "";
  for (let index = 0; index < firstLine.length; index += 1) {
    const char = firstLine[index];
    if (char === '"') {
      if (quoted && firstLine[index + 1] === '"') index += 1;
      else quoted = !quoted;
    } else if (!quoted && char === "\t") tabs += 1;
    else if (!quoted && char === ",") commas += 1;
  }
  return tabs >= commas && tabs > 0 ? "\t" : ",";
}

/** Parse spreadsheet clipboard text (TSV or CSV), including quoted newlines. */
function parseDelimited(text: string, delimiter: "\t" | ","): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let index = 0; index < text.length; index += 1) {
    const char = text[index];
    if (char === '"') {
      if (quoted && text[index + 1] === '"') {
        cell += '"';
        index += 1;
      } else {
        quoted = !quoted;
      }
    } else if (!quoted && char === delimiter) {
      row.push(cell);
      cell = "";
    } else if (!quoted && (char === "\n" || char === "\r")) {
      if (char === "\r" && text[index + 1] === "\n") index += 1;
      row.push(cell);
      if (row.some((value) => value.trim())) rows.push(row);
      row = [];
      cell = "";
    } else {
      cell += char;
    }
  }
  row.push(cell);
  if (row.some((value) => value.trim())) rows.push(row);
  return rows;
}

const headerKey = (value: string) =>
  value
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "");

function findColumn(headers: string[], aliases: string[]): number {
  const keys = headers.map(headerKey);
  for (const alias of aliases) {
    const exact = keys.indexOf(headerKey(alias));
    if (exact >= 0) return exact;
  }
  for (const alias of aliases) {
    const key = headerKey(alias);
    const partial = keys.findIndex((header) => header.includes(key));
    if (partial >= 0) return partial;
  }
  return -1;
}

function locateColumns(headers: string[]): EmployerColumns {
  return {
    company: findColumn(headers, ["Company Name", "Company"]),
    intro: findColumn(headers, ["Company Introduction", "Company Intro"]),
    address: findColumn(headers, ["Address", "Company Address"]),
    positions: findColumn(headers, ["Positions (Headcount)", "Positions", "Vacancies"]),
    conditions: headers
      .map((header, index) => ({ key: headerKey(header), index }))
      .filter(({ key }) =>
        ["workingconditions", "workconditions", "workingday", "workinghour", "holiday"].some(
          (part) => key.includes(part),
        ),
      )
      .map(({ index }) => index),
    descriptions: headers
      .map((header, index) => ({ key: headerKey(header), index }))
      .filter(({ key }) => key.includes("jobdescription"))
      .map(({ index }) => index),
  };
}

function cellAt(row: string[], index: number): string {
  return index >= 0 ? (row[index] ?? "").trim() : "";
}

function splitPositionEntries(value: string): string[] {
  const entries = value
    .split(/\r?\n|[;|•]+/)
    .map((entry) => entry.replace(/^\s*(?:[-*]|\d+[.)])\s*/, "").trim())
    .filter(Boolean);
  if (entries.length !== 1 || !entries[0].includes(",")) return entries;
  const commaEntries = entries[0]
    .split(",")
    .map((entry) => entry.trim())
    .filter(Boolean);
  // A comma can be part of a title, so only treat it as a list separator when
  // every comma-delimited piece carries its own explicit headcount.
  return commaEntries.length > 1 && commaEntries.every((entry) => parsePosition(entry).headcount)
    ? commaEntries
    : entries;
}

function parsePosition(entry: string): { title: string; headcount: number | null } {
  const patterns = [
    /^(.*?)\s*[x×]\s*(\d{1,6})$/i,
    /^(.*?)\s*\(\s*(\d{1,6})\s*(?:openings?|positions?|people|workers?)?\s*\)\s*$/i,
    /^(.*?)\s*[-–—:]\s*(\d{1,6})\s*(?:openings?|positions?|people|workers?|staff)?\s*$/i,
    /^(\d{1,6})\s*[x×]\s*(.+)$/i,
    /^(.*?)\s+(\d{1,6})\s+(?:openings?|positions?|people|workers?|staff)$/i,
    /^(.*?)\s+(\d{1,6})$/,
  ];
  for (let index = 0; index < patterns.length; index += 1) {
    const match = entry.match(patterns[index]);
    if (!match) continue;
    const title = index === 3 ? match[2].trim() : match[1].trim();
    const count = Number(index === 3 ? match[1] : match[2]);
    if (title && Number.isInteger(count) && count > 0 && count <= 100_000) {
      return { title, headcount: count };
    }
  }
  return { title: entry, headcount: null };
}

function textFromColumns(row: string[], columns: number[]): string {
  return columns
    .map((index) => cellAt(row, index))
    .filter(Boolean)
    .join("\n");
}

function isDriveLink(value: string): boolean {
  return /https?:\/\/(?:drive\.google\.com|docs\.google\.com)\//i.test(value);
}

/**
 * Convert one-company-per-row HRCC response sheets into reviewed job drafts.
 * This only reads pasted cell text; Drive upload links are never fetched.
 */
export function parseEmployerSheet(text: string): EmployerImportPreview {
  if (!text.trim()) {
    return {
      listings: [],
      warnings: [],
      error: "Paste the spreadsheet header and at least one company row.",
      companyRows: 0,
    };
  }
  if (text.length > MAX_PASTE_CHARS) {
    return {
      listings: [],
      warnings: [],
      error: "This paste is too large. Import up to 1 MB at a time.",
      companyRows: 0,
    };
  }

  const rows = parseDelimited(text.replace(/^\uFEFF/, ""), delimiterFor(text));
  if (rows.length < 2) {
    return {
      listings: [],
      warnings: [],
      error: "Include the header row and at least one company response.",
      companyRows: 0,
    };
  }
  if (rows.length - 1 > MAX_ROWS) {
    return {
      listings: [],
      warnings: [],
      error: `Import at most ${MAX_ROWS} company rows at a time.`,
      companyRows: 0,
    };
  }

  const headers = rows[0];
  const columns = locateColumns(headers);
  if (columns.company < 0 || columns.positions < 0) {
    return {
      listings: [],
      warnings: [],
      error:
        "I couldn't identify the Company Name and Positions (Headcount) columns. Keep the original header row in the paste.",
      companyRows: 0,
    };
  }

  const listings: EmployerImportPreview["listings"] = [];
  const warnings: string[] = [];
  let companyRows = 0;
  rows.slice(1).forEach((row, rowIndex) => {
    const company = cellAt(row, columns.company);
    const positionCell = cellAt(row, columns.positions);
    if (!company && !positionCell) return;
    if (!company) {
      warnings.push(`Spreadsheet row ${rowIndex + 2}: skipped because Company Name is empty.`);
      return;
    }
    const entries = splitPositionEntries(positionCell);
    if (!entries.length) {
      warnings.push(
        `Spreadsheet row ${rowIndex + 2} (${company}): no position could be read; no listing was created.`,
      );
      return;
    }
    companyRows += 1;
    const intro = cellAt(row, columns.intro);
    const conditions = textFromColumns(row, columns.conditions);
    const descriptions = textFromColumns(row, columns.descriptions);
    const sourceWarnings: string[] = [];
    if (descriptions && isDriveLink(descriptions)) {
      sourceWarnings.push(
        "Job-description Drive links were not opened; add requirements manually before relying on match scores.",
      );
    } else if (descriptions) {
      sourceWarnings.push(
        "Description text was kept as a summary; confirm and add structured requirements before matching.",
      );
    } else {
      sourceWarnings.push(
        "No readable job-description text was included; requirements are empty until reviewed.",
      );
    }

    entries.forEach((entry, entryIndex) => {
      const parsed = parsePosition(entry);
      const summaryParts = [
        intro ? `Company introduction: ${intro}` : "",
        descriptions && !isDriveLink(descriptions) ? `Job description: ${descriptions}` : "",
      ].filter(Boolean);
      listings.push({
        title: parsed.title,
        company,
        headcount: parsed.headcount,
        location: cellAt(row, columns.address),
        workType: conditions,
        summary: summaryParts.join("\n\n"),
        requirements: { skills: [], experience: [], education: [], languages: [] },
        sourceRow: rowIndex + 2,
        sourcePosition: entryIndex + 1,
        sourceKey: `${rowIndex + 2}:${entryIndex + 1}:${company.trim().toLocaleLowerCase()}:${parsed.title.trim().toLocaleLowerCase()}`,
        warnings: [
          ...sourceWarnings,
          ...(parsed.headcount === null
            ? ["Headcount not recognized; confirm it or leave it unspecified."]
            : []),
        ],
      });
    });
  });

  if (listings.length > MAX_LISTINGS) {
    return {
      listings: [],
      warnings: [],
      error: `This sheet creates more than ${MAX_LISTINGS} position listings. Split it into smaller imports.`,
      companyRows,
    };
  }
  if (!listings.length) {
    return {
      listings,
      warnings,
      error: "No position listings were found in the company rows.",
      companyRows,
    };
  }
  return { listings, warnings, error: "", companyRows };
}
