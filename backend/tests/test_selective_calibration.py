"""META-03: fitted calibration, risk-coverage and abstention thresholds (synthetic data only, no model or patient data)."""
import numpy as np
import pytest

from app.services.calibration_service import (apply_isotonic, apply_temperature_scaling, fit_isotonic, fit_temperature,
                                              risk_coverage_curve, select_abstention_threshold, selective_outcome)


def _sampled(temperature: float, n: int = 4000, classes: int = 3, seed: int = 7):
    rng = np.random.default_rng(seed)
    logits = rng.normal(0, 3, size=(n, classes))
    probabilities = apply_temperature_scaling(logits, temperature)
    labels = np.array([rng.choice(classes, p=row) for row in probabilities])
    return logits, labels


def test_fitted_temperature_recovers_the_generating_temperature_and_lowers_nll():
    logits, labels = _sampled(2.0)
    fit = fit_temperature(logits, labels)
    assert abs(fit["temperature"] - 2.0) < 0.2 and not fit["at_bound"]
    assert fit["nll_after"] < fit["nll_before"]


def test_fit_temperature_refuses_malformed_inputs():
    logits, labels = _sampled(1.0, n=10)
    for bad_logits, bad_labels in ((logits[:, :1], labels), (logits, labels[:-1]), (logits, labels + 5),
                                   (logits, labels + 0.5), (logits[:1], labels[:1])):
        with pytest.raises(ValueError):
            fit_temperature(bad_logits, bad_labels)


def test_isotonic_pools_violators_and_ties_and_is_order_independent():
    fit = fit_isotonic(np.array([1.0, 2.0, 3.0, 4.0]), np.array([1, 0, 1, 1]))
    assert [b["value"] for b in fit["blocks"]] == [0.5, 1.0, 1.0]  # only strict violations are pooled
    assert fit["blocks"][0] == {"low": 1.0, "high": 2.0, "value": 0.5, "weight": 2}
    ties = fit_isotonic(np.array([1.0, 1.0, 2.0]), np.array([0, 1, 1]))
    assert ties == fit_isotonic(np.array([2.0, 1.0, 1.0]), np.array([1, 1, 0]))
    assert [b["value"] for b in ties["blocks"]] == [0.5, 1.0]


def test_isotonic_output_is_monotone_bounded_and_does_not_extrapolate():
    rng = np.random.default_rng(3)
    scores = rng.uniform(size=500)
    labels = (rng.uniform(size=500) < scores).astype(float)
    model = fit_isotonic(scores, labels)
    grid = np.linspace(-1, 2, 301)
    calibrated = apply_isotonic(model, grid)
    assert np.all(np.diff(calibrated) >= 0) and calibrated.min() >= 0 and calibrated.max() <= 1
    assert calibrated[0] == model["blocks"][0]["value"] and calibrated[-1] == model["blocks"][-1]["value"]


def test_risk_coverage_points_and_aurc_are_exact():
    curve = risk_coverage_curve(np.array([0.9, 0.8, 0.7, 0.6]), np.array([1, 1, 0, 1]))
    assert [(p["coverage"], round(p["selective_risk"], 6)) for p in curve["points"]] == [
        (0.25, 0.0), (0.5, 0.0), (0.75, round(1 / 3, 6)), (1.0, 0.25)]
    assert curve["aurc"] == pytest.approx((0 + 0 + 1 / 3 + 0.25) / 4)
    assert curve["full_coverage_risk"] == 0.25


def test_tied_confidences_are_accepted_together():
    curve = risk_coverage_curve(np.array([0.9, 0.9, 0.5]), np.array([1, 0, 1]))
    assert [p["accepted"] for p in curve["points"]] == [2, 3]
    assert curve["aurc"] == pytest.approx((2 / 3) * 0.5 + (1 / 3) * (1 / 3))


def test_abstention_threshold_is_conservative_and_abstains_when_no_threshold_qualifies():
    confidences = np.concatenate([np.linspace(0.95, 0.99, 300), np.linspace(0.3, 0.5, 100)])
    correctness = np.concatenate([np.ones(300), np.zeros(100)])
    chosen = select_abstention_threshold(confidences, correctness, target_risk=0.05)
    # Bonferroni over the fixed 100-point grid: admits the single 0.50 error, not the bulk of the errors below it.
    assert chosen["status"] == "THRESHOLD_SELECTED" and chosen["procedure"] == "bonferroni" and chosen["grid_size"] == 100
    assert chosen["threshold"] == 0.5 and chosen["coverage"] == 301 / 400
    assert chosen["selective_risk"] <= chosen["risk_upper_bound"] <= 0.05
    assert selective_outcome(confidences, correctness, chosen["threshold"])["coverage"] == chosen["coverage"]
    # A zero-risk target can never be bounded from finite data; all-wrong data never qualifies either.
    assert select_abstention_threshold(confidences, correctness, target_risk=0.0)["status"] == "ABSTAIN_ALL"
    assert select_abstention_threshold(confidences, np.zeros(400), target_risk=0.5)["status"] == "ABSTAIN_ALL"
    # Too few inputs for the bound to reach the target: abstain rather than trust a small perfect sample.
    assert select_abstention_threshold(np.array([0.9, 0.8]), np.array([1, 1]), target_risk=0.05)["status"] == "ABSTAIN_ALL"


