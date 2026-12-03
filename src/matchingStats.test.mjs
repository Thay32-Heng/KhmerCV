import assert from "node:assert/strict";
import test from "node:test";
import {
  countCandidateSuggestions,
  getCompanyMatchSummaries,
  getCvMatchingStatus,
  getMatchingOverview,
  getSuggestionBlocker,
  MAX_SUGGESTIONS_PER_CANDIDATE,
} from "./matchingStats.ts";

const cv = (overrides = {}) => ({
  id: "cv-1",
  nameEn: "Candidate One",
  nameKm: "",
  status: "Completed",
  isDemo: false,
  archivedAt: undefined,
  suggestedJobIds: [],
  ...overrides,
});

test("a CV can hold at most ten positions", () => {
  const ten = Array.from({ length: 10 }, (_, index) => `job-${index + 1}`);
  assert.equal(MAX_SUGGESTIONS_PER_CANDIDATE, 10);
  assert.equal(countCandidateSuggestions(cv({ suggestedJobIds: ten })), 10);
  // No suggestions at all is a legal state.
  assert.equal(countCandidateSuggestions(cv()), 0);
});

test("the tenth position blocks an eleventh until one is removed", () => {
  const ten = Array.from({ length: 10 }, (_, index) => `job-${index + 1}`);
  const full = cv({ id: "full", suggestedJobIds: ten });

  assert.deepEqual(getSuggestionBlocker(full, "job-11"), {
    kind: "candidateCap",
    message: "This CV already has 10 suggested positions",
  });
  assert.equal(
    getSuggestionBlocker(full, "job-1"),
    null,
    "an existing suggestion can always be removed",
  );
  assert.equal(getSuggestionBlocker(cv({ suggestedJobIds: ten.slice(0, 9) }), "job-11"), null);
});

test("an ineligible CV reports its status, never the cap note", () => {
  const draft = cv({ id: "draft", status: "Draft" });
  const demo = cv({ id: "demo", isDemo: true });
  const archived = cv({ id: "archived", archivedAt: "2026-01-01" });
  for (const ineligible of [draft, demo, archived]) {
    assert.equal(getSuggestionBlocker(ineligible, "job-2")?.kind, "status");
  }
  // A Draft CV that is also full is still a status block, not a cap note.
  const fullDraft = cv({
    status: "Draft",
    suggestedJobIds: ["a", "b", "c", "d", "e", "f", "g", "h", "i", "j"],
  });
  assert.equal(getSuggestionBlocker(fullDraft, "job-2")?.kind, "status");
  assert.equal(getSuggestionBlocker(cv(), "job-2"), null);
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

test("company summaries count each CV once across that company's jobs", () => {
  const listings = [
    { id: "job-1", company: "Acme Ltd" },
    { id: "job-2", company: "acme  ltd" },
    { id: "job-3", company: "Other Co" },
  ];
  const [acme, other] = getCompanyMatchSummaries(
    [
      cv({ id: "cv-1", suggestedJobIds: ["job-1", "job-2"] }),
      cv({ id: "cv-2", suggestedJobIds: ["job-2"] }),
      cv({ id: "cv-3", suggestedJobIds: ["job-3"] }),
    ],
    listings,
  );

  assert.equal(acme.company, "Acme Ltd");
  assert.equal(acme.count, 2);
  assert.deepEqual(
    acme.matches.map((match) => match.candidate.id),
    ["cv-1", "cv-2"],
  );
  assert.equal(acme.matches[0].jobs.length, 2);
  assert.equal(other.company, "Other Co");
  assert.equal(other.count, 1);
});

test("company summaries ignore ineligible CVs and stale suggestions", () => {
  const summaries = getCompanyMatchSummaries(
    [
      cv({ id: "cv-1", suggestedJobIds: ["deleted-job"] }),
      cv({ id: "cv-2", status: "Draft", suggestedJobIds: ["job-1"] }),
      cv({ id: "cv-3", isDemo: true, suggestedJobIds: ["job-1"] }),
      cv({ id: "cv-4", archivedAt: "2026-01-01", suggestedJobIds: ["job-1"] }),
      cv({ id: "cv-5", suggestedJobIds: ["job-1"] }),
    ],
    [{ id: "job-1", company: "Acme Ltd" }],
  );

  assert.equal(summaries[0].count, 1);
  assert.equal(summaries[0].matches[0].candidate.id, "cv-5");
});
