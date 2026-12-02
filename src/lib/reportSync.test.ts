import assert from "node:assert/strict";
import test from "node:test";
import { hasEvidenceVersionChanged, REPORTS_POLL_INTERVAL_MS } from "./reportSync.ts";

test("REPORTS_POLL_INTERVAL_MS is 10 seconds", () => {
  assert.equal(REPORTS_POLL_INTERVAL_MS, 10_000);
});

test("hasEvidenceVersionChanged returns false when versions match or either is missing", () => {
  assert.equal(hasEvidenceVersionChanged("abc123", "abc123"), false);
  assert.equal(hasEvidenceVersionChanged("", "abc123"), false);
  assert.equal(hasEvidenceVersionChanged("abc123", ""), false);
  assert.equal(hasEvidenceVersionChanged(null, "abc123"), false);
  assert.equal(hasEvidenceVersionChanged("abc123", undefined), false);
});

test("hasEvidenceVersionChanged returns true when non-empty versions differ", () => {
  assert.equal(hasEvidenceVersionChanged("abc123", "def456"), true);
});
