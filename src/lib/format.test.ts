import { test } from "node:test";
import assert from "node:assert/strict";
import { formatNumber, formatUnitScale, humanize } from "./format.ts";

test("unit-scale quantities hide cancellation residue but never a real small value", () => {
  assert.equal(formatUnitScale(0), "0.0000");
  assert.equal(formatUnitScale(-0), "0.0000"); // no negative zero
  assert.equal(formatUnitScale(-1.1102230246251565e-16), "0.0000"); // the observed risk-difference artifact
  assert.equal(formatUnitScale(0.1 + 0.2 - 0.3), "0.0000"); // floating-point cancellation
  assert.equal(formatUnitScale(0.00003), "< 0.0001"); // a real small positive
  assert.equal(formatUnitScale(-0.00004), "> -0.0001"); // a real small negative
  assert.equal(formatUnitScale(0.25), "0.2500");
  assert.equal(formatUnitScale(-0.5), "-0.5000");
  assert.equal(formatUnitScale(0.004, 2), "< 0.01");
  assert.equal(formatUnitScale(null), "—");
  assert.equal(formatUnitScale(Number.NaN), "—");
});

test("general numbers keep showing genuinely tiny values", () => {
  assert.equal(formatNumber(1e-16), "1.00e-16"); // e.g. a p-value: never rounded away
});

test("status codes read as sentences", () => {
  assert.equal(humanize("MODEL_NOT_VALIDATED"), "Model not validated");
  assert.equal(humanize(null), "—");
  assert.equal(humanize("  READY-UNVALIDATED "), "Ready unvalidated");
});

test("acronyms and fixed spellings keep their form", () => {
  assert.equal(humanize("ECG"), "ECG");
  assert.equal(humanize("HEAD_CT_SERIES"), "Head CT series");
  assert.equal(humanize("CHEST_XRAY"), "Chest X-ray");
  assert.equal(humanize("NIFTI_VOLUME"), "NIfTI volume");
  assert.equal(humanize("OCR_NO_TEXT"), "OCR no text");
  assert.equal(humanize("L1_GENERIC"), "L1 generic");
});

test("ordinary words are not mistaken for acronyms", () => {
  assert.equal(humanize("PENDING_HUMAN_REVIEW"), "Pending human review");
  assert.equal(humanize("IDENTIFIED"), "Identified");
});
