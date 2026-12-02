import assert from "node:assert/strict";
import test from "node:test";
import {
  countCandidateSuggestions,
  countJobSuggestions,
  getCompanyMatchSummaries,
  getCvMatchingStatus,
  getMatchingOverview,
  getSuggestionBlocker,
  MAX_SUGGESTIONS_PER_CANDIDATE,
  MAX_SUGGESTIONS_PER_JOB,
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

test("suggestion limits count only active, completed, real CVs", () => {
  const candidates = [
    cv({ id: "1", suggestedJobIds: ["job-1"] }),
    cv({ id: "2", suggestedJobIds: ["job-1"] }),
    cv({ id: "draft", status: "Draft", suggestedJobIds: ["job-1"] }),
    cv({ id: "demo", isDemo: true, suggestedJobIds: ["job-1"] }),
    cv({ id: "archived", archivedAt: "2026-01-01", suggestedJobIds: ["job-1"] }),
  ];

  assert.equal(MAX_SUGGESTIONS_PER_JOB, 5);
  assert.equal(countJobSuggestions(candidates, "job-1"), 2);
  assert.equal(countJobSuggestions(candidates, "job-2"), 0);
});

test("a CV can hold at most five positions, and dead listings do not count", () => {
  const five = ["job-1", "job-2", "job-3", "job-4", "job-5"];
  assert.equal(MAX_SUGGESTIONS_PER_CANDIDATE, 5);
  assert.equal(countCandidateSuggestions(cv({ suggestedJobIds: five })), 5);

  // A suggestion pointing at a listing that no longer exists frees a slot.
  const live = new Set(["job-1", "job-2", "job-3", "job-4", "job-9"]);
  assert.equal(countCandidateSuggestions(cv({ suggestedJobIds: five }), live), 4);

  // No suggestions at all is a legal state.
  assert.equal(countCandidateSuggestions(cv()), 0);
});

test("the fifth position blocks a sixth until one is removed", () => {
  const five = ["job-1", "job-2", "job-3", "job-4", "job-5"];
  const full = cv({ id: "full", suggestedJobIds: five });
  const pool = [full];

  assert.equal(
    getSuggestionBlocker(full, "job-6", pool),
    null === null ? "This CV already has 5 suggested positions" : null,
  );
  assert.equal(
    getSuggestionBlocker(full, "job-1", pool),
    null,
    "an existing suggestion can always be removed",
  );

  const four = cv({ id: "four", suggestedJobIds: five.slice(0, 4) });
  assert.equal(getSuggestionBlocker(four, "job-6", [four]), null);

  // A stale id frees the slot again.
  assert.equal(
    getSuggestionBlocker(full, "job-6", pool, new Set(["job-1", "job-2", "job-3", "job-4"])),
    null,
  );
});

test("the job cap and the CV cap are reported separately", () => {
  const jobFull = ["a", "b", "c", "d", "e"].map((id) => cv({ id, suggestedJobIds: ["job-1"] }));
  const fresh = cv({ id: "fresh" });
  assert.equal(
    getSuggestionBlocker(fresh, "job-1", [...jobFull, fresh]),
    "This job already has 5 suggested CVs",
  );

  const draft = cv({ id: "draft", status: "Draft" });
  assert.equal(
    getSuggestionBlocker(draft, "job-2", [draft]),
    "Only active, completed, real CVs can be suggested",
  );

  assert.equal(getSuggestionBlocker(fresh, "job-2", [fresh]), null);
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
