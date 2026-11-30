import assert from "node:assert/strict";
import test from "node:test";
import { getCvMatchingStatus, getMatchingOverview } from "./matchingStats.ts";

const cv = (overrides = {}) => ({
  status: "Completed",
  isDemo: false,
  archivedAt: undefined,
  suggestedJobIds: [],
  ...overrides,
});

test("counts completed CVs with a live marked job as matched", () => {
  assert.deepEqual(
    getMatchingOverview(
      [cv({ suggestedJobIds: ["job-1"] }), cv(), cv({ suggestedJobIds: ["job-2"] })],
      [{ id: "job-1" }, { id: "job-2" }],
    ),
    { completed: 3, matched: 2, notMatched: 1 },
  );
});

test("ignores drafts, demo and archived CVs", () => {
  assert.deepEqual(
    getMatchingOverview(
      [
        cv({ status: "Draft", suggestedJobIds: ["job-1"] }),
        cv({ isDemo: true, suggestedJobIds: ["job-1"] }),
        cv({ archivedAt: "2026-01-01", suggestedJobIds: ["job-1"] }),
        cv(),
      ],
      [{ id: "job-1" }],
    ),
    { completed: 1, matched: 0, notMatched: 1 },
  );
});

test("stale suggestions to deleted listings do not count as matched", () => {
  assert.deepEqual(
    getMatchingOverview(
      [cv({ suggestedJobIds: ["deleted-job", "job-1"] }), cv({ suggestedJobIds: ["deleted-job"] })],
      [{ id: "job-1" }],
    ),
    { completed: 2, matched: 1, notMatched: 1 },
  );
});

test("a single CV reports matched, not matched, or not eligible", () => {
  const liveJobIds = new Set(["job-1"]);
  assert.equal(getCvMatchingStatus(cv({ suggestedJobIds: ["job-1"] }), liveJobIds), "matched");
  assert.equal(getCvMatchingStatus(cv(), liveJobIds), "notMatched");
  assert.equal(
    getCvMatchingStatus(cv({ status: "Draft", suggestedJobIds: ["job-1"] }), liveJobIds),
    "notEligible",
  );
  assert.equal(
    getCvMatchingStatus(cv({ isDemo: true, suggestedJobIds: ["job-1"] }), liveJobIds),
    "notEligible",
  );
  assert.equal(getCvMatchingStatus(cv({ archivedAt: "2026-01-01" }), liveJobIds), "notEligible");
});
