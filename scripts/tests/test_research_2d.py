"""ml_training.research_2d on tiny generated images (no real data)."""
import csv
import json

import numpy as np
import pytest
from PIL import Image

pytest.importorskip("monai")
from ml_training import research_2d  # noqa: E402



@pytest.fixture(autouse=True)
def isolated_repository(tmp_path, monkeypatch):
    monkeypatch.setattr(research_2d, "ROOT", tmp_path)

def make_rows(tmp_path, groups_by_split, mask=False):
    rows = []
    for split, groups in groups_by_split.items():
        for group, labels in groups.items():
            for index, label in enumerate(labels):
                value = 40 if label == "a" else 200
                path = tmp_path / f"{split}-{group}-{index}.png"
                Image.fromarray(np.full((32, 32, 3), value, np.uint8)).save(path)
                row = {"path": str(path), "label": label, "split": split, "group_id": group}
                if mask:
                    target = np.zeros((32, 32), np.uint8)
                    target[8:24, 8:24] = 255
                    mask_path = tmp_path / f"{split}-{group}-{index}-mask.png"
                    Image.fromarray(target).save(mask_path)
                    row["mask_path"] = str(mask_path)
                    row["stratum"] = label
                rows.append(row)
    path = tmp_path / "samples.csv"
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    return path


def run(tmp_path, samples, *extra):
    protocol = tmp_path / "protocol.json"
    protocol.write_text("{}")
    out = tmp_path / "artifacts/training/run"
    research_2d.main([*extra, "--samples", str(samples), "--output", str(out), "--protocol", str(protocol), "--epochs", "2",
                      "--batch-size", "4", "--size", "32", "--threads", "1"])
    return json.loads((out / "execution.json").read_text())


def test_holdout_classification_reports_grouped_metrics(tmp_path):
    samples = make_rows(tmp_path, {"train": {"g1": "aabb", "g2": "abab"}, "val": {"g3": "ab"}, "test": {"g4": "aabb", "g5": "ab"}})
    result = run(tmp_path, samples, "classify")
    fold = result["result"]["folds"]["holdout"]
    assert fold["test"]["test_images"] == 6 and fold["test"]["test_groups"] == 2 and fold["selection"]["selected_epoch"] in (1, 2)
    assert "auroc" in fold["test"] and result["clinical_validation"] is False


def test_twofold_marks_classes_missing_from_training_not_evaluable(tmp_path):
    # side A (train+val) has only class a; side B (test) has a and b: fold 2 trains on B and tests on A.
    samples = make_rows(tmp_path, {"train": {"g1": "aaaa"}, "val": {"g2": "aa"}, "test": {"g3": "abab"}})
    result = run(tmp_path, samples, "classify", "--design", "twofold")
    fold1 = result["result"]["folds"]["fold1_trainA_testB"]["test"]
    assert fold1["per_class"]["b"]["status"] == "NOT_EVALUABLE" and fold1["evaluable_classes"] == ["a"]


def test_group_leakage_is_refused(tmp_path):
    samples = make_rows(tmp_path, {"train": {"g1": "ab"}, "val": {"g2": "ab"}, "test": {"g1": "ab"}})
    with pytest.raises(SystemExit, match="GROUP_LEAKAGE"):
        run(tmp_path, samples, "classify")


def test_segmentation_selects_on_validation_and_scores_test(tmp_path):
    samples = make_rows(tmp_path, {"train": {"s1": "aa", "s2": "ab"}, "val": {"s3": "a"}, "test": {"s4": "ab", "s5": "b"}}, mask=True)
    result = run(tmp_path, samples, "segment")
    test = result["result"]["test"]
    assert test["images"] == 3 and 0.0 <= test["mean_dice"] <= 1.0 and result["result"]["checkpoint_sha256"]
    # Each stratum (here the label stands in for the muscle) is reported with its own image and subject counts.
    assert test["by_stratum"]["a"]["images"] == 1 and test["by_stratum"]["b"] == {**test["by_stratum"]["b"], "images": 2, "groups": 2}
    with (tmp_path / "artifacts/training/run" / "test_dice.csv").open(encoding="utf-8") as handle:
        assert len(list(csv.DictReader(handle))) == 3
