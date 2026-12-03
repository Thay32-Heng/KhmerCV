import assert from "node:assert/strict";
import test from "node:test";
import { getCompletionIssues } from "./validation.ts";

/**
 * The browser copy of the completion contract. It must agree with
 * backend/app/validation.py: the button state and the server's answer have to be
 * the same rule, and two hand-mirrored copies drift silently.
 */

const candidate = (overrides = {}) => ({
  nameKm: "",
  nameEn: "",
  positionKm: "",
  positionEn: "",
  phone: "",
  email: "",
  addressKm: "",
  addressEn: "",
  profileKm: "",
  profileEn: "",
  experiences: [],
  translations: {},
  reviewApprovals: {},
  ...overrides,
});

const messages = (value) => getCompletionIssues(value).map((issue) => issue.message);

test("a name in either language satisfies the name rule", () => {
  const englishOnly = messages(candidate({ nameEn: "Sok Dara", phone: "012 345 678" }));
  assert.ok(!englishOnly.includes("Name is required in Khmer or English."));

  const khmerOnly = messages(candidate({ nameKm: "សុខ ដារា", phone: "012 345 678" }));
  assert.ok(!khmerOnly.includes("Name is required in Khmer or English."));

  const none = messages(candidate({ phone: "012 345 678" }));
  assert.ok(none.includes("Name is required in Khmer or English."));
});

test("a phone or an email is required", () => {
  assert.ok(
    messages(candidate({ nameEn: "Sok Dara" })).includes("Add a phone number or email address."),
  );
  assert.deepEqual(
    messages(
      candidate({
        nameEn: "Sok Dara",
        email: "sok@example.com",
        reviewApprovals: { "contact-name": true },
      }),
    ),
    [],
  );
});

test("English-only text still needs an approval", () => {
  const issues = messages(candidate({ nameEn: "Sok Dara", phone: "012 345 678" }));
  assert.ok(issues.includes("English result needs volunteer review."), issues);
  assert.ok(!issues.includes("English result is missing."), issues);

  const approved = messages(
    candidate({
      nameEn: "Sok Dara",
      phone: "012 345 678",
      reviewApprovals: { "contact-name": true },
    }),
  );
  assert.deepEqual(approved, []);
});

test("Khmer text without English cannot complete", () => {
  const issues = messages(
    candidate({
      nameEn: "Sok Dara",
      phone: "012 345 678",
      reviewApprovals: { "contact-name": true },
      experiences: [
        {
          id: "e1",
          titleKm: "កម្មករកសិដ្ឋាន",
          descriptionKm: "ធ្វើការនៅកសិដ្ឋានស្រូវ",
          descriptionEn: "",
          approved: false,
        },
      ],
    }),
  );
  assert.ok(issues.includes("English result is missing."), issues);
});

test("an English-only experience prints once it is approved", () => {
  const issues = messages(
    candidate({
      nameEn: "Sok Dara",
      phone: "012 345 678",
      reviewApprovals: { "contact-name": true },
      experiences: [
        {
          id: "e1",
          titleEn: "Farm Worker",
          descriptionKm: "",
          descriptionEn: "Worked on a rice farm.",
          approved: true,
        },
      ],
    }),
  );
  assert.deepEqual(issues, []);
});

test("an English-only experience without approval is refused", () => {
  const issues = messages(
    candidate({
      nameEn: "Sok Dara",
      phone: "012 345 678",
      reviewApprovals: { "contact-name": true },
      experiences: [
        {
          id: "e1",
          titleEn: "Farm Worker",
          descriptionKm: "",
          descriptionEn: "Worked on a rice farm.",
          approved: false,
        },
      ],
    }),
  );
  assert.ok(issues.includes("English result needs volunteer review."), issues);
});

test("an untouched field asks for nothing", () => {
  const issues = messages(
    candidate({
      nameEn: "Sok Dara",
      phone: "012 345 678",
      reviewApprovals: { "contact-name": true },
      addressKm: "",
      addressEn: "",
      profileKm: "",
      profileEn: "",
    }),
  );
  assert.deepEqual(issues, []);
});
