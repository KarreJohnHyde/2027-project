import csv
import importlib.util
from pathlib import Path
import sys
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from ml_training.manifest_tables import export_tables


def manifest():
    return {"kind": "volumetric_segmentation_manifest", "dataset_id": "synthetic", "dataset_version": "fixture-v1",
        "provenance": {"license_gate": {"authorization_status": "SYNTHETIC_TEST_ONLY"}}, "labels": [{"id": 0, "name": "background"}, {"id": 1, "name": "synthetic_target"}],
        "cases": [{"case_id": f"case-{i}", "patient_id": f"patient-{i}", "split": split, "image_sha256": str(i)*64, "mask_sha256": str(i+3)*64, "image_path": f"private/{i}/ct.nii.gz", "mask_path": f"private/{i}/mask.nii.gz"} for i, split in enumerate(["train", "val", "test"])]}


def test_ten_csv_views_are_hashed_minimized_and_never_fabricate_metrics(tmp_path):
    source = manifest(); result = export_tables(source, tmp_path/"public", public=True)
    assert len(result["files"]) == 10
    assert result["files"]["training_runs.csv"]["rows"] == result["files"]["model_evaluation.csv"]["rows"] == 0
    values = list(csv.DictReader((tmp_path/"public/file_integrity.csv").open()))
    assert all(row["relative_path"] == "" and row["case_id"].startswith("group-") for row in values)
    assert source["cases"][0]["image_path"] == "private/0/ct.nii.gz"
    with pytest.raises(ValueError, match="NEW_MANIFEST"): export_tables(source, tmp_path/"public")
    source["cases"][1]["patient_id"] = source["cases"][0]["patient_id"]
    with pytest.raises(ValueError, match="LEAKAGE"): export_tables(source, tmp_path/"refused")


def test_run_and_metric_rows_require_matching_source_and_preserve_undefined_values(tmp_path):
    source = manifest()
    execution = {"run_id": "synthetic-run", "manifest_sha256": "e"*64, "dataset_version": "fixture-v1", "synthetic_test_fixture": True,
        "execution_status": "COMPLETE", "config": {"seed": 10, "preprocessing_version": "synthetic-test"}, "checkpoint": {"sha256": "f"*64},
        "held_out_test": {"cases": [{"case_id": "case-2", "patient_id": "patient-2", "classes": {"1": {"dice": .5, "iou": 1/3, "hd95_mm": None}}}]}}
    with pytest.raises(ValueError, match="MANIFEST_BINDING"): export_tables(source, tmp_path/"wrong", execution=execution, manifest_file_sha256="a"*64)
    result = export_tables(source, tmp_path/"measured", public=True, execution=execution, manifest_file_sha256="e"*64)
    assert result["files"]["training_runs.csv"]["rows"] == 1 and result["files"]["model_evaluation.csv"]["rows"] == 3
    rows = list(csv.DictReader((tmp_path/"measured/model_evaluation.csv").open()))
    assert rows[-1]["value"] == "" and rows[-1]["eligibility_status"] == "UNDEFINED"
    assert rows[0]["eligibility_status"] == "SYNTHETIC_TEST_ONLY" and rows[0]["patient_id"].startswith("group-")
    execution["held_out_test"]["cases"][0]["patient_id"] = "another"
    with pytest.raises(ValueError, match="CASE_BINDING"): export_tables(source, tmp_path/"unpaired", execution=execution, manifest_file_sha256="e"*64)
