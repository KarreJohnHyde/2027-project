"""Covariate-balance diagnostics for an exploratory inverse-propensity-weighted trial emulation (META-11).

Definitions (documented, conventional; diagnostics only, never proof of causal validity):
- Standardized mean difference (SMD) of a continuous covariate: (m1 - m0) / sqrt((v1 + v0) / 2), arm 1 = treated.
  Unadjusted: sample means and variances. Adjusted: the analysis's own normalized inverse-propensity weights
  (treated 1/p, control 1/(1-p)), weighted mean, and the reliability-weighted variance
  sum(w) / (sum(w)^2 - sum(w^2)) * sum(w (x - m)^2)  (Austin 2009, Stat Med 28:3083).
- Categorical covariate: one indicator per observed level; SMD of a proportion is (p1 - p0) / sqrt((p1(1-p1) + p0(1-p0)) / 2);
  the covariate's SMD is the level with the largest absolute value.
- A pooled standard deviation of zero gives SMD 0 when the arms agree (a constant covariate) and is undefined otherwise.
- |adjusted SMD| < 0.10 is the conventional balance diagnostic (Austin 2009; Stuart 2010, Stat Sci 25:1).
- Common support: the overlap of the two arms' propensity ranges; subjects outside it are counted.
- Extreme weight: a subject weighted more than 10 times its arm's mean weight (scale-free; concentration of weight in a
  small arm is caught by the effective sample size instead).
- Effective sample size per arm: (sum w)^2 / sum w^2; below 5 is insufficient support.
Missing covariate values are never imputed: they make balance unassessable (INSUFFICIENT_EVIDENCE)."""
from __future__ import annotations

import math

import numpy as np

BALANCE_THRESHOLD = 0.10
MIN_EFFECTIVE_SAMPLE = 5.0
EXTREME_WEIGHT_RATIO = 10.0
POOR_OVERLAP_FRACTION = 0.10
NOTICE = ("Balance on measured covariates does not address unmeasured confounding, propensity-model misspecification or "
          "measurement error. These diagnostics cannot establish a causal treatment effect.")


class BalanceInputError(ValueError):
    """Covariates that cannot be assessed as supplied (undeclared names or mixed types)."""


def _stats(x: np.ndarray, w: np.ndarray) -> tuple[float, float]:
    total, squares = float(w.sum()), float((w ** 2).sum())
    mean = float(np.dot(w, x) / total)
    denominator = total ** 2 - squares
    variance = total / denominator * float(np.dot(w, (x - mean) ** 2)) if denominator > 0 else 0.0
    return mean, variance


def _smd(mean1: float, var1: float, mean0: float, var0: float) -> float | None:
    pooled = math.sqrt((var1 + var0) / 2)
    if pooled == 0:
        return 0.0 if math.isclose(mean1, mean0) else None
    return (mean1 - mean0) / pooled


def _proportion_smd(p1: float, p0: float) -> float | None:
    return _smd(p1, p1 * (1 - p1), p0, p0 * (1 - p0))


def _weights(rows: list[dict], arm: int) -> np.ndarray:
    return np.array([1 / (r["propensity"] if arm else 1 - r["propensity"]) for r in rows], dtype=float)


def _covariate(name: str, arms: dict[int, list[dict]]) -> dict:
    values = {arm: [r["covariates"][name] for r in rows] for arm, rows in arms.items()}
    kinds = {type(v) for vs in values.values() for v in vs}
    if kinds <= {int, float}:
        result: dict = {"type": "continuous"}
        for label, weighted in (("unadjusted", False), ("adjusted", True)):
            stats = {arm: _stats(np.array(vs, dtype=float), _weights(arms[arm], arm) if weighted else np.ones(len(vs)))
                     for arm, vs in values.items()}
            result[f"smd_{label}"] = _smd(*stats[1], *stats[0])
            result[f"means_{label}"] = {"treated": stats[1][0], "comparator": stats[0][0]}
    elif kinds <= {str}:
        levels = sorted({v for vs in values.values() for v in vs})
        result = {"type": "categorical", "levels": {}}
        for label, weighted in (("unadjusted", False), ("adjusted", True)):
            per_level = {}
            for level in levels:
                share = {arm: float(np.dot(_weights(arms[arm], arm) if weighted else np.ones(len(vs)), np.array([v == level for v in vs], float))
                                    / (_weights(arms[arm], arm).sum() if weighted else len(vs))) for arm, vs in values.items()}
                per_level[level] = _proportion_smd(share[1], share[0])
                result["levels"].setdefault(level, {})[f"smd_{label}"] = per_level[level]
            defined = [abs(s) for s in per_level.values() if s is not None]
            result[f"smd_{label}"] = None if len(defined) < len(per_level) else max(defined, default=0.0)
    else:
        raise BalanceInputError(f"COVARIATE_TYPE_INCONSISTENT:{name}")
    adjusted, unadjusted = result["smd_adjusted"], result["smd_unadjusted"]
    result["balanced"] = adjusted is not None and abs(adjusted) < BALANCE_THRESHOLD
    result["change"] = (None if adjusted is None or unadjusted is None else
                        "IMPROVED" if abs(adjusted) < abs(unadjusted) else "WORSENED" if abs(adjusted) > abs(unadjusted) else "UNCHANGED")
    return result


