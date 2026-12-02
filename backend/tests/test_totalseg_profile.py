import csv
import hashlib
import json
from pathlib import Path
import sys
import nibabel as nib
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from ml_training.totalseg import prepare
from ml_training.ct_preprocessing import prepare as prepare_ct, restore
from ml_training.segmentation_metrics import surface_metrics


def test_totalseg_adapter_uses_explicit_identity_split_and_version(tmp_path):
    rows = []
    for index in range(6):
        name = f"s{index:04d}"; directory = tmp_path / name; (directory / "segmentations").mkdir(parents=True)
        image = np.random.default_rng(index).normal(size=(8, 8, 8)).astype(np.float32)
        mask = np.zeros((8, 8, 8), dtype=np.uint8); mask[index:index+2, 2:4, 2:4] = 1
        for path, data in [(directory/"ct.nii.gz", image), (directory/"segmentations/liver.nii.gz", mask)]:
            volume = nib.Nifti1Image(data, np.diag([1.5, 2., 3., 1.])); volume.header.set_xyzt_units("mm"); nib.save(volume, path)
        rows.append({"case_id": name, "patient_id": f"authoritative-group-{index}", "split": ["train", "train", "val", "val", "test", "test"][index]})
    csv_path = tmp_path / "identities.csv"
    with csv_path.open("w", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    evidence = {"publisher_record": "10047292", "dataset_version": "2.0.1", "metadata_sha256": hashlib.sha256(csv_path.read_bytes()).hexdigest(), "identity_mapping_reference": "synthetic-authoritative-mapping-for-software-tests", "patient_grouping_verified": True}
    evidence_path = tmp_path / "identity.json"; evidence_path.write_text(json.dumps(evidence))
    result = prepare(tmp_path, csv_path, evidence_path)
    assert not result["training_eligible"]  # preparing a manifest grants no rights
    assert all(r["split"] == row["split"] and r["patient_id"] == row["patient_id"] for r, row in zip(result["cases"], rows))
    assert result["task_profile"]["source_label_id"] == 5
    evidence["dataset_version"] = "3.0"; evidence_path.write_text(json.dumps(evidence))
    with pytest.raises(ValueError, match="AUTHORITATIVE"): prepare(tmp_path, csv_path, evidence_path)


def test_ct_normalization_native_restoration_and_empty_surface_metrics():
    image = np.arange(512, dtype=np.float32).reshape(8, 8, 8) * 10 - 2000
    mask = np.zeros_like(image, dtype=np.uint8); mask[2:6, 2:6, 2:6] = 1
    affine = np.diag([1., 2., 4., 1.]); affine[:3, 3] = [10, 20, 30]
    prepared, target, transform = prepare_ct(image, mask, affine)
    assert prepared.min() >= -1 and prepared.max() <= 1
    assert restore(target, transform).shape == mask.shape
    assert set(np.unique(restore(target, transform))) <= {0, 1}
    native_corner = affine @ [7, 7, 7, 1]
    np.testing.assert_allclose(np.array(transform["network_ijk_to_ras_mm"]) @ [*(np.array(target.shape)-1), 1], native_corner)
    score = surface_metrics(mask, mask, 1, affine)
    assert score["hd95_mm"] == score["average_surface_distance_mm"] == 0
    assert surface_metrics(np.zeros_like(mask), mask, 1, affine)["hd95_mm"] is None
