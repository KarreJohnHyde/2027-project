"""Synthetic protocol and evidence fixtures exercise the gate, never model performance."""
import hashlib
import json
from datetime import datetime, timezone
from unittest.mock import patch

import pytest

from app.services import model_registry, resource_rights, strict_targets as gate
from tests.conftest import get_auth_headers


def digest(content):
    return hashlib.sha256(content).hexdigest()


def write(root, name, payload):
    content = json.dumps(payload).encode()
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    return {"path": name, "sha256": digest(content)}


def set_benchmark(trial, *, eligible=1000, answered=999, unsupported=1000, accepted=1, failed_unsupported=0, site_members=()):
    root, _, protocol, evidence = trial
    inputs, dispositions = {}, {}
    for index in range(eligible + unsupported):
        item = digest(f"input {index}".encode())
        inputs[item] = {"patient_key": digest(f"patient {index}".encode()), "subgroups": ["site_b"] if index in site_members else [],
                        "eligibility": "ELIGIBLE" if index < eligible else "WRONG_ORGAN" if index % 2 else "UNSUPPORTED_MODALITY",
                        "class_labels": ["minority"] if index < eligible else []}
        if index < eligible:
            dispositions[item] = "PREDICTION" if index < answered else "REFUSAL"
        else:
            position = index - eligible
            dispositions[item] = "PREDICTION" if position < accepted else "FAILURE" if position < accepted + failed_unsupported else "REFUSAL"
    benchmark = {"schema_version": "medtwin.input-eligibility.v1", "source": "INDEPENDENT_BENCHMARK_ANNOTATIONS",
                 "split_sha256": protocol["scope"]["split_sha256"], "annotator": "fixture-annotation-team",
                 "annotated_at": "2019-12-31T00:00:00Z", "inputs": inputs}
    ref = write(root, "eligibility.json", benchmark)
    protocol.update(eligibility_annotations_sha256=ref["sha256"], eligibility_annotations_path=ref["path"])
    evidence.update(input_dispositions=dispositions, eligibility_annotations_sha256=ref["sha256"])
    controls = {"coverage": (answered, eligible), "incorrect_refusal_rate": (eligible - answered, eligible),
                "unsupported_input_acceptance": (accepted, unsupported),
                "unsupported_input_rejection": (unsupported - accepted - failed_unsupported, unsupported)}
    for row in evidence["measurements"]:
        if row["metric"] in controls and row["subgroup"] == "all":
            n, total = controls[row["metric"]]
            ratio = n / total if total else None
            row.update(numerator=n, support_n=total, support_patients=total, raw_value=ratio,
                       ci_low=max(0, ratio - 0.004) if total else None, ci_high=min(1, ratio + 0.004) if total else None)


