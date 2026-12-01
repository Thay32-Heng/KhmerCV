import assert from "node:assert/strict";
import test from "node:test";
import {
  ALL_OWNERS,
  UNASSIGNED_OWNER,
  collectOwnerEmails,
  matchesCandidateQuery,
  matchesOwnerScope,
} from "./candidateSearch.ts";

const cv = (overrides = {}) => ({
  nameEn: "Sokha Chan",
  nameKm: "សុខា ចាន់",
  positionEn: "Cashier",
  positionKm: "",
  addressEn: "Phnom Penh",
  addressKm: "",
  ownerEmail: "owner@example.org",
  ...overrides,
});

test("search matches the candidate name, position, address, or owner email", () => {
  assert.equal(matchesCandidateQuery(cv(), "sokha"), true);
  assert.equal(matchesCandidateQuery(cv(), "cashier"), true);
  assert.equal(matchesCandidateQuery(cv(), "phnom"), true);
  assert.equal(matchesCandidateQuery(cv(), "owner@example"), true);
  assert.equal(matchesCandidateQuery(cv(), "OWNER@EXAMPLE.ORG"), true);
  assert.equal(matchesCandidateQuery(cv(), "nobody"), false);
});

test("an empty query keeps every CV", () => {
  assert.equal(matchesCandidateQuery(cv(), ""), true);
  assert.equal(matchesCandidateQuery(cv(), "   "), true);
});

test("a CV without an owner is still searchable by name", () => {
  assert.equal(matchesCandidateQuery(cv({ ownerEmail: null }), "sokha"), true);
  assert.equal(matchesCandidateQuery(cv({ ownerEmail: null }), "example.org"), false);
});

test("owner scope keeps only the chosen owner's CVs", () => {
  assert.equal(matchesOwnerScope(cv(), ALL_OWNERS), true);
  assert.equal(matchesOwnerScope(cv(), "owner@example.org"), true);
  assert.equal(matchesOwnerScope(cv(), "OWNER@example.org"), true);
  assert.equal(matchesOwnerScope(cv(), "other@example.org"), false);
  assert.equal(matchesOwnerScope(cv(), UNASSIGNED_OWNER), false);
  assert.equal(matchesOwnerScope(cv({ ownerEmail: null }), UNASSIGNED_OWNER), true);
  assert.equal(matchesOwnerScope(cv({ ownerEmail: null }), ALL_OWNERS), true);
});

test("owner emails are listed once, sorted, with a CV count each", () => {
  assert.deepEqual(
    collectOwnerEmails([
      cv({ ownerEmail: "b@example.org" }),
      cv({ ownerEmail: "a@example.org" }),
      cv({ ownerEmail: "B@Example.org" }),
      cv({ ownerEmail: "" }),
      cv({ ownerEmail: null }),
    ]),
    [
      { email: "a@example.org", count: 1 },
      { email: "b@example.org", count: 2 },
    ],
  );
});
