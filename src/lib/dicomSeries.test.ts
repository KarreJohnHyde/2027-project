import assert from "node:assert/strict";
import test from "node:test";
import { matchesSeriesSource } from "./dicomSeries.ts";

test("restored DICOM overlays require the bound hash for each slice", () => {
  const [a, b, c] = ["a", "b", "c"].map(s => s.repeat(64));
  const uploads = [{ id: 8, file_hash: b }, { id: 12, file_hash: c }, { id: 3, file_hash: a }];
  const ids = [12, 3, 8];
  const current = { ordered_upload_ids: ids, file_sha256: [c, a, b], file_sha256_order: "NATIVE_SLICE_ORDER", cardiac_phase: 2 };
  assert.ok(matchesSeriesSource(current, ids, uploads, 2));
  assert.equal(matchesSeriesSource(current, ids, uploads, 1), false);
  assert.equal(matchesSeriesSource({ ...current, file_sha256: [a, b, c] }, ids, uploads, 2), false);
  assert.equal(matchesSeriesSource({ ...current, file_sha256_order: "unknown" }, ids, uploads, 2), false);
  const legacy = { ordered_upload_ids: ids, file_sha256: [a, b, c], cardiac_phase: 2 };
  assert.ok(matchesSeriesSource(legacy, ids, uploads, 2));
  assert.equal(matchesSeriesSource({ ...legacy, file_sha256: [b, a, c] }, ids, uploads, 2), false);
  assert.equal(matchesSeriesSource(current, ids, uploads.slice(1), 2), false);
});
