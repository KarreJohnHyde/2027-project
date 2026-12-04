"""META-03 calibration lifecycle: versioned, model-specific calibration artifacts and the gate before serving.

  DEVELOPMENT -> FROZEN -> EVALUATED -> APPROVED

- DEVELOPMENT: a calibrator (temperature, Platt or isotonic) fitted on a calibration split, and optionally an abstention threshold
  chosen on a threshold split with calibration_service.select_abstention_threshold (Bonferroni over the thresholds tried).
- FROZEN: parameters, threshold and both split manifests are fixed before any evaluation data is used.
- EVALUATED: ECE (with its contract fields), Brier, NLL, AURC, coverage and selective risk measured once on an evaluation
  split disjoint from both fitting splits. A sealed test split counts only with a recorded owner approval.
- APPROVED: the owner approved this exact artifact (by hash) for one served checkpoint.

Serving may apply an artifact only through ``approved_calibration_for``: APPROVED status, matching checkpoint SHA-256,
matching class labels and an intact artifact hash. No artifact exists yet, so the lookup returns None for every model
and serving is unchanged. Abstaining on everything is a safe outcome, never a strict-target success; valid-input coverage
is reported separately.
"""
from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from typing import Annotated, Any, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

ARTIFACT_DIR = Path(__file__).resolve().parents[3] / "model_registry" / "calibration"
STATUSES = ("DEVELOPMENT", "FROZEN", "EVALUATED", "APPROVED")
Sha = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


def _finite_number(value: Any) -> bool:
    return type(value) in (int, float) and abs(value) <= sys.float_info.max


