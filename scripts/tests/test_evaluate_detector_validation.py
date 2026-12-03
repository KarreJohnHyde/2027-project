"""scripts/evaluate_detector_validation.py on synthetic boxes and a synthetic run directory (no real data)."""
import csv
import json

import numpy as np
import pytest
from PIL import Image

from ml_training import coronary_metrics as cm
from scripts import evaluate_detector_validation as ev


def synthetic_images(count=30, seed=7):
    rng = np.random.default_rng(seed)
    images = []
    for _ in range(count):
        references = []
        for _ in range(rng.integers(1, 4)):
            x, y, size = rng.uniform(0, 400), rng.uniform(0, 400), rng.choice([20.0, 60.0, 120.0])
            references.append([x, y, x + size, y + size])
        boxes, scores = [], []
        for ref in references:
            if rng.random() < 0.7:  # a near hit
                jitter = rng.normal(0, 4, 4)
                box = [ref[0] + jitter[0], ref[1] + jitter[1], ref[2] + abs(jitter[2]) + 1, ref[3] + abs(jitter[3]) + 1]
                boxes.append(box); scores.append(float(rng.uniform(0.3, 1.0)))
        for _ in range(rng.integers(0, 3)):  # false positives
            x, y = rng.uniform(0, 400), rng.uniform(0, 400)
            boxes.append([x, y, x + 30, y + 30]); scores.append(float(rng.uniform(0.0, 0.7)))
        images.append({"boxes": boxes, "scores": scores, "references": references})
    return images


def test_point_estimates_equal_the_metric_library_and_intervals_bracket_them():
    images = synthetic_images()
    result = ev.evaluate(images, threshold=0.5, resamples=200, seed=3)
    m = result["metrics"]
    library = cm.mean_average_precision(images)
    assert m["ap_50"]["value"] == pytest.approx(library["ap_50"], abs=1e-12)
    assert m["map_50_95"]["value"] == pytest.approx(library["map_50_95"], abs=1e-12)
    assert m["froc"]["mean_sensitivity"]["value"] == pytest.approx(cm.froc(images)["mean_sensitivity"], abs=1e-12)
    region = cm.region_metrics(images, 0.5, 0.5)
    assert m["region_at_operating_point"]["f1"]["value"] == region["f1"]
    for key in ("ap_50", "map_50_95"):
        low, high = m[key]["ci95"]["low"], m[key]["ci95"]["high"]
        assert low <= m[key]["value"] <= high
    assert result["bootstrap"] == {"unit": "image", "resamples": 200, "seed": 3, "method": "percentile"}


def test_intervals_are_reproducible_by_seed_and_change_with_it():
    images = synthetic_images()
    first = ev.evaluate(images, 0.5, resamples=100, seed=11)["metrics"]["ap_50"]["ci95"]
    assert ev.evaluate(images, 0.5, resamples=100, seed=11)["metrics"]["ap_50"]["ci95"] == first
    assert ev.evaluate(images, 0.5, resamples=100, seed=12)["metrics"]["ap_50"]["ci95"] != first


def test_pooled_bootstrap_statistic_equals_the_library_on_a_resample():
    images = synthetic_images()
    records = ev.precompute(images, 0.5)
    picked = [0, 0, 3, 5, 5, 5, 9, 17, 22, 29]
    assert ev.map_50_95([records[i] for i in picked]) == pytest.approx(cm.mean_average_precision([images[i] for i in picked])["map_50_95"], abs=1e-12)
    assert ev.size_ap([records[i] for i in picked], "large", cm.IOU_THRESHOLDS) == pytest.approx(
        cm.average_precision_by_size([images[i] for i in picked])["large"]["map_50_95"], abs=1e-9)


def test_all_positive_validation_marks_image_level_specificity_and_auc_not_estimable():
    image_level = ev.evaluate(synthetic_images(), 0.5, resamples=50)["metrics"]["image_level"]
    assert image_level["negative_images"] == 0
    assert set(image_level["not_estimable"]) >= {"specificity", "roc_auc", "pr_auc"}
    assert "roc_auc" not in image_level