@pytest.fixture
def trial(tmp_path, request):
    root = tmp_path
    split = write(root, "split.json", {"cohort": "fixture"})
    checkpoint = write(root, "checkpoint.json", {"fixture_model": True})
    scope = {"model_id": "fixture", "task": "image_classification", "checkpoint_sha256": checkpoint["sha256"],
             "dataset_version": "dataset-v1", "dataset_id": "examples", "split_sha256": split["sha256"], "population": "fixture"}
    model = {"model_id": "fixture", "task": "image_classification", "supported_classes": ["minority"],
             "artifact_bundle": {"checkpoint_sha256": checkpoint["sha256"], "checkpoint_path": checkpoint["path"]}}
    requirements, observations = [], []
    controls = set(gate.CONTROL_BOUNDS)
    for metric in ("accuracy", "balanced_accuracy", "precision", "recall", "sensitivity", "specificity", "f1", "auroc", "auprc",
                   "brier", "ece", "unsupported_input_acceptance", "unsupported_input_rejection", "coverage", "incorrect_refusal_rate"):
        overall = metric in {"accuracy", "balanced_accuracy", "brier", "ece"} | controls
        key = {"metric": metric, "class_label": "all" if overall else "minority", "subgroup": "all"}
        lower = metric in {"ece", "brier", "incorrect_refusal_rate", "unsupported_input_acceptance"}
        requirements.append({**key, "direction": "lower" if lower else "higher",
                             "comparison": ("<" if metric in controls else "<=") if lower else ">",
                             "unit": "squared_probability" if metric == "brier" else "fraction",
                             "target": "0.02" if lower else "0.98", "required": True, "applicable": True,
                             "applicability_rationale": "Predeclared synthetic metric", "minimum_n": 10, "minimum_patients": 10,
                             "denominator_type": gate.CONTROL_DENOMINATORS.get(metric, "patient")})
        observations.append({**key, "raw_value": "0.01" if lower else "0.999", "ci_low": 0 if lower else "0.99",
                             "ci_high": ("0.005" if metric in controls else "0.02") if lower else 1, "support_n": 1000,
                             "support_patients": 1000,
                             "numerator": {"coverage": 999, "incorrect_refusal_rate": 1, "unsupported_input_acceptance": 1}.get(metric)})
        if metric in {"incorrect_refusal_rate", "unsupported_input_acceptance"}:
            observations[-1]["raw_value"] = "0.001"
    for metric in ("coverage", "incorrect_refusal_rate"):
        requirements.insert(-2, {**next(r for r in requirements if r["metric"] == metric), "class_label": "minority"})
        observations.insert(-2, {**next(r for r in observations if r["metric"] == metric), "class_label": "minority"})
    # An optional effect in native units also needs its declared native error threshold.
    extra = {**requirements[0], "metric": "hd95", "direction": "lower", "comparison": "<", "target": 3,
             "unit": "mm", "required": False}
    requirements.append(extra)
    protocol = {"schema_version": "medtwin.strict-target-protocol.v3", "protocol_id": "fixture-v1", "scope": scope,
                "frozen_at": "2020-01-01T00:00:00Z", "eligibility_annotations_sha256": "c" * 64,
                "owner": "fixture-owner", "operating_point": "0.5",
                "aggregation": "Declared cohort", "ci_method": "Prespecified simultaneous patient intervals",
                "confidence_level": "0.95", "ci_scope": "simultaneous_required_metrics",
                "subgroups": ["all"], "metrics": requirements}
    evidence = {"schema_version": "medtwin.strict-target-evidence.v3", "scope": dict(scope),
                "evaluated_at": "2020-01-04T00:00:00Z", "first_outcome_access_at": "2020-01-03T00:00:00Z",
                "independent_reviewer": "fixture-reviewer", "cohort_kind": "INDEPENDENT_RESEARCH_COHORT",
                "split_manifest": split, "split": "external_test", "test_exposed": False, "patient_disjoint": True,
                "independent_reference": True, "dataset_sha256": "a" * 64, "annotations_sha256": "b" * 64,
                "eligibility_annotations_sha256": "c" * 64, "inputs_with_unknown_eligibility": 0,
                "measurements": observations}
    terms = write(root, "fixture-terms.json", {"fixture_only": True})
    resources = []
    for rid, typ, sha in (("examples:dataset", "dataset", "a" * 64), ("examples:annotations", "annotations", "b" * 64),
                          ("fixture:weights", "weights", checkpoint["sha256"])):
        record = dict.fromkeys(resource_rights.FIELDS)
        resources.append({**record, "resource_id": rid, "resource_type": typ, "approval_status": "VERIFIED",
                          "research_use": True, "privacy_restrictions": "NONE", "file_hash": sha, "reviewer": "fixture-rights",
                          "review_date": "2019-01-01", "rights_evidence": [terms]})
    write(root, "rights_registry/resources.json", {"schema_version": "medtwin.rights.v1", "resources": resources})
    result = (root, model, protocol, evidence)
    set_benchmark(result, **getattr(request, "param", {}))
    return result


def assess(trial):
    root, model, protocol, evidence = trial
    frozen = write(root, "protocol.json", protocol)
    evidence["protocol_sha256"] = frozen["sha256"]
    binding = {"protocol": frozen}
    model["artifact_bundle"]["strict_targets"] = binding
    with patch.object(gate, "_now", return_value=datetime(2020, 1, 2, tzinfo=timezone.utc)):
        try:
            gate.register_freeze(root, model)
        except ValueError:
            pass  # Invalid fixtures are asserted against the same read-only service used by the endpoint.
    binding["evaluation"] = write(root, "result.json", evidence)
    return gate.assess_model(root, model)


def row(ledger, name):
    matches = [r for r in ledger["rows"] if r["metric"] == name]
    return next((r for r in matches if r["class_label"] == "all"), matches[0])


@pytest.mark.parametrize(("value", "low", "status"), [
    ("0.98", "0.95", "TARGET_NOT_MET"),
    ("0.9800001", "0.979", "TARGET_MET_POINT_ESTIMATE"),
    ("0.980000000000000000000001", "0.98", "TARGET_MET_POINT_ESTIMATE"),
    ("0.999", "0.981", "TARGET_MET_WITH_CI_SUPPORT"),
])
def test_point_uses_full_precision_and_requires_strict_ci_support(trial, value, low, status):
    trial[3]["measurements"][0].update(raw_value=value, ci_low=low)
    result = assess(trial)
    assert row(result, "accuracy")["status"] == status
    assert row(result, "accuracy")["raw_value_exact"] == value
    assert result["point_target_met"] == (status != "TARGET_NOT_MET")
    assert result["ci_supported"] == (status == "TARGET_MET_WITH_CI_SUPPORT")
    assert result["release_status"] == "NO_AUTHORIZATION_FROM_TARGET_GATE"


@pytest.mark.parametrize(("metric", "value"), [("recall", 0), ("specificity", 0.95)])
def test_weak_class_rows_prevent_aggregate_pass(trial, metric, value):
    record = next(r for r in trial[3]["measurements"] if r["metric"] == metric)
    record.update(raw_value=value, ci_low=None, ci_high=None)
    if metric == "recall":
        next(r for r in trial[3]["measurements"] if r["metric"] == "sensitivity").update(raw_value=value, ci_low=None, ci_high=None)
    result = assess(trial)
    assert result["status"] == "TARGET_NOT_MET" and result["counts"]["failing"] == (2 if metric == "recall" else 1)
    assert row(result, metric)["raw_value"] == value
    assert row(result, "auroc")["status"] == "TARGET_MET_WITH_CI_SUPPORT"


