"""META-03 calibration lifecycle: what may and may not reach serving. Synthetic records only."""
import json

import pytest

from app.services.calibration_artifacts import (Approval, CalibrationArtifact, approved_calibration_for,
                                                artifact_sha256, serving_refusals)

CKPT = "c" * 64
LABELS = ["negative", "positive"]


def split(name, sha, sealed=False):
    return {"dataset_id": "synthetic", "split_name": name, "manifest_sha256": sha, "n": 200, "sealed_test": sealed}


def evaluation(sha="e" * 64, sealed=False):
    return {"split": split("evaluation", sha, sealed), "brier": 0.1, "nll": 0.3, "aurc": 0.05, "coverage": 0.8,
            "selective_risk": 0.02, "evidence_path": "synthetic/eval.json",
            "ece": {"value": 0.03, "definition": "top_label", "bins": 10, "bin_rule": "right_closed"}}


def artifact(status="DEVELOPMENT", **overrides):
    body = {"model_id": "synthetic-model", "checkpoint_sha256": CKPT, "version": "1", "status": status,
            "method": "temperature", "class_labels": LABELS, "parameters": {"temperature": 1.4},
            "calibration_split": split("calibration", "a" * 64), "threshold_split": split("threshold", "b" * 64),
            "abstention": {"status": "THRESHOLD_SELECTED", "threshold": 0.8}, "input_domain": "synthetic"}
    if status in ("EVALUATED", "APPROVED"):
        body["evaluation"] = evaluation()
    body.update(overrides)
    return CalibrationArtifact.model_validate(body)


def approved(**overrides):
    candidate = artifact("EVALUATED", **overrides)
    return candidate.model_copy(update={"status": "APPROVED", "approval": Approval(
        approved_by="owner", approval_source="synthetic test", artifact_sha256=artifact_sha256(candidate))})


@pytest.mark.parametrize("overrides,error", [
    ({"calibration_split": split("calibration", "a" * 64, sealed=True)}, "SEALED_TEST_SPLIT_USED_FOR_FITTING"),
    ({"parameters": {}}, "TEMPERATURE_PARAMETER_REQUIRED"),
    ({"parameters": {"temperature": float("inf")}}, "TEMPERATURE_PARAMETER_REQUIRED"),
    ({"threshold_split": split("threshold", "a" * 64)}, "THRESHOLD_SPLIT_REUSES_CALIBRATION_MANIFEST"),
    ({"method": "isotonic", "parameters": {}}, "ISOTONIC_BLOCKS_REQUIRED"),
    ({"method": "platt", "parameters": {"a": -1.0, "b": 0.0}}, "PLATT_PARAMETERS_REQUIRED"),
    ({"method": "platt", "parameters": {"a": 1.0}}, "PLATT_PARAMETERS_REQUIRED"),
    ({"abstention": None}, "ABSTENTION_AND_THRESHOLD_SPLIT_GO_TOGETHER"),
    ({"abstention": {"status": "MADE_UP"}}, "ABSTENTION_RECORD_INVALID"),
    ({"abstention": {"status": "THRESHOLD_SELECTED"}}, "ABSTENTION_THRESHOLD_OUT_OF_RANGE"),
    ({"abstention": {"status": "THRESHOLD_SELECTED", "threshold": -0.1}}, "ABSTENTION_THRESHOLD_OUT_OF_RANGE"),
    ({"abstention": {"status": "THRESHOLD_SELECTED", "threshold": True}}, "ABSTENTION_THRESHOLD_OUT_OF_RANGE"),
    ({"evaluation": evaluation()}, "EVALUATION_BEFORE_FREEZE"),
])
def test_development_records_refuse_invalid_lifecycle_states(overrides, error):
    with pytest.raises(ValueError, match=error):
        artifact(**overrides)


def test_evaluation_must_be_disjoint_from_both_fitting_splits_and_approval_needs_evaluation():
    with pytest.raises(ValueError, match="EVALUATION_REQUIRED"):
        artifact("EVALUATED", evaluation=None)
    for reused in ("a" * 64, "b" * 64):
        with pytest.raises(ValueError, match="NOT_DISJOINT"):
            artifact("EVALUATED", evaluation=evaluation(reused))
    with pytest.raises(ValueError, match="OWNER_APPROVAL_REQUIRED"):
        artifact("APPROVED")
    with pytest.raises(ValueError, match="APPROVAL_BEFORE_EVALUATION"):
        artifact("FROZEN", approval={"approved_by": "owner", "approval_source": "x", "artifact_sha256": "d" * 64})
    with pytest.raises(ValueError):  # the approver must be the owner
        Approval(approved_by="claude", approval_source="x", artifact_sha256="d" * 64)


