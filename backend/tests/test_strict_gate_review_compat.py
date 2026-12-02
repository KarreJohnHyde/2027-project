"""Collect the published independent review and its eligibility-schema fixture migration."""
import runpy
from pathlib import Path

import pytest

from tests.test_strict_targets import assess, trial  # noqa: F401  (pytest fixture)

# Preserve the author's tests verbatim. Only R5's input representation changed between contracts.
review_file = Path(__file__).resolve().parents[2] / "docs/reviews/strict_gate_review_probes.py"
r5 = "test_r5_safe_refusal_of_unsupported_inputs_does_not_count_against_coverage"
globals().update({name: probe for name, probe in runpy.run_path(str(review_file)).items()
                  if name.startswith("test_") and name != r5})


@pytest.mark.parametrize("trial", [{"eligible": 950, "answered": 950, "unsupported": 50, "accepted": 0}], indirect=True)
def test_r5_safe_refusal_of_unsupported_inputs_does_not_count_against_coverage(trial):
    """Owner decision (R2): coverage > 0.98 of valid, in-distribution inputs; unsupported, corrupted or out-of-distribution
    inputs must still be refused and are not counted against coverage. Scenario: 1,000 presented inputs, 50 of them
    unsupported and correctly refused, all 950 valid inputs answered (no incorrect refusal). Expressed in the gate's current
    schema; if the fix changes the schema, the scenario is re-expressed, not dropped."""
    _root, _model, _protocol, evidence = trial
    # Re-expressed for the eligibility schema of the proposed fix: coverage and refusal over the 950 eligible inputs,
    # the 50 unsupported inputs in their own acceptance row. Same scenario as before.
    for measurement in evidence["measurements"]:
        if measurement["metric"] == "coverage":
            measurement.update(raw_value="1", numerator=950, support_n=950, support_patients=950, ci_low="0.996", ci_high="1")
        if measurement["metric"] == "incorrect_refusal_rate":
            measurement.update(raw_value="0", numerator=0, support_n=950, support_patients=950, ci_low="0", ci_high="0.004")
        if measurement["metric"] == "unsupported_input_acceptance":
            measurement.update(raw_value="0", numerator=0, support_n=50, support_patients=50, ci_low="0", ci_high="0.071")
    result = assess(trial)
    assert result["status"] == "ALL_APPLICABLE_TARGETS_MET", (
        "a model that answers every valid input fails because it safely refused unsupported ones: " + str(result.get("blocker") or result["status"]))