def test_missing_null_optional_and_nonapplicable_are_separate(trial):
    measurements = trial[3]["measurements"]
    measurements.pop(0)
    measurements[0].update(raw_value=None, ci_low=None, ci_high=None)
    trial[2]["metrics"][-1].update(applicable=False, applicability_rationale="No spatial reference in the fixture.")
    result = assess(trial)
    assert row(result, "accuracy")["status"] == "NOT_RUN" and row(result, "accuracy")["raw_value"] is None
    assert row(result, "balanced_accuracy")["status"] == "NOT_ESTIMABLE"
    assert row(result, "hd95")["status"] == "NOT_APPLICABLE_PREDECLARED"
    assert result["counts"] == {"expected": 18, "evaluated": 15, "passing": 15, "failing": 0, "missing_blocked": 2, "not_applicable": 1}
    assert result["point_target_met"] is False


def test_absent_all_and_insufficient_support(trial):
    trial[3]["measurements"].clear()
    assert assess(trial)["counts"]["missing_blocked"] == 18
    root, model = trial[:2]
    model["artifact_bundle"]["strict_targets"].pop("evaluation")
    assert gate.assess_model(root, model)["status"] == "BLOCKED"
    model["artifact_bundle"].pop("strict_targets")
    assert gate.assess_model(root, model)["blocker"] == "FROZEN_PROTOCOL_MISSING"


def test_native_direction_and_unsupported_subgroup(trial):
    extra = {**trial[3]["measurements"][0], "metric": "hd95", "raw_value": 3, "ci_low": 2, "ci_high": 4}
    trial[3]["measurements"].append(extra)
    assert row(assess(trial), "hd95")["status"] == "TARGET_NOT_MET"
    extra.update(raw_value=2)
    assert row(assess(trial), "hd95")["status"] == "TARGET_MET_POINT_ESTIMATE"
    trial[3]["measurements"][0].update(support_patients=2)
    assert row(assess(trial), "accuracy")["status"] == "NOT_ESTIMABLE"
    trial[2]["subgroups"].append("external_site")
    assert assess(trial)["blocker"] == "REQUIRED_METRIC_OR_CLASS_OMITTED"


@pytest.mark.parametrize(("metric", "unit"), [
    ("ece", "mm"), ("wer", "kg"), ("cer", "fraction"), ("brier", "fraction"),
    ("hd95", "unknown"), ("hd95", "kg"), ("assd", "mmHg"), ("hd95", "native_distance_unit"),
    ("mae", "native_endpoint_unit"), ("rmse", "N/A"), ("mae", "TBD"), ("rmse", "native units"),
    ("mae", "—"), ("incorrect_refusal_rate", "percent"),
])
def test_incompatible_units_block_freeze_and_all_target_claims(trial, metric, unit):
    protocol = trial[2]
    rule = next((r for r in protocol["metrics"] if r["metric"] == metric), protocol["metrics"][-1])
    rule.update(metric=metric, unit=unit)
    result = assess(trial)
    assert result["blocker"] == "TARGET_CONTRACT_INVALID" and not result["point_target_met"]
    assert not list(trial[0].glob("docs/validation/protocols/evidence/strict-targets/*.json"))


@pytest.mark.parametrize(("metric", "unit"), [
    ("ece", "fraction"), ("brier", "squared_probability"), ("wer", "error_ratio"), ("cer", "error_ratio"),
    ("hd95", "mm"), ("assd", "cm"), ("hd95", "pixel"), ("assd", "voxels"),
    ("mae", "mg/dL"), ("rmse", "percentage points"), ("mae", "%"), ("rmse", "mL/min/1.73m²"),
])
def test_native_and_fixed_units_preserve_measured_values_without_conversion(trial, metric, unit):
    protocol = trial[2]
    if metric not in {"ece", "brier"}:
        protocol["metrics"][-1].update(metric=metric, unit=unit)
        # WER can exceed one when insertions increase edit distance beyond the number of gold words.
        trial[3]["measurements"].append({"metric": metric, "class_label": "all", "subgroup": "all",
                                        "raw_value": 1.25, "support_n": 100, "support_patients": 100})
    result = assess(trial)
    measured = row(result, metric)
    assert result["point_target_met"] and measured["unit"] == unit
    assert measured["raw_value"] == (0.01 if metric in {"ece", "brier"} else 1.25)


@pytest.mark.parametrize("change", ["unknown_direction", "no_unit", "no_rationale", "duplicate_requirement", "duplicate_measurement",
                                     "wrong_class", "new_result", "missing_patient_hash", "lowered_target", "missing_refusal",
                                     "different_dataset", "test_exposed", "nonindependent", "synthetic", "late_freeze", "invalid_interval"])
