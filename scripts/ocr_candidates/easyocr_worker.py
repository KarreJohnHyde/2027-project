"""EasyOCR worker for the OCR candidate comparison (runs inside .cache/ocr-candidates/easyocr-venv).

Reads one JSON request per line on stdin, {"path": "<image file>"}, and writes one JSON line per request,
{"detections": [[[[x, y] x 4], text, confidence], ...]} in input-image pixels (the RapidOCR detection shape).
Local weights only: download_enabled=False, so a missing model file is an error, never a download.
"""
import json
import os
import sys

import torch

MODELS = os.environ.get("MEDTWIN_EASYOCR_MODELS", r"D:\project\.cache\ocr-candidates\models\easyocr")


def main() -> int:
    torch.set_num_threads(int(os.environ.get("MEDTWIN_EASYOCR_THREADS", "2")))
    import easyocr

    reader = easyocr.Reader(["en"], gpu=False, model_storage_directory=MODELS, download_enabled=False, verbose=False)
    for line in sys.stdin:
        request = json.loads(line)
        result = reader.readtext(request["path"], detail=1, paragraph=False)
        detections = [[[[float(x), float(y)] for x, y in box], str(text), float(confidence)] for box, text, confidence in result]
        sys.stdout.write(json.dumps({"detections": detections}) + "\n")
        sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