def covariate_balance(rows: list[dict], confounders: list[str]) -> dict:
    """Diagnostics for the analysis rows (each with treatment, propensity and optional covariates)."""
    supplied = [r for r in rows if r.get("covariates")]
    base = {"threshold_abs_smd": BALANCE_THRESHOLD, "method": "NORMALIZED_INVERSE_PROPENSITY_WEIGHTING (same weights as the estimate)",
            "propensity_provenance": "SUPPLIED_UNVERIFIED", "covariate_provenance": "SUPPLIED_UNVERIFIED", "notice": NOTICE}
    if not supplied:
        return {**base, "state": "NOT_SUPPLIED", "reasons": ["NO_COVARIATE_VALUES_SUPPLIED"]}
    undeclared = sorted({name for r in supplied for name in r["covariates"]} - set(confounders))
    if undeclared:
        raise BalanceInputError("UNDECLARED_COVARIATE:" + ",".join(undeclared))
    arms = {arm: [r for r in rows if r["treatment"] == arm] for arm in (0, 1)}
    reasons: list[str] = []
    missing = {name: sum(1 for r in rows if (r.get("covariates") or {}).get(name) is None) for name in confounders}
    if any(missing.values()):
        reasons.append("MISSING_COVARIATE_VALUES_NOT_IMPUTED")
    propensity = {arm: [r["propensity"] for r in arms[arm]] for arm in (0, 1)}
    low, high = max(min(p) for p in propensity.values()), min(max(p) for p in propensity.values())
    outside = sum(1 for r in rows if not low <= r["propensity"] <= high) if low <= high else len(rows)
    overlap = {"common_support": [low, high] if low <= high else None, "subjects_outside_common_support": outside,
               "propensity_range": {("treated" if arm else "comparator"): [min(p), max(p)] for arm, p in propensity.items()}}
    if low > high or outside / len(rows) > POOR_OVERLAP_FRACTION:
        reasons.append("POOR_PROPENSITY_OVERLAP")
    weights = {}
    for arm in (0, 1):
        w = _weights(arms[arm], arm)
        ess = float(w.sum() ** 2 / np.dot(w, w))
        share, ratio = float(w.max() / w.sum()), float(w.max() / w.mean())
        weights["treated" if arm else "comparator"] = {"effective_sample_size": ess, "largest_weight_share": share, "largest_weight_to_mean": ratio,
                                                       "maximum_weight": float(w.max())}
        if ess < MIN_EFFECTIVE_SAMPLE:
            reasons.append("INSUFFICIENT_EFFECTIVE_SAMPLE_SIZE")
        if ratio > EXTREME_WEIGHT_RATIO:
            reasons.append("EXTREME_WEIGHTS")
    result = {**base, "overlap": overlap, "weights": weights, "missing_values": missing}
    if "MISSING_COVARIATE_VALUES_NOT_IMPUTED" in reasons:
        return {**result, "state": "INSUFFICIENT_EVIDENCE", "reasons": sorted(set(reasons)), "covariates": None}
    covariates = {name: _covariate(name, arms) for name in confounders}
    result["covariates"] = covariates
    if any(not item["balanced"] for item in covariates.values()):
        reasons.append("RESIDUAL_IMBALANCE_AFTER_WEIGHTING")
    if "RESIDUAL_IMBALANCE_AFTER_WEIGHTING" in reasons:
        state = "RESIDUAL_IMBALANCE"
    elif reasons:
        state = "INSUFFICIENT_EVIDENCE"
    else:
        state = "BALANCE_DEMONSTRATED_UNDER_DIAGNOSTICS"
    return {**result, "state": state, "reasons": sorted(set(reasons))}
