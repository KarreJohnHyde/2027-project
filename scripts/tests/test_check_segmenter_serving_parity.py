import numpy as np
import pytest

from scripts.check_segmenter_serving_parity import dice


def test_dice_of_two_empty_masks_is_one():
    empty = np.zeros((4, 4), dtype=bool)
    assert dice(empty, empty) == 1.0


def test_dice_counts_overlap_against_both_areas():
    prediction = np.zeros((4, 4), dtype=bool)
    truth = np.zeros((4, 4), dtype=bool)
    prediction[0, :2] = True  # 2 pixels
    truth[0, 1:4] = True  # 3 pixels, 1 shared
    assert dice(prediction, truth) == pytest.approx(2 * 1 / 5)


def test_dice_of_disjoint_masks_is_zero():
    prediction = np.zeros((2, 2), dtype=bool)
    truth = np.zeros((2, 2), dtype=bool)
    prediction[0, 0] = True
    truth[1, 1] = True
    assert dice(prediction, truth) == 0.0
