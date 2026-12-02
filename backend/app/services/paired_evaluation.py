"""Predeclared held-out paired binary benchmarks; no fitting, calibration or clinical activation."""
from __future__ import annotations
import csv
from datetime import datetime
import hashlib
import io
from collections import defaultdict
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator
from app.services.evaluation_metrics import evaluate_classification, _auroc, _average_precision, _bootstrap

Token = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")]
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
MODALITIES = ("image", "ecg", "document", "biomarker")
Modality = Literal["image", "ecg", "document", "biomarker"]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Source(Strict):
    modality: Modality
    patient_id: Token
    evidence_id: Token
    sha256: SHA
    observed_at: datetime
    available_at: datetime | None = None
    quality_status: Literal["PASSED", "FAILED", "UNKNOWN"] = "UNKNOWN"
    applicability_status: Literal["SUPPORTED", "UNSUPPORTED", "UNKNOWN"] = "UNKNOWN"


class Arm(Strict):
    modalities: list[Modality] = Field(min_length=1, max_length=4)
    minimum_modalities: int | None = Field(default=None, ge=1, le=4, strict=True)
    checkpoint_sha256: SHA
    threshold: float = Field(default=.5, ge=0, le=1)


class Row(Strict):
    sample_id: Token
    patient_id: Token
    target_observed_at: datetime
    prediction_at: datetime | None = None
    y_true: Literal[0, 1]
    sources: list[Source] = Field(max_length=4)
    predictions: dict[Token, float | None] = Field(max_length=8)
    prediction_modalities: dict[Token, list[Modality]] = Field(default_factory=dict, max_length=8)

    @field_validator("y_true", mode="before")
    @classmethod
    def binary_integer(cls, value):
        if type(value) is not int: raise ValueError("Binary labels must be integer 0/1")
        return value

    @field_validator("predictions", mode="before")
    @classmethod
    def numeric_predictions(cls, values):
        if not isinstance(values, dict) or any(v is not None and type(v) not in (int, float) for v in values.values()):
            raise ValueError("Predictions must be numbers or null")
        return values


class Protocol(Strict):
    schema_version: Literal["medtwin.paired-benchmark.v1"]
    evidence_kind: Literal["SYNTHETIC_SOFTWARE_TEST", "DECLARED_DEIDENTIFIED_RESEARCH"]
    dataset_id: Token
    dataset_version: Token
    split_manifest_sha256: SHA
    code_commit: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    target: str = Field(min_length=1, max_length=256)
    split: Literal["test", "external_test"]
    training_patient_ids: list[Token] = Field(max_length=100000)
    validation_patient_ids: list[Token] = Field(default_factory=list, max_length=100000)
    maximum_pairing_window_days: int = Field(default=7, ge=0, le=365)
    arms: dict[Token, Arm] = Field(min_length=2, max_length=8)
    rows: list[Row] = Field(min_length=2, max_length=5000)
    bootstrap_resamples: int = Field(default=200, ge=100, le=1000)
    seed: int = Field(default=20261116, ge=0, le=2**32-1)


def _time(value: datetime) -> float:
    if value.tzinfo is None: raise ValueError("TIMEZONE_REQUIRED")
    return value.timestamp()


