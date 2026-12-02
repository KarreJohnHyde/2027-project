"""Explicit evaluation identity must match the checkpoint being served."""

import json

import pytest

from app.services import model_inference


@pytest.fixture
def bound_report(tmp_path, monkeypatch):
    path = tmp_path / "report.json"
    model = {"model_id": "fixture", "artifact_bundle": {"evaluation_report_path": "report.json", "dataset_version": "v1", "checkpoint_sha256": "a" * 64}}
    report = {"model_id": "fixture", "dataset_version": "v1", "checkpoint": {"sha256": "a" * 64}}
    path.write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setattr(model_inference, "_resolve_artifact_path", lambda _: path)
    return model, report, path


def test_matching_identity_and_legacy_reference_reports_are_read(bound_report):
    model, report, path = bound_report
    assert model_inference._report(model) == report
    path.write_text('{"note": "legacy reference agreement"}', encoding="utf-8")
    assert model_inference._report(model)["note"] == "legacy reference agreement"


@pytest.mark.parametrize("field,value,reason", [
    ("model_id", "different", "EVALUATION_MODEL_MISMATCH"),
    ("dataset_version", "v2", "EVALUATION_DATASET_MISMATCH"),
    ("checkpoint", {"sha256": "b" * 64}, "EVALUATION_CHECKPOINT_MISMATCH"),
    ("checkpoint", "invalid", "EVALUATION_REPORT_INVALID"),
])
def test_explicit_identity_disagreement_is_rejected(bound_report, field, value, reason):
    model, report, path = bound_report
    report[field] = value
    path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(model_inference.InferenceNotPermitted, match=reason):
        model_inference._report(model)


@pytest.mark.parametrize("content", ["[]", "null", "{broken"])
def test_invalid_evaluation_report_is_a_typed_refusal(bound_report, content):
    model, _, path = bound_report
    path.write_text(content, encoding="utf-8")
    with pytest.raises(model_inference.InferenceNotPermitted, match="EVALUATION_REPORT_INVALID"):
        model_inference._report(model)


def test_conflicting_top_level_and_nested_hashes_are_rejected(bound_report):
    model, report, path = bound_report
    report["checkpoint_sha256"] = "a" * 64
    report["checkpoint"]["sha256"] = "b" * 64
    path.write_text(json.dumps(report), encoding="utf-8")
    with pytest.raises(model_inference.InferenceNotPermitted, match="EVALUATION_CHECKPOINT_MISMATCH"):
        model_inference._report(model)


def test_research_gate_rechecks_report_identity(bound_report, monkeypatch):
    from app.services import model_usage_policy
    model, report, path = bound_report
    model.update(research_inference=True, status="READY_UNVALIDATED", inference_input="ecg_12lead")
    model["artifact_bundle"].update(dataset_license="CC BY 4.0", checkpoint_path="checkpoint.bin")
    monkeypatch.setattr(model_usage_policy, "usage_gate", lambda _: {"blockers": []})
    monkeypatch.setattr(model_inference, "_checkpoint_hash", lambda _: "a" * 64)
    assert model_inference.research_gate(model)["allowed"]
    report["checkpoint"]["sha256"] = "b" * 64
    path.write_text(json.dumps(report), encoding="utf-8")
    gate = model_inference.research_gate(model)
    assert gate["allowed"] is False
    assert "EVALUATION_CHECKPOINT_MISMATCH" in gate["blockers"]
