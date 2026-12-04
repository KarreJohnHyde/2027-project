import type { Finding, ResearchRun } from "../services/api";

/** What a model's number means (META-03): the stored score exactly as stored, its kind, and calibration state.
 * A score is never shown as a percentage or as "confidence"; only an approved calibration yields a probability. */
export type ConfidenceView = {
  score: number | null;
  kind: string; // CALIBRATED_PROBABILITY | UNCALIBRATED_PROBABILITY | RAW_SCORE | POINT_ESTIMATE | NONE | UNKNOWN
  basis?: string | null;
  calibration: { status: string; reason?: string | null; version?: string | null; calibrated?: number | null; label?: string | null };
  modelId?: string | null;
  checkpoint?: string | null;
  evaluation?: string | null;
  abstention?: { status: string; reason?: string | null; decision?: string | null } | null;
  recorded?: boolean; // false: the stored record carries no score semantics (older findings)
};

export const SCORE_MEANING: Record<string, { label: string; text: string }> = {
  CALIBRATED_PROBABILITY: { label: "Calibrated probability", text: "From an approved, evaluated calibration of this exact checkpoint. A research estimate, not a diagnosis." },
  UNCALIBRATED_PROBABILITY: { label: "Uncalibrated score", text: "Model output scaled on an internal validation split. Not a calibrated probability of disease." },
  RAW_SCORE: { label: "Raw score", text: "Raw model score. Not a probability and not calibrated." },
  POINT_ESTIMATE: { label: "Point estimate", text: "Research point estimate; its held-out error is stated with the model." },
  NONE: { label: "No score", text: "This output carries no confidence score." },
};
export const UNKNOWN_MEANING = { label: "Score meaning not recorded", text: "This record does not state what its number means; treat it as unscored." };

type Contract = { score_kind?: string; basis?: string | null; calibration?: { status?: string; reason?: string; version?: string; calibrated_confidence?: number; predicted_label?: string };
  abstention?: { status?: string; reason?: string; decision?: string } };

/** A stored finding. Its META-03 contract is the only source of score semantics; a finding stored before the contract
 * existed is marked as not recorded (UNKNOWN), never given an inferred meaning. A calibrated value is shown only when
 * the contract says calibration was applied. Detectors and multi-label models keep several scores in the output and
 * none on the finding, so an empty finding score alone does not mean "no score". */
export function confidenceFromFinding(finding: Finding): ConfidenceView {
  const provenance = (finding.evidence_provenance ?? {}) as Record<string, unknown>;
  const output = (provenance.output ?? {}) as Record<string, unknown>;
  const contract = output.confidence_contract as Contract | undefined;
  const applied = contract?.calibration?.status === "APPLIED";
  const scoreless = finding.raw_confidence === null && (typeof output.type !== "string" || output.type.endsWith("segmentation"));
  return {
    score: finding.raw_confidence,
    kind: contract?.score_kind ?? (scoreless ? "NONE" : "UNKNOWN"),
    basis: contract?.basis ?? null,
    calibration: { status: applied ? "APPLIED" : "UNAVAILABLE", reason: contract?.calibration?.reason ?? finding.calibration_status,
      version: contract?.calibration?.version ?? null, calibrated: applied ? contract?.calibration?.calibrated_confidence ?? null : null,
      label: applied ? contract?.calibration?.predicted_label ?? null : null },
    modelId: typeof provenance.model_id === "string" ? provenance.model_id : null,
    checkpoint: typeof provenance.checkpoint_sha256 === "string" ? provenance.checkpoint_sha256 : null,
    abstention: contract?.abstention ? { status: contract.abstention.status ?? "NOT_APPLIED", reason: contract.abstention.reason, decision: contract.abstention.decision } : null,
    recorded: Boolean(contract),
  };
}

/** One evidence item of a META-05 alignment lineage. */
export function confidenceFromAlignmentItem(item: { confidence: number | null; confidence_semantics: string; calibration_version: string | null;
  model_id: string | null; checkpoint: string | null; evaluation_status: string }): ConfidenceView {
  return {
    score: item.confidence, kind: item.confidence === null ? "NONE" : item.confidence_semantics,
    calibration: { status: item.calibration_version ? "APPLIED" : "UNAVAILABLE", version: item.calibration_version },
    modelId: item.model_id, checkpoint: item.checkpoint, evaluation: item.evaluation_status, recorded: true,
  };
}