class Split(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dataset_id: str = Field(min_length=1)
    split_name: str = Field(min_length=1)
    manifest_sha256: Sha
    n: int = Field(ge=1)
    sealed_test: bool = False


class EceRecord(BaseModel):
    """Fields required by docs/validation/CALIBRATION_METRIC_CONTRACT.md."""
    model_config = ConfigDict(extra="forbid")
    value: float = Field(ge=0, le=1)
    definition: Literal["top_label", "positive_class"]
    bins: int = Field(ge=1)
    bin_rule: Literal["right_closed", "left_closed"]
    weighting: Literal["sample_share"] = "sample_share"
    empty_bins: Literal["skipped"] = "skipped"


class Evaluation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    split: Split
    ece: EceRecord
    brier: float = Field(ge=0)
    nll: float = Field(ge=0)
    aurc: Optional[float] = Field(default=None, ge=0, le=1)
    coverage: Optional[float] = Field(default=None, ge=0, le=1)
    selective_risk: Optional[float] = Field(default=None, ge=0, le=1)
    per_class: dict[str, dict[str, Any]] = Field(default_factory=dict)
    subgroups: dict[str, dict[str, Any]] = Field(default_factory=dict)
    evidence_path: str = Field(min_length=1)


class Approval(BaseModel):
    model_config = ConfigDict(extra="forbid")
    approved_by: Literal["owner"]
    approval_source: str = Field(min_length=1)
    artifact_sha256: Sha


class CalibrationArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["medtwin.calibration-artifact.v1"] = "medtwin.calibration-artifact.v1"
    model_id: str = Field(min_length=1)
    checkpoint_sha256: Sha
    version: str = Field(min_length=1)
    status: Literal["DEVELOPMENT", "FROZEN", "EVALUATED", "APPROVED"]
    method: Literal["temperature", "platt", "isotonic"]
    class_labels: list[str] = Field(min_length=2)
    parameters: dict[str, Any]
    calibration_split: Split
    threshold_split: Optional[Split] = None
    abstention: Optional[dict[str, Any]] = None  # output of select_abstention_threshold
    input_domain: str = Field(min_length=1)
    evaluation: Optional[Evaluation] = None
    approval: Optional[Approval] = None

    @model_validator(mode="after")
    def _lifecycle(self):
        fitting = [self.calibration_split] + ([self.threshold_split] if self.threshold_split else [])
        if any(s.sealed_test for s in fitting):
            raise ValueError("SEALED_TEST_SPLIT_USED_FOR_FITTING")
        if self.threshold_split and self.threshold_split.manifest_sha256 == self.calibration_split.manifest_sha256:
            raise ValueError("THRESHOLD_SPLIT_REUSES_CALIBRATION_MANIFEST")
        temperature = self.parameters.get("temperature")
        if self.method == "temperature" and not (_finite_number(temperature) and temperature > 0):
            raise ValueError("TEMPERATURE_PARAMETER_REQUIRED")
        a, b = self.parameters.get("a"), self.parameters.get("b")
        if self.method == "platt" and not (_finite_number(a) and a > 0 and _finite_number(b)):
            raise ValueError("PLATT_PARAMETERS_REQUIRED")
        if self.method == "isotonic" and not self.parameters.get("blocks"):
            raise ValueError("ISOTONIC_BLOCKS_REQUIRED")
        if (self.abstention is None) != (self.threshold_split is None):
            raise ValueError("ABSTENTION_AND_THRESHOLD_SPLIT_GO_TOGETHER")
        if self.abstention is not None and self.abstention.get("status") not in ("THRESHOLD_SELECTED", "ABSTAIN_ALL"):
            raise ValueError("ABSTENTION_RECORD_INVALID")
        if self.abstention and self.abstention["status"] == "THRESHOLD_SELECTED":
            threshold = self.abstention.get("threshold")
            if not (_finite_number(threshold) and 0 <= threshold <= 1):
                raise ValueError("ABSTENTION_THRESHOLD_OUT_OF_RANGE")
        stage = STATUSES.index(self.status)
        if stage >= STATUSES.index("EVALUATED"):
            if self.evaluation is None:
                raise ValueError("EVALUATION_REQUIRED")
            used = {s.manifest_sha256 for s in fitting}
            if self.evaluation.split.manifest_sha256 in used:
                raise ValueError("EVALUATION_SPLIT_NOT_DISJOINT_FROM_FITTING_SPLITS")
        elif self.evaluation is not None:
            raise ValueError("EVALUATION_BEFORE_FREEZE")
        if stage == STATUSES.index("APPROVED"):
            if self.approval is None:
                raise ValueError("OWNER_APPROVAL_REQUIRED")
        elif self.approval is not None:
            raise ValueError("APPROVAL_BEFORE_EVALUATION")
        return self


def artifact_sha256(artifact: CalibrationArtifact) -> str:
    """Hash of everything except the approval itself, so an approval names exactly what it approved."""
    body = artifact.model_dump(mode="json", exclude={"approval", "status"})
    return hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def serving_refusals(artifact: CalibrationArtifact, *, checkpoint_sha256: str, class_labels: list[str]) -> list[str]:
    """Why this artifact may NOT be applied to the served model (empty list = may be applied)."""
    reasons = []
    if artifact.status != "APPROVED" or artifact.approval is None:
        reasons.append("NOT_APPROVED")
    elif artifact.approval.artifact_sha256 != artifact_sha256(artifact):
        reasons.append("ARTIFACT_CHANGED_AFTER_APPROVAL")
    if artifact.checkpoint_sha256 != checkpoint_sha256:
        reasons.append("CHECKPOINT_MISMATCH")
    if list(artifact.class_labels) != list(class_labels):
        reasons.append("CLASS_LABELS_MISMATCH")
    return reasons


def serving_output(model_id: str, checkpoint_sha256: str, class_labels: list[str], *, logits=None, probabilities=None,
                   directory: Path = ARTIFACT_DIR) -> dict:
    """The serving contract for one prediction. Every output names its confidence kind:

    - UNAVAILABLE calibration: the raw top-label score is returned as RAW_SCORE (never presented as a probability) and
      selective prediction is NOT_APPLIED.
    - Approved calibration: CALIBRATED_PROBABILITY from the approved artifact; if the artifact carries an abstention
      record whose confidence basis is the calibrated top-label confidence, the decision is ANSWERED or ABSTAINED
      (ABSTAIN_ALL always abstains).
    Temperature artifacts need logits; Platt and isotonic artifacts are binary only. If an artifact cannot be applied to these
    inputs, the output falls back to the raw score with the reason, rather than guessing.
    """
    import numpy as np

    from app.services.calibration_service import apply_isotonic, apply_platt, apply_temperature_scaling

    if logits is not None:
        raw = apply_temperature_scaling(np.asarray(logits, dtype=float), 1.0)
    elif probabilities is not None:
        raw = np.asarray(probabilities, dtype=float)
        if raw.ndim != 1 or len(raw) != len(class_labels) or np.any(raw < 0) or not np.isclose(raw.sum(), 1.0):
            raise ValueError("probabilities must be one normalised row over the class labels")
    else:
        raise ValueError("logits or probabilities are required")
    if raw.ndim != 1 or len(raw) != len(class_labels):
        raise ValueError("one prediction over the class labels is required")
    index = int(np.argmax(raw))
    base = {"model_id": model_id, "predicted_label": class_labels[index], "raw_confidence": float(raw[index])}

    def uncalibrated(reason: str) -> dict:
        return {**base, "confidence_kind": "RAW_SCORE", "calibrated_confidence": None,
                "calibration": {"status": "UNAVAILABLE", "reason": reason},
                "selective": {"status": "NOT_APPLIED", "reason": reason}, "decision": "ANSWERED_UNCALIBRATED"}

    artifact = approved_calibration_for(model_id, checkpoint_sha256, class_labels, directory=directory)
    if artifact is None:
        return uncalibrated("NO_APPROVED_CALIBRATION_FOR_THIS_CHECKPOINT")
    if artifact.method == "temperature":
        if logits is None:
            return uncalibrated("TEMPERATURE_CALIBRATION_NEEDS_LOGITS")
        calibrated = apply_temperature_scaling(np.asarray(logits, dtype=float), float(artifact.parameters["temperature"]))
    else:
        if len(class_labels) != 2:
            return uncalibrated(f"{artifact.method.upper()}_CALIBRATION_IS_BINARY_ONLY")
        if artifact.method == "platt":
            # Positive minus negative logit. Rebuilding it from probabilities is only exact until the softmax saturates.
            log_odds = np.diff(np.asarray(logits, dtype=float) if logits is not None else np.log(np.maximum(raw, 1e-300)))
            positive = float(apply_platt(artifact.parameters, log_odds)[0])
        else:
            positive = float(apply_isotonic(artifact.parameters, np.array([raw[1]]))[0])
        calibrated = np.array([1 - positive, positive])
    index = int(np.argmax(calibrated))
    confidence = float(calibrated[index])
    output = {**base, "predicted_label": class_labels[index], "confidence_kind": "CALIBRATED_PROBABILITY",
              "calibrated_confidence": confidence,
              "calibration": {"status": "APPLIED", "version": artifact.version, "method": artifact.method,
                              "artifact_sha256": artifact_sha256(artifact), "input_domain": artifact.input_domain}}
    record = artifact.abstention
    if record is None:
        return {**output, "selective": {"status": "NOT_APPLIED", "reason": "NO_ABSTENTION_RECORD"},
                "decision": "ANSWERED_CALIBRATED"}
    if record.get("confidence_basis") != "calibrated_top_label":
        return {**output, "selective": {"status": "NOT_APPLIED", "reason": "THRESHOLD_BASIS_NOT_CALIBRATED_TOP_LABEL"},
                "decision": "ANSWERED_CALIBRATED"}
    if record["status"] == "ABSTAIN_ALL" or confidence < float(record["threshold"]):
        return {**output, "selective": {"status": "APPLIED", "threshold": record.get("threshold"),
                                        "target_risk": record.get("target_risk")}, "decision": "ABSTAINED"}
    return {**output, "selective": {"status": "APPLIED", "threshold": record["threshold"],
                                    "target_risk": record.get("target_risk")}, "decision": "ANSWERED_CALIBRATED"}


CONTRACT_SCHEMA = "medtwin.confidence-contract.v1"
VALIDATION_THRESHOLD = "chosen on a validation split; not a clinical decision threshold"
# Per output type: which fields hold scores, what kind of number they are, and which fields hold thresholds.
# Softmax, sigmoid and Platt outputs scaled on internal validation splits are UNCALIBRATED_PROBABILITY; only an
# approved artifact (serving_output) yields a calibrated probability, and it is reported beside the stored value.
SCORE_SEMANTICS: dict[str, tuple[list[str], str, dict[str, str]]] = {
    "classification": (["top_probability", "classes[].probability"], "UNCALIBRATED_PROBABILITY", {}),
    "multilabel_classification": (["labels[].probability"], "UNCALIBRATED_PROBABILITY", {"labels[].threshold": VALIDATION_THRESHOLD}),
    "series_slice_multilabel": (["series_level.probability", "label_maxima[].probability"], "UNCALIBRATED_PROBABILITY",
                                {"series_level.threshold": VALIDATION_THRESHOLD, "label_maxima[].threshold": VALIDATION_THRESHOLD}),
    "ecg_multilabel": (["classes[].probability"], "UNCALIBRATED_PROBABILITY", {"classes[].threshold": VALIDATION_THRESHOLD}),
    "detection": (["boxes[].score"], "RAW_SCORE", {"display_score_threshold": "display filter only; not a decision threshold"}),
    "regression": (["ef_percent"], "POINT_ESTIMATE", {}),
    "segmentation": ([], "NONE", {}),
    "volume_segmentation": ([], "NONE", {}),
    "chest_radiograph_findings": (["findings[].score"], "RAW_SCORE",
                                  {"operating_point": "set by the model's publisher; not a clinical decision threshold"}),
    "video_classification": (["frames[].result.top_probability", "frames[].result.top_classes[].probability"],
                             "UNCALIBRATED_PROBABILITY", {}),
    "video_detection": (["frames[].result.boxes[].score"], "RAW_SCORE", {}),
    "video_segmentation": ([], "NONE", {}),
}


def confidence_contract(model_id: str, checkpoint_sha256: str, output: dict, *, directory: Path = ARTIFACT_DIR) -> dict:
    """What every score in one inference output means (META-03). It describes the output and never changes a value in
    it: with an approved artifact the calibrated confidence and the selective decision are reported here, beside the
    stored score, so no existing value or decision changes silently. Unknown output types are labelled UNKNOWN."""
    fields, kind, thresholds = SCORE_SEMANTICS.get(output.get("type", ""), ([], "UNKNOWN", {}))
    basis = next((output[key] for key in ("probability_semantics", "score_semantics", "estimate_semantics") if key in output), None)
    reason = "NO_APPROVED_CALIBRATION_FOR_THIS_CHECKPOINT" if output.get("type") == "classification" \
        else "CALIBRATION_ARTIFACTS_COVER_SINGLE_LABEL_CLASSIFICATION_ONLY"
    contract = {"schema": CONTRACT_SCHEMA, "score_fields": fields, "score_kind": kind, "basis": basis,
                "raw_logits_field": "logits" if "logits" in output else None, "decision_thresholds": thresholds,
                "uncertainty": "NOT_QUANTIFIED_PER_PREDICTION", "values_changed": False,
                "calibration": {"status": "UNAVAILABLE", "reason": reason},
                "abstention": {"status": "NOT_APPLIED", "reason": reason}}
    if output.get("type") != "classification" or not isinstance(output.get("logits"), dict):
        return contract
    logits = output["logits"]  # class name -> logit, in the model's class order
    served = serving_output(model_id, checkpoint_sha256, list(logits), logits=list(logits.values()), directory=directory)
    contract["calibration"] = served["calibration"]
    if served["calibration"]["status"] == "APPLIED":
        contract["calibration"] = {**served["calibration"], "predicted_label": served["predicted_label"],
                                   "calibrated_confidence": served["calibrated_confidence"]}
        contract["abstention"] = {**served["selective"], "decision": served["decision"]}
    return contract


def audit_details(contract: dict) -> dict:
    """The calibration state and selective decision of one stored output, for its audit event."""
    calibration, abstention = contract["calibration"], contract["abstention"]
    return {"score_kind": contract["score_kind"], "calibration_status": calibration["status"],
            "calibration_artifact_sha256": calibration.get("artifact_sha256"),
            "selective_decision": abstention.get("decision", abstention["status"])}


def approved_calibration_for(model_id: str, checkpoint_sha256: str, class_labels: list[str], *,
                             directory: Path = ARTIFACT_DIR) -> Optional[CalibrationArtifact]:
    """The single lookup serving may use. Returns an artifact only if exactly one file for this model passes every check;
    any invalid or ambiguous file means None (serve uncalibrated, as today) rather than a guess."""
    if not directory.is_dir():
        return None
    eligible = []
    for path in sorted(directory.glob(f"{model_id}__*.json")):
        try:
            artifact = CalibrationArtifact.model_validate_json(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        if artifact.model_id == model_id and not serving_refusals(artifact, checkpoint_sha256=checkpoint_sha256,
                                                                  class_labels=class_labels):
            eligible.append(artifact)
    return eligible[0] if len(eligible) == 1 else None
