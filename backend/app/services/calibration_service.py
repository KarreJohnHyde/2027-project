"""
Probability Calibration and Metric Evaluation Module for MedTwin.
Implements Section VI-F (Equation 15) of the IEEE manuscript.

Implemented here:
- Brier Score (BS) (Eq. 15a) and Expected Calibration Error (ECE) (Eq. 15b).
- ``apply_temperature_scaling``: applies a GIVEN temperature; it fits nothing.
- ``fit_temperature``: fits T by minimising multiclass NLL on a reserved development split.
- ``fit_isotonic`` / ``apply_isotonic``: binary isotonic calibration (pool-adjacent-violators), fitted on development data.
- ``fit_platt`` / ``apply_platt``: binary Platt scaling of a logit, fitted on development data.
- ``risk_coverage_curve``: selective risk against coverage, with a tie-aware AURC.
- ``select_abstention_threshold``: a threshold from a grid fixed in advance, chosen by fixed-sequence (default) or
  Bonferroni testing of one-sided Clopper-Pearson bounds on selective risk against a predeclared target (Learn-then-Test
  style). If none passes, it abstains on everything. ``selective_outcome`` reports coverage and risk on separate
  evaluation data.

Every fitting function is for development data. Fitting a calibrator or choosing a threshold on the evaluation or
held-out split invalidates that split. The serving path uses this module only through ``calibration_artifacts``, which
applies a calibrator only from an owner-approved artifact for the served checkpoint.
"""

from typing import Dict, Any, List, Optional, Tuple
import numpy as np


