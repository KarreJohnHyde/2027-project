"""Disabled-by-default input-drift and shadow-comparison records for research models.

The monitoring half of the governed lifecycle (ml_training/model_lifecycle.py). Nothing here serves, routes, trains,
promotes or rolls back a model, and nothing in backend/app imports it. In a file store outside Git it keeps:

* versioned, model-specific **reference distributions** of model inputs, from the training or validation split;
* **input-drift reports** of a window of inputs against one reference: per-feature population stability index (PSI),
  share outside the model's declared input envelope, and missingness shift;
* pre-registered **comparison plans** and paired, group-bootstrap **candidate-versus-current** comparisons;
* **shadow-comparison records**, whose lifecycle evidence feeds the SHADOW_EVALUATED gate.

Privacy: inputs are numeric feature values (for images, per-image summaries from image_input_summary), never pixels,
text or identifiers. A feature name that looks like an identifier is refused, as is any non-numeric value. Records hold
aggregate bin counts, decile edges and summary statistics only: no rows, no per-case scores, no group keys and no hash
of any input. A reference bin with fewer than MIN_CELL members is merged into a neighbour.

A drift or comparison status is an input statistic, not accuracy: without labels, a stable input distribution does not
show that a model is still correct, and drift does not show that it is wrong. The advice is always a human review.

Policy (policy.json in the store; defaults below): enabled=False, store_raw_inputs=False, influence_serving=False.
While disabled, references and plans (metadata) can be registered; drift and shadow results are not recorded. A
policy asking to store raw inputs or to influence serving is a configuration error.

    python -m ml_training.model_monitoring status --store artifacts/model-monitoring
"""
from __future__ import annotations

import argparse
import json
import math
import re
from pathlib import Path

import numpy as np

from ml_training.model_lifecycle import (ROOT, SERVING_REGISTRY_DIR, LifecycleRefused, _atomic_write, _canonical, _is_sha256, _now, _sha,
                                         append_chained_event, chained_log_intact, read_chained_log)

DEFAULT_STORE = ROOT / "artifacts" / "model-monitoring"
DEFAULT_POLICY = {"schema": "medtwin.monitoring-policy.v1", "enabled": False, "store_raw_inputs": False, "influence_serving": False}

SCHEMA_REFERENCE = "medtwin.monitoring-reference.v1"
SCHEMA_DRIFT = "medtwin.monitoring-drift.v1"
SCHEMA_PLAN = "medtwin.comparison-plan.v1"
SCHEMA_COMPARISON = "medtwin.candidate-comparison.v1"
SCHEMA_SHADOW = "medtwin.shadow-comparison.v1"

# The drift method is versioned as a whole: a reference built under other constants is INCOMPATIBLE_REFERENCE.
# PSI uses 0.5-count smoothing like the research-lab cohort drift check (backend/app/services/research_lab_operations.py).
DRIFT_METHOD = {"version": "medtwin.input-drift.psi-deciles.v1", "quantiles": [round(k / 10, 1) for k in range(1, 10)],
                "count_smoothing": 0.5, "min_cell": 5, "edge_significant_digits": 6, "min_reference_samples": 200,
                "min_window_samples": 50, "psi_suspected": 0.10, "psi_drift": 0.25, "envelope_share_drift": 0.05,
                "missing_shift_suspected": 0.10}
DRIFT_METHOD_SHA256 = _sha(_canonical(DRIFT_METHOD))
MIN_CELL = DRIFT_METHOD["min_cell"]

REFERENCE_SPLITS = ("train", "validation")
COMPARISON_COHORTS = ("validation", "retrospective_research", "silent_prospective")
SHADOW_TO_LIFECYCLE = {"IMPROVED": "SHADOW_EVALUATED", "NOT_IMPROVED": "SHADOW_EVALUATED", "INCONCLUSIVE": "SHADOW_EVALUATED",
                       "REGRESSED": "SHADOW_FAILED", "INSUFFICIENT_SAMPLES": "INSUFFICIENT_EVIDENCE"}

_IDENTIFIER_TOKENS = frozenset({"id", "ids", "uid", "uuid", "identifier", "name", "names", "patient", "mrn", "uhid", "hospital",
                                "phone", "mobile", "email", "address", "street", "zip", "postcode", "pincode", "dob", "birthdate",
                                "date", "ssn", "aadhaar", "passport", "accession", "file", "filename", "path", "url", "ip",
                                "pid", "subject", "nhs", "abha", "case", "encounter", "record", "visit", "serial", "pin"})