def test_serving_requires_approval_of_these_exact_bytes_for_this_checkpoint_and_labels():
    ok = approved()
    assert serving_refusals(ok, checkpoint_sha256=CKPT, class_labels=LABELS) == []
    assert serving_refusals(artifact("EVALUATED"), checkpoint_sha256=CKPT, class_labels=LABELS) == ["NOT_APPROVED"]
    assert serving_refusals(ok, checkpoint_sha256="9" * 64, class_labels=LABELS) == ["CHECKPOINT_MISMATCH"]
    assert serving_refusals(ok, checkpoint_sha256=CKPT, class_labels=LABELS[::-1]) == ["CLASS_LABELS_MISMATCH"]
    tampered = ok.model_copy(update={"parameters": {"temperature": 3.0}})
    assert serving_refusals(tampered, checkpoint_sha256=CKPT, class_labels=LABELS) == ["ARTIFACT_CHANGED_AFTER_APPROVAL"]


def test_the_serving_lookup_returns_only_a_single_clean_approved_artifact(tmp_path):
    assert approved_calibration_for("synthetic-model", CKPT, LABELS, directory=tmp_path / "missing") is None
    (tmp_path / "synthetic-model__1.json").write_text(artifact("EVALUATED").model_dump_json(), encoding="utf-8")
    assert approved_calibration_for("synthetic-model", CKPT, LABELS, directory=tmp_path) is None  # not approved
    (tmp_path / "synthetic-model__2.json").write_text(approved().model_dump_json(), encoding="utf-8")
    found = approved_calibration_for("synthetic-model", CKPT, LABELS, directory=tmp_path)
    assert found is not None and found.status == "APPROVED"
    (tmp_path / "synthetic-model__3.json").write_text(approved(version="2").model_dump_json(), encoding="utf-8")
    assert approved_calibration_for("synthetic-model", CKPT, LABELS, directory=tmp_path) is None  # ambiguous
    (tmp_path / "synthetic-model__3.json").write_text(json.dumps({"broken": True}), encoding="utf-8")
    assert approved_calibration_for("synthetic-model", CKPT, LABELS, directory=tmp_path) is None  # invalid file


def _write(directory, model):
    (directory / f"{model.model_id}__{model.version}.json").write_text(model.model_dump_json(), encoding="utf-8")


def test_serving_without_an_approved_artifact_returns_a_raw_score_never_a_probability(tmp_path):
    from app.services.calibration_artifacts import serving_output

    result = serving_output("synthetic-model", CKPT, LABELS, logits=[0.2, 1.4], directory=tmp_path)
    assert result["confidence_kind"] == "RAW_SCORE" and result["calibrated_confidence"] is None
    assert result["calibration"]["status"] == "UNAVAILABLE" and result["selective"]["status"] == "NOT_APPLIED"
    assert result["decision"] == "ANSWERED_UNCALIBRATED" and result["predicted_label"] == "positive"
    with pytest.raises(ValueError):
        serving_output("synthetic-model", CKPT, LABELS, probabilities=[0.7, 0.7], directory=tmp_path)


def test_serving_applies_approved_temperature_and_the_threshold_on_the_matching_basis(tmp_path):
    from app.services.calibration_artifacts import serving_output

    abstention = {"status": "THRESHOLD_SELECTED", "threshold": 0.8, "target_risk": 0.05,
                  "confidence_basis": "calibrated_top_label"}
    _write(tmp_path, approved(parameters={"temperature": 2.0}, abstention=abstention))
    confident = serving_output("synthetic-model", CKPT, LABELS, logits=[0.0, 6.0], directory=tmp_path)
    assert confident["confidence_kind"] == "CALIBRATED_PROBABILITY" and confident["decision"] == "ANSWERED_CALIBRATED"
    assert confident["calibrated_confidence"] < confident["raw_confidence"]  # T = 2 softens
    assert confident["calibration"]["status"] == "APPLIED" and confident["selective"]["threshold"] == 0.8
    unsure = serving_output("synthetic-model", CKPT, LABELS, logits=[0.0, 1.0], directory=tmp_path)
    assert unsure["decision"] == "ABSTAINED"
    # Probabilities alone cannot be temperature-scaled: fall back to the raw score, with the reason.
    fallback = serving_output("synthetic-model", CKPT, LABELS, probabilities=[0.1, 0.9], directory=tmp_path)
    assert fallback["calibration"]["reason"] == "TEMPERATURE_CALIBRATION_NEEDS_LOGITS"
    assert fallback["confidence_kind"] == "RAW_SCORE"
    # A different checkpoint never receives this calibration.
    other = serving_output("synthetic-model", "9" * 64, LABELS, logits=[0.0, 6.0], directory=tmp_path)
    assert other["calibration"]["status"] == "UNAVAILABLE"


