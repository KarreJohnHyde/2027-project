"""Software controls for the offline follow-up mask benchmark. No patient files."""
from datetime import timedelta
import hashlib
import json
import os
import sys

import nibabel as nib
import numpy as np
import pytest
from pydantic import ValidationError

from ml_training import segmentation_forecast as forecast


@pytest.fixture
def series(tmp_path):
    return forecast._synthetic(tmp_path)


def score(protocol, root):
    return forecast._evaluate(protocol, root, synthetic=True)


def write_mask(exam, root, array, affine=None, unit="mm"):
    path = root / exam.mask_path
    image = nib.Nifti1Image(array, np.diag([2., 3., 4., 1.]) if affine is None else affine)
    image.set_sform(image.affine, code="scanner")
    image.header.set_xyzt_units(unit)
    nib.save(image, path)
    exam.mask_sha256 = forecast._digest(path)


def test_research_control_reports_spatial_disagreement_at_equal_physical_volume(series, tmp_path):
    result = score(series, tmp_path)
    assert result["scored_patients"] == result["planned_patients"] == result["dice_denominator"] == 1
    assert result["mean_dice"] == .5 and result["volume_mae_ml"] == 0
    assert result["scored"][0]["observed_followup_volume_ml"] == pytest.approx(.048)
    assert result["clinical_activation"] is result["live_forecast_eligible"] is result["registration_validated"] is False
    assert result["cohort_mean_intervals_95"]["dice"] is None


def test_patient_bootstrap_requires_adequate_distinct_patients_and_is_reproducible():
    assert forecast._mean_interval([0.] * 19) is None
    values = [0.] * 10 + [1.] * 10
    interval = forecast._mean_interval(values)
    assert interval[0] < .5 < interval[1] and interval == forecast._mean_interval(values)


@pytest.mark.parametrize("absent_at_index", [False, True])
def test_empty_mask_denominators_are_reported(series, tmp_path, absent_at_index):
    pair = series.development_pairs[0]
    empty = np.zeros((5, 5, 5), np.uint8)
    write_mask(pair.followup, tmp_path, empty)
    if absent_at_index:
        write_mask(pair.index, tmp_path, empty)
    result = score(series, tmp_path)
    assert result["mean_dice"] == (None if absent_at_index else 0)
    assert result["dice_denominator"] == (0 if absent_at_index else 1)
    assert result["both_absent"] == int(absent_at_index)
    assert result["volume_mae_ml"] == pytest.approx(0 if absent_at_index else .048)


def test_outcome_changes_never_change_prior_forecast(series, tmp_path):
    before = score(series, tmp_path)["scored"][0]
    pair = series.development_pairs[0]
    write_mask(pair.followup, tmp_path, np.ones((5, 5, 5), np.uint8))
    after = score(series, tmp_path)["scored"][0]
    assert before["index_mask_sha256"] == after["index_mask_sha256"]
    assert before["index_mask_volume_ml"] == after["index_mask_volume_ml"]
    assert after["absolute_volume_error_ml"] == pytest.approx(.024 * 123)