_IDENTIFIER_FRAGMENTS = ("patient", "mrn", "uhid", "aadhaar", "passport", "phone", "email", "address", "abha", "nhs")
_SAFE_NAME = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}")
IMAGE_SUMMARY_FEATURES = frozenset({"height", "width", "channels", "intensity_mean", "intensity_std", "intensity_p01", "intensity_p99"})


class MonitoringRefused(LifecycleRefused):
    """A refused monitoring step. The code names the reason; nothing was written."""


# ---- inputs ----------------------------------------------------------------------------------------------------------
def looks_like_identifier(name: str) -> bool:
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", name).lower()
    tokens = {token for token in re.split(r"[^a-z0-9]+", spaced) if token}
    return bool(tokens & _IDENTIFIER_TOKENS) or any(fragment in spaced for fragment in _IDENTIFIER_FRAGMENTS)


def _valid_id(value: str, code: str) -> str:
    if not isinstance(value, str) or not value or len(value) > 96 or not all(c.isalnum() or c in "-_." for c in value):
        raise MonitoringRefused(code, repr(value))
    return value


def _number(feature: str, value) -> float:
    if value is None:
        return math.nan  # missing; NaN is never accepted as an input value, so it only ever means "missing" here
    if isinstance(value, (bool, np.bool_)) or not isinstance(value, (int, float, np.integer, np.floating)):
        raise MonitoringRefused("VALUE_NOT_NUMERIC", f"{feature}: {type(value).__name__}")
    if not math.isfinite(float(value)):
        raise MonitoringRefused("VALUE_NOT_FINITE", feature)
    return float(value)


def _looks_like_numeric_identifier(observed: np.ndarray) -> bool:
    """Heuristic secondary guard for high-cardinality near-unique large integer sequences (e.g. record numbers)."""
    if observed.size < 50:
        return False
    if not np.all(observed == np.floor(observed)):
        return False
    unique_count = int(np.unique(observed).size)
    if unique_count / observed.size < 0.95:
        return False
    return bool(float(np.max(np.abs(observed))) >= 10_000.0 or float(np.ptp(observed)) >= 1_000.0)


def allowed_features_for_model(model_id: str, *, registry_path: Path | None = None) -> frozenset[str]:
    """Offline read-only allow-list of declared numeric features from the model's registered envelope or image summary."""
    _valid_id(model_id, "MODEL_ID_INVALID")
    path = Path(registry_path) if registry_path is not None else (SERVING_REGISTRY_DIR / "models.json")
    if not path.is_file():
        raise MonitoringRefused("REGISTRY_MISSING", str(path))
    models = json.loads(path.read_text(encoding="utf-8")).get("models") or []
    model = next((item for item in models if item.get("model_id") == model_id), None)
    if model is None:
        raise MonitoringRefused("MODEL_UNKNOWN", model_id)
    kind = model.get("inference_input", "image_2d")
    if kind == "image_2d":
        return IMAGE_SUMMARY_FEATURES
    bundle = model.get("artifact_bundle") or {}
    env_rel = bundle.get("input_envelope_path")
    if env_rel:
        env_path = Path(env_rel) if Path(env_rel).is_absolute() else (ROOT / env_rel)
        if env_path.is_file():
            env = json.loads(env_path.read_text(encoding="utf-8"))
            fields = env.get("fields") or []
            numeric = {f["name"] for f in fields if isinstance(f, dict) and f.get("name") and f.get("type", "number") == "number"}
            if numeric:
                return frozenset(numeric)
    raise MonitoringRefused("ALLOWLIST_UNAVAILABLE", f"no declared numeric feature allow-list for {model_id}")


def _columns(rows, *, allowed_features=None, reject_id_like_integers: bool = False) -> tuple[int, dict[str, np.ndarray]]:
    """Validates rows of {feature: number or None} and returns them column-wise. Refuses before anything is computed."""
    if not isinstance(rows, (list, tuple)) or not rows or not all(isinstance(row, dict) for row in rows):
        raise MonitoringRefused("ROWS_MALFORMED", "a non-empty list of {feature: number or None} rows is required")
    allow: frozenset[str] | None = None
    if allowed_features is not None:
        if not isinstance(allowed_features, (set, frozenset, list, tuple)) or not allowed_features or not all(
                isinstance(name, str) and _SAFE_NAME.fullmatch(name) for name in allowed_features):
            raise MonitoringRefused("ALLOWLIST_INVALID", "allowed_features must be a non-empty collection of valid feature names")
        allow = frozenset(allowed_features)
    keys = {key for row in rows for key in row}
    if not all(isinstance(key, str) for key in keys):
        raise MonitoringRefused("FEATURE_NAME_INVALID", "feature names are strings")
    names = sorted(keys)
    for name in names:  # the privacy refusal comes first, so an identifier is never even validated as a feature
        if looks_like_identifier(name):
            raise MonitoringRefused("IDENTIFIER_FIELD_REFUSED", "identifier-like fields are never monitored")
    for name in names:
        if not _SAFE_NAME.fullmatch(name):
            raise MonitoringRefused("FEATURE_NAME_INVALID", repr(name))
        if allow is not None and name not in allow:
            raise MonitoringRefused("FEATURE_NOT_IN_ALLOWLIST", "feature is not in the model's declared allow-list")
    columns = {name: np.array([_number(name, row.get(name)) for row in rows], dtype=float) for name in names}
    if reject_id_like_integers:
        for values in columns.values():
            observed = values[~np.isnan(values)]
            if _looks_like_numeric_identifier(observed):
                raise MonitoringRefused("NUMERIC_IDENTIFIER_SUSPECTED", "high-cardinality integer sequence refused")
    return len(rows), columns


