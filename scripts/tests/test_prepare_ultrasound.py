"""Muscle and nerve ultrasound preparation on tiny generated archives (no real data)."""
import csv
import hashlib
import io
import json
import zipfile

import numpy as np
import pytest
from PIL import Image

from ml_training import prepare_muscle_ultrasound, prepare_nerve_ultrasound


def png(value, mask=False, fmt="PNG"):
    array = np.zeros((24, 32), np.uint8)
    if mask:
        array[6:18, 8:24] = 255
    else:
        array[:] = value
    buffer = io.BytesIO()
    Image.fromarray(array).save(buffer, format=fmt)
    return buffer.getvalue()


def read(path):
    with path.open(encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def test_muscle_split_keeps_each_subject_in_one_partition_across_muscles(tmp_path):
    archive = tmp_path / "muscle.zip"
    root = "Polito-Radboud-DeepLearningUS/"
    with zipfile.ZipFile(archive, "w") as zf:
        for subject in range(1000, 1040):
            for muscle in ("BB", "TA"):
                condition = "Pathological" if subject % 4 == 0 else "Healthy"
                stem = f"{root}{muscle}/{condition}/%s/anon_{subject}_1.png"
                zf.writestr(stem % "Images", png(subject % 200))
                zf.writestr(stem % "Masks", png(0, mask=True))
        zf.writestr(root + "Segmentation_models/main.py", "print('never extracted')")
    sha = hashlib.sha256(archive.read_bytes()).hexdigest()
    out, extracted = tmp_path / "derived", tmp_path / "extracted"
    prepare_muscle_ultrasound.main(["--archive", str(archive), "--expected-sha256", sha, "--extract-to", str(extracted), "--output-dir", str(out)])
    rows = read(out / "samples.csv")
    assert len(rows) == 80
    split_of = {}
    for row in rows:
        assert split_of.setdefault(row["group_id"], row["split"]) == row["split"]
    assert {r["split"] for r in rows} == {"train", "val", "test"}
    assert not list(extracted.rglob("*.py"))
    assert json.loads((out / "preparation.json").read_text())["subjects_in_more_than_one_split"] == 0


def test_muscle_preparation_refuses_a_wrong_archive_hash(tmp_path):
    archive = tmp_path / "muscle.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        zf.writestr("x.txt", "x")
    with pytest.raises(SystemExit, match="ARCHIVE_SHA256_MISMATCH"):
        prepare_muscle_ultrasound.main(["--archive", str(archive), "--expected-sha256", "0" * 64, "--extract-to", str(tmp_path / "e"), "--output-dir", str(tmp_path / "o")])


def test_nerve_preparation_never_extracts_label_bearing_fused_images(tmp_path):
    archive = tmp_path / "Final.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for group in ("Control", "CTS"):
            for number in range(1, 13):
                zf.writestr(f"Final/{group}/{number} B-mode.bmp", png(number * 7 + (group == "CTS"), fmt="BMP"))
                zf.writestr(f"Final/{group}/{number} Mask.bmp", png(0, mask=True, fmt="BMP"))
                zf.writestr(f"Final/{group}/{number} FusedB.bmp", png(1, fmt="BMP"))
                zf.writestr(f"Final/{group}/{number} FusedE.bmp", png(1, fmt="BMP"))
            zf.writestr(f"Final/{group}/untitled2.m", "clc")
    md5 = hashlib.md5(archive.read_bytes()).hexdigest()
    out, extracted = tmp_path / "derived", tmp_path / "extracted"
    prepare_nerve_ultrasound.main(["--archive", str(archive), "--expected-md5", md5, "--extract-to", str(extracted), "--output-dir", str(out)])
    assert not list(extracted.rglob("*Fused*")) and not list(extracted.rglob("*.m"))
    rows = read(out / "samples.csv")
    assert len(rows) == 24 and {r["stratum"] for r in rows} == {"Control", "CTS"}
    assert all("B-mode" in r["path"] and "Mask" in r["mask_path"] for r in rows)
    assert {r["split"] for r in rows} == {"train", "val", "test"}


def test_nerve_duplicate_images_share_one_group(tmp_path):
    archive = tmp_path / "Final.zip"
    with zipfile.ZipFile(archive, "w") as zf:
        for number in range(1, 11):
            value = 50 if number in (1, 2) else number * 9  # wrists 1 and 2 carry the identical image
            zf.writestr(f"Final/Control/{number} B-mode.bmp", png(value, fmt="BMP"))
            zf.writestr(f"Final/Control/{number} Mask.bmp", png(0, mask=True, fmt="BMP"))
    md5 = hashlib.md5(archive.read_bytes()).hexdigest()
    out = tmp_path / "derived"
    prepare_nerve_ultrasound.main(["--archive", str(archive), "--expected-md5", md5, "--extract-to", str(tmp_path / "e"), "--output-dir", str(out)])
    rows = {r["wrist"]: r for r in read(out / "samples.csv")}
    assert rows["Control_001"]["group_id"] == rows["Control_002"]["group_id"] and rows["Control_001"]["split"] == rows["Control_002"]["split"]
