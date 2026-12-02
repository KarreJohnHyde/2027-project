import assert from "node:assert/strict";
import test from "node:test";
import { normalizeTrainedReport, segmentationForegroundLabel, splitCountTotal } from "./trainedReport.ts";

test("single-class saved segmentation reports use their declared anatomy without changing measurements", () => {
  const source = { classes: ["fetal_head"], foreground_label: "vessel", test: { mean_foreground_dice_per_image: .97, vessel_dice: .97 } };
  const normalized = normalizeTrainedReport(source);
  assert.equal(normalized.kind, "segmentation");
  assert.equal(normalized.report.foreground_label, "fetal_head");
  assert.equal(normalized.report.test, source.test);
  assert.equal(source.foreground_label, "vessel");
  assert.equal(segmentationForegroundLabel(["polyp"], "vessel"), "polyp");
});

test("multiple classes retain a declared union label; absent labels use foreground", () => {
  assert.equal(segmentationForegroundLabel(["left", "right"], "vessel"), "vessel");
  assert.equal(segmentationForegroundLabel(["left", "right"]), "foreground");
  assert.equal(segmentationForegroundLabel(undefined), "foreground");
  assert.equal(segmentationForegroundLabel([""] , "  "), "foreground");
  assert.equal(normalizeTrainedReport({ classes: ["polyp"], test: { mean_foreground_dice_per_image: 0 } }).report.foreground_label, "polyp");
});

test("tabular binary, ECG beat, and video regression saved reports resolve to their task kinds without mutating metrics", () => {
  const tabular = { task_type: "tabular_binary_classification", metrics: { auroc: 0.985, auprc: 0.979 } };
  assert.equal(normalizeTrainedReport(tabular, "tabular_classification").kind, "tabular_binary");
  assert.equal(normalizeTrainedReport({ task_type: "tabular_binary_classification", metrics: {} }).kind, "unsupported");

  const ecgBeat = { task_type: "ecg_beat_classification", metrics: { accuracy: 0.93, macro_f1: 0.423 } };
  assert.equal(normalizeTrainedReport(ecgBeat).kind, "ecg_beats");
  assert.equal(normalizeTrainedReport({ task_type: "ecg_beat_classification", metrics: { accuracy: 0.93 } }).kind, "unsupported");

  const echo = { task_type: "video_regression", test: { metrics: { mae: 6.45, rmse: 7.84 } } };
  assert.equal(normalizeTrainedReport(echo).kind, "video_regression");
  assert.equal(normalizeTrainedReport({ task_type: "video_regression", test: {} }).kind, "unsupported");
});

test("splitCountTotal reads flat counts and sums nested per-class split maps", () => {
  assert.equal(splitCountTotal(81), 81);
  assert.equal(splitCountTotal({ N: 44218, S: 1836, V: 3219, F: 388 }), 49661);
  assert.equal(splitCountTotal({}), null);
  assert.equal(splitCountTotal("not-a-number"), null);
});
