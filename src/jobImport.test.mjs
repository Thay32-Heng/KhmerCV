import assert from "node:assert/strict";
import test from "node:test";
import { parseEmployerSheet } from "./jobImport.ts";

test("one company response row becomes one listing per explicit position", () => {
  const result = parseEmployerSheet(
    [
      "Timestamp\tCompany Name\tCompany Introduction\tAddress\tPositions (Headcount)\tWorking Conditions\tJob Description",
      '2026-11-26\tLotus Logistics\tLocal distribution\tPhnom Penh\tWarehouse Worker x 8, Cleaner (2)\tMonday-Friday, 8 hours\t"https://drive.google.com/file/d/example"',
    ].join("\n"),
  );

  assert.equal(result.error, "");
  assert.equal(result.companyRows, 1);
  assert.deepEqual(
    result.listings.map(({ company, title, headcount }) => [company, title, headcount]),
    [
      ["Lotus Logistics", "Warehouse Worker", 8],
      ["Lotus Logistics", "Cleaner", 2],
    ],
  );
  assert.equal(result.listings[0].location, "Phnom Penh");
  assert.equal(result.listings[0].workType, "Monday-Friday, 8 hours");
  assert.doesNotMatch(result.listings[0].summary, /drive\.google\.com/);
  assert.match(result.listings[0].warnings.join(" "), /Drive links were not opened/);
});

test("CSV quotes preserve commas and embedded line breaks in company fields", () => {
  const result = parseEmployerSheet(
    [
      "Company Name,Company Introduction,Address,Positions (Headcount),Working Conditions,Job Description",
      '"Mekong, Co.","First line\nSecond line",Siem Reap,"Cook - 3; Server - 5",Weekends,',
    ].join("\n"),
  );

  assert.equal(result.listings.length, 2);
  assert.equal(result.listings[0].company, "Mekong, Co.");
  assert.equal(result.listings[0].summary, "Company introduction: First line\nSecond line");
  assert.deepEqual(
    result.listings.map(({ title, headcount }) => [title, headcount]),
    [
      ["Cook", 3],
      ["Server", 5],
    ],
  );
});

test("unknown headcount stays unknown rather than defaulting to one", () => {
  const result = parseEmployerSheet(
    "Company Name\tPositions (Headcount)\nSingle Role Co\tReceptionist",
  );
  assert.equal(result.listings[0].headcount, null);
  assert.match(result.listings[0].warnings.join(" "), /Headcount not recognized/);
});

test("maximum supported headcount is parsed and source keys survive repeated previews", () => {
  const sheet = "Company Name\tPositions (Headcount)\nLarge Employer\tWarehouse Worker - 100000";
  const first = parseEmployerSheet(sheet).listings[0];
  const second = parseEmployerSheet(sheet).listings[0];

  assert.equal(first.headcount, 100_000);
  assert.equal(first.title, "Warehouse Worker");
  assert.equal(first.sourceKey, second.sourceKey);
});

test("the importer refuses sheets without recognizable company and position headers", () => {
  const result = parseEmployerSheet("Name\tRole\nSome company\tCook");
  assert.match(result.error, /Company Name and Positions/);
  assert.equal(result.listings.length, 0);
});
