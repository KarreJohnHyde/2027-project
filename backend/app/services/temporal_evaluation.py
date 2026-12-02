"""Frozen rolling-origin baseline evaluation, never a patient forecasting service."""
from __future__ import annotations

from datetime import datetime
import hashlib
import json
from typing import Annotated, Literal

import numpy as np
from pydantic import BaseModel, ConfigDict, Field, field_validator

Token = Annotated[str, Field(pattern=r"^[A-Za-z0-9_.:-]{1,128}$")]
SHA = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Observation(Strict):
    observed_at: datetime
    value: float
    unit: str = Field(min_length=1, max_length=64)
    metric: Token
    source_sha256: SHA
    source_id: Token
    quality: Literal["PASSED", "UNKNOWN", "FAILED"]
    result_operator: Literal["="] = "="

    @field_validator("value", mode="before")
    @classmethod
    def numeric_value(cls, value):
        if type(value) not in (float, int):
            raise ValueError("NUMERIC_OBSERVATION_REQUIRED")
        return value


class PatientSeries(Strict):
    patient_id: Token
    split: Literal["train", "validation", "test"]
    observations: list[Observation] = Field(min_length=1, max_length=1000)


class Protocol(Strict):
    schema_version: Literal["medtwin.temporal-benchmark.v1"]
    evidence_kind: Literal["SYNTHETIC_SOFTWARE_TEST", "DECLARED_DEIDENTIFIED_RESEARCH"]
    dataset_id: Token
    dataset_version: Token
    split_manifest_sha256: SHA
    code_commit: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    metric: Token
    unit: str = Field(min_length=1, max_length=64)
    evaluation_start: datetime
    horizon_days: int = Field(ge=1, le=3650)
    tolerance_days: int = Field(default=0, ge=0, le=365)
    minimum_history: int = Field(default=3, ge=3, le=100)
    maximum_history_gap_days: int = Field(ge=1, le=3650)
    bootstrap_resamples: int = Field(default=200, ge=100, le=1000)
    seed: int = Field(default=42, ge=0, le=2**32-1)
    patients: list[PatientSeries] = Field(min_length=1, max_length=2000)


def _day(value: datetime) -> float:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError("TIMEZONE_REQUIRED")
    return value.timestamp() / 86400


def _metrics(groups: dict[str, list[float]], rounds: int, seed: int) -> dict:
    """Equal patient weights; multiple forecast origins do not inflate support."""
    if not groups:
        return {"status": "INSUFFICIENT_EVIDENCE", "mae": None, "rmse": None, "patients": 0}
    absolute = np.array([np.mean(np.abs(values)) for values in groups.values()])
    squared = np.array([np.mean(np.square(values)) for values in groups.values()])
    result = {"status": "COMPUTED_ON_OBSERVED_OUTCOMES", "mae": float(absolute.mean()),
              "rmse": float(np.sqrt(squared.mean())), "patients": len(groups),
              "confidence_intervals_95": {"status": "NOT_COMPUTED_SMALL_PATIENT_SAMPLE", "minimum_patients": 20}}
    if len(groups) >= 20:
        rng = np.random.default_rng(seed)
        draws = [rng.integers(len(groups), size=len(groups)) for _ in range(rounds)]
        result["confidence_intervals_95"] = {
            "status": "PATIENT_CLUSTER_BOOTSTRAP", "resamples": rounds, "seed": seed,
            "mae": np.quantile([absolute[i].mean() for i in draws], [.025, .975]).tolist(),
            "rmse": np.quantile([np.sqrt(squared[i].mean()) for i in draws], [.025, .975]).tolist()}
    return result


