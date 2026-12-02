"""Independent review probes for backend/app/services/strict_targets.py (Claude Code, 26 November 2026).

Not collected by the normal test runs: the name has no test_ prefix and docs/ is outside the test paths. Run explicitly:

    cd backend
    ..\\.venv\\Scripts\\python.exe -m pytest ..\\docs\\reviews\\strict_gate_review_probes.py -p no:cacheprovider -o addopts=

Each probe starts from the gate author's own fully passing fixture (backend/tests/test_strict_targets.py) and changes one
thing. A probe passes when the gate refuses the loophole; a failing probe is a finding. Fixtures live in tmp_path; the
repository is not written. Findings and suggested fixes: docs/reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend"))

from tests.test_strict_targets import assess, trial  # noqa: E402,F401  (the author's fixture, reused unchanged)

CORE_OFF = {"precision", "recall", "specificity", "f1", "auprc"}
OVERALL_OFF = {"accuracy", "balanced_accuracy", "brier", "ece"}


def switch_off(trial, metrics):
    _root, _model, protocol, evidence = trial
    for requirement in protocol["metrics"]:
        if requirement["metric"] in metrics:
            requirement.update(applicable=False, applicability_rationale="declared not applicable")
    evidence["measurements"] = [m for m in evidence["measurements"] if m["metric"] not in metrics]


def test_baseline_fixture_passes(trial):
    assert assess(trial)["status"] == "ALL_APPLICABLE_TARGETS_MET"


def test_r1_weak_specificity_cannot_be_declared_not_applicable(trial):
    switch_off(trial, {"specificity"})
    assert assess(trial)["status"] != "ALL_APPLICABLE_TARGETS_MET", "specificity switched off, model still passes"


def test_r1b_auroc_alone_cannot_pass_a_classifier(trial):
    switch_off(trial, CORE_OFF | OVERALL_OFF)
    result = assess(trial)
    assert result["status"] != "ALL_APPLICABLE_TARGETS_MET", "only AUROC, coverage and refusal applicable: " + result["status"]


def test_r2_vacuous_coverage_and_refusal_bounds_are_refused(trial):
    _root, _model, protocol, evidence = trial
    for requirement in protocol["metrics"]:
        if requirement["metric"] == "coverage":
            requirement.update(comparison=">=", target="0")
        if requirement["metric"] == "incorrect_refusal_rate":
            requirement.update(comparison="<=", target="1")
    for measurement in evidence["measurements"]:
        if measurement["metric"] == "coverage":  # 1 % of presented inputs answered
            measurement.update(raw_value="0.01", numerator=10, ci_low="0.005", ci_high="0.02")
        if measurement["metric"] == "incorrect_refusal_rate":  # 99 % of valid inputs refused
            measurement.update(raw_value="0.99", numerator=990, ci_low="0.98", ci_high="0.995")
    assert assess(trial)["status"] != "ALL_APPLICABLE_TARGETS_MET", "a model answering 1 % of inputs passes"


def test_r3_lower_is_better_metric_with_unknown_unit_is_a_configuration_failure(trial):
    _root, _model, protocol, evidence = trial
    template = next(r for r in protocol["metrics"] if r["metric"] == "accuracy")
    protocol["metrics"].append({**template, "metric": "tre", "direction": "lower", "comparison": "<", "target": "3",
                                "unit": "unknown", "required": True})
    evidence["measurements"].append({"metric": "tre", "class_label": "all", "subgroup": "all", "raw_value": "1",
                                     "support_n": 1000, "support_patients": 1000})
    result = assess(trial)
    assert result.get("blocker") == "TARGET_CONTRACT_INVALID" or result["status"] != "ALL_APPLICABLE_TARGETS_MET", (
        "TRE with unit 'unknown' accepted: " + result["status"])


# Added 26 November 2026 after the owner's continuation brief, which lists these requirements explicitly. The six probes
# above are unchanged and remain the "original six".

def test_r5_safe_refusal_of_unsupported_inputs_does_not_count_against_coverage(trial):
    """Owner decision (R2): coverage > 0.98 of valid, in-distribution inputs; unsupported, corrupted or out-of-distribution
    inputs must still be refused and are not counted against coverage. Scenario: 1,000 presented inputs, 50 of them
    unsupported and correctly refused, all 950 valid inputs answered (no incorrect refusal). Expressed in the gate's current
    schema; if the fix changes the schema, the scenario is re-expressed, not dropped."""
    # Re-expressed on 26 November (~14:00 UTC) for the author's eligibility schema v3, where coverage and refusal counts
    # are derived from per-input dispositions against independent benchmark annotations. Same scenario as before.
    from tests.test_strict_targets import set_benchmark
    set_benchmark(trial, eligible=950, answered=950, unsupported=50, accepted=0)
    result = assess(trial)
    assert result["status"] == "ALL_APPLICABLE_TARGETS_MET", (
        "a model that answers every valid input fails because it safely refused unsupported ones: " + str(result.get("blocker") or result["status"]))
    coverage = next(r for r in result["rows"] if r["metric"] == "coverage" and r["class_label"] == "all" and r["subgroup"] == "all")
    assert coverage["numerator"] == coverage["support_n"] == 950  # the 50 refused unsupported inputs are not in the denominator


def _eligible_keys(trial):
    from tests.test_strict_targets import digest
    return [digest(f"input {index}".encode()) for index in range(1000)]  # the author's fixture: inputs 0-999 are eligible


def test_crashes_on_eligible_inputs_count_against_coverage(trial):
    """Added ~14:00 UTC. A job that fails on an eligible input has not covered it, whatever the rows claim."""
    _root, _model, _protocol, evidence = trial
    for key in _eligible_keys(trial)[:20]:
        evidence["input_dispositions"][key] = "FAILURE"  # 979 predictions, 21 not answered (20 failures + 1 refusal)
    for row in evidence["measurements"]:
        if row["metric"] == "coverage" and row["subgroup"] == "all":
            row.update(numerator=979, raw_value=0.979, ci_low=0.97, ci_high=0.985)
        if row["metric"] == "incorrect_refusal_rate" and row["subgroup"] == "all":
            row.update(numerator=21, raw_value=0.021, ci_low=0.015, ci_high=0.03)
    result = assess(trial)
    assert result["status"] == "TARGET_NOT_MET" and result["point_target_met"] is False


def test_rows_that_flatter_the_recorded_dispositions_are_refused(trial):
    """Added ~14:00 UTC. Coverage rows claiming more answered inputs than the per-input record cannot pass."""
    _root, _model, _protocol, evidence = trial
    for key in _eligible_keys(trial)[:30]:
        evidence["input_dispositions"][key] = "REFUSAL"  # the record says 969 of 1,000 answered; the rows still claim 999
    result = assess(trial)
    assert result["status"] != "ALL_APPLICABLE_TARGETS_MET" and result["blocker"] == "DISPOSITION_BENCHMARK_COUNT_MISMATCH"


def test_omitting_a_supported_class_from_the_protocol_is_refused(trial):
    _root, _model, protocol, evidence = trial
    protocol["metrics"] = [r for r in protocol["metrics"] if r["class_label"] != "minority"]
    evidence["measurements"] = [m for m in evidence["measurements"] if m["class_label"] != "minority"]
    result = assess(trial)
    assert result["status"] != "ALL_APPLICABLE_TARGETS_MET" and result.get("blocker") == "REQUIRED_METRIC_OR_CLASS_OMITTED"


def test_a_missing_mandatory_measurement_blocks_the_aggregate(trial):
    _root, _model, _protocol, evidence = trial
    evidence["measurements"] = [m for m in evidence["measurements"] if m["metric"] != "specificity"]
    result = assess(trial)
    assert result["status"] != "ALL_APPLICABLE_TARGETS_MET" and result["point_target_met"] is False


def test_a_failing_mandatory_aggregate_metric_blocks_the_aggregate(trial):
    _root, _model, _protocol, evidence = trial
    next(m for m in evidence["measurements"] if m["metric"] == "accuracy").update(raw_value="0.97", ci_low="0.96", ci_high="0.98")
    result = assess(trial)
    assert result["status"] == "TARGET_NOT_MET" and result["point_target_met"] is False


def test_registry_classifiers_declare_their_classes():
    from app.services.strict_targets import CLASSIFICATION_TASKS

    registry = json.loads((ROOT / "model_registry/models.json").read_text(encoding="utf-8"))
    missing = sorted(m["model_id"] for m in registry["models"] if m.get("task") in CLASSIFICATION_TASKS and not m.get("supported_classes"))
    assert not missing, f"classifiers without supported_classes, so per-class rows are not required: {missing}"
