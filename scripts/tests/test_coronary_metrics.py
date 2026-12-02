"""Coronary metrics against hand-computed values on synthetic masks and boxes."""
import numpy as np
import pytest

from ml_training import coronary_metrics as cm


def test_pixel_metrics_match_hand_counts_and_empty_pairs_are_undefined():
    ref = np.zeros((4, 4), bool); ref[0, :2] = True                      # 2 reference pixels
    pred = np.zeros((4, 4), bool); pred[0, 1:3] = True                   # 1 TP, 1 FP, 1 FN, 13 TN
    m = cm.pixel_metrics(pred, ref)
    assert (m["tp"], m["fp"], m["fn"], m["tn"]) == (1, 1, 1, 13)
    assert m["dice"] == pytest.approx(0.5) and m["iou"] == pytest.approx(1 / 3)
    assert m["sensitivity"] == pytest.approx(0.5) and m["precision"] == pytest.approx(0.5)
    assert m["specificity"] == pytest.approx(13 / 14) and m["pixel_accuracy"] == pytest.approx(14 / 16)
    empty = cm.pixel_metrics(np.zeros((3, 3)), np.zeros((3, 3)))
    assert empty["dice"] is None and empty["iou"] is None and empty["sensitivity"] is None  # never reported as 1 or 0
    with pytest.raises(ValueError):
        cm.pixel_metrics(np.zeros((2, 2)), np.zeros((3, 3)))


def test_box_iou_and_degenerate_boxes():
    assert cm.box_iou([0, 0, 2, 2], [1, 1, 3, 3]) == pytest.approx(1 / 7)
    assert cm.box_iou([0, 0, 1, 1], [2, 2, 3, 3]) == 0
    with pytest.raises(ValueError):
        cm.box_iou([0, 0, 0, 1], [0, 0, 1, 1])


IMAGES = [
    {"boxes": [[0, 0, 10, 10], [50, 50, 60, 60]], "scores": [0.9, 0.6], "references": [[1, 1, 10, 10]]},  # TP + FP
    {"boxes": [[0, 0, 10, 10]], "scores": [0.3], "references": [[0, 0, 10, 10], [20, 20, 30, 30]]},      # TP (low score) + FN
    {"boxes": [], "scores": [], "references": []},                                                        # true negative image
    {"boxes": [[5, 5, 9, 9]], "scores": [0.7], "references": []},                                         # FP on a negative image
]


def test_region_metrics_at_a_score_threshold():
    m = cm.region_metrics(IMAGES, iou_threshold=0.5, score_threshold=0.5)
    assert (m["tp"], m["fp"], m["fn"]) == (1, 2, 2)   # the 0.3 detection is below the threshold
    assert m["precision"] == pytest.approx(1 / 3) and m["recall"] == pytest.approx(1 / 3) and m["f1"] == pytest.approx(1 / 3)
    assert m["mean_matched_box_iou"] == pytest.approx(81 / 100)


def test_average_precision_perfect_and_imperfect():
    perfect = [{"boxes": [[0, 0, 10, 10]], "scores": [0.9], "references": [[0, 0, 10, 10]]}]
    assert cm.average_precision(perfect, 0.5) == pytest.approx(1.0)
    assert cm.mean_average_precision(perfect)["map_50_95"] == pytest.approx(1.0)
    ap = cm.average_precision(IMAGES, 0.5)
    # Ranked: 0.9 TP, 0.7 FP, 0.6 FP, 0.3 TP; 3 references. Envelope precision is 1.0 up to recall 1/3, then 0.5 to 2/3.
    expected = (34 * 1.0 + 33 * 0.5) / 101
    assert ap == pytest.approx(expected)
    assert cm.average_precision([{"boxes": [], "scores": [], "references": []}], 0.5) is None


def test_image_level_metrics_and_auc():
    m = cm.image_level(IMAGES, score_threshold=0.5)
    assert m["confusion_matrix"] == {"tp": 1, "fp": 1, "fn": 1, "tn": 1}
    assert m["sensitivity"] == 0.5 and m["specificity"] == 0.5 and m["accuracy"] == 0.5
    # positives score 0.9 and 0.3; negatives 0.0 and 0.7: pairs won 0.9>0, 0.9>0.7, 0.3>0 => 3 of 4
    assert m["roc_auc"] == pytest.approx(0.75)
    assert cm.roc_auc([0.5, 0.5], [True, False]) == pytest.approx(0.5)  # ties count one half
    assert cm.roc_auc([0.1], [True]) is None


def test_bootstrap_interval_contains_the_point_estimate_and_is_reproducible():
    values = list(np.linspace(0, 1, 50))
    def mean(xs):
        return float(np.mean(xs))

    low, high = cm.bootstrap_ci(values, mean)
    assert low < 0.5 < high and cm.bootstrap_ci(values, mean) == (low, high)
    assert cm.bootstrap_ci([], mean) is None
    assert cm.bootstrap_ci([1, 2, 3], lambda xs: None) is None