def test_negative_images_give_image_level_specificity_and_auc():
    images = synthetic_images() + [{"boxes": [[0, 0, 10, 10]], "scores": [0.2], "references": []},
                                   {"boxes": [], "scores": [], "references": []}]
    image_level = ev.evaluate(images, 0.5, resamples=50)["metrics"]["image_level"]
    assert image_level["negative_images"] == 2 and image_level["specificity"] == 1.0
    assert image_level["roc_auc"] is not None and "not_estimable" not in image_level


def write_run(root, *, predictions_for):
    """A finished-run directory: two validation images, one training image, COCO references."""
    data = root / "data"; data.mkdir()
    coco = {"categories": [{"id": 1, "name": "stenosis"}], "images": [], "annotations": []}
    rows = []
    for image_id, (split, boxes) in enumerate([("train", [[5, 5, 20, 20]]), ("val", [[10, 10, 40, 40]]), ("val", [[50, 50, 90, 80]])], start=1):
        path = data / f"{image_id}.png"
        Image.new("L", (128, 96)).save(path)
        coco["images"].append({"id": image_id, "file_name": path.name, "width": 128, "height": 96})
        for x1, y1, x2, y2 in boxes:
            coco["annotations"].append({"id": len(coco["annotations"]) + 1, "image_id": image_id, "category_id": 1, "bbox": [x1, y1, x2 - x1, y2 - y1]})
        rows.append({"entry": f"img/{image_id}.png", "split": split, "path": str(path), "annotation_file": str(data / "coco.json"), "image_id": image_id})
    (data / "coco.json").write_text(json.dumps(coco), encoding="utf-8")
    run = root / "run"; run.mkdir()
    with (run / "split-manifest.csv").open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0])); writer.writeheader(); writer.writerows(rows)
    (run / "predictions-validation.json").write_text(json.dumps(predictions_for), encoding="utf-8")
    (run / "thresholds.json").write_text(json.dumps({"chosen": {"threshold": 0.5}}), encoding="utf-8")
    (run / "report.json").write_text(json.dumps({
        "model_id": "synthetic_detector", "run_id": "r1", "checkpoint_sha256": "0" * 64, "selection": {"best_epoch": 1},
        "label_definition": {"format": "COCO", "category": "stenosis", "yolo_classes": None, "class_name": "stenosis"},
        "validation": {"metrics": {"ap_50": 1.0, "map_50_95": 1.0}}}), encoding="utf-8")
    return run


def test_main_scores_only_validation_rows_and_never_overwrites(tmp_path):
    predictions = [{"entry": "img/2.png", "boxes": [{"bbox": [10, 10, 40, 40], "score": 0.9}]},
                   {"entry": "img/3.png", "boxes": [{"bbox": [50, 50, 90, 80], "score": 0.8}]}]
    run = write_run(tmp_path, predictions_for=predictions)
    output = tmp_path / "metrics.json"
    assert ev.main(["--run", str(run), "--output", str(output), "--resamples", "50"]) == 0
    payload = json.loads(output.read_text(encoding="utf-8"))
    assert payload["status"] == "DEVELOPMENT_ESTIMATE_REUSED_VALIDATION" and payload["images"] == 2
    assert payload["metrics"]["ap_50"]["value"] == 1.0 and payload["trainer_pycocotools_check"]["abs_difference_ap_50"] == 0.0
    assert payload["independent_validation"] is False and payload["promotion"] is False and payload["target_98_percent"]["qualified"] is False
    assert "entry" not in json.dumps(payload["metrics"])  # aggregates only
    with pytest.raises(FileExistsError):
        ev.main(["--run", str(run), "--output", str(output), "--resamples", "50"])


def test_main_refuses_predictions_that_do_not_cover_the_validation_split(tmp_path):
    run = write_run(tmp_path, predictions_for=[{"entry": "img/2.png", "boxes": []}])
    with pytest.raises(ValueError, match="ONE_PREDICTION_LIST_PER_VALIDATION_IMAGE_REQUIRED"):
        ev.main(["--run", str(run), "--output", str(tmp_path / "m.json"), "--resamples", "10"])
