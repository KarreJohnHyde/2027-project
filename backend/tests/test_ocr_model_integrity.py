"""The OCR pipeline was validated with these exact RapidOCR models; a package change that alters them must be deliberate.

RapidOCR bundles three PP-OCR ONNX models in its wheel. The pipeline uses detection and recognition and handles page
rotation itself (use_cls=False), but the engine loads all three. A dependency upgrade that swaps any of them changes
what OCR reads, so it fails here until the new models are re-validated and these hashes updated on purpose.
"""
import hashlib
from importlib.metadata import version
from pathlib import Path

import pytest

rapidocr = pytest.importorskip("rapidocr_onnxruntime")

VALIDATED = {
    "ch_PP-OCRv4_det_infer.onnx": "d2a7720d45a54257208b1e13e36a8479894cb74155a5efe29462512d42f49da9",
    "ch_PP-OCRv4_rec_infer.onnx": "48fc40f24f6d2a207a2b1091d3437eb3cc3eb6b676dc3ef9c37384005483683b",
    "ch_ppocr_mobile_v2.0_cls_infer.onnx": "e47acedf663230f8863ff1ab0e64dd2d82b838fceb5957146dab185a89d6215c",
}
VALIDATED_PACKAGE = "1.4.4"


def test_bundled_ocr_models_are_the_validated_ones():
    models = Path(rapidocr.__file__).resolve().parent / "models"
    found = {path.name: hashlib.sha256(path.read_bytes()).hexdigest() for path in models.glob("*.onnx")}
    assert found == VALIDATED, f"rapidocr-onnxruntime {version('rapidocr-onnxruntime')} ships different OCR models; re-validate before use"


def test_the_validated_package_version_and_all_three_model_sessions_load():
    assert version("rapidocr-onnxruntime") == VALIDATED_PACKAGE
    engine = rapidocr.RapidOCR(intra_op_num_threads=1)
    assert all(getattr(engine, part, None) is not None for part in ("text_det", "text_cls", "text_rec"))
