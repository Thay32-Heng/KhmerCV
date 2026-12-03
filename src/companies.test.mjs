import assert from "node:assert/strict";
import test from "node:test";
import {
  companyKey,
  companyKeys,
  companyMatchesStatus,
  companyStatusCounts,
  groupByCompany,
  jobStatus,
} from "./companies.ts";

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

test("publish state wins in this order: archived, draft, live", () => {
  assert.equal(jobStatus({ status: "live", publishedAt: "2026-01-01", archivedAt: null }), "live");
  assert.equal(jobStatus({ status: "draft", publishedAt: null, archivedAt: null }), "draft");
  assert.equal(
    jobStatus({ status: "live", publishedAt: "2026-01-01", archivedAt: "2026-02-01" }),
    "archived",
  );
  // Older API rows carry no status; the timestamps still decide.
  assert.equal(jobStatus({ publishedAt: "2026-01-01" }), "live");
  assert.equal(jobStatus({ publishedAt: null }), "draft");
  // Neither field: a local or bundled row that was always visible.
  assert.equal(jobStatus({}), "live");
});

test("company counts split live, draft and archived listings", () => {
  const counts = companyStatusCounts([
    { status: "live", publishedAt: "2026-01-01", archivedAt: null },
    { status: "live", publishedAt: "2026-01-01", archivedAt: null },
    { status: "draft", publishedAt: null, archivedAt: null },
    { status: "archived", publishedAt: "2026-01-01", archivedAt: "2026-02-01" },
  ]);
  assert.deepEqual(counts, { total: 4, live: 2, draft: 1, archived: 1 });
});

test("a status tab matches a company with at least one listing in it", () => {
  const mixed = { live: 1, draft: 2, archived: 1 };
  assert.equal(companyMatchesStatus(mixed, "all"), true);
  assert.equal(companyMatchesStatus(mixed, "live"), true);
  assert.equal(companyMatchesStatus(mixed, "draft"), true);
  assert.equal(companyMatchesStatus(mixed, "archived"), true);
  assert.equal(companyMatchesStatus({ live: 0, draft: 1, archived: 0 }, "live"), false);
  assert.equal(
    companyMatchesStatus({ live: 0, draft: 0, archived: 0, archivedAt: "2026-02-01" }, "archived"),
    true,
  );
});
