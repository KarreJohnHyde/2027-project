"""Regressions for the requested accuracy and PPV objective on supplied cohorts."""

import math

import pytest
from scipy import stats

from app.services.evaluation_metrics import EvaluationInputError, evaluate_classification, evaluate_multiclass
from conftest import get_auth_headers


def predictions(n=20, groups=None):
    header = "y_true,y_score" + (",group_id" if groups is not None else "")
    rows = [f"{index % 2},{0.9 if index % 2 else 0.1}" + (f",{groups[index]}" if groups is not None else "") for index in range(n)]
    return (header + "\n" + "\n".join(rows) + "\n").encode()


def test_perfect_small_sample_retains_exact_binomial_uncertainty():
    result = evaluate_classification(predictions(), rounds=100)
    target = result["classification_target"]
    assert target["status"] == "UNCERTAINTY_CROSSES_TARGET"
    assert target["target"] == 0.98
    precision = target["metrics"]["precision_ppv"]
    assert precision["value"] == 1
    assert precision["denominator"] == 10
    expected = stats.binomtest(10, 10).proportion_ci(confidence_level=0.975)
    assert precision["interval"]["low"] == pytest.approx(expected.low)
    assert precision["ci_lower_bound_exceeds"] is False
    assert "precision_ppv" in result["confidence_intervals_95"]


def test_sufficient_perfect_rows_exceed_both_lower_bounds_with_recorded_assumptions():
    target = evaluate_classification(predictions(600), rounds=100)["classification_target"]
    assert target["status"] == "LOWER_BOUNDS_EXCEED_TARGET"
    assert target["joint_confidence_level"] == 0.95
    assert target["independence_assumption"] == "independent_rows"
    assert target["clinical_validation"] is False


def test_exactly_98_percent_does_not_satisfy_strictly_above_target():
    content = predictions(100).replace(b"1,0.9", b"1,0.1", 2)
    target = evaluate_classification(content, rounds=100)["classification_target"]
    assert target["metrics"]["accuracy"]["value"] == 0.98
    assert target["status"] == "BELOW_TARGET"


def test_many_correlated_rows_cannot_replace_independent_groups():
    content = predictions(600, ["a"] * 300 + ["b"] * 300)
    target = evaluate_classification(content, rounds=100)["classification_target"]
    assert target["status"] == "INSUFFICIENT_EVIDENCE"
    assert target["metrics"]["accuracy"]["interval"]["status"] == "NOT_COMPUTED_TOO_FEW_GROUPS"


def test_perfect_cluster_bootstrap_does_not_establish_certain_performance():
    content = predictions(40, [f"group-{index // 2}" for index in range(40)])
    target = evaluate_classification(content, rounds=100)["classification_target"]
    assert target["status"] == "INSUFFICIENT_EVIDENCE"
    assert target["metrics"]["accuracy"]["interval"]["status"] == "NOT_COMPUTED_DEGENERATE_CLUSTER_INTERVAL"


def test_missing_group_identity_and_excluded_rows_remain_visible():
    groups = [f"group-{index}" for index in range(40)]
    groups[0] = ""
    target = evaluate_classification(predictions(40, groups), rounds=100)["classification_target"]
    assert target["metrics"]["accuracy"]["interval"]["status"] == "NOT_COMPUTED_MISSING_GROUP_IDENTITIES"
    target = evaluate_classification(predictions(600) + b"1,\n", rounds=100)["classification_target"]
    assert target["status"] == "INPUT_COVERAGE_INCOMPLETE"
    assert target["excluded_rows"] == 1


def test_no_positive_predictions_has_undefined_precision():
    result = evaluate_classification(predictions().replace(b"0.9", b"0.1"), rounds=100)
    precision = result["classification_target"]["metrics"]["precision_ppv"]
    assert precision["value"] is None
    assert precision["denominator"] == 0
    assert precision["ci_lower_bound_exceeds"] is None


@pytest.mark.parametrize("threshold", [math.nan, math.inf, -math.inf])
def test_nonfinite_threshold_is_rejected(threshold):
    with pytest.raises(EvaluationInputError, match="finite"):
        evaluate_classification(predictions(), threshold=threshold, rounds=100)


def test_target_roundtrips_through_authenticated_evaluation_api(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    response = client.post(
        "/api/v1/evaluation/classification", headers=headers,
        files={"file": ("synthetic-predictions.csv", predictions(), "text/csv")},
        data={"bootstrap": "100"},
    )
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["classification_target"]["status"] == "UNCERTAINTY_CROSSES_TARGET"
    assert result["evaluation_context"]["reporting_status"] == "EXPLORATORY"
    saved = client.get(f"/api/v1/evaluation/runs/{result['run_id']}", headers=headers)
    assert saved.status_code == 200, saved.text
    assert saved.json()["classification_target"] == result["classification_target"]


def test_multiclass_assesses_every_precision_and_adjusts_for_multiple_classes():
    content = b"y_true,y_pred\na,a\nb,b\nc,c\n"
    result = evaluate_multiclass(content, rounds=100)
    target = result["classification_target"]
    assert len(target["metrics"]) == 4
    assert target["metrics"]["precision_class_2"]["label"] == "Precision · c"
    assert target["metrics"]["accuracy"]["interval"]["confidence_level"] == 0.9875
    assert target["status"] == "UNCERTAINTY_CROSSES_TARGET"
    assert result["metrics"]["macro_precision"] == 1


def test_multiclass_rare_class_and_group_id_are_preserved():
    content = b"y_true,y_pred,patient_id\na,a,one\nb,a,two\n"
    result = evaluate_multiclass(content, rounds=100)
    assert result["n_groups"] == 2
    assert result["metrics"]["macro_precision"] is None
    precision = result["classification_target"]["metrics"]["precision_class_1"]
    assert precision["denominator"] == 0
    assert precision["interval"]["status"] == "UNDEFINED_NO_POSITIVE_PREDICTIONS"


def test_multiclass_empty_evaluation_is_rejected():
    with pytest.raises(EvaluationInputError, match="complete prediction"):
        evaluate_multiclass(b"y_true,y_pred\n")


def test_declared_ontology_retains_an_absent_class_and_undefined_precision():
    result = evaluate_multiclass(b"y_true,y_pred\na,a\nb,b\n", declared_labels=["a", "b", "c"])
    assert result["confusion_matrix"] == [[1, 0, 0], [0, 1, 0], [0, 0, 0]]
    assert result["per_class"][2]["support"] == 0
    assert result["metrics"]["macro_precision"] is None
    assert result["classification_target"]["metrics"]["precision_class_2"]["value"] is None


@pytest.mark.parametrize("labels", [[], ["a", "a"], ["a"], ["a", "b", ""]])
def test_invalid_declared_ontology_is_rejected(labels):
    with pytest.raises(EvaluationInputError, match="Declared labels"):
        evaluate_multiclass(b"y_true,y_pred\na,b\n", declared_labels=labels)
