import assert from "node:assert/strict";
import test from "node:test";
import { companyKey, companyKeys, groupByCompany } from "./companies.ts";

const job = (company, id = company) => ({ id, company });

test("legal suffixes, punctuation and case do not create a second company", () => {
  const pairs = [
    ["CAM Upper Promotion Co., Ltd", "CAM Upper Promotion Co., Ltd."],
    ["Gubic and Partners", "Gubic and Partners Co., Ltd"],
    ["Mekong Serenity Co., Ltd", "Mekong Serenity Co., Ltd."],
    ["Time Square", "Time square"],
    ["ZINUS (CAMBODIA) CO., LTD", "ZINUS Cambodia"],
    ["VW&C Co., LTD (VERYWORDS)", "VERYWORDS"],
  ];
  for (const [a, b] of pairs) {
    const groups = groupByCompany([job(a, "a"), job(b, "b")]);
    assert.equal(groups.length, 1, `${a} and ${b} must be one company`);
    assert.equal(groups[0].jobs.length, 2);
  }
});

test("different employers stay apart", () => {
  const groups = groupByCompany([
    job("AEON (Cambodia)Co.,Ltd.", "aeon"),
    job("ZINUS Cambodia", "zinus"),
    job("JHC SERVICE (CAMBODIA) CO., LTD", "jhc"),
    job("GGear Group Co., Ltd", "ggear"),
  ]);
  assert.equal(groups.length, 4);
});

test("a shared parenthetical location is not treated as a company alias", () => {
  const groups = groupByCompany([
    job("Acme Services (Phnom Penh)", "acme"),
    job("Beta Logistics (Phnom Penh)", "beta"),
  ]);
  assert.equal(groups.length, 2);
});

test("a bracketed trading name matches the standalone spelling", () => {
  assert.ok(companyKeys("VW&C Co., LTD (VERYWORDS)").includes("verywords"));
  assert.equal(companyKey("VERYWORDS"), "verywords");
});

test("generic bracket labels do not merge different employers", () => {
  const groups = groupByCompany([
    job("Tonle Digital Support Co. (Fictional)", "tonle"),
    job("Mekong Office Works (Fictional)", "mekong"),
    job("Lotus Language Services (Fictional)", "lotus"),
    job("Angkor Community Logistics (Fictional)", "angkor"),
  ]);
  assert.equal(groups.length, 4);
  assert.deepEqual(groups.map((group) => group.jobs[0].id).sort(), [
    "angkor",
    "lotus",
    "mekong",
    "tonle",
  ]);
});

test("Khmer company names keep a stable key", () => {
  const khmer = "មីណាមី (ខេមបូឌា) អុិនធើណេសិនណល សឺវីស ឯ.ក";
  assert.ok(companyKey(khmer).length > 0, "a Khmer name must not collapse to an empty key");
  assert.equal(groupByCompany([job(khmer, "1"), job(khmer, "2")]).length, 1);
});

test("grouping keeps every listing and picks the fullest name", () => {
  const groups = groupByCompany([
    job("Gubic and Partners", "1"),
    job("Gubic and Partners Co., Ltd", "2"),
    job("Gubic and Partners Co., Ltd", "3"),
  ]);
  assert.equal(groups.length, 1);
  assert.equal(groups[0].jobs.length, 3);
  assert.equal(groups[0].name, "Gubic and Partners Co., Ltd");
});