def image_input_summary(image) -> dict:
    """Per-image geometry and intensity statistics for drift monitoring of an image model; never the pixels themselves."""
    array = np.asarray(image, dtype=float)
    if array.ndim not in (2, 3) or array.size == 0:
        raise MonitoringRefused("IMAGE_SHAPE_INVALID", str(array.shape))
    if not np.isfinite(array).all():
        raise MonitoringRefused("VALUE_NOT_FINITE", "image")
    low, high = np.percentile(array, [1, 99])
    return {"height": int(array.shape[0]), "width": int(array.shape[1]), "channels": int(array.shape[2]) if array.ndim == 3 else 1,
            "intensity_mean": float(array.mean()), "intensity_std": float(array.std()), "intensity_p01": float(low), "intensity_p99": float(high)}


# ---- reference distributions -----------------------------------------------------------------------------------------
def _round_significant(value: float, digits: int) -> float:
    return float(f"{value:.{digits}g}")


def _counts(values: np.ndarray, edges: list[float]) -> list[int]:
    """Bin i holds edges[i-1] < v <= edges[i]; the first bin is open below and the last open above."""
    return np.bincount(np.searchsorted(np.asarray(edges, dtype=float), values, side="left"), minlength=len(edges) + 1).tolist()


def _reference_bins(observed: np.ndarray) -> tuple[list[float], list[int]]:
    digits = DRIFT_METHOD["edge_significant_digits"]
    edges = sorted({_round_significant(float(q), digits) for q in np.quantile(observed, DRIFT_METHOD["quantiles"])})
    counts = _counts(observed, edges)
    while len(counts) > 1 and min(counts) < MIN_CELL:
        small = int(np.argmin(counts))  # the first smallest bin joins its smaller neighbour (the left one on a tie)
        if small == 0:
            left = 0
        elif small == len(counts) - 1:
            left = small - 1
        else:
            left = small - 1 if counts[small - 1] <= counts[small + 1] else small
        del edges[left]
        counts[left:left + 2] = [counts[left] + counts[left + 1]]
    return edges, counts


def build_reference(model_id: str, *, checkpoint_sha256: str, rows, source_split: str, source_manifest_sha256: str,
                    envelopes: dict | None = None, allowed_features=None, reject_id_like_integers: bool = False) -> dict:
    """A reference distribution of one model's inputs. Deterministic; the store adds the version, time and record hash."""
    _valid_id(model_id, "MODEL_ID_INVALID")
    if not _is_sha256(checkpoint_sha256) or not _is_sha256(source_manifest_sha256):
        raise MonitoringRefused("SHA256_REQUIRED", "checkpoint and source manifest")
    if source_split not in REFERENCE_SPLITS:
        raise MonitoringRefused("REFERENCE_SPLIT_REFUSED", f"{source_split!r}: a reference comes from training or validation data, never the test split")
    n, columns = _columns(rows, allowed_features=allowed_features, reject_id_like_integers=reject_id_like_integers)
    envelopes = dict(envelopes or {})
    for name, envelope in envelopes.items():
        if name not in columns or not isinstance(envelope, (list, tuple)) or len(envelope) != 2:
            raise MonitoringRefused("ENVELOPE_INVALID", repr(name))
        low, high = (_number(name, bound) for bound in envelope)
        if math.isnan(low) or math.isnan(high) or not low < high:
            raise MonitoringRefused("ENVELOPE_INVALID", repr(name))
    features = {}
    for name, values in columns.items():
        observed = values[~np.isnan(values)]
        if observed.size < DRIFT_METHOD["min_reference_samples"]:
            raise MonitoringRefused("REFERENCE_TOO_SMALL", f"{name}: {observed.size} observed values, {DRIFT_METHOD['min_reference_samples']} needed")
        edges, counts = _reference_bins(observed)
        envelope = envelopes.get(name)
        features[name] = {"edges": edges, "counts": counts, "observed": int(observed.size), "missing": int(n - observed.size),
                          "envelope": [float(envelope[0]), float(envelope[1])] if envelope else None}
    return {"schema": SCHEMA_REFERENCE, "model_id": model_id, "checkpoint_sha256": checkpoint_sha256, "method": DRIFT_METHOD["version"],
            "method_sha256": DRIFT_METHOD_SHA256, "source": {"split": source_split, "manifest_sha256": source_manifest_sha256},
            "n_rows": n, "feature_schema_sha256": _sha(_canonical(sorted(features))), "features": features}


