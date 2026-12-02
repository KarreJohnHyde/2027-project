import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { compareVerseLabels, verseModelId } from "./verseLabels.ts";

test("VerSe preserves transitional levels and unannotated codes against the registered CT classes", () => {
  const registry = JSON.parse(readFileSync(new URL("../../model_registry/models.json", import.meta.url), "utf8"));
  const report = compareVerseLabels(registry.models);
  assert.equal(report.annotated, 26);
  assert.equal(report.matching, 24);
  assert.equal(new Set(report.rows.map(row => row.sourceId)).size, 28);
  assert.deepEqual(report.rows.filter(row => row.state === "NO_MATCHING_OUTPUT").map(row => row.anatomy), ["L6", "T13"]);
  assert.deepEqual(report.rows.filter(row => row.state === "SOURCE_UNANNOTATED").map(row => row.anatomy), ["Sacrum", "Coccyx"]);
  assert.equal(report.rows.find(row => row.sourceId === 8)?.output, "vertebrae_T1");
  assert.equal(report.rows.find(row => row.sourceId === 20)?.output, "vertebrae_L1");
});

test("registry absence or an incompatible task cannot establish any matches", () => {
  const wrongTask = { model_id: verseModelId, task: "classification", supported_classes: ["vertebrae_C1"] };
  for (const models of [[], [wrongTask]]) {
    const report = compareVerseLabels(models);
    assert.equal(report.matching, null);
    assert.equal(report.rows.filter(row => row.state === "MODEL_UNAVAILABLE").length, 26);
    assert.equal(report.rows.every(row => row.output === null), true);
  }
});
