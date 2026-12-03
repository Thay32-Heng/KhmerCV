import assert from "node:assert/strict";
import test from "node:test";
import {
  allCandidatesFileName,
  allCompaniesFileName,
  candidateFileName,
  candidateSheetRows,
  companyFileName,
  companySheetRows,
  MAX_POSITIONS_PER_CANDIDATE,
  NO_POSITIONS_TEXT,
  safeFileLabel,
  sheetName,
} from "./companyExport.ts";

const people = [
  { name: "HUN SOK HENG", positions: ["Korean Language Teacher"] },
  { name: "UM MAKARA", positions: ["English Teacher", "Admin Assistant"] },
  { name: "PHEN NARA", positions: [] },
];

test("company sheet keeps the agreed three columns", () => {
  const rows = companySheetRows(people);
  assert.deepEqual(rows[0], ["Name", "Position", "Head-Count"]);
});

test("one row per person, positions joined in one cell", () => {
  const rows = companySheetRows(people);
  assert.deepEqual(rows[1], ["HUN SOK HENG", "Korean Language Teacher", 3]);
  assert.deepEqual(rows[2], ["UM MAKARA", "English Teacher / Admin Assistant", 3]);
});

test("a person with no suggestion still gets a row with an empty position", () => {
  const rows = companySheetRows(people);
  assert.deepEqual(rows[3], ["PHEN NARA", "", 3]);
});

test("head-count is the number of people and is repeated on every row", () => {
  const rows = companySheetRows(people);
  const body = rows.slice(1, -1);
  assert.equal(body.length, 3);
  for (const row of body) assert.equal(row[2], 3);
  assert.deepEqual(rows.at(-1), ["Total", "", 3]);
});

test("an empty company still produces a readable sheet", () => {
  const rows = companySheetRows([]);
  assert.deepEqual(rows, [
    ["Name", "Position", "Head-Count"],
    ["Total", "", 0],
  ]);
});

test("worker sheet keeps the agreed two columns", () => {
  const rows = candidateSheetRows([{ company: "ACME", position: "Driver", score: 90 }]);
  assert.deepEqual(rows[0], ["Company_Name", "Position"]);
  assert.deepEqual(rows[1], ["ACME", "Driver"]);
});

test("worker sheet keeps the ten best positions, highest score first", () => {
  const positions = Array.from({ length: 12 }, (_, index) => ({
    company: `Company ${index}`,
    position: `Position ${index}`,
    score: index * 10,
  }));
  const rows = candidateSheetRows(positions);
  assert.equal(rows.length, 1 + MAX_POSITIONS_PER_CANDIDATE);
  assert.deepEqual(rows[1], ["Company 11", "Position 11"]);
  assert.deepEqual(rows[10], ["Company 2", "Position 2"]);
});

test("equal scores keep a stable company-then-position order", () => {
  const rows = candidateSheetRows([
    { company: "Beta", position: "B", score: 50 },
    { company: "Alpha", position: "A", score: 50 },
  ]);
  assert.deepEqual(rows.slice(1), [
    ["Alpha", "A"],
    ["Beta", "B"],
  ]);
});

test("a candidate with no suggestion gets one explanatory row", () => {
  const rows = candidateSheetRows([]);
  assert.deepEqual(rows, [
    ["Company_Name", "Position"],
    [NO_POSITIONS_TEXT, ""],
  ]);
});

test("rows never contain undefined or NaN", () => {
  const rows = [
    ...companySheetRows([{ name: undefined, positions: [undefined, "Driver"] }]),
    ...candidateSheetRows([{ company: undefined, position: "Driver", score: Number.NaN }]),
  ];
  for (const row of rows) {
    for (const cell of row) {
      assert.notEqual(cell, undefined);
      assert.ok(typeof cell === "string" || Number.isFinite(cell));
    }
  }
});

test("sheet names drop the characters Excel refuses", () => {
  assert.equal(sheetName("A/B: Co? *Ltd* [KH]"), "A B Co Ltd KH");
});

test("sheet names stop at 31 characters", () => {
  const name = sheetName("MEGUMI VOCATIONAL EDUCATION SCHOOL (PHNOM PENH)");
  assert.equal(name.length, 31);
  assert.equal(name, "MEGUMI VOCATIONAL EDUCATION SCH");
});

test("duplicate sheet names are numbered, case-insensitively", () => {
  const used = new Set();
  assert.equal(sheetName("ACME", used), "ACME");
  assert.equal(sheetName("acme", used), "acme (2)");
  assert.equal(sheetName("ACME", used), "ACME (3)");
});

test("a blank company name still yields a valid sheet name", () => {
  assert.equal(sheetName("   "), "Sheet");
});

test("quotes around a name are stripped, because Excel refuses them", () => {
  assert.equal(sheetName("'ACME'"), "ACME");
});

test("the reserved name History is never used as a tab", () => {
  const used = new Set();
  assert.equal(sheetName("History", used), "History (2)");
  assert.equal(sheetName("history", used), "history (3)");
});

test("file names follow the Company_/Candidate_ pattern", () => {
  assert.equal(
    companyFileName("MEGUMI VOCATIONAL EDUCATION SCHOOL", 18),
    "Company_MEGUMI VOCATIONAL EDUCATION SCHOOL(18).xlsx",
  );
  assert.equal(allCompaniesFileName(18), "Company_All(18).xlsx");
  assert.equal(candidateFileName("HUN SOK HENG", 3), "Candidate_HUN SOK HENG(3).xlsx");
  assert.equal(allCandidatesFileName(207), "Candidate_All(207).xlsx");
});

test("file names cannot contain path or wildcard characters", () => {
  assert.equal(safeFileLabel('A/B:C*D?E"F<G>H|I'), "A-B-C-D-E-F-G-H-I");
  assert.equal(safeFileLabel("  ..  "), "Untitled");
});