# ---- drift -----------------------------------------------------------------------------------------------------------
def _psi(reference_counts, window_counts) -> float:
    smoothing = DRIFT_METHOD["count_smoothing"]
    expected = np.asarray(reference_counts, dtype=float) + smoothing
    actual = np.asarray(window_counts, dtype=float) + smoothing
    expected /= expected.sum()
    actual /= actual.sum()
    return float(np.sum((actual - expected) * np.log(actual / expected)))


def drift_report(reference: dict, rows, *, checkpoint_sha256: str, allowed_features=None,
                 reject_id_like_integers: bool = False, suppress_small_counts: bool = False) -> dict:
    """Input drift of a window of rows against one reference. Deterministic and aggregate-only; it never acts on a model."""
    n, columns = _columns(rows, allowed_features=allowed_features, reject_id_like_integers=reject_id_like_integers)
    report = {"schema": SCHEMA_DRIFT, "model_id": reference.get("model_id"), "reference_version": reference.get("version"),
              "reference_sha256": reference.get("record_sha256"), "method": DRIFT_METHOD["version"], "n_rows": n,
              "accuracy_established": False, "automatic_action": "NONE"}
    incompatible = []
    if "version" not in reference or not _record_hash_ok(reference):
        incompatible.append("REFERENCE_NOT_REGISTERED_OR_EDITED")
    if reference.get("schema") != SCHEMA_REFERENCE or reference.get("method_sha256") != DRIFT_METHOD_SHA256:
        incompatible.append("METHOD_VERSION_MISMATCH")
    if reference.get("checkpoint_sha256") != checkpoint_sha256:
        incompatible.append("CHECKPOINT_CHANGED")
    unknown = sorted(set(columns) - set(reference.get("features") or {}))
    if unknown:
        incompatible.append("FEATURES_NOT_IN_REFERENCE: " + ", ".join(unknown))
    if incompatible:
        return {**report, "status": "INCOMPATIBLE_REFERENCE", "reasons": incompatible, "features": {}}
    if n < DRIFT_METHOD["min_window_samples"]:
        return {**report, "status": "INSUFFICIENT_SAMPLES", "reasons": [f"{n} rows, {DRIFT_METHOD['min_window_samples']} needed"], "features": {}}
    features = {}
    for name, ref in sorted(reference["features"].items()):
        values = columns.get(name, np.full(n, np.nan))
        observed = values[~np.isnan(values)]
        missing_shift = (n - observed.size) / n - ref["missing"] / (ref["observed"] + ref["missing"])
        outside = None
        outside_count = 0
        if ref["envelope"] is not None and observed.size:
            outside_count = int(np.sum((observed < ref["envelope"][0]) | (observed > ref["envelope"][1])))
            outside = float(outside_count / observed.size)
        psi, reasons = None, []
        if observed.size == 0:
            reasons.append("NO_OBSERVED_VALUES")
        elif observed.size < DRIFT_METHOD["min_window_samples"]:
            reasons.append("TOO_FEW_OBSERVED_VALUES")
        else:
            psi = _psi(ref["counts"], _counts(observed, ref["edges"]))
            if psi >= DRIFT_METHOD["psi_drift"]:
                reasons.append("PSI_DRIFT")
            elif psi >= DRIFT_METHOD["psi_suspected"]:
                reasons.append("PSI_SUSPECTED")
        if outside is not None and outside > DRIFT_METHOD["envelope_share_drift"]:
            reasons.append("OUT_OF_ENVELOPE_DRIFT")
        elif outside:
            reasons.append("OUT_OF_ENVELOPE_INPUTS")
        if observed.size and abs(missing_shift) >= DRIFT_METHOD["missing_shift_suspected"]:
            reasons.append("MISSINGNESS_SHIFT")
        level = ("DRIFT" if set(reasons) & {"NO_OBSERVED_VALUES", "PSI_DRIFT", "OUT_OF_ENVELOPE_DRIFT"}
                 else "SUSPECTED" if set(reasons) & {"PSI_SUSPECTED", "OUT_OF_ENVELOPE_INPUTS", "MISSINGNESS_SHIFT"}
                 else "INSUFFICIENT_SAMPLES" if reasons else "STABLE")
        suppressed = suppress_small_counts and (0 < outside_count < MIN_CELL)
        features[name] = {
            "status": level,
            "reasons": reasons,
            "psi": None if psi is None else round(psi, 6),
            "observed": int(observed.size),
            "missing_shift": round(missing_shift, 6),
            "out_of_envelope_share": None if (outside is None or suppressed) else round(outside, 6),
            **({"out_of_envelope_suppressed": f"<{MIN_CELL}"} if suppressed else {}),
        }
    levels = {feature["status"] for feature in features.values()}
    status = ("DRIFT_DETECTED" if "DRIFT" in levels else "DRIFT_SUSPECTED" if "SUSPECTED" in levels
              else "INSUFFICIENT_SAMPLES" if "INSUFFICIENT_SAMPLES" in levels else "NO_DRIFT_DETECTED")
    return {**report, "status": status, "reasons": sorted({reason for feature in features.values() for reason in feature["reasons"]}),
            "features": features}