def _finite_array(value: np.ndarray, name: str) -> np.ndarray:
    try:
        if np.iscomplexobj(value):
            raise ValueError(f"{name} must contain real values.")
        array = np.asarray(value, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a numeric array.") from exc
    if array.size == 0 or array.ndim == 0 or not np.all(np.isfinite(array)):
        raise ValueError(f"{name} must be a nonempty finite array.")
    return array


def compute_brier_score(
    probabilities: np.ndarray, ground_truth: np.ndarray, *, multiclass: bool = False
) -> float:
    """
    Mean squared probability error for binary or multilabel observations.

    The default preserves the existing elementwise mean (including class averaging
    for 2-D multilabel inputs). With ``multiclass=True``, require N x C normalized
    probabilities and one-hot truth and return the conventional mean of each row's
    SUM of class errors (range 0..2). Class indices must be encoded explicitly;
    broadcasting targets is refused. These definitions must not be mixed in reports.
    """
    probabilities = _finite_array(probabilities, "probabilities")
    ground_truth = _finite_array(ground_truth, "ground_truth")
    if probabilities.shape != ground_truth.shape or probabilities.ndim not in (1, 2):
        raise ValueError("probabilities and ground_truth must have identical 1-D or 2-D shapes.")
    if np.any((probabilities < 0) | (probabilities > 1)):
        raise ValueError("probabilities must be in [0, 1].")
    if not np.all((ground_truth == 0) | (ground_truth == 1)):
        raise ValueError("ground_truth must contain binary indicators.")
    squared_error = (probabilities - ground_truth) ** 2
    if multiclass:
        if probabilities.ndim != 2 or probabilities.shape[1] < 2:
            raise ValueError("Multiclass Brier requires N x C arrays with at least two classes.")
        if not np.allclose(probabilities.sum(axis=1), 1.0, atol=1e-7, rtol=0) or not np.all(ground_truth.sum(axis=1) == 1):
            raise ValueError("Multiclass probabilities must sum to one and truth must be one-hot.")
        return float(squared_error.sum(axis=1).mean())
    return float(squared_error.mean())


def compute_expected_calibration_error(
    confidences: np.ndarray,
    correctness: np.ndarray,
    num_bins: int = 10
) -> Tuple[float, List[Dict[str, Any]]]:
    """
    Top-label/decision ECE for aligned 1-D confidence and binary correctness.

    Bins are [0, 1/B], (1/B, 2/B], ..., ((B-1)/B, 1]. Every observation,
    including confidence exactly zero or one, contributes exactly once. For a
    multiclass model, callers must explicitly choose top-label confidences and
    corresponding correctness (or evaluate each class separately); no flattening
    or implicit averaging of class probabilities is performed.
    """
    confidences = _finite_array(confidences, "confidences")
    correctness = _finite_array(correctness, "correctness")
    if confidences.ndim != 1 or confidences.shape != correctness.shape:
        raise ValueError("confidences and correctness must have identical 1-D shapes.")
    if np.any((confidences < 0) | (confidences > 1)):
        raise ValueError("confidences must be in [0, 1].")
    if not np.all((correctness == 0) | (correctness == 1)):
        raise ValueError("correctness must contain binary indicators.")
    if isinstance(num_bins, (bool, np.bool_)) or not isinstance(num_bins, (int, np.integer)) or num_bins < 1:
        raise ValueError("num_bins must be a positive integer.")
    bin_boundaries = np.linspace(0, 1, num_bins + 1)
    ece = 0.0
    bin_stats = []

    for i in range(num_bins):
        bin_lower = bin_boundaries[i]
        bin_upper = bin_boundaries[i + 1]

        # Samples in current bin S_b
        in_bin = ((confidences >= bin_lower) if i == 0 else (confidences > bin_lower)) & (confidences <= bin_upper)
        prop_in_bin = np.mean(in_bin)

        if prop_in_bin > 0:
            acc_in_bin = float(np.mean(correctness[in_bin]))
            conf_in_bin = float(np.mean(confidences[in_bin]))
            bin_error = abs(acc_in_bin - conf_in_bin)
            ece += bin_error * prop_in_bin

            bin_stats.append({
                "bin_index": i + 1,
                "range": [round(float(bin_lower), 2), round(float(bin_upper), 2)],
                "count": int(np.sum(in_bin)),
                "accuracy": round(acc_in_bin, 4),
                "confidence": round(conf_in_bin, 4),
                "calibration_gap": round(bin_error, 4)
            })

    return float(ece), bin_stats


def apply_temperature_scaling(logits: np.ndarray, temperature: float = 1.25) -> np.ndarray:
    """
    Apply multiclass softmax(z / T); this does not fit a calibrator.

    The historical default is retained for API compatibility, not as a learned
    calibration parameter. Use a temperature fitted on reserved development data.
    This function is not a sigmoid/multilabel calibrator.
    """
    logits = _finite_array(logits, "logits")
    if logits.ndim not in (1, 2) or logits.shape[-1] < 2:
        raise ValueError("logits must have a class axis of at least two classes (C or N x C).")
    if isinstance(temperature, (bool, np.bool_)) or not np.isscalar(temperature):
        raise ValueError("Temperature parameter T must be a finite positive scalar.")
    try:
        temperature = float(temperature)
    except (TypeError, ValueError) as exc:
        raise ValueError("Temperature parameter T must be a finite positive scalar.") from exc
    if not np.isfinite(temperature) or temperature <= 0:
        raise ValueError("Temperature parameter T must be a finite positive scalar.")
    # Center before dividing: tiny positive T cannot overflow the winning logit.
    # Finite extreme negative differences may reach -inf and correctly exponentiate to 0.
    with np.errstate(over="ignore", under="ignore"):
        scaled_logits = (logits - np.max(logits, axis=-1, keepdims=True)) / temperature
        exp_scaled = np.exp(scaled_logits)
    probs = exp_scaled / np.sum(exp_scaled, axis=-1, keepdims=True)
    return probs


def _binary_pair(confidences: np.ndarray, correctness: np.ndarray, *, scores_in_unit: bool = True) -> Tuple[np.ndarray, np.ndarray]:
    confidences = _finite_array(confidences, "confidences")
    correctness = _finite_array(correctness, "correctness")
    if confidences.ndim != 1 or confidences.shape != correctness.shape:
        raise ValueError("confidences and correctness must have identical 1-D shapes.")
    if scores_in_unit and np.any((confidences < 0) | (confidences > 1)):
        raise ValueError("confidences must be in [0, 1].")
    if not np.all((correctness == 0) | (correctness == 1)):
        raise ValueError("correctness must contain binary indicators.")
    return confidences, correctness


def _multiclass_nll(logits: np.ndarray, labels: np.ndarray, temperature: float) -> float:
    scaled = logits / temperature
    shifted = scaled - scaled.max(axis=1, keepdims=True)
    log_norm = np.log(np.exp(shifted).sum(axis=1))
    return float(np.mean(log_norm - shifted[np.arange(len(labels)), labels]))


def fit_temperature(logits: np.ndarray, labels: np.ndarray, *, bounds: Tuple[float, float] = (0.05, 20.0)) -> Dict[str, Any]:
    """Fit a single temperature T on a reserved DEVELOPMENT split by minimising mean multiclass negative log-likelihood.

    ``logits`` is N x C (C >= 2); ``labels`` holds integer classes 0..C-1. The search is over log T within ``bounds``;
    ``at_bound`` flags a fit that hit an edge (usually too little data or a degenerate split). The returned T is meant for
    ``apply_temperature_scaling``.
    """
    from scipy.optimize import minimize_scalar

    logits = _finite_array(logits, "logits")
    labels = _finite_array(labels, "labels")
    if logits.ndim != 2 or logits.shape[1] < 2 or labels.ndim != 1 or len(labels) != len(logits) or len(labels) < 2:
        raise ValueError("fit_temperature needs N x C logits (C >= 2, N >= 2) and N integer labels.")
    if not np.all(labels == np.round(labels)) or labels.min() < 0 or labels.max() >= logits.shape[1]:
        raise ValueError("labels must be integer class indices within the logit columns.")
    low, high = bounds
    if not (0 < low < 1 < high):
        raise ValueError("bounds must satisfy 0 < low < 1 < high.")
    labels = labels.astype(np.int64)
    result = minimize_scalar(lambda log_t: _multiclass_nll(logits, labels, float(np.exp(log_t))),
                             bounds=(np.log(low), np.log(high)), method="bounded", options={"xatol": 1e-6})
    temperature = float(np.exp(result.x))
    edge = 1e-3 * (np.log(high) - np.log(low))
    return {"temperature": temperature, "nll_before": _multiclass_nll(logits, labels, 1.0),
            "nll_after": _multiclass_nll(logits, labels, temperature), "n": int(len(labels)),
            "at_bound": bool(result.x <= np.log(low) + edge or result.x >= np.log(high) - edge)}


def fit_isotonic(scores: np.ndarray, labels: np.ndarray) -> Dict[str, Any]:
    """Binary isotonic calibration by pool-adjacent-violators, fitted on DEVELOPMENT data.

    Tied scores are pooled first, so the fit does not depend on input order. Returns non-decreasing blocks
    ``[{"low", "high", "value", "weight"}]`` over the score axis; ``apply_isotonic`` evaluates them.
    """
    scores, labels = _binary_pair(scores, labels, scores_in_unit=False)
    order = np.argsort(scores, kind="stable")
    scores, labels = scores[order], labels[order]
    unique, start = np.unique(scores, return_index=True)
    counts = np.diff(np.append(start, len(scores)))
    sums = np.add.reduceat(labels, start)
    blocks: List[List[float]] = []  # [low, high, label_sum, weight]
    for value, total, weight in zip(unique, sums, counts):
        blocks.append([float(value), float(value), float(total), float(weight)])
        while len(blocks) > 1 and blocks[-2][2] / blocks[-2][3] > blocks[-1][2] / blocks[-1][3]:
            low, _, total_a, weight_a = blocks[-2]
            _, high, total_b, weight_b = blocks.pop()
            blocks[-1] = [low, high, total_a + total_b, weight_a + weight_b]
    return {"method": "isotonic-pav", "n": int(len(scores)),
            "blocks": [{"low": b[0], "high": b[1], "value": b[2] / b[3], "weight": int(b[3])} for b in blocks]}


def apply_isotonic(model: Dict[str, Any], scores: np.ndarray) -> np.ndarray:
    """Step function from ``fit_isotonic``: each score takes the value of the last block starting at or below it.
    Scores below the fitted range take the first block's value (no extrapolation beyond the fitted values)."""
    scores = _finite_array(scores, "scores")
    lows = np.array([block["low"] for block in model["blocks"]])
    values = np.array([block["value"] for block in model["blocks"]])
    return values[np.clip(np.searchsorted(lows, scores, side="right") - 1, 0, len(values) - 1)]


def fit_platt(scores: np.ndarray, labels: np.ndarray) -> Dict[str, Any]:
    """Binary Platt scaling, sigmoid(a * score + b), fitted on DEVELOPMENT data.

    ``scores`` are logits (for two classes: the positive minus the negative logit). Platt's smoothed targets keep the fit
    finite when the classes separate perfectly.
    """
    from scipy.optimize import minimize

    scores, labels = _binary_pair(scores, labels, scores_in_unit=False)
    positives = float(labels.sum())
    negatives = len(labels) - positives
    if not positives or not negatives:
        raise ValueError("fit_platt needs both outcomes.")
    targets = np.where(labels == 1, (positives + 1) / (positives + 2), 1 / (negatives + 2))

    def nll(parameters, truth):
        z = parameters[0] * scores + parameters[1]
        return float(np.mean(np.logaddexp(0, z) - truth * z))

    def gradient(parameters, truth):
        error = apply_platt({"a": parameters[0], "b": parameters[1]}, scores) - truth
        return np.array([np.mean(error * scores), np.mean(error)])

    result = minimize(nll, np.array([1.0, 0.0]), args=(targets,), jac=gradient, method="BFGS")
    if not result.success:
        raise ValueError(f"Platt scaling did not converge: {result.message}")
    a, b = result.x
    return {"a": float(a), "b": float(b), "n": int(len(labels)), "nll_before": nll((1.0, 0.0), labels), "nll_after": nll((a, b), labels)}


def apply_platt(model: Dict[str, Any], scores: np.ndarray) -> np.ndarray:
    """sigmoid(a * score + b) with the parameters from ``fit_platt``."""
    return np.exp(-np.logaddexp(0, -(model["a"] * _finite_array(scores, "scores") + model["b"])))


def risk_coverage_curve(confidences: np.ndarray, correctness: np.ndarray) -> Dict[str, Any]:
    """Selective risk (error rate among accepted inputs) at every confidence threshold, accepting confidence >= t.

    Tied confidences are accepted or refused together, so each curve point is a reachable operating point. AURC is
    the tie-aware area: each threshold's selective risk weighted by the share of inputs it adds.
    """
    confidences, correctness = _binary_pair(confidences, correctness)
    n = len(confidences)
    order = np.argsort(-confidences, kind="stable")
    sorted_conf, errors = confidences[order], 1.0 - correctness[order]
    cumulative_errors = np.cumsum(errors)
    points, aurc, previous = [], 0.0, 0
    for threshold in np.unique(sorted_conf)[::-1]:
        accepted = int(np.searchsorted(-sorted_conf, -threshold, side="right"))
        risk = float(cumulative_errors[accepted - 1] / accepted)
        aurc += risk * (accepted - previous) / n
        previous = accepted
        points.append({"threshold": float(threshold), "accepted": accepted, "coverage": accepted / n,
                       "selective_risk": risk})
    return {"n": n, "full_coverage_risk": float(errors.mean()), "aurc": float(aurc), "points": points}


DEFAULT_THRESHOLD_GRID = tuple(round(1 - i / 100, 2) for i in range(1, 101))  # 0.99, 0.98, ..., 0.00 (fixed in advance)


def select_abstention_threshold(confidences: np.ndarray, correctness: np.ndarray, *, target_risk: float,
                                delta: float = 0.05, min_accepted: int = 1,
                                thresholds: Tuple[float, ...] = DEFAULT_THRESHOLD_GRID,
                                procedure: str = "bonferroni") -> Dict[str, Any]:
    """Choose an abstention threshold on a DEVELOPMENT threshold split with a risk guarantee (Learn-then-Test style).

    For each threshold t in a grid FIXED BEFORE SEEING THE DATA, test H_t: selective risk(t) > target_risk with the
    one-sided Clopper-Pearson bound on the errors among the k accepted inputs. Two procedures control the chance of
    choosing any threshold whose true selective risk exceeds the target at ``delta``:

    - ``bonferroni`` (default): every grid threshold is tested at delta / len(grid); the passing threshold with the
      largest coverage is chosen. Each test is exact given its own accepted count, and the family is fixed in advance.
    - ``fixed_sequence``: thresholds are tested from most to least conservative at level delta, stopping at the first
      that is not rejected, including one with fewer than ``min_accepted`` inputs. That strict stopping rule is what
      makes it valid without a correction. It loses power when the grid starts where almost nothing is accepted, so
      start the grid where enough inputs are accepted (decided before seeing the data). Skipping low-count thresholds
      instead would make the sequence data-dependent.

    Assumptions behind the bound:
    - the threshold split and the data the threshold is later applied to are exchangeable (no distribution shift);
    - given k accepted inputs at a fixed t, their errors are Binomial(k, risk(t));
    - the grid does not depend on the threshold split. Thresholds read off the split's own confidence values would make
      the family data-dependent and void the guarantee, which is why the grid is an argument fixed in advance.

    If no threshold passes, the result is ABSTAIN_ALL (threshold None). That is a safe refusal, not a strict-target pass,
    and coverage of valid inputs is reported separately. Report the chosen threshold's coverage and risk on separate
    evaluation data with ``selective_outcome``; development figures are optimistic by construction.
    """
    from scipy.stats import beta

    if not (0 <= target_risk < 1) or not (0 < delta < 1) or min_accepted < 1:
        raise ValueError("target_risk must be in [0, 1), delta in (0, 1) and min_accepted >= 1.")
    if procedure not in ("fixed_sequence", "bonferroni"):
        raise ValueError("procedure must be 'fixed_sequence' or 'bonferroni'.")
    grid = sorted({float(t) for t in thresholds}, reverse=True)
    if not grid or any(not 0 <= t <= 1 for t in grid):
        raise ValueError("thresholds must be a nonempty grid within [0, 1].")
    confidences, correctness = _binary_pair(confidences, correctness)
    level = delta if procedure == "fixed_sequence" else delta / len(grid)
    chosen, tested = None, 0
    for t in grid:
        accepted = confidences >= t
        k = int(accepted.sum())
        tested += 1
        if k < min_accepted:
            if procedure == "fixed_sequence":
                break  # cannot be rejected, so the sequence ends here
            continue
        e = int(k - correctness[accepted].sum())
        upper = 1.0 if e >= k else float(beta.ppf(1 - level, e + 1, k - e))
        if upper <= target_risk:
            if chosen is None or k > chosen["accepted"]:
                chosen = {"threshold": t, "accepted": k, "coverage": k / len(confidences), "selective_risk": e / k,
                          "risk_upper_bound": upper}
        elif procedure == "fixed_sequence":
            break
    base = {"target_risk": target_risk, "delta": delta, "procedure": procedure, "grid_size": len(grid),
            "thresholds_tested": tested, "n": int(len(confidences))}
    if chosen is None:
        return {**base, "status": "ABSTAIN_ALL", "threshold": None, "coverage": 0.0, "selective_risk": None,
                "risk_upper_bound": None}
    return {**base, "status": "THRESHOLD_SELECTED", "threshold": chosen["threshold"], "coverage": chosen["coverage"],
            "selective_risk": chosen["selective_risk"], "risk_upper_bound": chosen["risk_upper_bound"]}


def selective_outcome(confidences: np.ndarray, correctness: np.ndarray, threshold: Optional[float]) -> Dict[str, Any]:
    """Coverage and selective risk of a FIXED threshold on evaluation data (threshold None = abstain on everything)."""
    confidences, correctness = _binary_pair(confidences, correctness)
    accepted = np.zeros(len(confidences), dtype=bool) if threshold is None else confidences >= threshold
    count = int(accepted.sum())
    return {"n": int(len(confidences)), "accepted": count, "coverage": count / len(confidences),
            "selective_risk": None if count == 0 else float(1.0 - correctness[accepted].mean())}