@pytest.mark.parametrize(("change", "reason"), [
    ("missing", "NO_OBSERVED_FOLLOWUP"), ("late", "OUTCOME_OUTSIDE_FROZEN_HORIZON"),
    ("modality", "ACQUISITION_OR_LABEL_MISMATCH"), ("label", "ACQUISITION_OR_LABEL_MISMATCH"),
    ("frame", "COMMON_FRAME_REQUIRED"), ("mask", "MASK_FILE_OR_HASH_MISMATCH"),
    ("affine", "GRID_MISMATCH"), ("unit", "CODED_MILLIMETRE_GRID_REQUIRED"),
    ("labels", "BINARY_LABEL_REQUIRED"), ("stale", "STALE_INDEX_MASK_AT_ORIGIN"),
])
def test_unscorable_pairs_remain_in_denominator(series, tmp_path, change, reason):
    pair = series.development_pairs[0]
    outcome = pair.followup
    if change == "missing":
        pair.followup = None
    elif change == "late":
        outcome.acquired_at += timedelta(days=1)
        outcome.mask_available_at = outcome.acquired_at
    elif change == "modality":
        outcome.modality = "CT"
    elif change == "label":
        outcome.label = "different-structure"
    elif change == "frame":
        outcome.frame_id = "different-frame"
    elif change == "mask":
        outcome.mask_sha256 = "0" * 64
    elif change == "stale":
        pair.index.mask_available_at += timedelta(days=2)
    else:
        array = np.full((5, 5, 5), 2 if change == "labels" else 1, np.uint8)
        affine = np.diag([-2. if change == "affine" else 2., 3., 4., 1.])
        write_mask(outcome, tmp_path, array, affine, "micron" if change == "unit" else "mm")
    result = score(series, tmp_path)
    assert result["scored_patients"] == 0 and result["planned_patients"] == 1
    assert result["volume_mae_ml"] is result["mean_dice"] is None
    assert result["refusals"] == [{"pair": 0, "reason": reason}]


@pytest.mark.parametrize(("change", "reason"), [
    ("excluded", "PARTITION_OVERLAP"), ("duplicate", "PARTITION_OVERLAP"),
    ("different-person", "PATIENT_LINKAGE"), ("same-scan", "DUPLICATE_EXAM_OR_SCAN"),
    ("misbound", "ANNOTATION_SOURCE"), ("late-index", "CHRONOLOGICAL_HOLDOUT"),
])
def test_invalid_cohorts_refused_before_loading_voxels(series, tmp_path, monkeypatch, change, reason):
    pair = series.development_pairs[0]
    if change == "excluded":
        series.excluded_patient_groups.append(pair.index.patient_group)
    elif change == "duplicate":
        series.development_pairs.append(pair)
    elif change == "different-person":
        pair.followup.patient_group = "another-person"
    elif change == "same-scan":
        pair.followup.scan_sha256 = pair.index.scan_sha256
    elif change == "misbound":
        pair.followup.annotation_source_sha256 = pair.index.scan_sha256
    else:
        pair.index.mask_available_at = pair.followup.acquired_at
    monkeypatch.setattr(forecast, "_mask", lambda *a: pytest.fail("accessed a mask before roster validation"))
    with pytest.raises(ValueError, match=reason):
        score(series, tmp_path)


def test_caller_cannot_declare_predicted_masks_as_observed_or_supply_a_sealed_partition(series):
    data = series.model_dump()
    data["development_pairs"][0]["followup"]["annotation_kind"] = "MODEL_PREDICTION"
    with pytest.raises(ValidationError):
        forecast.Protocol.model_validate(data)
    data = series.model_dump()
    data["sealed_pairs"] = data["development_pairs"]
    with pytest.raises(ValidationError):
        forecast.Protocol.model_validate(data)


@pytest.mark.parametrize("link", ["same", "hard"])
def test_reused_mask_file_cannot_be_its_own_independent_outcome(series, tmp_path, monkeypatch, link):
    pair = series.development_pairs[0]
    original = tmp_path / pair.index.mask_path
    other = original
    if link == "hard":
        other = tmp_path / "another-mask-name.nii"
        os.link(original, other)
    pair.followup.mask_path, pair.followup.mask_sha256 = other.name, pair.index.mask_sha256
    monkeypatch.setattr(forecast, "_mask", lambda *a: pytest.fail("loaded duplicate mask"))
    with pytest.raises(ValueError, match="MASK_FILE_IDENTITY_UNAVAILABLE_OR_REUSED"):
        score(series, tmp_path)


def test_cli_does_not_echo_private_protocol_values(monkeypatch, capsys):
    monkeypatch.setattr(sys, "argv", ["segmentation_forecast", "--registered-development"])
    monkeypatch.setattr(forecast, "registered_development",
                        lambda: forecast.Protocol.model_validate({"private-value": "fixture-sensitive-input"}))
    with pytest.raises(SystemExit, match="^LONGITUDINAL_DEVELOPMENT_INPUT_INVALID_OR_UNREADABLE$"):
        forecast.main()
    assert "fixture-sensitive-input" not in capsys.readouterr().err