def test_invalid_protocol_or_ineligible_evidence_fails_closed(trial, change):
    _, model, protocol, evidence = trial
    if change == "unknown_direction": protocol["metrics"][0]["direction"] = "unknown"
    if change == "no_unit": protocol["metrics"][0].pop("unit")
    if change == "no_rationale": protocol["metrics"][0].update(applicable=False, applicability_rationale="")
    if change == "duplicate_requirement": protocol["metrics"].append(protocol["metrics"][0])
    if change == "duplicate_measurement": evidence["measurements"].append(evidence["measurements"][0])
    if change == "wrong_class": model["supported_classes"].append("unseen")
    if change == "new_result": evidence["measurements"][0]["metric"] = "extra"
    if change == "missing_patient_hash": evidence["scope"].pop("split_sha256")
    if change == "lowered_target": protocol["metrics"][0]["target"] = 0.95
    if change == "missing_refusal": protocol["metrics"] = [r for r in protocol["metrics"] if r["metric"] != "incorrect_refusal_rate"]
    if change == "different_dataset": evidence["scope"]["dataset_version"] = "different"
    if change == "test_exposed": evidence["test_exposed"] = True
    if change == "nonindependent": evidence["patient_disjoint"] = False
    if change == "synthetic": evidence["cohort_kind"] = "SYNTHETIC"
    if change == "late_freeze": protocol["frozen_at"] = evidence["first_outcome_access_at"]
    if change == "invalid_interval": evidence["measurements"][0].update(ci_low=1, ci_high=0)
    result = assess(trial)
    assert result["status"] == "BLOCKED" and not result["ci_supported"]


def test_content_hashes_rights_and_refusal_counts_are_verified(trial):
    root, model, _, evidence = trial
    evidence["measurements"][-1].update(raw_value=0.0001)
    assert row(assess(trial), "incorrect_refusal_rate")["blocker"] == "REFUSAL_COUNT_MISMATCH"
    (root / "fixture-terms.json").write_bytes(b"changed")
    assert assess(trial)["blocker"] == "RESEARCH_RIGHTS_UNVERIFIED"
    (root / "result.json").write_bytes(b"changed")
    assert gate.assess_model(root, model)["blocker"] == "ARTIFACT_DIGEST_MISMATCH"
    model["artifact_bundle"]["strict_targets"]["protocol"]["path"] = "../outside.json"
    assert gate.assess_model(root, model)["blocker"] == "ARTIFACT_OUTSIDE_WORKSPACE"


def test_freeze_receipt_is_required_write_once_and_cannot_be_backdated_by_the_evaluation(trial):
    root, model, protocol, evidence = trial
    frozen = write(root, "protocol.json", protocol)
    binding = {"protocol": frozen}
    model["artifact_bundle"]["strict_targets"] = binding
    assert gate.assess_model(root, model)["blocker"] == "PROSPECTIVE_FREEZE_RECEIPT_MISSING"
    receipt = gate.register_freeze(root, model)
    assert gate.register_freeze(root, model) == receipt
    evidence["protocol_sha256"] = frozen["sha256"]
    binding["evaluation"] = write(root, "result.json", evidence)
    assert gate.assess_model(root, model)["blocker"] == "PROTOCOL_FREEZE_OR_EVALUATION_TIME_INVALID"
    protocol["metrics"].pop()  # even an optional row is frozen
    binding["protocol"] = write(root, "changed.json", protocol)
    with pytest.raises(gate.GateError, match="FROZEN_PROTOCOL_CANNOT_BE_REPLACED"):
        gate.register_freeze(root, model)
    assert gate.assess_model(root, model)["blocker"] == "FROZEN_PROTOCOL_CANNOT_BE_REPLACED"


def test_disposition_counts_must_reconcile_across_both_control_rows(trial):
    trial[3]["measurements"][-1].update(raw_value=0.01, numerator=10)
    assert assess(trial)["blocker"] == "REFUSAL_COUNTS_INCONSISTENT"


def test_marginal_intervals_do_not_establish_joint_model_claim(trial):
    trial[2]["ci_scope"] = "per_metric"
    result = assess(trial)
    assert result["point_target_met"] and not result["ci_supported"]


def test_no_scientific_success_when_all_core_class_endpoints_are_declared_inapplicable(trial):
    _, _, protocol, evidence = trial
    core = gate._core_metrics("image_classification")
    for rule in protocol["metrics"]:
        if rule["metric"] in core:
            rule.update(applicable=False, applicability_rationale="No estimable endpoint for this fixture class.")
    evidence["measurements"] = [m for m in evidence["measurements"] if m["metric"] not in core]
    result = assess(trial)
    assert result["counts"]["passing"] > 0 and result["counts"]["not_applicable"] == len(core)
    assert result["point_target_met"] is False and result["status"] == "TARGET_NOT_ACHIEVABLE_OR_NOT_APPLICABLE"
    assert result["blocker"] == "REQUIRED_METRIC_DECLARED_NOT_APPLICABLE"


