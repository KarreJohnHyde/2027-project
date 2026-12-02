"""Image input validation and preprocessing for MedTwin.

No trained image checkpoint is bundled with this repository. This module therefore
validates supported files and records preprocessing metadata, but it deliberately
does not emit a diagnostic class, confidence, or attribution map.
"""

from pathlib import Path
from typing import Dict, Any, Tuple
import numpy as np
from PIL import Image
from app.services.imaging_readers import open_raster

from app.models.entities import RepresentationLevel

IMAGENET_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
IMAGENET_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)


def _prepare_image(image_path: Path):
    """
    Validates image readability and applies standardized normalization.
    """
    try:
        with Image.open(image_path) as img:
            if not 0 < img.width * img.height <= 32_000_000:
                raise ValueError("IMAGE_PIXEL_BUDGET_EXCEEDED")
        img, _orientation = open_raster(image_path)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("IMAGE_DECODE_FAILED: corrupted or unsupported raster input.") from exc

    with img:
        img_rgb = img.convert("RGB")
        original_size = img_rgb.size # (width, height)

        # Standard transformation: 224x224, normalized with ImageNet stats. Plain NumPy: only the
        # shape is recorded, so this metadata path needs no PyTorch on slim deployments.
        resized = np.asarray(img_rgb.resize((224, 224), Image.BILINEAR), dtype=np.float32) / 255.0
        tensor = ((resized - IMAGENET_MEAN) / IMAGENET_STD).transpose(2, 0, 1)[np.newaxis]  # (1, 3, 224, 224)
        from app.services.raster_quality import describe
        quality = describe(img_rgb)
        img_rgb.close()

    return tensor, original_size, quality


def preprocess_image(image_path: Path) -> Tuple[np.ndarray, Tuple[int, int]]:
    tensor, size, _quality = _prepare_image(image_path)
    return tensor, size


def analyze_medical_image(image_path: Path, file_hash: str) -> Dict[str, Any]:
    """Validate and preprocess an image without claiming unavailable inference."""
    tensor, orig_size, quality = _prepare_image(image_path)
    reason = "No compatible, validated image-classification checkpoint is configured."

    return {
        "modality": "IMAGE",
        "category": "Medical Image Input",
        "label": "MODEL_UNAVAILABLE",
        "probabilities": {},
        "raw_confidence": None,
        "calibrated_confidence": None,
        "calibration_status": "NOT_APPLICABLE_MODEL_UNAVAILABLE",
        "visual_explanation_path": None,
        "explanation_type": None,
        "representation_level": RepresentationLevel.L1_GENERIC.value,
        "anatomical_region": None,
        "mapping_status": "MAPPING_UNSUPPORTED: generic L1 anatomy only; no registration evidence",
        "model_name": "UNCONFIGURED",
        "model_version": "NONE",
        "preprocessing_version": "EXIF-upright+Resize(224x224)+ImageNetNorm-v2",
        "evidence_status": "NOT_RUN",
        "failure_reason": reason,
        "is_demo": False,
        "provenance": {
            "original_dimensions": f"{orig_size[0]}x{orig_size[1]}",
            "preprocessed_shape": list(tensor.shape),
            "input_hash": file_hash,
            "image_quality": quality,
            "inference_status": "NOT_RUN",
            "reason": reason,
        }
    }
