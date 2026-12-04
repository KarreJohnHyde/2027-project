"""Error analysis on synthetic boxes: causes, counts equal to coronary_metrics, anchor fit and localisation bias."""
import json
import math

import pytest

from ml_training import coronary_metrics as cm
from scripts import analyze_detector_errors as ea

REFS = [[0, 0, 10, 10], [50, 50, 60, 60], [100, 100, 110, 110], [300, 300, 340, 340]]
BOXES = [[0, 0, 10, 10],        # 0.9  TP on ref 0
         [0, 0, 10, 9],         # 0.8  duplicate of ref 0
         [50, 50, 56, 60],      # 0.7  TP on ref 1 (IoU 0.6)
         [100, 100, 104, 110],  # 0.6  localisation (IoU 0.4); ref 2 missed although overlapped
         [200, 200, 210, 210],  # 0.65 background
         [300, 300, 340, 340]]  # 0.1  below the cutoff: ref 3 found only below it
SCORES = [0.9, 0.8, 0.7, 0.6, 0.65, 0.1]


def test_each_detection_and_missed_box_gets_its_cause():
    result = ea.classify_image(BOXES, SCORES, REFS, threshold=0.5)
    assert [round(p[2], 6) for p in result["pairs"]] == [1.0, 0.6]
    assert sorted(c for c, _ in result["fp"]) == ["background", "duplicate", "localisation"]
    assert sorted(c for c, _ in result["missed"]) == ["found_only_below_cutoff", "poorly_localised_detection_above_cutoff"]
    assert result["best_any_iou"][3] == pytest.approx(1.0)


def test_counts_equal_coronary_metrics_and_iou_summaries_hold():
    images = [{"boxes": BOXES, "scores": SCORES, "references": REFS}, {"boxes": [], "scores": [], "references": [[5, 5, 20, 20]]}]
    result = ea.errors(images, 0.5)
    library = cm.region_metrics(images, 0.5, 0.5)
    assert (result["tp"], result["fp"], result["fn"]) == (library["tp"], library["fp"], library["fn"]) == (2, 3, 3)
    assert result["false_negative_causes"]["no_detection_nearby"] == 1
    assert result["true_positive_share_iou_at_least_0_75"] == pytest.approx(0.5)
    assert result["localisation_ceiling_any_score"]["share_at_least_0_5"] == pytest.approx(3 / 5)


def test_bias_measures_centre_offset_and_log_size_ratio():
    out = ea.bias([([5, 0, 15, 10], [0, 0, 10, 10]), ([0, 0, 20, 10], [0, 0, 10, 10])])
    assert out["centre_offset_x_over_width"]["max"] == pytest.approx(0.5)
    assert out["log_width_ratio"]["max"] == pytest.approx(math.log(2))
    assert out["log_height_ratio"]["max"] == pytest.approx(0.0)


def test_anchor_coverage_uses_the_model_input_scale():
    # A 512 x 512 image is resized by min(768 / 512, 1024 / 512) = 1.5: a 64 px box becomes 96 px.
    assert ea.input_scale(512, 512, 768, 1024) == pytest.approx(1.5)
    items = [{"width": 512, "height": 512, "boxes": [[0, 0, 64 / 1.5, 64 / 1.5], [0, 0, 64, 64]]}]
    coverage = ea.anchor_coverage(items, {"sizes": (64,), "aspect_ratios": (1.0,)}, 768, 1024)
    assert coverage["best_shape_iou"]["max"] == pytest.approx(1.0)
    assert coverage["best_shape_iou"]["min"] == pytest.approx((64 * 64) / (96 * 96))
    assert coverage["share_at_least_0_7"] == pytest.approx(0.5)


def test_annotation_consistency_checks_box_bounds_area_and_fill_and_refuses_test_rows(tmp_path):
    coco = {"categories": [{"id": 1, "name": "stenosis"}, {"id": 2, "name": "other"}], "images": [],
            "annotations": [
                # A right triangle: bounds equal the box, area 50 is right, the polygon fills half the box.
                {"id": 1, "image_id": 1, "category_id": 1, "segmentation": [[0, 0, 10, 0, 0, 10]], "area": 50, "bbox": [0, 0, 10, 10],
                 "attributes": {"occluded": False}},
                # Box 3 px wider than its polygon, stored area 10 % high.
                {"id": 2, "image_id": 1, "category_id": 1, "segmentation": [[0, 0, 10, 0, 10, 10, 0, 10]], "area": 110, "bbox": [0, 0, 13, 10]},
                {"id": 3, "image_id": 1, "category_id": 2, "segmentation": [[0, 0, 1, 0, 1, 1]], "area": 0.5, "bbox": [0, 0, 1, 1]},
                {"id": 4, "image_id": 9, "category_id": 1, "segmentation": [[0, 0, 1, 0, 1, 1]], "area": 0.5, "bbox": [0, 0, 1, 1]}]}
    path = tmp_path / "train.json"
    path.write_text(json.dumps(coco), encoding="utf-8")
    result = ea.annotation_consistency([{"split": "train", "annotation_file": str(path), "image_id": "1"}], "stenosis")
    assert result["annotations"] == 2 and result["boxes_off_polygon_bounds_by_more_than_1px"] == 1
    assert result["box_vs_polygon_bounds_max_abs_px"]["max"] == pytest.approx(3.0)
    assert result["stored_area_vs_polygon_area_relative_difference"]["max"] == pytest.approx(0.1)
    assert result["polygon_fill_of_its_box"]["min"] == pytest.approx(0.5)
    assert result["attributes"] == {"occluded=False": 1}
    with pytest.raises(ValueError, match="ONLY_DEVELOPMENT"):
        ea.annotation_consistency([{"split": "test", "annotation_file": str(path), "image_id": "1"}], "stenosis")


def test_geometry_counts_border_boxes_overlaps_and_size_classes():
    items = [{"width": 100, "height": 100, "boxes": [[0, 10, 20, 30], [1, 10, 20, 30], [40, 40, 140 - 40, 100]]},
             {"width": 100, "height": 100, "boxes": []}]
    g = ea.geometry(items)
    assert (g["boxes"], g["images_without_box"], g["touching_image_border"], g["same_image_pairs_iou_at_least_0_5"]) == (3, 1, 2, 1)
    assert g["size_class"] == {"small": 2, "medium": 1}


def test_degenerate_geometry_is_recorded_without_infinite_metrics(tmp_path):
    path = tmp_path / "train.json"
    path.write_text(json.dumps({"categories": [{"id": 1, "name": "stenosis"}], "annotations": [
        {"image_id": 1, "category_id": 1, "segmentation": [[0, 0, 1, 1, 2, 2]], "area": 0, "bbox": [0, 0, 2, 2]},
    ]}), encoding="utf-8")
    result = ea.annotation_consistency([{"split": "train", "annotation_file": str(path), "image_id": "1"}], "stenosis")
    assert result["degenerate_polygons"] == 1
    assert result["stored_area_vs_polygon_area_relative_difference"] is None
    json.dumps(result, allow_nan=False)
    with pytest.raises(ValueError, match="INVALID_DEVELOPMENT_BOX_GEOMETRY"):
        ea.geometry([{"width": 10, "height": 10, "boxes": [[0, 0, 2, 0]]}])