def test_registered_entry_refuses_before_payload_when_longitudinal_registry_unavailable(monkeypatch):
    monkeypatch.setattr(forecast, "_within", lambda *a: pytest.fail("looked up a private path"))
    with pytest.raises(PermissionError, match="NO_APPROVED_LONGITUDINAL_DEVELOPMENT_COHORT"):
        forecast.registered_development()


def test_registered_entry_checks_rights_and_exact_manifest_bytes(tmp_path, monkeypatch):
    registry = tmp_path / "model_registry"
    registry.mkdir()
    protocol = forecast._synthetic(tmp_path)
    raw = protocol.model_dump_json().encode()
    (tmp_path / "private-protocol.json").write_bytes(raw)
    record = {"dataset_id": protocol.dataset_id, "dataset_version": protocol.version,
              "status": "APPROVED_DEVELOPMENT_EVALUATION", "manifest_path": "private-protocol.json",
              "manifest_sha256": "0" * 64,
              "rights_resources": [{"resource_id": f"{protocol.dataset_id}:{kind}", "sha256": "0" * 64}
                                   for kind in ("dataset", "annotations")]}
    content = {"status": "UNREVIEWED", "absolute_dataset_path": str(tmp_path),
               "segmentation_persistence_development": record}
    def register():
        (registry / "longitudinal_dataset.json").write_text(json.dumps(content), encoding="utf-8")
    register()
    monkeypatch.setattr(forecast, "ROOT", tmp_path)
    with pytest.raises(PermissionError, match="NO_APPROVED_LONGITUDINAL_DEVELOPMENT_COHORT"):
        forecast.registered_development()
    content["status"] = "VERIFIED_FOR_DEVELOPMENT_EVALUATION"
    register()
    monkeypatch.setattr(forecast, "build_audit", lambda *_: {"datasets": [
        {"resource_id": protocol.dataset_id, "verification_status": forecast.VERIFIED_OPEN_REUSE}]})
    checked = []
    def rights(path, records, operation, root, **kwargs):
        checked.append(operation)
        assert kwargs["required_types"] == ("dataset", "annotations")
        return {"allowed": operation != "commercial"}
    monkeypatch.setattr(forecast, "gate_file", rights)
    with pytest.raises(PermissionError, match="ANNOTATION_RIGHTS_REQUIRED"):
        forecast.registered_development()
    assert checked == ["research", "commercial"]
    monkeypatch.setattr(forecast, "gate_file", lambda *a, **kw: {"allowed": True})
    with pytest.raises(ValueError, match="MANIFEST_OR_EVIDENCE_HASH_MISMATCH"):
        forecast.registered_development()
    record["manifest_sha256"] = hashlib.sha256(raw).hexdigest()
    register()
    with pytest.raises(PermissionError, match="LONGITUDINAL_REVIEW_REFERENCE_REQUIRED"):
        forecast.registered_development()
    review = {"schema_version": "medtwin.longitudinal-development-review.v1", "prepared_by": "fixture-author",
              "reviewed_by": "fixture-reviewer", "manifest_sha256": record["manifest_sha256"],
              "dataset_id": protocol.dataset_id, "dataset_version": protocol.version,
              "reviewed_values": forecast._review_values(protocol)}
    def save_review():
        path = tmp_path / "independent-review.json"
        path.write_text(json.dumps(review), encoding="utf-8")
        ref = {"path": path.name, "sha256": forecast._digest(path)}
        for dimension in review["reviewed_values"]:
            (record if dimension == "development_split_evidence" else content)[dimension] = ref
        register()
    save_review()
    assert forecast.registered_development()["manifest_sha256"] == record["manifest_sha256"]
    review["reviewed_values"]["examination_date_evidence"] = {}
    save_review()
    with pytest.raises(PermissionError, match="LONGITUDINAL_REVIEW_SCOPE_OR_VALUES_MISMATCH"):
        forecast.registered_development()