def evaluate(protocol: Protocol) -> dict:
    start = _day(protocol.evaluation_start)
    if sum(len(p.observations) for p in protocol.patients) > 100000:
        raise ValueError("OBSERVATION_BUDGET_EXCEEDED")
    if protocol.tolerance_days >= protocol.horizon_days:
        raise ValueError("TOLERANCE_MUST_BE_SMALLER_THAN_HORIZON")
    owners, subjects = {}, set()
    for patient in protocol.patients:
        if patient.patient_id in subjects:
            raise ValueError("DUPLICATE_PATIENT_OR_SPLIT_LEAKAGE")
        subjects.add(patient.patient_id)
        times = [_day(o.observed_at) for o in patient.observations]
        if times != sorted(times) or len(times) != len(set(times)):
            raise ValueError("UNORDERED_OR_DUPLICATE_TIMESTAMPS")
        if patient.split != "test" and max(times) >= start:
            raise ValueError("DEVELOPMENT_DATA_CROSSES_TEMPORAL_SEAL")
        for observation in patient.observations:
            if observation.metric != protocol.metric or observation.unit != protocol.unit:
                raise ValueError("INCOMPATIBLE_METRIC_OR_UNIT")
            for key in (("hash", observation.source_sha256), ("id", observation.source_id)):
                if key in owners and owners[key] != patient.patient_id:
                    raise ValueError("CROSS_PATIENT_DUPLICATE_SOURCE")
                owners[key] = patient.patient_id
    predictions, exclusions = [], []
    errors: dict[str, dict[str, list[float]]] = {"persistence": {}, "linear": {}}
    for index, patient in enumerate(protocol.patients):
        if patient.split != "test":
            continue
        observations = patient.observations
        times = np.array([_day(o.observed_at) for o in observations])
        for origin in range(len(observations)):
            if times[origin] < start:
                continue
            if len(predictions) + len(exclusions) >= 20000:
                raise ValueError("ROLLING_ORIGIN_BUDGET_EXCEEDED")
            # Earlier test observations become available only after their actual collection.
            history = observations[:origin+1]
            code = None
            if len(history) < protocol.minimum_history:
                code = "INSUFFICIENT_HISTORY"
            elif any(o.quality != "PASSED" for o in history):
                code = "HISTORY_QUALITY_NOT_PASSED"
            elif np.max(np.diff(times[:origin+1])) > protocol.maximum_history_gap_days:
                code = "HISTORY_GAP_EXCEEDED"
            target_day = times[origin] + protocol.horizon_days
            candidates = [j for j in range(origin+1, len(observations))
                          if abs(times[j]-target_day) <= protocol.tolerance_days]
            target = min(candidates, key=lambda j: (abs(times[j]-target_day), times[j])) if candidates else None
            if code is None and target is None:
                code = "NO_OBSERVED_OUTCOME_AT_HORIZON"
            if code is None and observations[target].quality != "PASSED":
                code = "OUTCOME_QUALITY_NOT_PASSED"
            if code:
                exclusions.append({"patient_index": index, "origin_index": origin, "reason": code})
                continue
            x = times[:origin+1] - times[origin]
            y = np.array([o.value for o in history])
            centered_x, centered_y = x-x.mean(), y-y.mean()
            with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
                slope = np.dot(centered_x, centered_y) / np.dot(centered_x, centered_x)
                values = {"persistence": float(y[-1]), "linear": float(y.mean()+slope*(protocol.horizon_days-x.mean()))}
                differences = {name: value-observations[target].value for name, value in values.items()}
            if not all(np.isfinite(v) and np.isfinite(differences[k]) and abs(differences[k]) < 1e150
                       for k, v in values.items()):
                exclusions.append({"patient_index": index, "origin_index": origin, "reason": "NUMERIC_RANGE_UNSUPPORTED"})
                continue
            for name, difference in differences.items():
                errors[name].setdefault(patient.patient_id, []).append(difference)
            predictions.append({"patient_index": index, "origin_index": origin,
                                "origin_at": history[-1].observed_at.isoformat(),
                                "outcome_at": observations[target].observed_at.isoformat(),
                                "actual_horizon_days": float(times[target]-times[origin]),
                                "observed_value": observations[target].value, "predictions": values,
                                "history_source_sha256": [o.source_sha256 for o in history],
                                "outcome_source_sha256": observations[target].source_sha256})
    canonical = json.dumps(protocol.model_dump(mode="json"), sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return {"schema_version": "medtwin.temporal-evaluation.v1", "protocol_sha256": hashlib.sha256(canonical).hexdigest(),
            "evidence_kind": protocol.evidence_kind, "status": "SYNTHETIC_SOFTWARE_TEST" if protocol.evidence_kind == "SYNTHETIC_SOFTWARE_TEST" else "EXPLORATORY_SUPPLIED_RESEARCH_OBSERVATIONS",
            "n": len(predictions), "metric": protocol.metric, "unit": protocol.unit,
            "horizon_days": protocol.horizon_days, "evaluation_start": protocol.evaluation_start.isoformat(),
            "metrics": {name: _metrics(groups, protocol.bootstrap_resamples, protocol.seed) for name, groups in errors.items()},
            "predictions": predictions, "exclusions": exclusions,
            "clinical_activation": False, "live_forecast_eligible": False,
            "assumptions": ["Rolling origin, frozen protocol, equal patient weights; no tuning on outcomes.",
                            "Linear predictions target the declared horizon; outcome tolerance is explicit.",
                            "No individual prediction intervals or causal/treatment effects are estimated.",
                            "Declared source and split hashes require independent artifact review.",
                            "Synthetic controls do not establish patient forecasting performance."]}
