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


def _random_images(seed, count=40):
    """Lesion-like boxes of all three COCO sizes, with jittered, missed and spurious detections."""
    rng = np.random.default_rng(seed)
    images = []
    for _ in range(count):
        references, boxes, scores = [], [], []
        for _ in range(rng.integers(0, 4)):
            side = float(rng.choice([12, 20, 40, 70, 120]))
            x, y = rng.uniform(0, 380, 2)
            references.append([x, y, x + side, y + side * rng.uniform(.7, 1.3)])
            if rng.random() < .8:
                j = rng.normal(0, side * .12, 4)
                boxes.append([x + j[0], y + j[1], x + side + j[2], references[-1][3] + j[3]]); scores.append(float(rng.random()))
        for _ in range(rng.integers(0, 3)):
            side = float(rng.choice([10, 30, 100])); x, y = rng.uniform(0, 380, 2)
            boxes.append([x, y, x + side, y + side]); scores.append(float(rng.random()))
        images.append({"boxes": boxes, "scores": scores, "references": references})
    return images


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_ap_by_size_is_identical_to_pycocotools(seed, capsys):
    pycocotools = pytest.importorskip("pycocotools.cocoeval")
    from pycocotools.coco import COCO
    images = _random_images(seed)
    gt = {"images": [{"id": k + 1, "width": 512, "height": 512} for k in range(len(images))], "categories": [{"id": 1, "name": "stenosis"}],
          "annotations": []}
    detections = []
    for k, image in enumerate(images):
        for r in image["references"]:
            w, h = r[2] - r[0], r[3] - r[1]
            gt["annotations"].append({"id": len(gt["annotations"]) + 1, "image_id": k + 1, "category_id": 1, "bbox": [r[0], r[1], w, h], "area": w * h, "iscrowd": 0})
        for b, s in zip(image["boxes"], image["scores"]):
            detections.append({"image_id": k + 1, "category_id": 1, "bbox": [b[0], b[1], b[2] - b[0], b[3] - b[1]], "score": s})
    coco = COCO(); coco.dataset = gt; coco.createIndex()
    evaluator = pycocotools.COCOeval(coco, coco.loadRes(detections), "bbox"); evaluator.evaluate(); evaluator.accumulate(); evaluator.summarize()
    capsys.readouterr()
    ours = cm.average_precision_by_size(images)
    for area, index in (("small", 3), ("medium", 4), ("large", 5)):
        expected = evaluator.stats[index]
        assert (ours[area]["map_50_95"] if ours[area]["map_50_95"] is not None else -1) == pytest.approx(expected, abs=1e-12)
    assert cm.average_precision_in_range(images, 0.5, "all") == pytest.approx(evaluator.stats[1], abs=1e-12)
    assert cm.average_precision_in_range(images, 0.5, "all") == pytest.approx(cm.average_precision(images, 0.5), abs=1e-12)


def test_froc_and_false_positives_per_image():
    # Ranked over IMAGES: 0.9 TP, 0.7 FP, 0.6 FP, 0.3 TP; 3 references; 4 images.
    result = cm.froc(IMAGES, rates=(0.125, 0.25, 0.5, 1.0))
    assert result["sensitivity_at"] == {"0.125": pytest.approx(1 / 3), "0.25": pytest.approx(1 / 3), "0.5": pytest.approx(2 / 3), "1.0": pytest.approx(2 / 3)}
    assert result["mean_sensitivity"] == pytest.approx(0.5)
    assert cm.froc([{"boxes": [], "scores": [], "references": []}])["mean_sensitivity"] is None
    assert cm.region_metrics(IMAGES, 0.5, 0.5)["false_positives_per_image"] == pytest.approx(2 / 4)


def test_pr_auc_matches_scikit_learn_including_ties():
    metrics = pytest.importorskip("sklearn.metrics")
    rng = np.random.default_rng(7)
    for _ in range(20):
        labels = rng.random(60) < .3
        scores = np.round(rng.random(60), 1)   # many ties
        if labels.any():
            assert cm.pr_auc(scores, labels) == pytest.approx(metrics.average_precision_score(labels, scores), abs=1e-12)
    assert cm.pr_auc([0.2, 0.4], [False, False]) is None
    assert cm.image_level(IMAGES, 0.5)["pr_auc"] == pytest.approx(cm.pr_auc([0.9, 0.3, 0.0, 0.7], [True, True, False, False]))


def test_calibration_brier_and_expected_calibration_error():
    result = cm.calibration([0.0, 1.0, 0.25, 0.25, 0.25, 0.25], [False, True, True, False, False, False])
    assert result["brier"] == pytest.approx((0 + 0 + 0.75 ** 2 + 3 * 0.25 ** 2) / 6)
    assert result["ece"] == pytest.approx(0.0)        # the 0.25 bin holds one positive in four
    assert cm.calibration([0.95, 0.95], [False, False])["ece"] == pytest.approx(0.95)
    assert cm.calibration([], [])["brier"] is None
    with pytest.raises(ValueError, match="PROBABILITIES_REQUIRED"):
        cm.calibration([1.2], [True])


def _vessels():
    """A thick horizontal vessel (9 px wide) and a thin vertical branch (3 px wide)."""
    ref = np.zeros((64, 64), bool)
    ref[28:37, 4:60] = True
    ref[37:60, 40:43] = True
    return ref


def test_cl_dice_rewards_topology_and_is_undefined_without_a_centreline():
    ref = _vessels()
    assert cm.cl_dice(ref, ref) == pytest.approx(1.0)
    thick_only = ref.copy(); thick_only[37:, :] = False
    assert 0 < cm.cl_dice(thick_only, ref) < 1                     # the missing branch lowers topology sensitivity
    assert cm.cl_dice(np.zeros_like(ref), ref) is None
    with pytest.raises(ValueError, match="TWO_D"):
        cm.cl_dice(np.zeros((2, 2, 2)), np.zeros((2, 2, 2)))


def test_hd95_of_a_shifted_square_and_empty_masks():
    a = np.zeros((40, 40), bool); a[10:20, 10:20] = True
    b = np.zeros((40, 40), bool); b[10:20, 13:23] = True
    assert cm.hd95(a, a) == 0.0
    assert cm.hd95(a, b) == pytest.approx(3.0)
    assert cm.hd95(a, b, spacing=(1.0, 0.5)) == pytest.approx(1.5)
    assert cm.hd95(a, np.zeros_like(a)) is None


def test_thin_branch_recall_separates_the_missed_thin_branch():
    ref = _vessels()
    thick_only = ref.copy(); thick_only[37:, :] = False
    result = cm.thin_branch_recall(thick_only, ref)
    assert result["thin_centreline_px"] > 10 and result["thick_centreline_px"] > 10
    assert result["thick_recall"] == pytest.approx(1.0) and result["thin_recall"] < 0.2
    assert cm.thin_branch_recall(ref, ref)["thin_recall"] == pytest.approx(1.0)
