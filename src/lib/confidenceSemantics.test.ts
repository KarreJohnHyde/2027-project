import { test } from "node:test";
import assert from "node:assert/strict";
import { confidenceFromFinding, confidenceFromResearchRun, describeScore, scoreSemanticsRecord } from "./confidenceSemantics.ts";

// Only the fields the score semantics read; synthetic values.
function finding(raw: number | null, contract?: Record<string, unknown>, calibrated: number | null = null) {
  return { id: 7, label: "Synthetic finding", raw_confidence: raw, calibrated_confidence: calibrated, calibration_status: "UNCALIBRATED",
    evidence_provenance: { model_id: "synthetic_model", checkpoint_sha256: "c".repeat(64), output: contract ? { confidence_contract: contract } : {} } } as never;
}

test("a finding stored before the contract existed is marked not recorded, never given an inferred meaning", () => {
  const view = confidenceFromFinding(finding(0.8));
  assert.equal(view.kind, "UNKNOWN");
  assert.equal(view.recorded, false);
  assert.equal(describeScore(view), "score meaning not recorded 0.800; calibration unavailable");
});

test("the stored contract supplies the kind; the score is never a percentage", () => {
  const view = confidenceFromFinding(finding(0.873, { score_kind: "UNCALIBRATED_PROBABILITY", calibration: { status: "UNAVAILABLE", reason: "NO_APPROVED_CALIBRATION_FOR_THIS_CHECKPOINT" } }));
  assert.equal(describeScore(view), "uncalibrated score 0.873; calibration unavailable");
  assert.doesNotMatch(describeScore(view), /%/);
});

test("a calibrated value is shown only when the contract says calibration was applied", () => {
  assert.equal(confidenceFromFinding(finding(0.9, undefined, 0.7)).calibration.calibrated, null);  // no contract
  const applied = confidenceFromFinding(finding(0.9, { score_kind: "UNCALIBRATED_PROBABILITY", calibration: { status: "APPLIED", version: "1", calibrated_confidence: 0.71 } }));
  assert.equal(applied.calibration.calibrated, 0.71);
  assert.equal(describeScore(applied), "uncalibrated score 0.900; calibrated probability 0.710 beside it");
});

test("a calibrated probability always names the class it belongs to", () => {
  const changed = finding(0.731, { score_kind: "UNCALIBRATED_PROBABILITY", calibration: { status: "APPLIED", version: "1", predicted_label: "negative", calibrated_confidence: 0.881 } });
  assert.equal(confidenceFromFinding(changed).calibration.label, "negative");
  assert.equal(describeScore(confidenceFromFinding(changed)), "uncalibrated score 0.731; calibrated probability 0.881 for negative beside it");
  assert.equal(scoreSemanticsRecord(changed).calibrated_label, "negative");
  const run = confidenceFromResearchRun(researchRun({ type: "classification", top_probability: 0.731, confidence_contract: { calibration: { status: "APPLIED", predicted_label: "negative", calibrated_confidence: 0.881 } } }));
  assert.equal(run.calibration.label, "negative");
});

test("no stored score reads as no score, and the export copies the stored score unchanged", () => {
  assert.equal(describeScore(confidenceFromFinding(finding(null))), "no score");
  const record = scoreSemanticsRecord(finding(0.123456, { score_kind: "RAW_SCORE" }));
  assert.equal(record.stored_score, 0.123456);
  assert.equal(record.score_kind, "RAW_SCORE");
  assert.equal(record.score_semantics_recorded, true);
  assert.equal(record.checkpoint_sha256, "c".repeat(64));
});

test("a model output with several scores is never reported as having no score", () => {
  const detector = confidenceFromFinding(finding(null, { score_kind: "RAW_SCORE", calibration: { status: "UNAVAILABLE" } }));
  assert.equal(detector.kind, "RAW_SCORE");
  assert.equal(describeScore(detector), "raw score (see the model output); calibration unavailable");
  const masks = confidenceFromFinding(finding(null, { score_kind: "NONE", calibration: { status: "UNAVAILABLE" } }));
  assert.equal(describeScore(masks), "no score");
  // Stored before the contract existed: scores in the output mean "not recorded"; masks carry none.
  const stored = (type: string) => confidenceFromFinding({ ...(finding(null) as object), evidence_provenance: { output: { type } } } as never).kind;
  assert.equal(stored("chest_radiograph_findings"), "UNKNOWN");
  assert.equal(stored("volume_segmentation"), "NONE");
});
function researchRun(output: Record<string, unknown>, modelName = "synthetic_model") {
  return {
    id: 11,
    model_name: modelName,
    research_output: output,
    research_provenance: { model_id: modelName, checkpoint_sha256: "d".repeat(64) },
  } as never;
}

test("confidenceFromResearchRun preserves uncalibrated classification score without percentages", () => {
  const view = confidenceFromResearchRun(researchRun({
    type: "classification",
    top_probability: 0.842,
    confidence_contract: {
      score_kind: "UNCALIBRATED_PROBABILITY",
      basis: "Softmax probability on an internal split.",
      calibration: { status: "UNAVAILABLE", reason: "NO_APPROVED_CALIBRATION_FOR_THIS_CHECKPOINT" },
    },
  }));
  assert.equal(view.score, 0.842);
  assert.equal(view.kind, "UNCALIBRATED_PROBABILITY");
  assert.equal(view.recorded, true);
  assert.equal(describeScore(view), "uncalibrated score 0.842; calibration unavailable");
  assert.doesNotMatch(describeScore(view), /%/);
});

test("confidenceFromResearchRun surfaces applied calibration beside unchanged raw score", () => {
  const view = confidenceFromResearchRun(researchRun({
    type: "classification",
    top_probability: 0.91,
    confidence_contract: {
      score_kind: "UNCALIBRATED_PROBABILITY",
      calibration: { status: "APPLIED", version: "cal-v2", calibrated_confidence: 0.74 },
      abstention: { status: "APPLIED", decision: "ANSWERED_CALIBRATED" },
    },
  }));
  assert.equal(view.score, 0.91);
  assert.equal(view.calibration.status, "APPLIED");
  assert.equal(view.calibration.calibrated, 0.74);
  assert.equal(view.calibration.version, "cal-v2");
  assert.equal(view.abstention?.decision, "ANSWERED_CALIBRATED");
});

test("confidenceFromResearchRun handles detection, regression, segmentation, and missing contracts", () => {
  const det = confidenceFromResearchRun(researchRun({
    type: "detection",
    boxes: [{ score: 0.42 }, { score: 0.79 }],
    confidence_contract: { score_kind: "RAW_SCORE", calibration: { status: "UNAVAILABLE" } },
  }));
  assert.equal(det.score, 0.79);
  assert.equal(det.kind, "RAW_SCORE");

  const reg = confidenceFromResearchRun(researchRun({
    type: "regression",
    ef_percent: 55.3,
    confidence_contract: { score_kind: "POINT_ESTIMATE", calibration: { status: "UNAVAILABLE" } },
  }));
  assert.equal(reg.score, 55.3);
  assert.equal(reg.kind, "POINT_ESTIMATE");

  const seg = confidenceFromResearchRun(researchRun({
    type: "segmentation",
    confidence_contract: { score_kind: "NONE", calibration: { status: "UNAVAILABLE" } },
  }));
  assert.equal(seg.score, null);
  assert.equal(seg.kind, "NONE");

  const legacy = confidenceFromResearchRun(researchRun({ type: "classification", top_probability: 0.65 }));
  assert.equal(legacy.score, 0.65);
  assert.equal(legacy.kind, "UNKNOWN");
  assert.equal(legacy.recorded, false);
});
