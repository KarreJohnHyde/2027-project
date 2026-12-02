"""Bounded descriptive raster quality, not a learned/clinical applicability gate."""
from __future__ import annotations
import numpy as np
from PIL import Image


def describe(image: Image.Image) -> dict:
    width, height = image.size
    ratio = min(1.0, 256/width, 256/height)
    thumbnail = image.resize((max(1, round(width*ratio)), max(1, round(height*ratio))), Image.Resampling.BILINEAR)
    gray = np.asarray(thumbnail.convert("L"), dtype=np.float32)
    thumbnail.close()
    low, high = np.quantile(gray, [.01, .99])
    histogram = np.bincount(gray.astype(np.uint8).ravel(), minlength=256).astype(np.float64)
    probabilities = histogram[histogram > 0]/gray.size
    laplacian = gray[1:-1, :-2]+gray[1:-1, 2:]+gray[:-2, 1:-1]+gray[2:, 1:-1]-4*gray[1:-1, 1:-1]
    flags = []
    if min(width, height) < 128: flags.append("LOW_PIXEL_DIMENSIONS_REVIEW_REQUIRED")
    if high-low < 1: flags.append("NEAR_UNIFORM_IMAGE_REVIEW_REQUIRED")
    return {"version": "raster-quality-descriptive-v1", "state": "REQUIRES_TASK_SPECIFIC_REVIEW",
            "sample_dimensions": [int(gray.shape[1]), int(gray.shape[0])], "intensity_unit": "8_BIT_RENDERED_GRAYSCALE_NOT_HU",
            "percentile_01_99": [float(low),float(high)], "entropy_bits": float(-np.sum(probabilities*np.log2(probabilities))),
            "laplacian_variance": float(np.var(laplacian)) if laplacian.size else None,
            "flags": flags, "clinical_applicability_verified": False,
            "notice": "No denoising, contrast enhancement or interpolation change is applied to model inputs."}
