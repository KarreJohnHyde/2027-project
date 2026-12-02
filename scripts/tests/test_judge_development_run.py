"""Verdict logic for once-only development tests (synthetic reports)."""
from scripts.judge_development_run import judge


def report(value, low, kind="segmentation"):
    metric = "mean_foreground_dice_per_image" if kind == "segmentation" else "accuracy"
    return {"held_out_test": {"status": "EVALUATED_ONCE", "n_images": 120, metric: value,
                              "confidence_intervals_95": {metric: {"status": "COMPUTED", "low": low, "high": value + 0.02}}}}


def test_passes_only_when_target_and_improvement_both_hold():
    assert judge(report(0.88, 0.85), {}, target=0.85, baseline=0.768)["verdict"] == "PASSED_DECLARED_TARGET"
    assert judge(report(0.84, 0.80), {}, target=0.85, baseline=0.768)["verdict"] == "IMPROVED_BUT_BELOW_TARGET"
    assert judge(report(0.86, 0.75), {}, target=0.85, baseline=0.768)["verdict"] == "TARGET_MET_IMPROVEMENT_NOT_ESTABLISHED"
    assert judge(report(0.70, 0.65), {}, target=0.85, baseline=0.768)["verdict"] == "FAILED_DECLARED_TARGET"


def test_classification_uses_accuracy_and_missing_test_is_not_evaluable():
    assert judge(report(0.985, 0.97, "classification"), {}, target=0.98, baseline=0.965)["verdict"] == "PASSED_DECLARED_TARGET"
    assert judge({"held_out_test": {"status": "NOT_EVALUATED"}}, {}, target=0.98, baseline=0.965)["verdict"] == "NOT_EVALUABLE"
