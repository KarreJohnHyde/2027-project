"""Finite, nondegenerate and disjoint landmark partitions in millimetres."""
import numpy as np
from app.services.registration_limits import COORDINATE_ABS_LIMIT_MM

TOLERANCE_MM = 0.001


def has_duplicate_coordinates(points: np.ndarray) -> bool:
    distances = np.linalg.norm(points[:, None] - points[None, :], axis=2)
    np.fill_diagonal(distances, np.inf)
    return bool(np.any(distances <= TOLERANCE_MM))


def validate_partitions(fit_source, fit_target, held_source, held_target):
    arrays = [np.asarray(p, dtype=float) for p in (fit_source, fit_target, held_source, held_target)]
    if any(p.ndim != 2 or p.shape[1:] != (3,) or not np.isfinite(p).all() for p in arrays):
        raise ValueError("FINITE_3D_LANDMARKS_REQUIRED")
    if any(np.any(np.abs(p) > COORDINATE_ABS_LIMIT_MM) for p in arrays):
        raise ValueError("LANDMARK_COORDINATE_MAGNITUDE_EXCEEDS_OPERATIONAL_LIMIT")
    fs, ft, hs, ht = arrays
    if len(fs) < 3 or len(hs) < 1 or len(fs) != len(ft) or len(hs) != len(ht):
        raise ValueError("INVALID_LANDMARK_PARTITIONS")
    for points in (fs, ft):
        if np.linalg.matrix_rank(points - points.mean(axis=0), tol=1e-6) < 2:
            raise ValueError("COLLINEAR_FITTING_LANDMARKS")
    for points in arrays:
        if has_duplicate_coordinates(points):
            raise ValueError("DUPLICATE_LANDMARK_COORDINATES")
    for fitting, held in ((fs, hs), (ft, ht)):
        if np.any(np.linalg.norm(fitting[:, None] - held[None, :], axis=2) <= TOLERANCE_MM):
            raise ValueError("HELD_OUT_LANDMARK_REUSES_FITTING_COORDINATE")
    return arrays
