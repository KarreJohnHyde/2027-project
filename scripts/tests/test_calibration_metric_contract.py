"""The four ECE implementations, pinned on known inputs (read-only use of the trainer modules; none is modified).

They are NOT interchangeable: two definitions (top-label confidence vs correctness; positive-class probability vs
outcome) and two boundary rules (right-closed vs left-closed bins). Historical values keep the definition they were
computed with; see docs/validation/CALIBRATION_METRIC_CONTRACT.md."""
import numpy as np
import pytest

from app.services.calibration_service import compute_expected_calibration_error
from ml_training.classify import expected_calibration_error as classify_ece
from ml_training.ecg import ece as ecg_ece
from ml_training.tabular import ece as tabular_ece


def test_top_label_implementations_agree_when_bin_counts_match():
    probabilities = np.array([[0.33, 0.67], [0.88, 0.12]])
    targets = np.array([1, 1])
    confidence = probabilities.max(axis=1)
    correct = (probabilities.argmax(axis=1) == targets).astype(float)
    service, _ = compute_expected_calibration_error(confidence, correct, num_bins=10)
    assert service == pytest.approx(0.605) and classify_ece(probabilities, targets, bins=10) == pytest.approx(0.605)


def test_default_bin_counts_differ_so_defaults_are_not_comparable():
    # 0.62 and 0.68 share a bin at 10 bins but sit either side of 2/3 at 15 bins. (When accuracy is below confidence in
    # every bin, ECE equals mean confidence minus accuracy whatever the binning, so random data can hide the difference.)
    probabilities = np.array([[0.62, 0.38], [0.68, 0.32]])
    targets = np.array([0, 1])
    service, _ = compute_expected_calibration_error(np.array([0.62, 0.68]), np.array([1.0, 0.0]))
    assert service == pytest.approx(0.15)                                  # calibration_service default: 10 bins
    assert classify_ece(probabilities, targets) == pytest.approx(0.53)     # classify default: 15 bins


def test_a_probability_on_an_interior_edge_lands_in_different_bins():
    p, y = np.array([0.1, 0.15]), np.array([0.0, 1.0])
    # Right-closed (tabular): 0.1 in (0, 0.1]; 0.15 in (0.1, 0.2] -> 0.5*0.1 + 0.5*0.85.
    assert tabular_ece(y, p) == pytest.approx(0.475)
    # Left-closed (ECG): both in [0.1, 0.2) -> |0.125 - 0.5|.
    assert ecg_ece(y, p) == pytest.approx(0.375)


def test_off_edge_binary_implementations_agree():
    p, y = np.array([0.05, 0.12, 0.47, 0.81, 0.99]), np.array([0.0, 0.0, 1.0, 1.0, 1.0])
    assert tabular_ece(y, p) == pytest.approx(ecg_ece(y, p))


def test_top_label_and_positive_class_definitions_give_different_values_on_the_same_binary_predictions():
    p, y = np.array([0.3, 0.7]), np.array([1.0, 1.0])
    assert tabular_ece(y, p) == pytest.approx(0.5)  # positive-class reliability
    confidence = np.maximum(p, 1 - p)
    correct = ((p >= 0.5).astype(float) == y).astype(float)
    top_label, _ = compute_expected_calibration_error(confidence, correct, num_bins=10)
    assert top_label == pytest.approx(0.2)  # decision confidence vs correctness


def test_extreme_values_are_counted_once_by_each_implementation():
    p, y = np.array([0.0, 1.0]), np.array([0.0, 1.0])
    assert tabular_ece(y, p) == 0.0 and ecg_ece(y, p) == 0.0
    service, bins = compute_expected_calibration_error(np.array([0.0, 1.0]), np.array([1.0, 1.0]))
    assert sum(b["count"] for b in bins) == 2 and service == pytest.approx(0.5)