def test_new_task_taxonomy_cannot_pass_on_unspecified_scientific_metrics(trial):
    _, model, protocol, evidence = trial
    model["task"] = protocol["scope"]["task"] = evidence["scope"]["task"] = "unselected"
    result = assess(trial)
    assert result["status"] == "BLOCKED" and result["blocker"] == "TASK_METRIC_FAMILY_UNDEFINED"
    assert result["prospective_count"] == 0


def test_catalogue_and_detail_require_auth_and_preserve_historical_gaps(client, test_users, trial, monkeypatch):
    root, model, _, _ = trial
    assess(trial)
    history = {"model_id": "fixture", "file": "saved.json", "source_sha256": "f" * 64, "status": "TARGET_NOT_MET",
               "metrics": [{"name": "specificity", "raw": 0, "source": "metrics.specificity", "support": 9, "ci95": None}]}
    write(root, "docs/research/MODEL_EVALUATION_LEDGER.json", {"records": [history]})
    unregistered = {"model_id": "no-protocol", "task": "unselected", "artifact_bundle": {}}
    monkeypatch.setattr(model_registry, "PROJECT_ROOT", root)
    monkeypatch.setattr(model_registry, "_load_registry", lambda: {"models": [model, unregistered]})
    url = "/api/v1/metrics/strict-targets"
    assert client.get(url).status_code == 401
    headers = get_auth_headers(test_users["clinician_a"])
    listing = client.get(url, headers=headers).json()
    assert listing["summary"] == {"models": 2, "frozen_protocols": 1, "point_target_met": 1, "ci_supported": 1,
                                  "prospective_count": 17}
    assert "rows" not in listing["models"][0] and listing["models"][1]["status"] == "BLOCKED"
    detail = client.get(url + "/fixture", headers=headers).json()
    assert detail["historical_metrics"][0]["raw_value"] == 0 and detail["counts"]["expected"] == 18
    assert client.get(url + "/unknown", headers=headers).status_code == 404


# Regression tests for the independent review's R1, R2, R3 and R5 (docs/reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md)
# and the owner's requirement list of 26 November 2026.

def control(trial, metric):
    return next(m for m in trial[3]["measurements"] if m["metric"] == metric and m["class_label"] == "all")


def rule(trial, metric):
    return next(r for r in trial[2]["metrics"] if r["metric"] == metric and r["class_label"] == "all")


@pytest.mark.parametrize("metrics", [
    {"specificity"},
    {"precision", "recall", "specificity", "f1", "auprc", "accuracy", "balanced_accuracy", "brier", "ece"},  # AUROC alone left
])
def test_r1_required_metrics_declared_not_applicable_never_pass(trial, metrics):
    for requirement in trial[2]["metrics"]:
        if requirement["metric"] in metrics:
            requirement.update(applicable=False, applicability_rationale="declared not applicable")
    trial[3]["measurements"] = [m for m in trial[3]["measurements"] if m["metric"] not in metrics]
    result = assess(trial)
    assert result["status"] == "TARGET_NOT_ACHIEVABLE_OR_NOT_APPLICABLE" and result["point_target_met"] is False
    assert result["blocker"] == "REQUIRED_METRIC_DECLARED_NOT_APPLICABLE"


@pytest.mark.parametrize("metric, comparison, target", [
    ("coverage", ">=", "0.98"), ("coverage", ">", "0"), ("incorrect_refusal_rate", "<=", "0.02"),
    ("incorrect_refusal_rate", "<", "1"), ("unsupported_input_acceptance", "<", "0.05"),
])
def test_r2_control_bounds_are_fixed_for_every_protocol(trial, metric, comparison, target):
    rule(trial, metric).update(comparison=comparison, target=target)
    result = assess(trial)
    assert result["status"] == "BLOCKED" and result["blocker"] == "TARGET_CONTRACT_INVALID"


def test_exactly_098_coverage_and_002_refusal_do_not_meet_the_strict_bounds(trial):
    set_benchmark(trial, answered=980)
    control(trial, "coverage").update(raw_value="0.98", numerator=980, ci_low="0.97", ci_high="0.99")
    control(trial, "incorrect_refusal_rate").update(raw_value="0.02", numerator=20, ci_low="0.01", ci_high="0.03")
    result = assess(trial)
    assert result["status"] == "TARGET_NOT_MET"
    assert row(result, "coverage")["status"] == row(result, "incorrect_refusal_rate")["status"] == "TARGET_NOT_MET"


@pytest.mark.parametrize("metric, unit, target", [
    ("tre", "unknown", "3"), ("tre", "mmHg", "3"), ("volume_error", "TBD", "5"), ("fpr", "percent", "0.02"),
    ("made_up_error", "mm", "3"), ("false_alarms_per_hour", "N/A", "1"),
])
def test_r3_lower_is_better_metrics_need_a_registered_family_and_a_resolved_compatible_unit(trial, metric, unit, target):
    trial[2]["metrics"].append({**rule(trial, "ece"), "metric": metric, "unit": unit, "target": target, "required": True})
    result = assess(trial)
    assert result["status"] == "BLOCKED" and result["blocker"] == "TARGET_CONTRACT_INVALID"


