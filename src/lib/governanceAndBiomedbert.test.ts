import assert from "node:assert/strict";
import test from "node:test";
import {
  canRunBiomedBertProbe,
  formatBiomedBertHeldOut,
  formatGovernanceChampion,
} from "./governanceAndBiomedbert.ts";

test("formatGovernanceChampion extracts candidate_id safely", () => {
  assert.equal(formatGovernanceChampion(null), "None");
  assert.equal(formatGovernanceChampion(undefined), "None");
  assert.equal(formatGovernanceChampion(""), "None");
  assert.equal(formatGovernanceChampion("cand-string-1"), "cand-string-1");
  assert.equal(
    formatGovernanceChampion({ candidate_id: "cand-1", checkpoint_sha256: "abc" }),
    "cand-1",
  );
  assert.equal(formatGovernanceChampion({ candidate_id: null }), "None");
});

test("canRunBiomedBertProbe enforces switch, verification, and researcher/admin role", () => {
  assert.equal(canRunBiomedBertProbe(false, { role: "researcher", verification_status: "VERIFIED" }), false);
  assert.equal(canRunBiomedBertProbe(true, null), false);
  assert.equal(canRunBiomedBertProbe(true, { role: "researcher", verification_status: "UNVERIFIED" }), false);
  assert.equal(canRunBiomedBertProbe(true, { role: "clinician", verification_status: "VERIFIED" }), false);
  assert.equal(canRunBiomedBertProbe(true, { role: "public", verification_status: "VERIFIED" }), false);
  assert.equal(canRunBiomedBertProbe(true, { role: "researcher", verification_status: "VERIFIED" }), true);
  assert.equal(canRunBiomedBertProbe(true, { role: "admin", verification_status: "VERIFIED" }), true);
});

test("formatBiomedBertHeldOut formats span F1+CI, scope token_f1+pcs, and unevaluated statuses", () => {
  assert.equal(
    formatBiomedBertHeldOut({
      status: "EVALUATED_ONCE",
      documents: 100,
      micro: { precision: 0.78, recall: 0.77, f1: 0.777 },
      micro_f1_ci95: [0.742, 0.811],
    }),
    "Micro F1 0.777 [0.742, 0.811] · 100 docs",
  );
  assert.equal(
    formatBiomedBertHeldOut({
      status: "EVALUATED_ONCE",
      documents: 500,
      micro: { f1: 0.854 },
      micro_f1_ci95: { low: 0.821, high: 0.884 },
    }),
    "Micro F1 0.854 [0.821, 0.884] · 500 docs",
  );
  assert.equal(
    formatBiomedBertHeldOut({
      status: "EVALUATED_ONCE",
      documents: 120,
      token_f1: 0.922,
      pcs: 0.482,
    }),
    "Token F1 0.922 · PCS 0.482 · 120 docs",
  );
  assert.equal(formatBiomedBertHeldOut({ status: "NOT_EVALUATED" }), "Not evaluated");
  assert.equal(formatBiomedBertHeldOut(null), "Not recorded");
});