def evaluate(protocol: Protocol) -> dict:
    if any(len(arm.modalities) != len(set(arm.modalities)) for arm in protocol.arms.values()):
        raise ValueError("DUPLICATE_ARM_MODALITIES")
    if any(arm.minimum_modalities is not None and arm.minimum_modalities > len(arm.modalities)
           for arm in protocol.arms.values()):
        raise ValueError("MINIMUM_MODALITIES_EXCEEDS_ARM_SIZE")
    if set(protocol.training_patient_ids) & set(protocol.validation_patient_ids):
        raise ValueError("TRAIN_VALIDATION_PATIENT_LEAKAGE")
    forbidden = set(protocol.training_patient_ids) | set(protocol.validation_patient_ids)
    samples, source_owners, audit = set(), {}, []
    for row in protocol.rows:
        if row.sample_id in samples or row.patient_id in forbidden:
            raise ValueError("DUPLICATE_SAMPLE_OR_PATIENT_LEAKAGE")
        samples.add(row.sample_id)
        available = [source.modality for source in row.sources]
        if len(available) != len(set(available)): raise ValueError("DUPLICATE_MODALITY_SOURCE")
        target_time = _time(row.target_observed_at)
        index_time = _time(row.prediction_at) if row.prediction_at is not None else target_time
        if index_time > target_time:
            raise ValueError("PREDICTION_AFTER_OUTCOME")
        times = [index_time]
        for source in row.sources:
            if source.patient_id != row.patient_id: raise ValueError("UNPAIRED_PATIENT_SOURCE")
            for key in (("hash", source.sha256), ("id", source.evidence_id)):
                if key in source_owners and source_owners[key] != row.patient_id:
                    raise ValueError("CROSS_PATIENT_DUPLICATE_SOURCE")
                source_owners[key] = row.patient_id
            observed = _time(source.observed_at)
            available_at = _time(source.available_at) if source.available_at is not None else observed
            if available_at < observed:
                raise ValueError("SOURCE_AVAILABLE_BEFORE_OBSERVATION")
            if available_at > index_time:
                raise ValueError("FUTURE_SOURCE_LEAKAGE")
            times.append(observed)
        if max(times) - min(times) > protocol.maximum_pairing_window_days * 86400:
            raise ValueError("PAIRING_TIME_WINDOW_EXCEEDED")
        if (row.predictions.keys() | row.prediction_modalities.keys()) - protocol.arms.keys():
            raise ValueError("UNDECLARED_ARM")
        if any(row.predictions.get(name) is None for name in row.prediction_modalities):
            raise ValueError("MODALITIES_DECLARED_WITHOUT_PREDICTION")
        eligible = {s.modality for s in row.sources
                    if s.quality_status != "FAILED" and s.applicability_status != "UNSUPPORTED"}
        used_by_arm = {}
        for name, value in row.predictions.items():
            if value is None:
                continue
            if not np.isfinite(value) or not 0 <= value <= 1:
                raise ValueError("INVALID_PROBABILITY")
            arm = protocol.arms[name]
            used = row.prediction_modalities.get(name)
            if used is None:
                if arm.minimum_modalities is not None:
                    raise ValueError("ADAPTIVE_ARM_MODALITIES_REQUIRED")
                used = arm.modalities
            used_set = set(used)
            minimum = arm.minimum_modalities if arm.minimum_modalities is not None else len(arm.modalities)
            if len(used_set) != len(used) or len(used) < minimum or not used_set <= set(arm.modalities):
                raise ValueError("INVALID_PREDICTION_MODALITIES")
            if not used_set <= set(available):
                raise ValueError("PREDICTION_USES_MISSING_MODALITY")
            if not used_set <= eligible:
                raise ValueError("PREDICTION_USES_INELIGIBLE_SOURCE")
            used_by_arm[name] = used
        decisions = {name: value >= protocol.arms[name].threshold for name, value in row.predictions.items() if value is not None}
        audit.append({"sample_id": row.sample_id, "source_evidence_ids": [s.evidence_id for s in row.sources],
                      "source_quality_flags": [{"evidence_id": s.evidence_id, "quality": s.quality_status, "applicability": s.applicability_status} for s in row.sources],
                      "missing_modality_mask": {m: m not in available for m in MODALITIES},
                      "ineligible_modality_mask": {m: m not in eligible for m in MODALITIES},
                      "prediction_modalities": used_by_arm,
                      "modality_level_predictions": row.predictions, "prediction_disagreement": len(set(decisions.values())) > 1})
    arms = {}
    for name, arm in protocol.arms.items():
        rows = [r for r in protocol.rows if r.predictions.get(name) is not None]
        if len({r.y_true for r in rows}) < 2:
            arms[name] = {"status": "INSUFFICIENT_EVIDENCE", "n": len(rows),
                          "refusal_or_missing_count": len(protocol.rows) - len(rows)}
            continue
        content = io.StringIO()
        writer = csv.writer(content); writer.writerow(["y_true", "y_score", "group_id"])
        writer.writerows((r.y_true, r.predictions[name], r.patient_id) for r in rows)
        arms[name] = {"status": "COMPUTED_ON_SUPPLIED_HELD_OUT_PREDICTIONS", **evaluate_classification(content.getvalue().encode(), arm.threshold, protocol.bootstrap_resamples, protocol.seed),
                      "refusal_or_missing_count": len(protocol.rows)-len(rows), "checkpoint_sha256": arm.checkpoint_sha256}
        if len({r.patient_id for r in rows}) < 20:
            arms[name]["confidence_intervals_95"] = {"status": "NOT_COMPUTED_SMALL_PATIENT_SAMPLE", "minimum_patients": 20}
    comparisons = []
    names = list(protocol.arms)
    for index, left in enumerate(names):
        for right in names[index+1:]:
            rows = [r for r in protocol.rows if r.predictions.get(left) is not None and r.predictions.get(right) is not None]
            if len({r.y_true for r in rows}) < 2:
                comparisons.append({"left": left, "right": right, "n": len(rows), "status": "INSUFFICIENT_COMMON_COHORT"}); continue
            y = np.array([r.y_true for r in rows]); a = np.array([r.predictions[left] for r in rows]); b = np.array([r.predictions[right] for r in rows])
            groups = np.array([r.patient_id for r in rows])

            def delta(metric):
                def difference(indices):
                    if len(set(y[indices])) < 2:
                        return None
                    aa, bb = metric(y[indices], a[indices]), metric(y[indices], b[indices])
                    return None if aa is None or bb is None else aa - bb
                interval = (_bootstrap(difference, len(rows), groups, protocol.bootstrap_resamples, protocol.seed)
                            if len(set(groups)) >= 20 else {"status": "NOT_COMPUTED_SMALL_PATIENT_SAMPLE"})
                return difference(np.arange(len(rows))), interval

            auroc_delta, auroc_interval = delta(_auroc)
            ap_delta, ap_interval = delta(_average_precision)
            comparisons.append({"left": left, "right": right, "n": len(rows), "status": "COMMON_COHORT_ONLY",
                                "auroc_left_minus_right": auroc_delta, "auprc_left_minus_right": ap_delta,
                                "paired_patient_bootstrap_ci95": auroc_interval,
                                "paired_patient_bootstrap_auprc_ci95": ap_interval, "sample_ids": [r.sample_id for r in rows]})
    rows_by_pattern = defaultdict(list)
    for item, row in zip(audit, protocol.rows, strict=True):
        pattern = "+".join(m for m in MODALITIES if not item["ineligible_modality_mask"][m]) or "none"
        rows_by_pattern[pattern].append(row)
    coverage = {}
    for pattern, rows in sorted(rows_by_pattern.items()):
        counts, metrics = {}, {}
        for name in names:
            scored = [row for row in rows if row.predictions.get(name) is not None]
            counts[name] = len(scored)
            if not scored:
                continue
            y = np.array([row.y_true for row in scored])
            score = np.array([row.predictions[name] for row in scored])
            metrics[name] = {
                "positives": int(y.sum()),
                "brier_score": float(np.mean((score - y) ** 2)),
                "auroc": _auroc(y, score),
                "auprc_average_precision": _average_precision(y, score) if len(set(y)) == 2 else None,
            }
        coverage[pattern] = {"n": len(rows), "arm_predictions": counts, "descriptive_arm_metrics": metrics}
    canonical = protocol.model_dump_json().encode()
    return {"task_type": "paired_binary", "n": len(protocol.rows), "n_groups": len({r.patient_id for r in protocol.rows}),
            "protocol_sha256": hashlib.sha256(canonical).hexdigest(), "protocol": protocol.model_dump(mode="json", exclude={"rows"}),
            "arms": arms, "comparisons": comparisons, "source_audit": audit, "modality_coverage": coverage,
            "reporting_status": "SYNTHETIC_SOFTWARE_TEST" if protocol.evidence_kind == "SYNTHETIC_SOFTWARE_TEST" else "EXPLORATORY",
            "calibration_status": "DESCRIPTIVE_ONLY_NOT_VALIDATED", "pairing_status": "DECLARATIONS_CHECKED_NOT_INDEPENDENTLY_VERIFIED",
            "clinical_activation": False, "notice": "No model was fitted. Metrics describe supplied predictions; identity/ground truth/rights still require independent verification. No clinical or fusion superiority claim is established."}
