"""MURA V9 study model: test exclusion, multi-view pooling, protocol gate and an end-to-end CPU run (11 December 2026)."""
import csv
import hashlib
import json

import numpy as np
import pytest
import torch
from PIL import Image

from ml_training import mura_study_development as mura

FIELDS = ["entry", "path", "label", "split", "group_id", "study_id", "body_part", "publisher_split", "dhash"]


def write_manifest(tmp_path, *, test_path_exists=False):
    rows, rng = [], np.random.default_rng(0)
    for split, patients in (("train", range(6)), ("val", range(6, 10)), ("test", range(10, 12))):
        for patient in patients:
            label = "abnormal" if patient % 2 else "normal"
            study = f"XR_HAND/patient{patient}/study1_{'positive' if label == 'abnormal' else 'negative'}"
            for view in range(1 + patient % 3):
                path = tmp_path / f"p{patient}_{view}.png"
                if split != "test" or test_path_exists:
                    Image.fromarray(rng.integers(0, 255, (40, 40), dtype=np.uint8)).save(path)
                rows.append(dict(entry=path.name, path=str(path), label=label, split=split, group_id=f"patient{patient}",
                                 study_id=study, body_part="XR_HAND", publisher_split=split, dhash="0"))
    manifest = tmp_path / "samples.csv"
    with manifest.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, FIELDS); writer.writeheader(); writer.writerows(rows)
    return manifest


def protocol_for(tmp_path, manifest, *, approved=True):
    protocol = json.loads((mura.ROOT / "docs/validation/protocols/mura-study-convnext-v9.json").read_text(encoding="utf-8"))
    protocol["data"]["manifest_sha256"] = hashlib.sha256(manifest.read_bytes()).hexdigest()
    protocol["training"]["input_resolution_px"] = [32, 384, 512]
    protocol.update(state="RUNS_APPROVED" if approved else "PROPOSED_AWAITING_OWNER_APPROVAL", runs_approved=approved)
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps(protocol), encoding="utf-8")
    return path


def test_test_rows_are_dropped_while_reading(tmp_path):
    studies = mura.load_studies(write_manifest(tmp_path))
    assert {rows[0]["split"] for rows in studies.values()} == {"train", "val"}


def test_padding_views_do_not_change_the_study_score():
    model = mura.StudyModel("densenet169", 1, pretrained=False).eval()
    views = torch.randn(1, 2, 3, 32, 32)
    padded = torch.cat([views, torch.randn(1, 1, 3, 32, 32)], 1)
    with torch.no_grad():
        a = model(views, torch.tensor([[True, True]]), torch.tensor([0]))
        b = model(padded, torch.tensor([[True, True, False]]), torch.tensor([0]))
    assert torch.allclose(a, b, atol=1e-5)


def test_auroc_matches_simple_cases():
    assert mura.auroc(np.array([0, 0, 1, 1]), np.array([0.1, 0.2, 0.8, 0.9])) == 1.0
    assert mura.auroc(np.array([0, 1]), np.array([0.5, 0.5])) == 0.5


def test_training_requires_an_approved_protocol(tmp_path):
    manifest = write_manifest(tmp_path)
    with pytest.raises(PermissionError, match="PROTOCOL_RUNS_NOT_APPROVED"):
        mura.main(["--development-only", "--output", str(tmp_path / "run"), "--arch", "densenet169", "--manifest", str(manifest),
                   "--training-protocol", str(protocol_for(tmp_path, manifest, approved=False)), "--image-size", "32"])


def test_end_to_end_cpu_run_and_restart_rules(tmp_path):
    manifest = write_manifest(tmp_path)
    protocol = protocol_for(tmp_path, manifest)
    common = ["--development-only", "--arch", "densenet169", "--manifest", str(manifest), "--training-protocol", str(protocol),
              "--image-size", "32", "--batch-size", "2", "--workers", "0", "--device", "cpu", "--no-pretrained", "--bootstrap", "100"]
    assert mura.main(common + ["--output", str(tmp_path / "full"), "--epochs", "2"]) == 0
    report = json.loads((tmp_path / "full/report.json").read_text(encoding="utf-8"))
    assert report["test_images_opened"] == 0 and report["studies"] == {"train": 6, "val": 4}
    with pytest.raises(ValueError, match="RUN_ALREADY_FINISHED"):
        mura.main(common + ["--output", str(tmp_path / "full"), "--epochs", "2"])
    (tmp_path / "partial").mkdir(); (tmp_path / "partial/resume.pt").write_bytes(b"x")
    with pytest.raises(ValueError, match="EXISTING_RUN_REQUIRES_RESUME"):
        mura.main(common + ["--output", str(tmp_path / "partial"), "--epochs", "2"])
    with pytest.raises(ValueError, match="RUN_ALREADY_FINISHED"):
        mura.main(common + ["--output", str(tmp_path / "full"), "--epochs", "2", "--resume"])
