"""ARCADE split audit on synthetic noise images: copies, flips and byte duplicates of training images are removed
from validation; distinct images stay; the test annotation file is never opened; tampering is refused."""
import csv
import json
import shutil

import numpy as np
import pytest
from PIL import Image

from ml_training import coronary_split_audit as audit

FIELDS = ["entry", "path", "split", "annotation_file", "image_id", "annotations", "width", "height", "group_id", "dhash", "cross_split_duplicate"]


def _image(path, seed, flip=False):
    pixels = np.random.default_rng(seed).integers(0, 256, (96, 96), dtype=np.uint8)
    Image.fromarray(pixels[:, ::-1] if flip else pixels).save(path)


def _dataset(tmp_path, extra_val=20, identifier=None, extra_train=0):
    """Train: images 0-2 and `extra_train` distinct images. Val: a flipped copy of train 0, a byte copy of train 1, and
    `extra_val` distinct images. Test: a copy of train 0 whose annotation file does not exist (opening it would fail)."""
    rows, coco = [], {"train": {"images": [], "annotations": []}, "val": {"images": [], "annotations": []}}
    def add(split, name, make, group):
        path = tmp_path / f"{split}-{name}.png"; make(path)
        image_id = len(coco.get(split, {"images": []})["images"]) + 1 if split in coco else 1
        annotation_file = tmp_path / f"{split}.json"
        if split in coco:
            entry = {"id": image_id, "file_name": path.name, "width": 96, "height": 96, "date_captured": 0}
            if identifier: entry[identifier] = "X1"
            coco[split]["images"].append(entry)
            coco[split]["annotations"].append({"id": len(coco[split]["annotations"]) + 1, "image_id": image_id, "category_id": 26, "bbox": [10, 10, 40, 40]})
        rows.append({"entry": f"{split}/{name}", "path": str(path), "split": split, "annotation_file": str(annotation_file),
                     "image_id": str(image_id), "annotations": "1", "width": "96", "height": "96", "group_id": group, "dhash": "0", "cross_split_duplicate": "0"})
    for k in range(3):
        add("train", f"t{k}", lambda p, k=k: _image(p, k), f"g{k}")
    for k in range(extra_train):
        add("train", f"x{k}", lambda p, k=k: _image(p, 1000 + k), f"gx{k}")
    add("val", "flip0", lambda p: _image(p, 0, flip=True), "gv0")
    add("val", "copy1", lambda p: shutil.copyfile(tmp_path / "train-t1.png", p), "gv1")
    for k in range(extra_val):
        add("val", f"v{k}", lambda p, k=k: _image(p, 100 + k), f"gv{k + 2}")
    add("test", "copy0", lambda p: shutil.copyfile(tmp_path / "train-t0.png", p), "gx")
    for split, data in coco.items():
        (tmp_path / f"{split}.json").write_text(json.dumps(data), encoding="utf-8")
    manifest = tmp_path / "samples.csv"
    with manifest.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS); writer.writeheader(); writer.writerows(rows)
    return manifest


def _run(tmp_path, **kwargs):
    manifest = _dataset(tmp_path, **kwargs)
    record = audit.audit(manifest, tmp_path / "amended.csv", tmp_path / "amendment.json")
    return manifest, record


def test_flipped_and_byte_copies_leave_validation_and_distinct_images_stay(tmp_path):
    manifest, record = _run(tmp_path)
    excluded = {item["entry"]: item for item in record["excluded_validation"]}
    assert set(excluded) == {"val/flip0", "val/copy1"}
    assert "R2_bytes" in excluded["val/copy1"]["relations"] and "R5_structure" in excluded["val/flip0"]["relations"]
    assert record["status"] == "PASSED" and record["excluded_test_rows"] == 1 and record["test_annotations_opened"] is False
    kept = audit.read_rows(tmp_path / "amended.csv")
    assert {r["split"] for r in kept} == {"train", "val"} and sum(r["split"] == "train" for r in kept) == 3
    assert record["distribution_before"]["val"]["images"] == 22 and record["distribution_after"]["val"]["images"] == 20
    assert record["patient_or_study_identifiers_available"] is False
    _amended, rows, info = audit.load_amendment(tmp_path / "amendment.json", manifest)
    assert len(rows) == 23 and info["excluded_validation"] == 2


