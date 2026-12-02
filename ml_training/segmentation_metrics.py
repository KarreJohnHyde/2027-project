"""Physical surface metrics on native grids with explicit undefined states."""
from __future__ import annotations
import numpy as np
from scipy.ndimage import binary_erosion, distance_transform_edt


def surface_metrics(prediction, reference, label, affine):
    a, b = prediction == label, reference == label
    result = {"hd95_mm": None, "average_surface_distance_mm": None, "surface_metric_status": "UNDEFINED_EMPTY_MASK"}
    if not a.any() or not b.any(): return result
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    directions = affine[:3, :3] / spacing
    if not np.allclose(directions.T @ directions, np.eye(3), atol=1e-5):
        return {**result, "surface_metric_status": "UNAVAILABLE_SHEARED_GRID"}
    aa = a & ~binary_erosion(a, border_value=0)
    bb = b & ~binary_erosion(b, border_value=0)
    ab = distance_transform_edt(~bb, sampling=spacing)[aa]
    ba = distance_transform_edt(~aa, sampling=spacing)[bb]
    return {"hd95_mm": float(max(np.percentile(ab, 95), np.percentile(ba, 95))),
            "average_surface_distance_mm": float((ab.sum()+ba.sum())/(len(ab)+len(ba))), "surface_metric_status": "COMPUTED_NATIVE_MM"}
