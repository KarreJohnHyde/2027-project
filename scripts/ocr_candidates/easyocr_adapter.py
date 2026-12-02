"""App-side adapter: EasyOCR (isolated environment) as an `OcrPage` source for scripts/ocr_candidate_compare.py.

    python -m scripts.ocr_candidate_compare --adapter scripts.ocr_candidates.easyocr_adapter:read --output <new dir>

EasyOCR runs in its own virtual environment (.cache/ocr-candidates/easyocr-venv) through a persistent worker process,
so the app's environment is never changed. Its detections have the same shape as RapidOCR's and go through the app's
own reading-order and line-joining code, so the comparison isolates the engine, not the glue.
"""
from __future__ import annotations

import atexit
import json
import subprocess
import tempfile
from pathlib import Path

from app.services.ocr import OcrPage, _reading_order, page_text

ROOT = Path(__file__).resolve().parents[2]
PYTHON = ROOT / ".cache/ocr-candidates/easyocr-venv/Scripts/python.exe"
WORKER = Path(__file__).with_name("easyocr_worker.py")
ENGINE = "EasyOCR 1.7.2 (english_g2 + craft_mlt_25k, CPU)"
_process: subprocess.Popen | None = None


def _worker() -> subprocess.Popen:
    global _process
    if _process is None or _process.poll() is not None:
        if not PYTHON.is_file():
            raise FileNotFoundError("EASYOCR_CANDIDATE_ENVIRONMENT_MISSING")
        _process = subprocess.Popen([str(PYTHON), str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL, text=True, encoding="utf-8")
        atexit.register(_process.kill)
    return _process


def detections_for(image) -> list:
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "page.png"
        image.convert("RGB").save(path)
        worker = _worker()
        worker.stdin.write(json.dumps({"path": str(path)}) + "\n")
        worker.stdin.flush()
        reply = worker.stdout.readline()
    if not reply:
        raise RuntimeError("EASYOCR_WORKER_NO_REPLY")
    return json.loads(reply)["detections"]


def read(image) -> OcrPage:
    lines = _reading_order(detections_for(image))
    confidences = [line["confidence"] for line in lines]
    return OcrPage(page_text(lines), ENGINE, len(lines), round(sum(confidences) / len(confidences), 4) if confidences else None,
                   image.width, image.height, lines=[{**line, "box": [round(value, 1) for value in line["box"]]} for line in lines])