def review_advice(report: dict) -> dict:
    """What a person should look at. Monitoring never rolls back, retrains or switches anything by itself."""
    advice = {"DRIFT_DETECTED": "HUMAN_REVIEW_CONSIDER_ROLLBACK", "DRIFT_SUSPECTED": "HUMAN_REVIEW", "INCOMPATIBLE_REFERENCE": "REBUILD_REFERENCE",
              "INSUFFICIENT_SAMPLES": "COLLECT_MORE_INPUTS", "NO_DRIFT_DETECTED": "NONE"}
    return {"advice": advice[report["status"]], "automatic_action": "NONE", "accuracy_established": False}


# ---- candidate versus current ----------------------------------------------------------------------------------------
def comparison_plan(plan_id: str, *, model_id: str, metric: str, higher_is_better: bool, margin: float, cohort_kind: str, seed: int,
                    resamples: int = 2000, confidence: float = 0.95, min_groups: int = 20) -> dict:
    """A comparison declared before any result is seen; the store keeps it write-once and the shadow record names its hash."""
    _valid_id(plan_id, "PLAN_ID_INVALID")
    _valid_id(model_id, "MODEL_ID_INVALID")
    if cohort_kind not in COMPARISON_COHORTS:
        raise MonitoringRefused("COHORT_NOT_FOR_COMPARISON", f"{cohort_kind!r}: the frozen test is evaluated once, in the lifecycle, never here")
    checks = (isinstance(metric, str) and bool(metric.strip()), isinstance(higher_is_better, bool),
              isinstance(margin, (int, float)) and not isinstance(margin, bool) and math.isfinite(margin) and margin >= 0,
              isinstance(seed, int) and not isinstance(seed, bool), isinstance(resamples, int) and 1000 <= resamples <= 100000,
              isinstance(confidence, float) and 0.5 < confidence < 1, isinstance(min_groups, int) and min_groups >= 10)
    if not all(checks):
        raise MonitoringRefused("PLAN_INVALID", "metric, direction, margin >= 0, integer seed, 1,000-100,000 resamples, confidence in (0.5, 1), min_groups >= 10")
    plan = {"schema": SCHEMA_PLAN, "plan_id": plan_id, "model_id": model_id, "metric": metric, "higher_is_better": higher_is_better,
            "margin": float(margin), "cohort_kind": cohort_kind, "seed": seed, "resamples": resamples, "confidence": confidence,
            "min_groups": min_groups, "bootstrap": "percentile, groups resampled with replacement (ml_training.common.bootstrap_ci draws)"}
    return {**plan, "plan_sha256": _sha(_canonical(plan))}


def _plan_hash_ok(plan: dict) -> bool:
    return plan.get("plan_sha256") == _sha(_canonical({key: value for key, value in plan.items() if key not in ("plan_sha256", "registered_utc", "record_sha256")}))


def _scores(values, n: int | None = None) -> np.ndarray:
    if not isinstance(values, (list, tuple, np.ndarray)) or len(values) == 0 or (n is not None and len(values) != n):
        raise MonitoringRefused("SCORES_INVALID", "paired score lists of equal, non-zero length are required")
    if any(value is None for value in values):
        raise MonitoringRefused("SCORES_INVALID", "a paired score is missing")
    return np.array([_number("score", value) for value in values], dtype=float)