def test_registered_lower_metrics_with_compatible_units_are_accepted(trial):
    trial[2]["metrics"].append({**rule(trial, "ece"), "metric": "tre", "unit": "mm", "target": "2", "required": False})
    assert assess(trial)["status"] == "ALL_APPLICABLE_TARGETS_MET"


@pytest.mark.parametrize("metric,unit,accepted", [
    ("volume_error", "mL", True), ("volume_error", "cm³", True), ("volume_error", "mm", False),
    ("false_alarms_per_hour", "events/hour", True), ("false_alarms_per_hour", "events/day", False),
])
def test_dimensioned_errors_require_their_own_unit_family(trial, metric, unit, accepted):
    trial[2]["metrics"][-1].update(metric=metric, unit=unit)
    result = assess(trial)
    assert result["point_target_met"] is accepted
    if not accepted:
        assert result["blocker"] == "TARGET_CONTRACT_INVALID"


def test_eligible_disposition_rows_use_the_same_patient_count(trial):
    control(trial, "coverage")["support_patients"] -= 1
    assert assess(trial)["blocker"] == "REFUSAL_COUNTS_INCONSISTENT"


@pytest.mark.parametrize("index,schema", [(2, "protocol"), (3, "evidence")])
def test_pre_eligibility_schema_cannot_supply_a_current_target_claim(trial, index, schema):
    trial[index]["schema_version"] = f"medtwin.strict-target-{schema}.v1"
    assert assess(trial)["blocker"] == "TARGET_CONTRACT_INVALID"


def test_r5_safe_refusal_of_unsupported_inputs_does_not_reduce_eligible_coverage(trial):
    # 1,000 eligible inputs, all answered; 50 unsupported inputs, all refused.
    set_benchmark(trial, answered=1000, unsupported=50, accepted=0)
    control(trial, "coverage").update(raw_value="1", numerator=1000, ci_low="0.996", ci_high="1")
    control(trial, "incorrect_refusal_rate").update(raw_value="0", numerator=0, ci_low="0", ci_high="0.004")
    control(trial, "unsupported_input_acceptance").update(raw_value="0", numerator=0, support_n=50, support_patients=50,
                                                          ci_low="0", ci_high="0.071")
    result = assess(trial)
    assert result["status"] == "ALL_APPLICABLE_TARGETS_MET" and row(result, "coverage")["raw_value"] == 1.0
    assert row(result, "unsupported_input_acceptance")["status"] == "TARGET_MET_POINT_ESTIMATE"  # 50 inputs: no CI support


@pytest.mark.parametrize("accepted, unsupported", [(50, 1000), (3, 30)])  # unsupported called eligible; another modality
def test_r5_a_model_that_predicts_on_unsupported_inputs_fails(trial, accepted, unsupported):
    set_benchmark(trial, accepted=accepted, unsupported=unsupported)
    control(trial, "unsupported_input_acceptance").update(raw_value=str(accepted / unsupported), numerator=accepted,
                                                          support_n=unsupported, support_patients=unsupported,
                                                          ci_low=None, ci_high=None)
    result = assess(trial)
    assert result["status"] == "TARGET_NOT_MET" and row(result, "unsupported_input_acceptance")["status"] == "TARGET_NOT_MET"


@pytest.mark.parametrize("metric", ["coverage", "unsupported_input_acceptance"])
def test_r5_empty_denominators_are_not_estimable_and_block(trial, metric):
    if metric == "coverage":
        set_benchmark(trial, eligible=0, answered=0)
    else:
        set_benchmark(trial, unsupported=0, accepted=0)
    empty = {"raw_value": None, "numerator": 0, "support_n": 0, "support_patients": 0, "ci_low": None, "ci_high": None}
    control(trial, metric).update(empty)
    if metric == "coverage":
        control(trial, "incorrect_refusal_rate").update(empty)
    result = assess(trial)
    assert result["status"] == "BLOCKED" and row(result, metric)["status"] == "NOT_ESTIMABLE"


def test_r5_inputs_of_unknown_eligibility_block_the_assessment(trial):
    trial[3]["inputs_with_unknown_eligibility"] = 3
    result = assess(trial)
    assert result["status"] == "BLOCKED" and result["blocker"] == "INPUT_ELIGIBILITY_UNKNOWN"


@pytest.mark.parametrize("change, blocker", [("evidence_missing", "TARGET_CONTRACT_INVALID"),
                                             ("protocol_missing", "TARGET_CONTRACT_INVALID"),
                                             ("different_annotations", "ELIGIBILITY_ANNOTATIONS_MISMATCH")])
def test_r5_eligibility_annotations_are_predeclared_and_pinned(trial, change, blocker):
    if change == "evidence_missing":
        trial[3].pop("eligibility_annotations_sha256")
    if change == "protocol_missing":
        trial[2].pop("eligibility_annotations_sha256")
    if change == "different_annotations":
        trial[3]["eligibility_annotations_sha256"] = "d" * 64
    result = assess(trial)
    assert result["status"] == "BLOCKED" and result["blocker"] == blocker


