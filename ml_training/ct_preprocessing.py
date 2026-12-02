"""Versioned CT normalization/resampling with an explicit native-index transform."""
from __future__ import annotations
import numpy as np
from scipy.ndimage import affine_transform

VERSION = "ct-window-resample-v1"


def resize(array: np.ndarray, shape: tuple[int, ...], *, labels: bool) -> np.ndarray:
    if len(shape) != 3 or min(shape) < 2 or min(array.shape) < 2:
        raise ValueError("Nondegenerate 3D grids required")
    matrix = np.diag((np.array(array.shape) - 1) / (np.array(shape) - 1))
    return affine_transform(array, matrix, output_shape=shape, order=0 if labels else 1,
                            mode="nearest", prefilter=False)


def prepare(image: np.ndarray, mask: np.ndarray, affine: np.ndarray, *, target=(2., 2., 2.)) -> tuple[np.ndarray, np.ndarray, dict]:
    if image.shape != mask.shape or image.ndim != 3 or not np.isfinite(image).all():
        raise ValueError("Finite, paired 3D CT/mask required")
    spacing = np.linalg.norm(affine[:3, :3], axis=0)
    if not np.isfinite(spacing).all() or (spacing <= 0).any():
        raise ValueError("Invalid source spacing")
    shape = tuple(max(2, int(round((n - 1) * s / t)) + 1) for n, s, t in zip(image.shape, spacing, target))
    if np.prod(shape) > 128 * 1024**2:
        raise ValueError("Resampled CT exceeds the bounded voxel budget")
    normalized = (np.clip(image, -1000, 1000).astype(np.float32) / 1000.)
    matrix = np.eye(4)
    matrix[:3, :3] = np.diag((np.array(image.shape) - 1) / (np.array(shape) - 1))
    return resize(normalized, shape, labels=False), resize(mask, shape, labels=True), {
        "version": VERSION, "ct_window_hu": [-1000, 1000], "normalization": "clipped HU / 1000",
        "original_shape": list(image.shape), "network_shape": list(shape), "target_spacing_requested_mm": list(target),
        "network_ijk_to_native_ijk": matrix.tolist(), "network_ijk_to_ras_mm": (affine @ matrix).tolist(),
        "image_interpolation": "linear", "mask_interpolation": "nearest", "corner_centres_preserved": True,
    }


def restore(mask: np.ndarray, transform: dict) -> np.ndarray:
    if list(mask.shape) != transform["network_shape"]:
        raise ValueError("Prediction is not on the recorded network grid")
    return resize(mask, tuple(transform["original_shape"]), labels=True)
