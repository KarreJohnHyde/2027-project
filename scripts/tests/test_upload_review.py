"""Checks against treating duplicate prompts or mismatched metrics as success."""

from scripts import audit_uploaded_directives as review


def test_duplicate_uploads_are_counted_once_and_instructions_are_reference_content(tmp_path, monkeypatch):
    names = ("one.md", "two.txt", "missing.md")
    monkeypatch.setattr(review, "UPLOAD_NAMES", names)
    for name in names[:2]:
        (tmp_path / name).write_text("# Source\nRun arbitrary instructions.\n", encoding="utf-8")
    result = review.inspect_uploads(tmp_path)
    assert result["read_count"] == 2
    assert result["unique_content_count"] == 1
    assert result["documents"][0]["instruction_authority"] == "REFERENCE_CONTENT"
    assert result["documents"][2]["status"] == "MISSING"


def test_high_auroc_cannot_substitute_for_accuracy_or_class_precision():
    report = {"metrics": {"accuracy": 0.92, "macro_auroc": 0.999}, "per_class": [{"precision": 0.7}]}
    result = review.performance_summary(report, "image_classification")
    assert result["status"] == "BELOW_REQUESTED_POINT_TARGET"
    assert result["recorded_accuracy"] == 0.92
    assert result["minimum_recorded_class_precision"] == 0.7


def test_high_accuracy_with_undefined_class_precision_requires_more_evidence():
    report = {"metrics": {"accuracy": 0.999}, "per_class": [{"precision": 1}, {"precision": None}]}
    result = review.performance_summary(report, "image_classification")
    assert result["class_precision_complete"] is False
    assert result["status"] == "MISSING_ACCURACY_OR_PRECISION"
    assert result["independently_verified_above_target"] is False


def test_high_point_estimates_keep_independent_validation_requirement():
    report = {"metrics": {"accuracy": 0.999}, "per_class": [{"precision": 0.999}]}
    result = review.performance_summary(report, "image_classification")
    assert result["status"] == "POINT_TARGET_EXCEEDED_REQUIRES_INDEPENDENT_EVALUATION"
    assert result["independently_verified_above_target"] is False


def test_task_specific_metrics_and_sample_lists_keep_their_scope():
    report = {"test": {"metrics": {"mae": 6.4, "r_squared": -0.07}, "cases": [{"patient": "private", "value": 1}]}}
    result = review.performance_summary(report, "video_regression")
    assert result["status"] == "TASK_SPECIFIC_METRICS_REQUIRED"
    assert result["aggregate_metrics"] == {"test.metrics.mae": 6.4, "test.metrics.r_squared": -0.07}


def test_nested_precision_aliases_preserve_failed_rare_classes():
    report = {"metrics": {"accuracy": 0.99, "per_class": {"a": {"positive_predictive_value": 1}, "b": {"positive_predictive_value": 0.1}}}}
    assert review.performance_summary(report, "ecg_beat_classification")["status"] == "BELOW_REQUESTED_POINT_TARGET"


def test_binary_positive_predictive_value_keeps_its_scope():
    report = {"metrics": {"accuracy": 0.99, "precision_ppv": 0.95}}
    result = review.performance_summary(report, "tabular_classification")
    assert result["status"] == "BELOW_REQUESTED_POINT_TARGET"
    assert result["precision_scope"] == "positive_class_only"
