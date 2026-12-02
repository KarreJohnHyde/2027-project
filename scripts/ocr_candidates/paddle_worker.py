"""PaddleOCR PP-OCRv5 worker for the OCR candidate comparison (runs inside .cache/ocr-candidates/paddle-venv).

Reads one JSON request per line, {"path": "<image>", "rotations": [0, 1, 2, 3]} (quarter turns counter-clockwise to
try; default [0]), and writes {"detections": [[[[x, y] x 4], text, score], ...], "turns": k}. Detections are in the
pixels of np.rot90(image, k); the caller maps line boxes back to the input image.
Local model directories only; the model-hoster connectivity check is disabled, so nothing is fetched.
"""
import json
import os
import sys

os.environ["DISABLE_MODEL_SOURCE_CHECK"] = "True"
os.environ["PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK"] = "True"

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

MODELS = os.environ.get("MEDTWIN_PADDLE_MODELS", r"D:\project\.cache\ocr-candidates\models\paddle")
UPRIGHT_CONFIDENCE = 0.85  # app.services.ocr.UPSIDE_DOWN_CHECK_BELOW


def main() -> int:
    from paddleocr import PaddleOCR

    engine = PaddleOCR(text_detection_model_name="PP-OCRv5_server_det", text_detection_model_dir=os.path.join(MODELS, "PP-OCRv5_server_det_infer"),
                       text_recognition_model_name="PP-OCRv5_server_rec", text_recognition_model_dir=os.path.join(MODELS, "PP-OCRv5_server_rec_infer"),
                       use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False,
                       device="cpu", cpu_threads=int(os.environ.get("MEDTWIN_PADDLE_THREADS", "2")))
    for line in sys.stdin:
        request = json.loads(line)
        rgb = np.asarray(Image.open(request["path"]).convert("RGB"))
        height, width = rgb.shape[:2]
        best = None
        for turns in request.get("rotations", [0]):
            array = np.ascontiguousarray(np.rot90(rgb, turns)[:, :, ::-1])  # PaddleOCR takes BGR arrays
            result = engine.predict(array)[0]
            texts, scores, polys = result["rec_texts"], result["rec_scores"], result["rec_polys"]
            # Detections stay in the upright (rotated) frame: the app orders lines there, then maps boxes back,
            # exactly as its own reader does for sideways pages (app.services.ocr._read_page).
            detections = [[np.asarray(poly, dtype=float).tolist(), str(text), float(score)] for poly, text, score in zip(polys, texts, scores)]
            # Upright text lines are wider than tall; PP-OCRv5 also reads sideways text, so confidence alone cannot
            # tell which quarter turn is upright. Prefer the turn with the most horizontal multi-character boxes.
            words = [(np.asarray(points), score) for points, text, score in detections if len(text.strip()) >= 3]
            horizontal = sum(1 for points, _ in words if np.ptp(points[:, 0]) > np.ptp(points[:, 1])) / len(words) if words else 0.0
            evidence = (round(horizontal, 2), sum(score for _, score in words))
            if best is None or evidence > best[0]:
                best = (evidence, turns, detections)
            # As the app's reader does: a page whose untouched reading is mostly horizontal and reads with the
            # app's upside-down threshold (character-weighted score >= 0.85) is upright; skip the other turns.
            characters = sum(len(text) for _, text, _ in detections)
            confidence = sum(len(text) * score for _, text, score in detections) / characters if characters else 0.0
            if turns == 0 and horizontal >= 0.5 and confidence >= UPRIGHT_CONFIDENCE:
                break
        sys.stdout.write(json.dumps({"detections": best[2], "turns": best[1]}) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
