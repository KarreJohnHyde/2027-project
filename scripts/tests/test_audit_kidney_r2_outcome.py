import pytest

from scripts.audit_kidney_r2_outcome import patients, stratum, tumour_score


def test_voxel_recall_reconciles_with_both_overlap_metrics():
    record = {"reference_ml": 4, "reference_voxels": 8, "predicted_voxels": 4, "dice": 0.5, "iou": 1 / 3}
    score = tumour_score(record)
    assert score["overlap_voxels"] == 3
    assert score["voxel_sensitivity"] == 3 / 8
    assert stratum([score])["patient_bootstrap_95ci"] is None
    with pytest.raises(ValueError, match="integer overlap"):
        tumour_score({**record, "iou": 0.9})


def test_empty_reference_does_not_look_like_measured_zero():
    record = {"reference_ml": 0, "reference_voxels": 0, "predicted_voxels": 3, "dice": 0, "iou": 0}
    assert tumour_score(record) is None
    assert stratum([])["mean_dice"] is None
    observed = tumour_score({**record, "reference_ml": 2, "reference_voxels": 10})
    assert stratum([observed])["mean_dice"] == 0
    assert stratum([observed])["patients_with_zero_prediction"] == 0
    assert stratum([observed])["patients_with_overlap"] == 0


def test_patient_overlap_requires_one_scored_row_per_patient():
    report = {"execution_status": "COMPLETE", "held_out_test": {
        "cases": [{"patient_id": "fixture-a"}, {"patient_id": "fixture-a"}], "patients": 2, "case_count": 2}}
    with pytest.raises(ValueError, match="one row"):
        patients(report)
