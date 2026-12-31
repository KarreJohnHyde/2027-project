"""Surface distances are reported in millimetres only when the header's affine and pixdim agree (generated control)."""
import numpy as np

from ml_training.segmentation_metrics import surface_metrics


def masks():
    reference = np.zeros((12, 12, 6), dtype=np.uint8); reference[3:8, 3:8, 1:4] = 1
    prediction = np.zeros_like(reference); prediction[4:9, 3:8, 1:5] = 1
    return prediction, reference


def test_consistent_header_reports_millimetres_scaled_by_spacing():
    prediction, reference = masks()
    affine = np.diag([1.5625, 1.5625, 10.0, 1.0])
    scored = surface_metrics(prediction, reference, 1, affine, (1.5625, 1.5625, 10.0))
    assert scored["surface_metric_status"] == "COMPUTED_NATIVE_MM"
    unit = surface_metrics(prediction, reference, 1, np.eye(4), (1.0, 1.0, 1.0))
    assert scored["hd95_mm"] > unit["hd95_mm"]


def test_identity_affine_with_anisotropic_pixdim_is_refused_not_reported_as_mm():
    """ACDC's files carry an identity sform while pixdim says 1.5625 x 1.5625 x 10 mm."""
    prediction, reference = masks()
    refused = surface_metrics(prediction, reference, 1, np.eye(4), (1.5625, 1.5625, 10.0))
    assert refused["surface_metric_status"] == "UNAVAILABLE_AFFINE_PIXDIM_MISMATCH"
    assert refused["hd95_mm"] is None and refused["average_surface_distance_mm"] is None


def test_without_zooms_the_previous_behaviour_is_kept():
    prediction, reference = masks()
    assert surface_metrics(prediction, reference, 1, np.eye(4))["surface_metric_status"] == "COMPUTED_NATIVE_MM"