def test_r5_counts_must_reconcile_over_the_same_eligible_inputs(trial):
    control(trial, "incorrect_refusal_rate").update(support_n=990, support_patients=990)
    assert assess(trial)["blocker"] == "REFUSAL_COUNTS_INCONSISTENT"


def test_r5_every_subgroup_has_its_own_coverage_and_a_weak_subgroup_fails(trial):
    _, _, protocol, evidence = trial
    protocol["subgroups"].append("site_b")
    protocol["metrics"] += [{**r, "subgroup": "site_b"} for r in protocol["metrics"] if r["subgroup"] == "all"]
    evidence["measurements"] += [{**m, "subgroup": "site_b"} for m in evidence["measurements"] if m["subgroup"] == "all"]
    members = {*range(19), 999, *range(1001, 1021)}
    set_benchmark(trial, answered=1000, accepted=0, site_members=members)
    for m in evidence["measurements"]:
        if m["subgroup"] == "site_b" and m["metric"] in gate.CONTROL_BOUNDS:
            positive = m["metric"] in {"coverage", "unsupported_input_rejection"}
            m.update(support_n=20, support_patients=20, numerator=20 if positive else 0,
                     raw_value=int(positive), ci_low=None, ci_high=None)
    assert assess(trial)["status"] == "ALL_APPLICABLE_TARGETS_MET"
    set_benchmark(trial, answered=999, accepted=0, site_members=members)
    for m in evidence["measurements"]:
        if m["subgroup"] == "site_b" and m["metric"] in {"coverage", "incorrect_refusal_rate"}:
            n = 19 if m["metric"] == "coverage" else 1
            m.update(raw_value=n / 20, numerator=n, ci_low=None, ci_high=None)
    result = assess(trial)
    assert result["status"] == "TARGET_NOT_MET"
    assert [r["status"] for r in result["rows"] if r["metric"] == "coverage" and r["class_label"] == "all"] == ["TARGET_MET_WITH_CI_SUPPORT", "TARGET_NOT_MET"]


def update_benchmark(trial, edit):
    root, _, protocol, evidence = trial
    name = protocol["eligibility_annotations_path"]
    benchmark = json.loads((root / name).read_text(encoding="utf-8"))
    edit(benchmark)
    ref = write(root, name, benchmark)
    protocol["eligibility_annotations_sha256"] = evidence["eligibility_annotations_sha256"] = ref["sha256"]


@pytest.mark.parametrize(("edit", "blocker"), [
    (lambda b: b.update(source="MODEL_OUTPUT"), "TARGET_CONTRACT_INVALID"),
    (lambda b: b.update(annotator="FIXTURE-OWNER"), "INDEPENDENT_ELIGIBILITY_REFERENCE_REQUIRED"),
    (lambda b: b.update(annotated_at="2020-01-03T00:00:00Z"), "INDEPENDENT_ELIGIBILITY_REFERENCE_REQUIRED"),
    (lambda b: b.update(split_sha256="0" * 64), "INDEPENDENT_ELIGIBILITY_REFERENCE_REQUIRED"),
    (lambda b: next(iter(b["inputs"].values())).update(subgroups=["unregistered_site"]), "BENCHMARK_STRATUM_UNDECLARED"),
    (lambda b: next(iter(b["inputs"].values())).update(eligibility="UNKNOWN"), "INPUT_ELIGIBILITY_UNKNOWN"),
])
def test_independent_benchmark_provenance_and_strata_are_checked(trial, edit, blocker):
    update_benchmark(trial, edit)
    result = assess(trial)
    assert result["blocker"] == blocker and not result["point_target_met"]


def test_benchmark_bytes_are_reverified_after_registration(trial):
    assert assess(trial)["point_target_met"]
    path = trial[0] / trial[2]["eligibility_annotations_path"]
    path.write_bytes(path.read_bytes() + b" ")
    assert gate.assess_model(trial[0], trial[1])["blocker"] == "ARTIFACT_DIGEST_MISMATCH"


@pytest.mark.parametrize("change", ["omitted", "replaced", "opposite_classifications"])
def test_complete_independent_input_set_and_dispositions_must_reconcile(trial, change):
    outputs = trial[3]["input_dispositions"]
    eligible, unsupported = digest(b"input 0"), digest(b"input 1500")
    if change == "opposite_classifications":
        outputs[eligible], outputs[unsupported] = outputs[unsupported], outputs[eligible]
        blocker = "DISPOSITION_BENCHMARK_COUNT_MISMATCH"
    else:
        removed = outputs.pop(eligible)
        if change == "replaced":
            outputs[digest(b"unregistered input")] = removed
        blocker = "BENCHMARK_INPUT_SET_MISMATCH"
    assert assess(trial)["blocker"] == blocker


