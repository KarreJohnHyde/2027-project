"""scripts/audit_model_readiness.py: integrity verdicts, the readiness decision and test-coverage mapping (no model loads)."""
import hashlib
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parents[1]))
import audit_model_readiness as audit  # noqa: E402


def test_integrity_distinguishes_intact_mismatched_missing_and_absent(tmp_path):
    checkpoint = tmp_path / "weights.pt"
    checkpoint.write_bytes(b"weights")
    good = hashlib.sha256(b"weights").hexdigest()
    assert audit.integrity(tmp_path, {"checkpoint_path": "weights.pt", "checkpoint_sha256": good})["verdict"] == "VERIFIED_INTACT"
    mismatch = audit.integrity(tmp_path, {"checkpoint_path": "weights.pt", "checkpoint_sha256": "0" * 64})
    assert mismatch["verdict"] == "HASH_MISMATCH" and mismatch["sha256_observed"] == good
    assert audit.integrity(tmp_path, {"checkpoint_path": "gone.pt", "checkpoint_sha256": good})["verdict"] == "MISSING_CHECKPOINT"
    assert audit.integrity(tmp_path, {})["verdict"] == "NO_CHECKPOINT"


@pytest.mark.parametrize("verdict, gate, load, expected", [
    ("HASH_MISMATCH", True, {"outcome": "LOADED"}, "HASH_MISMATCH"),  # a hash problem always wins
    ("MISSING_CHECKPOINT", None, None, "MISSING_CHECKPOINT"),
    ("NO_CHECKPOINT", None, None, "NO_CHECKPOINT"),
    ("VERIFIED_INTACT", True, None, "LOAD_NOT_ATTEMPTED"),
    ("VERIFIED_INTACT", True, {"outcome": "LOAD_FAILED"}, "LOAD_FAILED"),
    ("VERIFIED_INTACT", True, {"outcome": "LOADED", "forward": "FAILED"}, "FORWARD_FAILED"),
    ("VERIFIED_INTACT", True, {"outcome": "LOADED", "forward": "OK"}, "INFERENCE_LOADABLE"),
    ("VERIFIED_INTACT", True, {"outcome": "LOADED", "forward": "NOT_RUN"}, "INFERENCE_LOADABLE"),
    ("VERIFIED_INTACT", False, {"outcome": "LOADED", "forward": "OK"}, "LOADABLE_BUT_GATED"),  # a gated model is never "ready"
])
def test_readiness_never_reports_more_than_the_evidence_shows(verdict, gate, load, expected):
    assert audit.readiness(verdict, gate, load) == expected


def test_coverage_maps_model_ids_to_test_files_and_their_junit_results(tmp_path):
    (tmp_path / "test_alpha.py").write_text("MODEL = 'model_a'\n", encoding="utf-8")
    (tmp_path / "test_beta.py").write_text("nothing relevant\n", encoding="utf-8")
    junit = tmp_path / "junit.xml"
    junit.write_text(
        '<testsuites><testsuite>'
        '<testcase classname="backend.tests.test_alpha" name="one"/>'
        '<testcase classname="backend.tests.test_alpha" name="two"><failure message="x"/></testcase>'
        '<testcase classname="backend.tests.test_alpha" name="three"><skipped/></testcase>'
        '</testsuite></testsuites>', encoding="utf-8")
    coverage = audit.test_coverage(["model_a", "model_b"], [tmp_path / "test_alpha.py", tmp_path / "test_beta.py"], junit)
    assert coverage["model_a"] == {"test_files": ["test_alpha"], "junit": {"test_alpha": {"passed": 1, "failed": 1, "skipped": 1}}}
    assert coverage["model_b"] == {"test_files": [], "junit": {}}


def test_synthetic_inputs_stay_inside_each_declared_envelope():
    tabular = audit.synthetic_tabular_values([
        {"name": "age", "type": "number", "min": 20, "max": 80},
        {"name": "smoker", "type": "number", "min": 0, "max": 1, "allowed_values": [0, 1]},
        {"name": "sex", "type": "category", "categories": ["F", "M"]},
    ])
    assert tabular == {"age": 50.0, "smoker": 0, "sex": "F"}
    survival = audit.synthetic_survival_values([{"name": "bilirubin", "minimum": 0.3, "maximum": 28.0},
                                                {"name": "edema", "minimum": 0, "maximum": 1, "allowed_values": [0, 0.5, 1]}])
    assert survival == {"bilirubin": 14.15, "edema": 0} and isinstance(survival["bilirubin"], float)
    beat = audit.synthetic_beat()
    assert len(beat) == 256 and max(range(256), key=beat.__getitem__) == 90