function numericMax(items: unknown, field: string): number | null {
  if (!Array.isArray(items) || items.length === 0) return null;
  let best: number | null = null;
  for (const item of items) {
    if (item && typeof item === "object") {
      const value = (item as Record<string, unknown>)[field];
      if (typeof value === "number" && Number.isFinite(value) && (best === null || value > best)) best = value;
    }
  }
  return best;
}

/** A stored research run. Reads its META-03 confidence_contract without altering or rounding the stored score. */
export function confidenceFromResearchRun(run: ResearchRun): ConfidenceView {
  const output = (run.research_output ?? {}) as Record<string, unknown>;
  const provenance = (run.research_provenance ?? {}) as Record<string, unknown>;
  const contract = output.confidence_contract as Contract | undefined;
  const outputType = typeof output.type === "string" ? output.type : "";
  let score: number | null = null;
  if (outputType === "classification") {
    score = typeof output.top_probability === "number" && Number.isFinite(output.top_probability) ? output.top_probability : null;
  } else if (outputType === "multilabel_classification") {
    score = numericMax(output.labels, "probability");
  } else if (outputType === "series_slice_multilabel") {
    const level = output.series_level as Record<string, unknown> | undefined;
    score = typeof level?.probability === "number" && Number.isFinite(level.probability) ? level.probability : null;
  } else if (outputType === "ecg_multilabel") {
    score = numericMax(output.classes, "probability");
  } else if (outputType === "detection") {
    score = numericMax(output.boxes, "score");
  } else if (outputType === "regression") {
    score = typeof output.ef_percent === "number" && Number.isFinite(output.ef_percent) ? output.ef_percent : null;
  }
  const kind = typeof contract?.score_kind === "string" ? contract.score_kind : score === null ? "NONE" : "UNKNOWN";
  const applied = contract?.calibration?.status === "APPLIED";
  return {
    score,
    kind,
    basis: contract?.basis ?? null,
    calibration: {
      status: applied ? "APPLIED" : "UNAVAILABLE",
      reason: contract?.calibration?.reason ?? null,
      version: contract?.calibration?.version ?? null,
      calibrated: applied ? contract?.calibration?.calibrated_confidence ?? null : null,
      label: applied ? contract?.calibration?.predicted_label ?? null : null,
    },
    modelId: typeof provenance.model_id === "string" ? provenance.model_id : run.model_name ?? null,
    checkpoint: typeof provenance.checkpoint_sha256 === "string" ? provenance.checkpoint_sha256 : null,
    abstention: contract?.abstention
      ? { status: contract.abstention.status ?? "NOT_APPLIED", reason: contract.abstention.reason, decision: contract.abstention.decision }
      : null,
    recorded: Boolean(contract),
  };
}

export function scoreMeaning(view: ConfidenceView) {
  return SCORE_MEANING[view.kind] ?? UNKNOWN_MEANING;
}

/** One line for printed reports, e.g. "uncalibrated score 0.873; calibration unavailable". */
export function describeScore(view: ConfidenceView): string {
  const meaning = scoreMeaning(view);
  if (view.kind === "NONE") return meaning.label.toLowerCase();
  const calibration = view.calibration.status === "APPLIED" && view.calibration.calibrated != null
    ? `calibrated probability ${view.calibration.calibrated.toFixed(3)}${view.calibration.label ? ` for ${view.calibration.label}` : ""} beside it` : "calibration unavailable";
  return `${meaning.label.toLowerCase()} ${view.score?.toFixed(3) ?? "(see the model output)"}; ${calibration}`;
}

/** Machine-readable score semantics for one finding in an export. The stored score is copied unchanged. */
export function scoreSemanticsRecord(finding: Finding) {
  const view = confidenceFromFinding(finding);
  return {
    finding_id: finding.id, label: finding.label, stored_score: view.score, score_kind: view.kind,
    score_semantics_recorded: view.recorded ?? false, meaning: scoreMeaning(view).text, basis: view.basis ?? null,
    calibration_status: view.calibration.status, calibration_reason: view.calibration.reason ?? null,
    calibration_artifact_version: view.calibration.version ?? null, calibrated_probability: view.calibration.calibrated ?? null,
    calibrated_label: view.calibration.label ?? null,
    abstention: view.abstention ?? null, model_id: view.modelId ?? null, checkpoint_sha256: view.checkpoint ?? null,
  };
}