def test_insufficient_validation_coverage_is_not_a_usable_amendment(tmp_path):
    manifest, record = _run(tmp_path, extra_val=2)   # 2 of 4 validation images excluded
    assert record["status"] == "OPTION_A_INSUFFICIENT_VALIDATION_COVERAGE"
    with pytest.raises(ValueError, match="PASSED_SPLIT_AMENDMENT_REQUIRED"):
        audit.load_amendment(tmp_path / "amendment.json", manifest)


def test_an_identifier_field_stops_the_audit_for_review(tmp_path):
    with pytest.raises(ValueError, match="UNEXPECTED_IDENTIFIER_FIELD_PRESENT"):
        _run(tmp_path, identifier="patient_id")


def test_tampering_with_either_manifest_is_refused(tmp_path):
    manifest, _ = _run(tmp_path)
    amended = tmp_path / "amended.csv"
    original = amended.read_text(encoding="utf-8")
    amended.write_text(original + original.splitlines()[1] + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="AMENDED_MANIFEST_CHANGED"):
        audit.load_amendment(tmp_path / "amendment.json", manifest)
    amended.write_text(original, encoding="utf-8")
    manifest.write_text(manifest.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="NOT_BOUND_TO_CANONICAL_MANIFEST"):
        audit.load_amendment(tmp_path / "amendment.json", manifest)


def _rebuild(tmp_path, **kwargs):
    manifest = _dataset(tmp_path, **kwargs)
    record = audit.rebuild(manifest, tmp_path / "rebuilt.csv", tmp_path / "rebuild.json")
    return manifest, record


def test_rebuild_keeps_components_whole_and_quarantines_everything_linked_to_test(tmp_path):
    manifest, record = _rebuild(tmp_path, extra_train=60)
    assert record["status"] == "PASSED" and all(record["acceptance"]["checks"].values())
    # train 0, its flipped validation copy and the test copy form one component: none of it is used
    assert {item["entry"] for item in record["quarantined_development"]} == {"train/t0", "val/flip0"}
    rows = audit.read_rows(tmp_path / "rebuilt.csv")
    sides = {}
    for row in rows:
        sides.setdefault(row["audit_component"], set()).add(row["split"])
    assert all(len(s) == 1 for s in sides.values())
    by_entry = {row["entry"]: row for row in rows}
    assert by_entry["train/t1"]["split"] == by_entry["val/copy1"]["split"]           # byte copies stay together
    assert record["validation_targets_boxes_by_size"]["medium"] == 22
    assert 22 <= record["distribution_after"]["val"]["stenosis_boxes"] <= 25
    assert record["test_split"]["annotations_opened"] is False and record["registered_initialization_permitted"] is False
    _rebuilt, loaded, info = audit.load_amendment(tmp_path / "rebuild.json", manifest)
    assert info["kind"] == "REBUILD" and info["quarantined_development"] == 2 and len(loaded) == len(rows)
    assert info["canonical_train_rows_in_validation"] == record["moved"].get("train_to_val", 0)


def test_rebuild_that_starves_training_is_recorded_and_refused(tmp_path):
    manifest, record = _rebuild(tmp_path)          # 3 training images: validation would take almost all of them
    assert record["status"] == "REBUILD_CRITERIA_NOT_MET" and record["acceptance"]["checks"]["train_images"] is False
    with pytest.raises(ValueError, match="PASSED_SPLIT_AMENDMENT_REQUIRED"):
        audit.load_amendment(tmp_path / "rebuild.json", manifest)


def test_a_rebuilt_row_that_differs_from_its_canonical_row_is_refused(tmp_path):
    manifest, _record = _rebuild(tmp_path, extra_train=60)
    rebuilt = tmp_path / "rebuilt.csv"
    text = rebuilt.read_text(encoding="utf-8").replace(",96,96,", ",97,96,", 1)
    rebuilt.write_text(text, encoding="utf-8")
    data = json.loads((tmp_path / "rebuild.json").read_text(encoding="utf-8"))
    data["rebuilt_manifest_sha256"] = audit.sha256_file(rebuilt)      # even with the hash re-recorded
    (tmp_path / "rebuild.json").write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(ValueError, match="REBUILT_ROW_NOT_A_CANONICAL_DEVELOPMENT_ROW"):
        audit.load_amendment(tmp_path / "rebuild.json", manifest)