def _group_bootstrap(differences: np.ndarray, codes: np.ndarray, *, resamples: int, seed: int, confidence: float) -> tuple[float, float]:
    """The percentile group bootstrap of ml_training.common.bootstrap_ci (same generator and draws), without importing torch."""
    rng = np.random.default_rng(seed)
    sums = np.bincount(codes, weights=differences)
    sizes = np.bincount(codes).astype(float)
    values = np.empty(resamples)
    for draw in range(resamples):
        weights = np.bincount(rng.choice(len(sums), size=len(sums), replace=True), minlength=len(sums))
        values[draw] = weights @ sums / (weights @ sizes)
    tail = 100 * (1 - confidence) / 2
    low, high = np.percentile(values, [tail, 100 - tail])
    return float(low), float(high)


def compare_paired(plan: dict, current, candidate, groups=None) -> dict:
    """Paired per-case scores of the current and candidate models on the plan's cohort.

    Positive differences favour the candidate. IMPROVED needs the interval's lower bound above the declared margin;
    REGRESSED an upper bound below zero; NOT_IMPROVED an upper bound at or below the margin; anything else is INCONCLUSIVE.
    Group keys (for example opaque patient tokens) only steer the resampling and are never stored.
    """
    if plan.get("schema") != SCHEMA_PLAN or not _plan_hash_ok(plan):
        raise MonitoringRefused("PLAN_INVALID", "the plan was edited after it was declared")
    current_scores = _scores(current)
    candidate_scores = _scores(candidate, len(current_scores))
    if groups is None:
        codes = np.arange(len(current_scores))
    else:
        if not isinstance(groups, (list, tuple)) or len(groups) != len(current_scores) or not (
                all(isinstance(g, str) and g for g in groups) or all(isinstance(g, int) and not isinstance(g, bool) for g in groups)):
            raise MonitoringRefused("GROUPS_INVALID", "one non-empty string or integer group key per case")
        codes = np.unique(np.asarray(groups), return_inverse=True)[1].ravel()
    differences = candidate_scores - current_scores if plan["higher_is_better"] else current_scores - candidate_scores
    n_groups = int(codes.max()) + 1
    result = {"schema": SCHEMA_COMPARISON, "plan_id": plan["plan_id"], "plan_sha256": plan["plan_sha256"], "metric": plan["metric"],
              "higher_is_better": plan["higher_is_better"], "orientation": "positive difference favours the candidate",
              "n_cases": int(len(differences)), "n_groups": n_groups, "current_mean": round(float(current_scores.mean()), 6),
              "candidate_mean": round(float(candidate_scores.mean()), 6), "difference": round(float(differences.mean()), 6),
              "margin": plan["margin"], "interval": None}
    if n_groups < plan["min_groups"]:
        return {**result, "status": "INSUFFICIENT_SAMPLES"}
    low, high = _group_bootstrap(differences, codes, resamples=plan["resamples"], seed=plan["seed"], confidence=plan["confidence"])
    result["interval"] = {"low": round(low, 6), "high": round(high, 6), "confidence": plan["confidence"], "resamples": plan["resamples"],
                          "seed": plan["seed"], "unit": "group" if groups is not None else "case"}
    status = ("IMPROVED" if low > plan["margin"] else "REGRESSED" if high < 0 else "NOT_IMPROVED" if high <= plan["margin"] else "INCONCLUSIVE")
    return {**result, "status": status}


def shadow_record(plan: dict, comparison: dict, *, current_checkpoint_sha256: str, candidate_checkpoint_sha256: str,
                  cohort_manifest_sha256: str, influenced_users: bool, served_outputs_from: str) -> dict:
    """A shadow comparison: the candidate ran beside the current model, and only the current model's outputs were used."""
    if influenced_users is not False:
        raise MonitoringRefused("SHADOW_INFLUENCED_USERS", "shadow outputs must never reach a user")
    if served_outputs_from != "current":
        raise MonitoringRefused("SHADOW_SERVED_CANDIDATE", "only the current model's outputs may be served during shadow")
    if not all(_is_sha256(value) for value in (current_checkpoint_sha256, candidate_checkpoint_sha256, cohort_manifest_sha256)):
        raise MonitoringRefused("SHA256_REQUIRED", "current, candidate and cohort manifest")
    if current_checkpoint_sha256 == candidate_checkpoint_sha256:
        raise MonitoringRefused("SAME_CHECKPOINT", "the candidate is the current model")
    if not _plan_hash_ok(plan) or comparison.get("schema") != SCHEMA_COMPARISON or comparison.get("plan_sha256") != plan["plan_sha256"]:
        raise MonitoringRefused("COMPARISON_NOT_FROM_THIS_PLAN")
    record = {"schema": SCHEMA_SHADOW, "model_id": plan["model_id"], "plan_id": plan["plan_id"], "plan_sha256": plan["plan_sha256"],
              "current_checkpoint_sha256": current_checkpoint_sha256, "candidate_checkpoint_sha256": candidate_checkpoint_sha256,
              "cohort": {"kind": plan["cohort_kind"], "manifest_sha256": cohort_manifest_sha256, "n_cases": comparison["n_cases"],
                         "n_groups": comparison["n_groups"]},
              "influenced_users": False, "served_outputs_from": "current", "shadow_status": "COMPLETED",
              "comparison": {key: comparison[key] for key in ("status", "metric", "higher_is_better", "current_mean", "candidate_mean",
                                                              "difference", "margin", "interval")}}
    return {**record, "record_sha256": _sha(_canonical(record))}