def test_the_synthetic_ecg_csv_has_the_declared_leads_rate_and_length():
    import csv
    import io

    content = audit.synthetic_ecg_csv(["I", "II", "V1"], 100.0, 1000, flat_lead="V1")
    rows = list(csv.reader(io.StringIO(content.decode("utf-8"))))
    assert rows[0] == ["time_s", "I", "II", "V1"] and len(rows) == 1001
    assert float(rows[2][0]) - float(rows[1][0]) == pytest.approx(0.01)
    assert {row[3] for row in rows[1:]} == {"0.000000"} and len({row[1] for row in rows[1:]}) > 100


def test_the_synthetic_volume_has_the_requested_geometry_orientation_and_occupancy(tmp_path):
    nib = pytest.importorskip("nibabel")
    import numpy as np

    path = audit.synthetic_volume_nifti(tmp_path / "v.nii.gz", (40, 36, 20), (1.5, 1.5, 3.0), channels=2, axcodes="LAS", filled_fraction=0.3)
    image = nib.load(str(path))
    assert image.shape == (40, 36, 20, 2) and "".join(nib.aff2axcodes(image.affine)) == "LAS"
    assert tuple(round(float(z), 3) for z in image.header.get_zooms()[:3]) == (1.5, 1.5, 3.0)
    fraction = float(np.any(np.asarray(image.dataobj) != 0, axis=-1).mean())
    assert 0.2 < fraction < 0.4  # about the requested 30 %


def test_the_volume_plan_reads_every_bound_from_the_envelope():
    plan = audit._volume_plan({"matrix": {"i": {"min": 112, "max": 256}, "j": {"min": 120, "max": 256}, "k": {"min": 25, "max": 76}},
                               "in_plane_spacing_mm": {"min": 1.0, "max": 2.0}, "slice_spacing_mm": {"min": 2.0, "max": 4.0},
                               "slice_axis_last": False, "channels": ["DWI", "ADC"], "orientations": ["LAS"],
                               "nonzero_fraction": {"min": 0.14, "max": 1.0}})
    assert plan == {"shape": (112, 120, 25), "spacing": (1.5, 1.5, 3.0), "channels": 2, "axcodes": "LAS", "filled": 0.32, "background": 0.0}
    dense = audit._volume_plan({"in_plane_spacing_mm": {"min": 1.0, "max": 1.0}, "slice_spacing_mm": {"min": 1.0, "max": 1.0},
                                "slice_axis_last": False, "nonzero_fraction": {"min": 0.9993, "max": 1.0}})
    assert dense["background"] == 10.0  # an almost fully non-zero development set needs a non-zero background
    cine = audit._volume_plan({"in_plane_spacing_mm": {"min": 1.0, "max": 2.0}, "slice_spacing_mm": {"min": 1.0, "max": 1.2}})
    assert cine["spacing"][2] > cine["spacing"][0]  # slice axis last: the thickest spacing goes on the third axis


def test_the_synthetic_echo_video_decodes_with_its_declared_size_rate_and_length(tmp_path):
    cv2 = pytest.importorskip("cv2")

    path = audit.synthetic_echo_avi(tmp_path / "e.avi", size=112, fps=50.0, frames=70)
    capture = cv2.VideoCapture(str(path))
    try:
        frames = 0
        while True:
            ok, frame = capture.read()
            if not ok:
                break
            assert frame.shape == (112, 112, 3)
            frames += 1
        assert frames == 70 and round(capture.get(cv2.CAP_PROP_FPS)) == 50
    finally:
        capture.release()


def test_refused_with_requires_the_named_refusal_code():
    def refuse():
        raise ValueError("OUT_OF_DEVELOPMENT_RANGE: age")

    assert audit.refused_with(refuse, "OUT_OF_DEVELOPMENT_RANGE")
    assert not audit.refused_with(refuse, "UNKNOWN_FIELD")  # the wrong refusal is not a pass
    assert not audit.refused_with(lambda: None, "OUT_OF_DEVELOPMENT_RANGE")  # accepting the input is not a refusal


def test_the_audit_refuses_to_run_with_the_gpu_visible(monkeypatch):
    monkeypatch.delenv("CUDA_VISIBLE_DEVICES", raising=False)
    with pytest.raises(SystemExit, match="CUDA_VISIBLE_DEVICES=-1"):
        audit.run(None, 0)


