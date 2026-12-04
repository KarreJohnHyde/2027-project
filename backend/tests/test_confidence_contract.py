"""META-03 confidence contract: every inference output names what its numbers are; nothing stored changes.
Synthetic outputs and synthetic calibration artifacts only."""
import json

import pytest

from app.services.calibration_artifacts import audit_details, confidence_contract
from tests.test_calibration_artifacts import CKPT, LABELS, _write, approved, artifact

THRESHOLD = {"status": "THRESHOLD_SELECTED", "threshold": 0.8, "target_risk": 0.05, "confidence_basis": "calibrated_top_label"}


def classification(logits):
    return {"type": "classification", "top_class": "positive", "top_probability": 0.9, "logits": dict(zip(LABELS, logits)),
            "probability_semantics": "Softmax after temperature scaling fitted on the internal validation split."}


def test_without_an_approved_artifact_a_classification_is_an_uncalibrated_probability(tmp_path):
    output = classification([0.0, 2.0])
    contract = confidence_contract("synthetic-model", CKPT, output, directory=tmp_path)
    assert contract["score_kind"] == "UNCALIBRATED_PROBABILITY" and contract["raw_logits_field"] == "logits"
    assert contract["calibration"] == {"status": "UNAVAILABLE", "reason": "NO_APPROVED_CALIBRATION_FOR_THIS_CHECKPOINT"}
    assert contract["abstention"]["status"] == "NOT_APPLIED" and contract["values_changed"] is False
    assert output["top_probability"] == 0.9 and "confidence_contract" not in output  # the output itself is untouched


def test_an_approved_matching_artifact_is_reported_beside_the_stored_score(tmp_path):
    _write(tmp_path, approved(parameters={"temperature": 2.0}, abstention=THRESHOLD))
    confident = confidence_contract("synthetic-model", CKPT, classification([0.0, 6.0]), directory=tmp_path)
    assert confident["calibration"]["status"] == "APPLIED" and confident["calibration"]["predicted_label"] == "positive"
    assert 0.5 < confident["calibration"]["calibrated_confidence"] < 1.0
    assert confident["abstention"]["decision"] == "ANSWERED_CALIBRATED" and confident["values_changed"] is False
    unsure = confidence_contract("synthetic-model", CKPT, classification([0.0, 1.0]), directory=tmp_path)
    assert unsure["abstention"]["decision"] == "ABSTAINED"


@pytest.mark.parametrize("case", ["unapproved", "other_checkpoint", "relabelled", "corrupted", "changed_after_approval", "ambiguous"])
def test_unapproved_stale_incompatible_or_corrupted_artifacts_are_never_applied(tmp_path, case):
    model_id, checkpoint, labels = "synthetic-model", CKPT, LABELS
    if case == "unapproved":
        _write(tmp_path, artifact("EVALUATED"))
    elif case == "other_checkpoint":  # a calibration fitted for an earlier checkpoint is stale for this one
        _write(tmp_path, approved())
        checkpoint = "9" * 64
    elif case == "relabelled":
        _write(tmp_path, approved())
        labels = LABELS[::-1]
    elif case == "corrupted":
        (tmp_path / "synthetic-model__1.json").write_text("{not json", encoding="utf-8")
    elif case == "changed_after_approval":
        tampered = approved().model_dump(mode="json")
        tampered["parameters"]["temperature"] = 9.0
        (tmp_path / "synthetic-model__1.json").write_text(json.dumps(tampered), encoding="utf-8")
    else:
        _write(tmp_path, approved())
        _write(tmp_path, approved(version="2"))
    output = {"type": "classification", "logits": dict(zip(labels, [0.0, 6.0])), "top_probability": 0.99}
    contract = confidence_contract(model_id, checkpoint, output, directory=tmp_path)
    assert contract["calibration"]["status"] == "UNAVAILABLE" and contract["abstention"]["status"] == "NOT_APPLIED"


@pytest.mark.parametrize("output,kind,threshold_field", [
    ({"type": "detection", "score_semantics": "Detector confidence score; not a probability."}, "RAW_SCORE", "display_score_threshold"),
    ({"type": "multilabel_classification", "probability_semantics": "Independent sigmoid outputs."}, "UNCALIBRATED_PROBABILITY", "labels[].threshold"),
    ({"type": "ecg_multilabel", "probability_semantics": "Per-class Platt scaling."}, "UNCALIBRATED_PROBABILITY", "classes[].threshold"),
    ({"type": "series_slice_multilabel", "probability_semantics": "Independent sigmoid per slice."}, "UNCALIBRATED_PROBABILITY", "series_level.threshold"),
    ({"type": "regression", "estimate_semantics": "Mean of the clip estimates."}, "POINT_ESTIMATE", None),
    ({"type": "chest_radiograph_findings"}, "RAW_SCORE", "operating_point"),
    ({"type": "video_classification"}, "UNCALIBRATED_PROBABILITY", None),
    ({"type": "video_detection"}, "RAW_SCORE", None),
    ({"type": "video_segmentation"}, "NONE", None),
    ({"type": "segmentation"}, "NONE", None),
    ({"type": "volume_segmentation"}, "NONE", None),
    ({"type": "something_new"}, "UNKNOWN", None),
])
def test_every_output_type_names_its_score_kind_and_thresholds(tmp_path, output, kind, threshold_field):
    contract = confidence_contract("synthetic-model", CKPT, output, directory=tmp_path)
    assert contract["score_kind"] == kind
    assert (threshold_field in contract["decision_thresholds"]) if threshold_field else contract["decision_thresholds"] == {}
    assert contract["calibration"]["reason"] == "CALIBRATION_ARTIFACTS_COVER_SINGLE_LABEL_CLASSIFICATION_ONLY"
    assert contract["basis"] == next((output[k] for k in ("probability_semantics", "score_semantics", "estimate_semantics") if k in output), None)


def test_the_video_contract_names_every_score_a_frame_result_keeps(tmp_path):
    from app.services.video_frames import _result_summary

    kept = _result_summary({"type": "classification", "classes": [{"class": "a", "probability": 0.6}, {"class": "b", "probability": 0.4}]})
    assert {"top_probability", "top_classes"} <= set(kept)
    contract = confidence_contract("synthetic-model", CKPT, {"type": "video_classification"}, directory=tmp_path)
    assert contract["score_fields"] == ["frames[].result.top_probability", "frames[].result.top_classes[].probability"]


def test_a_classification_without_logits_is_described_but_not_calibrated(tmp_path):
    _write(tmp_path, approved())
    contract = confidence_contract("synthetic-model", CKPT, {"type": "classification", "top_probability": 0.7}, directory=tmp_path)
    assert contract["score_kind"] == "UNCALIBRATED_PROBABILITY" and contract["calibration"]["status"] == "UNAVAILABLE"


def test_the_audit_record_states_calibration_and_the_selective_decision(tmp_path):
    plain = audit_details(confidence_contract("synthetic-model", CKPT, classification([0.0, 2.0]), directory=tmp_path))
    assert plain == {"score_kind": "UNCALIBRATED_PROBABILITY", "calibration_status": "UNAVAILABLE", "calibration_artifact_sha256": None,
                     "selective_decision": "NOT_APPLIED"}
    _write(tmp_path, approved(parameters={"temperature": 2.0}, abstention=THRESHOLD))
    applied = audit_details(confidence_contract("synthetic-model", CKPT, classification([0.0, 1.0]), directory=tmp_path))
    assert applied["calibration_status"] == "APPLIED" and len(applied["calibration_artifact_sha256"]) == 64
    assert applied["selective_decision"] == "ABSTAINED"