def _record_hash_ok(record: dict) -> bool:
    return record.get("record_sha256") == _sha(_canonical({key: value for key, value in record.items() if key != "record_sha256"}))


def lifecycle_evidence(record: dict, candidate: dict) -> dict:
    """Evidence for the lifecycle's SHADOW_EVALUATED gate, bound to one candidate record; the caller makes the transition."""
    if record.get("schema") != SCHEMA_SHADOW or not _record_hash_ok(record):
        raise MonitoringRefused("RECORD_TAMPERED", "shadow record")
    expected = (candidate.get("model_id"), candidate.get("evidence", {}).get("candidate_sha256"), candidate.get("base_checkpoint_sha256"))
    if (record["model_id"], record["candidate_checkpoint_sha256"], record["current_checkpoint_sha256"]) != expected:
        raise MonitoringRefused("SHADOW_RECORD_IS_FOR_ANOTHER_CANDIDATE")
    return {"shadow_status": record["shadow_status"], "shadow_influenced_users": record["influenced_users"],
            "shadow_record_sha256": record["record_sha256"], "shadow_comparison_status": record["comparison"]["status"],
            "suggested_lifecycle_state": SHADOW_TO_LIFECYCLE[record["comparison"]["status"]]}


# ---- store -----------------------------------------------------------------------------------------------------------
class MonitoringStore:
    """Write-once records and a hash-chained audit log. Single writer; nothing here is read by serving."""

    def __init__(self, directory: Path = DEFAULT_STORE):
        directory = Path(directory).resolve()
        if directory == SERVING_REGISTRY_DIR or directory.is_relative_to(SERVING_REGISTRY_DIR):
            raise MonitoringRefused("STORE_INSIDE_SERVING_REGISTRY", str(directory))
        self.directory = directory

    def policy(self) -> dict:
        path = self.directory / "policy.json"
        policy = {**DEFAULT_POLICY, **(json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {})}
        if policy.get("store_raw_inputs") is not False:
            raise MonitoringRefused("POLICY_RAW_INPUT_STORAGE_NOT_PERMITTED")
        if policy.get("influence_serving") is not False:
            raise MonitoringRefused("POLICY_SERVING_INFLUENCE_NOT_PERMITTED")
        return policy

    def _require_enabled(self) -> None:
        if self.policy()["enabled"] is not True:
            raise MonitoringRefused("MONITORING_DISABLED", "set enabled=true in the store policy to record drift or shadow results")

    # audit log: the same SHA-256 chain as the lifecycle's events.jsonl
    def events(self) -> list[dict]:
        return read_chained_log(self.directory / "audit.jsonl")

    def _append_event(self, event: dict) -> dict:
        return append_chained_event(self.directory / "audit.jsonl", event)

    def verify_chain(self) -> bool:
        return chained_log_intact(self.directory / "audit.jsonl")

    def _write_once(self, path: Path, record: dict, *, action: str, actor: str) -> dict:
        if path.exists():
            raise MonitoringRefused("RECORD_EXISTS", path.relative_to(self.directory).as_posix())
        record = {**record, "registered_utc": _now()}
        record["record_sha256"] = _sha(_canonical({key: value for key, value in record.items() if key != "record_sha256"}))
        _atomic_write(path, record)
        self._append_event({"utc": record["registered_utc"], "action": action, "actor": actor, "model_id": record["model_id"],
                            "object": path.relative_to(self.directory).as_posix(), "object_sha256": record["record_sha256"]})
        return record

    def _load(self, path: Path, missing_code: str) -> dict:
        if not path.is_file():
            raise MonitoringRefused(missing_code, path.relative_to(self.directory).as_posix())
        record = json.loads(path.read_text(encoding="utf-8"))
        if not _record_hash_ok(record):
            raise MonitoringRefused("RECORD_TAMPERED", path.relative_to(self.directory).as_posix())
        return record

    # references
    def _reference_dir(self, model_id: str) -> Path:
        return self.directory / "references" / _valid_id(model_id, "MODEL_ID_INVALID")

    def reference_versions(self, model_id: str) -> list[int]:
        folder = self._reference_dir(model_id)
        return sorted(int(path.stem[1:]) for path in folder.glob("v*.json")) if folder.is_dir() else []

    def register_reference(self, reference: dict, *, actor: str) -> dict:
        if reference.get("schema") != SCHEMA_REFERENCE or reference.get("method_sha256") != DRIFT_METHOD_SHA256 or "version" in reference:
            raise MonitoringRefused("REFERENCE_INVALID", "build it with build_reference under the current drift method")
        version = len(self.reference_versions(reference["model_id"])) + 1
        path = self._reference_dir(reference["model_id"]) / f"v{version:04d}.json"
        return self._write_once(path, {**reference, "version": version}, action="REGISTER_REFERENCE", actor=actor)

    def reference(self, model_id: str, version: int | None = None) -> dict:
        versions = self.reference_versions(model_id)
        if not versions:
            raise MonitoringRefused("REFERENCE_UNKNOWN", model_id)
        return self._load(self._reference_dir(model_id) / f"v{version or versions[-1]:04d}.json", "REFERENCE_UNKNOWN")

    # plans
    def register_plan(self, plan: dict, *, actor: str) -> dict:
        if plan.get("schema") != SCHEMA_PLAN or not _plan_hash_ok(plan):
            raise MonitoringRefused("PLAN_INVALID")
        return self._write_once(self.directory / "plans" / f"{_valid_id(plan['plan_id'], 'PLAN_ID_INVALID')}.json", plan,
                                action="REGISTER_PLAN", actor=actor)

    def plan(self, plan_id: str) -> dict:
        return self._load(self.directory / "plans" / f"{_valid_id(plan_id, 'PLAN_ID_INVALID')}.json", "PLAN_NOT_PREREGISTERED")

    # results (need enabled=true)
    def record_drift(self, report: dict, *, actor: str) -> dict:
        self._require_enabled()
        if report.get("schema") != SCHEMA_DRIFT:
            raise MonitoringRefused("REPORT_INVALID")
        if report["status"] != "INCOMPATIBLE_REFERENCE":
            registered = self.reference(report["model_id"], report["reference_version"])
            if registered["record_sha256"] != report["reference_sha256"]:
                raise MonitoringRefused("REFERENCE_NOT_REGISTERED")
        folder = self.directory / "drift" / _valid_id(report["model_id"], "MODEL_ID_INVALID")
        sequence = len(list(folder.glob("*.json"))) + 1 if folder.is_dir() else 1
        return self._write_once(folder / f"{sequence:06d}.json", report, action="RECORD_DRIFT", actor=actor)

    def record_shadow(self, record: dict, *, actor: str) -> dict:
        self._require_enabled()
        if record.get("schema") != SCHEMA_SHADOW or not _record_hash_ok(record):
            raise MonitoringRefused("RECORD_TAMPERED", "shadow record")
        registered = self.plan(record["plan_id"])
        if registered["plan_sha256"] != record["plan_sha256"]:
            raise MonitoringRefused("PLAN_CHANGED_AFTER_REGISTRATION")
        path = self.directory / "shadow" / f"{record['plan_id']}.json"
        if path.exists():
            raise MonitoringRefused("SHADOW_ALREADY_RECORDED", "one shadow result per pre-registered plan; a rerun needs a new plan")
        return self._write_once(path, {key: value for key, value in record.items() if key != "record_sha256"}, action="RECORD_SHADOW", actor=actor)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("status", "verify-log"))
    parser.add_argument("--store", type=Path, default=DEFAULT_STORE)
    args = parser.parse_args(argv)
    store = MonitoringStore(args.store)
    if args.command == "verify-log":
        print(json.dumps({"events": len(store.events()), "chain_intact": store.verify_chain()}))
        return 0 if store.verify_chain() else 1
    references = store.directory / "references"
    counts = {name: len(list((store.directory / name).rglob("*.json"))) if (store.directory / name).is_dir() else 0
              for name in ("plans", "drift", "shadow")}
    print(json.dumps({"policy": store.policy(), "drift_method": DRIFT_METHOD["version"],
                      "references": {path.name: store.reference_versions(path.name) for path in sorted(references.iterdir())} if references.is_dir() else {},
                      **counts, "events": len(store.events()), "chain_intact": store.verify_chain()}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