def test_thresholds_come_only_from_the_grid_fixed_in_advance_never_from_the_data():
    from app.services.calibration_service import DEFAULT_THRESHOLD_GRID

    rng = np.random.default_rng(11)
    confidences = rng.uniform(0.5, 1.0, size=2000)
    correctness = (rng.uniform(size=2000) < confidences).astype(float)
    chosen = select_abstention_threshold(confidences, correctness, target_risk=0.15)
    assert chosen["status"] == "THRESHOLD_SELECTED" and chosen["threshold"] in DEFAULT_THRESHOLD_GRID
    custom = select_abstention_threshold(confidences, correctness, target_risk=0.15, thresholds=(0.9, 0.8, 0.7))
    assert custom["threshold"] in (0.9, 0.8, 0.7) and custom["grid_size"] == 3
    for bad in ((), (1.5,), (-0.1, 0.5)):
        with pytest.raises(ValueError):
            select_abstention_threshold(confidences, correctness, target_risk=0.15, thresholds=bad)
    with pytest.raises(ValueError):
        select_abstention_threshold(confidences, correctness, target_risk=0.15, procedure="best_looking")


def test_fixed_sequence_stops_at_the_first_threshold_it_cannot_reject():
    confidences = np.concatenate([np.full(400, 0.95), np.full(400, 0.75), np.full(50, 0.55)])
    correctness = np.concatenate([np.ones(400), np.ones(360), np.zeros(40), np.zeros(50)])
    grid = (0.9, 0.7, 0.5)
    sequence = select_abstention_threshold(confidences, correctness, target_risk=0.05, thresholds=grid,
                                           procedure="fixed_sequence")
    assert sequence["threshold"] == 0.9 and sequence["thresholds_tested"] == 2  # 0.7 fails, so 0.5 is never tested
    # Starting where almost nothing is accepted ends the sequence at once: strict, therefore valid.
    early = select_abstention_threshold(confidences, correctness, target_risk=0.05, thresholds=(0.99, 0.9),
                                        procedure="fixed_sequence", min_accepted=10)
    assert early["status"] == "ABSTAIN_ALL" and early["thresholds_tested"] == 1


def test_selective_outcome_reports_a_fixed_threshold_on_evaluation_data():
    outcome = selective_outcome(np.array([0.9, 0.6, 0.4]), np.array([1, 0, 1]), 0.5)
    assert outcome == {"n": 3, "accepted": 2, "coverage": 2 / 3, "selective_risk": 0.5}
    assert selective_outcome(np.array([0.9]), np.array([1]), None) == {"n": 1, "accepted": 0, "coverage": 0.0,
                                                                        "selective_risk": None}
    with pytest.raises(ValueError):
        selective_outcome(np.array([1.5]), np.array([1]), 0.5)


def test_platt_scaling_recovers_the_generating_parameters_and_stays_finite_on_separable_data():
    from app.services.calibration_service import apply_platt, fit_platt

    rng = np.random.default_rng(3)
    scores = rng.normal(size=20000)
    labels = (rng.random(20000) < 1 / (1 + np.exp(-(1.5 * scores - 0.5)))).astype(float)
    fit = fit_platt(scores, labels)
    assert fit["a"] == pytest.approx(1.5, abs=0.08) and fit["b"] == pytest.approx(-0.5, abs=0.06)
    assert fit["nll_after"] < fit["nll_before"]
    separable = fit_platt(np.array([-2.0, -1.0, 1.0, 2.0]), np.array([0, 0, 1, 1]))
    probabilities = apply_platt(separable, np.array([-2.0, 2.0]))
    assert 0 < probabilities[0] < 0.5 < probabilities[1] < 1
    with pytest.raises(ValueError, match="both outcomes"):
        fit_platt(np.array([0.1, 0.2]), np.array([1, 1]))


def test_platt_scaling_refuses_a_fit_that_did_not_converge(monkeypatch):
    import scipy.optimize

    from app.services.calibration_service import fit_platt

    real = scipy.optimize.minimize
    monkeypatch.setattr(scipy.optimize, "minimize", lambda *args, **kwargs: real(*args, **{**kwargs, "options": {"maxiter": 1}}))
    with pytest.raises(ValueError, match="did not converge"):
        fit_platt(np.array([-200.0, -90.0, 10.0, 40.0, 300.0]), np.array([0, 1, 0, 1, 1]))