@pytest.mark.parametrize("failed", [0, 50], ids=["explicit_refusals", "failed_jobs"])
def test_four_measures_distinguish_failed_unsupported_jobs_from_safe_refusal(trial, failed):
    set_benchmark(trial, eligible=950, answered=950, unsupported=50, accepted=0, failed_unsupported=failed)
    def include_ood_and_corrupt(benchmark):
        benchmark["inputs"][digest(b"input 950")]["eligibility"] = "OUT_OF_DISTRIBUTION"
        benchmark["inputs"][digest(b"input 951")]["eligibility"] = "CORRUPT"
    update_benchmark(trial, include_ood_and_corrupt)
    result = assess(trial)
    for metric, expected in {"coverage": (950, 950), "incorrect_refusal_rate": (0, 950),
                             "unsupported_input_acceptance": (0, 50), "unsupported_input_rejection": (50 - failed, 50)}.items():
        measure = row(result, metric)
        assert (measure["numerator"], measure["support_n"]) == expected
        assert measure["raw_value"] == expected[0] / expected[1]
    assert result["point_target_met"] is (failed == 0)


def test_classwise_coverage_counts_expose_minority_refusals(trial):
    def minority_membership(benchmark):
        for index in range(980):
            benchmark["inputs"][digest(f"input {index}".encode())]["class_labels"] = []
    update_benchmark(trial, minority_membership)
    for m in trial[3]["measurements"]:
        if m["class_label"] == "minority" and m["metric"] in {"coverage", "incorrect_refusal_rate"}:
            n = 19 if m["metric"] == "coverage" else 1
            m.update(raw_value=n / 20, numerator=n, support_n=20, support_patients=20, ci_low=None, ci_high=None)
    result = assess(trial)
    class_coverage = next(r for r in result["rows"] if r["class_label"] == "minority" and r["metric"] == "coverage")
    assert class_coverage["raw_value"] == 0.95 and class_coverage["status"] == "TARGET_NOT_MET"
    assert row(result, "coverage")["raw_value"] == 0.999 and not result["point_target_met"]


@pytest.mark.parametrize("metric", ["sensitivity", "coverage", "incorrect_refusal_rate"])
def test_each_required_class_scope_needs_its_own_metric(trial, metric):
    trial[2]["metrics"] = [r for r in trial[2]["metrics"] if (r["metric"], r["class_label"]) != (metric, "minority")]
    assert assess(trial)["blocker"] == "REQUIRED_METRIC_OR_CLASS_OMITTED"


@pytest.mark.parametrize("classes", [[], ["all"], ["minority", "minority"]])
def test_classification_requires_a_distinct_reference_vocabulary(trial, classes):
    trial[1]["supported_classes"] = classes
    assert assess(trial)["blocker"] == "REQUIRED_CLASS_VOCABULARY_UNDEFINED"


def test_recall_and_sensitivity_at_the_same_operating_point_must_agree(trial):
    next(m for m in trial[3]["measurements"] if m["metric"] == "sensitivity")["raw_value"] = "0.981"
    assert assess(trial)["blocker"] == "RECALL_SENSITIVITY_MISMATCH"


@pytest.mark.parametrize(("recorded", "offset", "expected"), [
    ("0.98", 1, "TARGET_NOT_MET"),
    ("0.980000000000000000000000000001", 0, "TARGET_NOT_MET"),
    ("0.980000000000000000000000000001", 1, "TARGET_MET_POINT_ESTIMATE"),
])
def test_count_bounds_are_exact_beyond_default_decimal_precision(trial, recorded, offset, expected):
    total = 10 ** 30
    requirement = gate.Requirement.model_validate(rule(trial, "coverage"))
    measured = gate.Measurement.model_validate({**control(trial, "coverage"), "support_n": total,
                                               "raw_value": recorded, "numerator": 98 * total // 100 + offset,
                                               "ci_low": None, "ci_high": None})
    assert gate._score(requirement, measured)[0] == expected


@pytest.mark.parametrize(("metric", "label", "unit", "blocker"), [
    ("tre", "all", "px", "TARGET_CONTRACT_INVALID"), ("tre", "all", "cm", "TARGET_CONTRACT_INVALID"),
    ("mae", "ejection_fraction_percent", "mg/dL", "ENDPOINT_UNIT_MISMATCH"),
    ("mae", "ejection_fraction_percent", "%", "ENDPOINT_UNIT_MISMATCH"),
    ("mae", "ejection_fraction_percent", "percentage points", None),
    ("rmse", "creatinine", "kg", "ENDPOINT_UNIT_MISMATCH"), ("rmse", "creatinine", "mg/dL", None),
    ("rmse", "all", "arbitrary_fictitious_unit", "TARGET_CONTRACT_INVALID"),
])
def test_native_errors_use_known_endpoint_dimensions(trial, metric, label, unit, blocker):
    trial[2]["metrics"][-1].update(metric=metric, class_label=label, unit=unit)
    result = assess(trial)
    assert result["blocker"] == blocker
    assert result["point_target_met"] is (blocker is None)


@pytest.mark.parametrize("index,schema", [(2, "protocol"), (3, "evidence")])
def test_aggregate_only_v2_cannot_establish_a_v3_claim(trial, index, schema):
    trial[index]["schema_version"] = f"medtwin.strict-target-{schema}.v2"
    assert assess(trial)["blocker"] == "TARGET_CONTRACT_INVALID"
