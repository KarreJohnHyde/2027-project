"""App-side adapter: PaddleOCR PP-OCRv5 (isolated environment) as an `OcrPage` source.

    python -m scripts.ocr_candidate_compare --adapter scripts.ocr_candidates.paddle_adapter:read --output <new dir>

`read_rotating` keeps the untouched reading when it is horizontal and confident (the app reader's rule); otherwise it
tries the four quarter turns and keeps the one with the most horizontal boxes, then the most confident (sideways photos).
Detections go through the app's own reading-order and line-joining code.
"""
from __future__ import annotations

import atexit
import json
import subprocess
import tempfile
from pathlib import Path

from app.services.ocr import OcrPage, _reading_order, _unrotate_box, page_text

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / ".cache/ocr-candidates/paddle-venv/Scripts/python.exe"
WORKER = Path(__file__).with_name("paddle_worker.py")
ENGINE = "PaddleOCR 3.3.0 PP-OCRv5 server (CPU)"
_process: subprocess.Popen | None = None


def _worker() -> subprocess.Popen:
    global _process
    if _process is None or _process.poll() is not None:
        if not PYTHON.is_file():
            raise FileNotFoundError("PADDLE_CANDIDATE_ENVIRONMENT_MISSING")
        _process = subprocess.Popen([str(PYTHON), str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        atexit.register(_process.kill)
    return _process


def _detections(image, rotations) -> tuple[list, int]:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "page.png"
        image.convert("RGB").save(path)
        worker = _worker()
        worker.stdin.write(json.dumps({"path": str(path), "rotations": rotations}) + "\n")
        worker.stdin.flush()
        reply = worker.stdout.readline()
    if not reply:
        raise RuntimeError("PADDLE_WORKER_NO_REPLY")
    payload = json.loads(reply)
    return payload["detections"], int(payload.get("turns", 0))


def _page(image, rotations) -> OcrPage:
    detections, turns = _detections(image, rotations)
    lines = _reading_order(detections)  # reading order on the upright page, as the app's own reader does
    if turns:
        # np.rot90 quarter turns 1, 2, 3 correspond to the app's 1, 2, -1; boxes return to the input image's pixels.
        for line in lines:
            line["box"] = _unrotate_box(line["box"], {1: 1, 2: 2, 3: -1}[turns], image.width, image.height)
    confidences = [line["confidence"] for line in lines]
    return OcrPage(page_text(lines), ENGINE, len(lines), round(sum(confidences) / len(confidences), 4) if confidences else None,
                   image.width, image.height, lines=[{**line, "box": [round(value, 1) for value in line["box"]]} for line in lines])


def read(image) -> OcrPage:
    return _page(image, [0])


def read_rotating(image) -> OcrPage:
    return _page(image, [0, 1, 2, 3])
