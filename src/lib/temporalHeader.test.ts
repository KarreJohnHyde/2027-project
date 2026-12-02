import assert from "node:assert/strict";
import test from "node:test";
import { parseComparisonStatistics } from "./temporalHeader.ts";

test("parseComparisonStatistics extracts valid statistics and safely ignores malformed headers", () => {
  assert.deepEqual(
    parseComparisonStatistics(JSON.stringify({ statistics: { valid_pixels: 42, total_pixels: 64 } })),
    { valid_pixels: 42, total_pixels: 64 },
  );
  assert.equal(parseComparisonStatistics(null), null);
  assert.equal(parseComparisonStatistics(""), null);
  assert.equal(parseComparisonStatistics("{not-json"), null);
  assert.equal(parseComparisonStatistics(JSON.stringify({ ok: true })), null);
  assert.equal(parseComparisonStatistics(JSON.stringify({ statistics: [1, 2, 3] })), null);
  assert.equal(parseComparisonStatistics(JSON.stringify({ statistics: "invalid" })), null);
});