def test_serving_threshold_rules_abstain_all_and_basis_mismatch(tmp_path):
    from app.services.calibration_artifacts import serving_output

    _write(tmp_path, approved(abstention={"status": "ABSTAIN_ALL", "threshold": None,
                                          "confidence_basis": "calibrated_top_label"}))
    assert serving_output("synthetic-model", CKPT, LABELS, logits=[0.0, 9.0], directory=tmp_path)["decision"] == "ABSTAINED"
    for path in tmp_path.glob("*.json"):
        path.unlink()
    _write(tmp_path, approved(abstention={"status": "THRESHOLD_SELECTED", "threshold": 0.8, "confidence_basis": "raw"}))
    mismatch = serving_output("synthetic-model", CKPT, LABELS, logits=[0.0, 1.0], directory=tmp_path)
    assert mismatch["selective"]["reason"] == "THRESHOLD_BASIS_NOT_CALIBRATED_TOP_LABEL"
    assert mismatch["decision"] == "ANSWERED_CALIBRATED"


def test_serving_applies_an_approved_binary_isotonic_artifact(tmp_path):
    from app.services.calibration_artifacts import serving_output

    blocks = {"blocks": [{"low": 0.0, "high": 0.5, "value": 0.2, "weight": 50},
                         {"low": 0.5, "high": 1.0, "value": 0.7, "weight": 50}]}
    _write(tmp_path, approved(method="isotonic", parameters=blocks, threshold_split=None, abstention=None))
    result = serving_output("synthetic-model", CKPT, LABELS, probabilities=[0.1, 0.9], directory=tmp_path)
    assert result["calibrated_confidence"] == pytest.approx(0.7) and result["predicted_label"] == "positive"
    assert result["selective"]["reason"] == "NO_ABSTENTION_RECORD" and result["decision"] == "ANSWERED_CALIBRATED"


def test_serving_applies_an_approved_binary_platt_artifact(tmp_path):
    from app.services.calibration_artifacts import serving_output

    _write(tmp_path, approved(method="platt", parameters={"a": 2.0, "b": -1.0}, threshold_split=None, abstention=None))
    out = serving_output("synthetic-model", CKPT, LABELS, logits=[0.0, 1.0], directory=tmp_path)
    assert out["calibration"]["method"] == "platt" and out["confidence_kind"] == "CALIBRATED_PROBABILITY"
    assert out["calibrated_confidence"] == pytest.approx(0.7310586)  # sigmoid(2 * 1 - 1)
    same = serving_output("synthetic-model", CKPT, LABELS, probabilities=[0.2689414, 0.7310586], directory=tmp_path)
    assert same["calibrated_confidence"] == pytest.approx(out["calibrated_confidence"], abs=1e-6)


def test_platt_serving_uses_the_original_logits_when_the_softmax_saturates(tmp_path):
    from app.services.calibration_artifacts import serving_output

    _write(tmp_path, approved(method="platt", parameters={"a": 0.001, "b": -0.8}, threshold_split=None, abstention=None))
    out = serving_output("synthetic-model", CKPT, LABELS, logits=[0.0, 1000.0], directory=tmp_path)
    assert out["predicted_label"] == "positive"
    assert out["calibrated_confidence"] == pytest.approx(0.549834)  # sigmoid(0.001 * 1000 - 0.8)


def test_no_calibration_artifact_is_registered_today():
    from app.services.calibration_artifacts import ARTIFACT_DIR

    assert not ARTIFACT_DIR.exists() or not list(ARTIFACT_DIR.glob("*.json"))