def test_synthetic_image_png_produces_coloured_uniform_and_achromatic_variants(tmp_path):
    import numpy as np
    from PIL import Image

    coloured = audit.synthetic_image_png(tmp_path / "grad.png", width=96, height=80)
    with Image.open(coloured) as img:
        assert img.size == (96, 80) and img.mode == "RGB"
        arr = np.asarray(img, dtype=np.float32)
        assert arr.std() > 20.0
        chroma = float((np.abs(arr[..., 0] - arr[..., 1]) + np.abs(arr[..., 1] - arr[..., 2])).mean() / 2)
        assert chroma > 10.0

    blank = audit.synthetic_image_png(tmp_path / "blank.png", uniform=True)
    with Image.open(blank) as img:
        assert float(np.asarray(img, dtype=np.float32).std()) == 0.0

    grey = audit.synthetic_image_png(tmp_path / "grey.png", achromatic=True)
    with Image.open(grey) as img:
        arr = np.asarray(img, dtype=np.float32)
        assert float(np.abs(arr[..., 0] - arr[..., 1]).max()) == 0.0 and arr.std() > 20.0


def test_validate_image_2d_output_checks_all_four_task_contracts():
    from pycocotools import mask as coco_mask
    import numpy as np

    cls_model = {"task": "image_classification", "supported_classes": ["a", "b"], "requires_clinical_features": True}
    cls_out = {
        "type": "classification", "exif_orientation_applied": 1, "top_class": "b", "top_probability": 0.7,
        "classes": [{"class": "b", "probability": 0.7}, {"class": "a", "probability": 0.3}],
        "clinical_metadata": {"fields": ["age"]},
    }
    assert audit.validate_image_2d_output(cls_model, cls_out, (128, 128))
    assert not audit.validate_image_2d_output(cls_model, {**cls_out, "clinical_metadata": None}, (128, 128))
    assert not audit.validate_image_2d_output(cls_model, {**cls_out, "classes": [{"class": "b", "probability": 0.7}]}, (128, 128))

    ml_model = {"task": "multilabel_image_classification", "supported_classes": ["epidural", "any"]}
    ml_out = {
        "type": "multilabel_classification", "exif_orientation_applied": 1,
        "labels": [
            {"label": "epidural", "probability": 0.1, "threshold": 0.4, "at_or_above_threshold": False},
            {"label": "any", "probability": 0.8, "threshold": 0.5, "at_or_above_threshold": True},
        ],
        "positive_labels": ["any"],
    }
    assert audit.validate_image_2d_output(ml_model, ml_out, (128, 128))
    assert not audit.validate_image_2d_output(ml_model, {**ml_out, "positive_labels": []}, (128, 128))

    det_model = {"task": "object_detection", "supported_classes": ["fracture"]}
    det_out = {
        "type": "detection", "exif_orientation_applied": 1, "class": "fracture", "image_size": [128, 128],
        "display_score_threshold": 0.5,
        "boxes": [{"bbox_xyxy": [10.0, 10.0, 50.0, 60.0], "score": 0.75, "above_display_threshold": True}],
    }
    assert audit.validate_image_2d_output(det_model, det_out, (128, 128))
    bad_box = {**det_out, "boxes": [{"bbox_xyxy": [10.0, 10.0, 200.0, 60.0], "score": 0.75, "above_display_threshold": True}]}
    assert not audit.validate_image_2d_output(det_model, bad_box, (128, 128))

    seg_model = {"task": "semantic_segmentation", "supported_classes": ["polyp"]}
    binary = np.zeros((128, 128), dtype=np.uint8, order="F")
    binary[10:30, 20:40] = 1
    rle = coco_mask.encode(binary)
    seg_out = {
        "type": "segmentation", "exif_orientation_applied": 1, "image_size": [128, 128],
        "foreground_label": "polyp", "foreground_classes": ["polyp"], "foreground_area_px": 400,
        "segments": [{"class_index": 1, "segment": "polyp", "area_px": 400,
                      "rle": {"size": rle["size"], "counts": rle["counts"].decode("ascii")}}],
    }
    assert audit.validate_image_2d_output(seg_model, seg_out, (128, 128))
    assert not audit.validate_image_2d_output(seg_model, {**seg_out, "foreground_area_px": 999}, (128, 128))
