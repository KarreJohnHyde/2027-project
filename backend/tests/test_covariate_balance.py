"""META-11 covariate-balance diagnostics on synthetic trial rows: the definitions, every state, and the trial-analysis
route (which stays an exploratory association and never recommends a treatment)."""

import math

import numpy as np
import pytest

from app.services.covariate_balance import BalanceInputError, covariate_balance


def rows(n=10, propensity=lambda i, arm: 0.5, covariates=lambda i, arm: None):
    out = []
    for i in range(n):
        arm = int(i >= n // 2)
        row = {"subject": f"s-{i}", "treatment": arm, "outcome": arm, "propensity": propensity(i, arm)}
        values = covariates(i, arm)
        if values is not None:
            row["covariates"] = values
        out.append(row)
    return out


def test_no_covariates_is_reported_as_not_supplied():
    result = covariate_balance(rows(), ["age"])
    assert result["state"] == "NOT_SUPPLIED"


def test_identical_arms_are_balanced_under_the_diagnostics():
    result = covariate_balance(rows(covariates=lambda i, arm: {"age": float(i % 5)}), ["age"])
    assert result["state"] == "BALANCE_DEMONSTRATED_UNDER_DIAGNOSTICS"
    assert result["covariates"]["age"]["smd_unadjusted"] == pytest.approx(0) and result["covariates"]["age"]["balanced"]
    assert "unmeasured confounding" in result["notice"]


def test_the_unadjusted_smd_matches_the_textbook_formula():
    data = rows(covariates=lambda i, arm: {"age": float(i)})
    treated, comparator = np.arange(5, 10, dtype=float), np.arange(0, 5, dtype=float)
    expected = (treated.mean() - comparator.mean()) / math.sqrt((treated.var(ddof=1) + comparator.var(ddof=1)) / 2)
    result = covariate_balance(data, ["age"])
    assert result["covariates"]["age"]["smd_unadjusted"] == pytest.approx(expected)
    assert result["state"] == "RESIDUAL_IMBALANCE"


def _confounded(propensity_by_age):
    """Age 1: 8 subjects, 2 treated. Age 2: 8 subjects, 6 treated. The true propensities are 0.25 and 0.75."""
    data = []
    for age, treated in ((1.0, 2), (2.0, 6)):
        for k in range(8):
            data.append({"subject": f"s-{age}-{k}", "treatment": int(k < treated), "outcome": 0,
                         "propensity": propensity_by_age[age], "covariates": {"age": age}})
    return data


def test_weighting_with_the_true_propensities_removes_the_imbalance():
    item = covariate_balance(_confounded({1.0: 0.25, 2.0: 0.75}), ["age"])["covariates"]["age"]
    assert item["means_unadjusted"] == {"treated": 1.75, "comparator": 1.25}
    assert item["means_adjusted"]["treated"] == pytest.approx(1.5) and item["means_adjusted"]["comparator"] == pytest.approx(1.5)
    assert item["smd_adjusted"] == pytest.approx(0) and item["change"] == "IMPROVED" and item["balanced"]


def test_wrong_propensities_worsen_the_balance_and_it_is_reported():
    result = covariate_balance(_confounded({1.0: 0.75, 2.0: 0.25}), ["age"])
    item = result["covariates"]["age"]
    assert abs(item["smd_adjusted"]) > abs(item["smd_unadjusted"]) and item["change"] == "WORSENED"
    assert result["state"] == "RESIDUAL_IMBALANCE" and "RESIDUAL_IMBALANCE_AFTER_WEIGHTING" in result["reasons"]

def test_a_constant_covariate_is_balanced_and_a_separated_constant_is_undefined():
    same = covariate_balance(rows(covariates=lambda i, arm: {"site": 3.0}), ["site"])
    assert same["covariates"]["site"]["smd_unadjusted"] == 0.0 and same["covariates"]["site"]["balanced"]
    split = covariate_balance(rows(covariates=lambda i, arm: {"site": float(arm)}), ["site"])
    assert split["covariates"]["site"]["smd_adjusted"] is None and not split["covariates"]["site"]["balanced"]
    assert split["state"] == "RESIDUAL_IMBALANCE"


def test_categorical_covariates_use_per_level_proportions():
    data = rows(covariates=lambda i, arm: {"sex": ["F", "M"][i % 2]})
    result = covariate_balance(data, ["sex"])
    assert result["covariates"]["sex"]["type"] == "categorical" and set(result["covariates"]["sex"]["levels"]) == {"F", "M"}
    imbalanced = covariate_balance(rows(covariates=lambda i, arm: {"sex": "F" if arm else ["F", "M"][i % 2]}), ["sex"])
    assert imbalanced["state"] == "RESIDUAL_IMBALANCE"


def test_missing_values_are_never_imputed():
    data = rows(covariates=lambda i, arm: {"age": None if i == 3 else float(i % 5)})
    result = covariate_balance(data, ["age"])
    assert result["state"] == "INSUFFICIENT_EVIDENCE" and result["missing_values"] == {"age": 1} and result["covariates"] is None


def test_undeclared_or_mixed_covariates_are_invalid_input():
    with pytest.raises(BalanceInputError, match="UNDECLARED_COVARIATE"):
        covariate_balance(rows(covariates=lambda i, arm: {"age": 1.0, "zip": 2.0}), ["age"])
    with pytest.raises(BalanceInputError, match="COVARIATE_TYPE_INCONSISTENT"):
        covariate_balance(rows(covariates=lambda i, arm: {"age": 1.0 if i % 2 else "old"}), ["age"])


def test_an_extreme_weight_and_poor_overlap_are_flagged():
    # 30 per arm; one treated subject has propensity .02, i.e. weight 50 against ~1.1 for the others (ratio ~18).
    data = rows(n=60, propensity=lambda i, arm: (0.02 if i == 30 else 0.9) if arm else 0.1, covariates=lambda i, arm: {"age": float(i % 5)})
    result = covariate_balance(data, ["age"])
    assert result["weights"]["treated"]["largest_weight_to_mean"] > 10
    assert {"EXTREME_WEIGHTS", "POOR_PROPENSITY_OVERLAP"} <= set(result["reasons"])
    assert result["state"] in {"INSUFFICIENT_EVIDENCE", "RESIDUAL_IMBALANCE"}


def test_equal_weights_are_never_called_extreme():
    result = covariate_balance(rows(covariates=lambda i, arm: {"age": float(i % 5)}), ["age"])
    assert "EXTREME_WEIGHTS" not in result["reasons"] and result["weights"]["treated"]["largest_weight_to_mean"] == 1


def test_a_dominant_weight_in_a_small_arm_leaves_too_little_effective_sample():
    data = rows(propensity=lambda i, arm: (0.06 if i == 5 else 0.9) if arm else 0.1, covariates=lambda i, arm: {"age": float(i % 5)})
    result = covariate_balance(data, ["age"])
    assert result["weights"]["treated"]["effective_sample_size"] < 5
    assert "INSUFFICIENT_EFFECTIVE_SAMPLE_SIZE" in result["reasons"] and result["state"] != "BALANCE_DEMONSTRATED_UNDER_DIAGNOSTICS"

def test_an_improvement_is_not_by_itself_adequate_balance():
    item = covariate_balance(_confounded({1.0: 0.4, 2.0: 0.6}), ["age"])["covariates"]["age"]
    assert item["change"] == "IMPROVED" and abs(item["smd_adjusted"]) >= 0.10 and not item["balanced"]