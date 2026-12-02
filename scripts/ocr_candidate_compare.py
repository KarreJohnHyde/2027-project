"""Compare local OCR adapters on the generated document extraction stress set.

Run with ``python -m scripts.ocr_candidate_compare --adapter module:function --output NEW_DIR``.
The trusted, offline adapter accepts a PIL image and returns an
``app.services.ocr.OcrPage``. Supply lines in reading order with ``text``,
``box`` (left, top, right, bottom in the input image's pixels), and
``confidence`` (0 to 1). Use ``ocr.page_text(lines)`` for the page text.
Configure the adapter for CPU, one compute thread, and local weights only.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import time
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from importlib import import_module
from pathlib import Path
from unittest.mock import patch

from scripts import document_extraction_stress as stress


PROTOCOL = stress.ROOT / "docs/validation/protocols/ocr-candidate-v1.json"
WRITERS = {
    "TXT": (".txt", stress.write_txt),
    "PDF_TEXT": (".pdf", stress.write_text_pdf),
    "PDF_SCAN": (".pdf", stress.write_scan_pdf),
}


def write_json(path: Path, payload) -> str:
    data = (json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n").encode("utf-8")
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def acceptance_metrics(outcomes: list[dict]) -> dict:
    counts = Counter()
    for row in outcomes:
        if row["catalogued"] and row["outcome"] in {"CORRECT", "INCORRECT"}:
            counts[f"{row['kind']}_fields_found"] += 1
        if row["kind"] == "numeric" and row["outcome"] in {"INCORRECT", "SPURIOUS"}:
            counts["wrong_values"] += 1
        counts["assertion_reversals"] += row.get("assertion_reversals", 0)
    return {
        "catalogued_fields_found": counts["numeric_fields_found"] + counts["statement_fields_found"],
        "catalogued_numeric_found": counts["numeric_fields_found"],
        "statements_found": counts["statement_fields_found"],
        "wrong_values": counts["wrong_values"],
        "assertion_reversals": counts["assertion_reversals"],
    }


def score_case(truth: list[dict], result: dict, document: str, path: str) -> list[dict]:
    outcomes = stress.score(truth, result, document, path)
    # The stress scorer pairs each statement with the first matching prediction.
    # Also count later contradictory predictions for the same expected keyword.
    statements = [
        ("".join((item.get("entity_text") or item.get("entity") or "").casefold().split()), item.get("negation"))
        for item in result.get("statements", []) if isinstance(item, dict)
    ]
    for row in outcomes:
        if row["kind"] == "statement":
            keyword = "".join(row["analyte"].casefold().split())
            row["assertion_reversals"] = sum(
                keyword in entity and {row["truth_negation"], polarity} == {"AFFIRMED", "NEGATED"}
                for entity, polarity in statements
            )
    return outcomes


def run_arm(cases: list[dict], truth: list[dict], analyze) -> dict:
    outcomes, runs = [], []
    for case in cases:
        started = time.perf_counter()
        error = None
        try:
            result = analyze(case["source"], case["sha256"])
        except Exception as exc:
            result = {}
            error = f"{type(exc).__name__}: {exc}"
        outcomes.extend(score_case(truth, result, case["document"], case["path"]))
        pages = (result.get("provenance") or {}).get("pages", [])
        runs.append({
            "document": case["document"], "path": case["path"], "source_sha256": case["sha256"],
            "seconds": round(time.perf_counter() - started, 3), "error": error,
            "page_methods": dict(Counter(page["method"] for page in pages)),
            "ocr_engines": sorted({page["engine"] for page in pages if page.get("engine")}),
        })
    return {
        "runs": runs,
        "field_outcomes": outcomes,
        "summary": stress.summarise(outcomes),
        "acceptance_metrics": {path: acceptance_metrics([row for row in outcomes if row["path"] == path]) for path in WRITERS},
    }


def compare(output: Path, adapter_name: str) -> dict:
    protocol = PROTOCOL.read_bytes()
    if json.loads(protocol)["status"] != "DECLARED_BEFORE_RUN":
        raise ValueError("The comparison requires a declared protocol.")
    output.mkdir(parents=True, exist_ok=False)
    stress.isolate(output / "runtime")
    os.environ.update(OMP_NUM_THREADS="1", MKL_NUM_THREADS="1", OPENBLAS_NUM_THREADS="1",
                      NUMEXPR_NUM_THREADS="1", MEDTWIN_TORCH_THREADS="1",
                      HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1")

    import cv2
    import rapidocr_onnxruntime
    from app.services import derived_text, nlp_processor, ocr

    cv2.setNumThreads(1)
    module_name, separator, function_name = adapter_name.partition(":")
    if not separator or not module_name or not function_name:
        raise ValueError("Use --adapter module:function.")
    adapter = getattr(import_module(module_name), function_name)
    if not callable(adapter):
        raise ValueError("The OCR adapter must be callable.")

    def read_candidate(image):
        page = adapter(image)
        if (not isinstance(page, ocr.OcrPage) or (page.image_width, page.image_height) != image.size
                or page.line_count != len(page.lines) or page.text != ocr.page_text(page.lines)):
            raise ValueError("The adapter must return a consistent OcrPage in input-image coordinates.")
        return page

    truth = stress.truth_table()
    truth_sha256 = write_json(output / "truth.json", truth)
    documents_dir = output / "documents"
    documents_dir.mkdir()
    cases = []
    for document, pages in stress.DOCUMENTS.items():
        for path, (suffix, writer) in WRITERS.items():
            source = documents_dir / f"{document}-{path.lower()}{suffix}"
            writer(pages, source)
            cases.append({"document": document, "path": path, "source": source,
                          "sha256": hashlib.sha256(source.read_bytes()).hexdigest()})

    # Keep the parser and its page renderer on their normal paths. Both reads
    # bypass the derived-text cache so the second arm cannot reuse the first.
    # The NLP processor imports its executor inside the analysis function.
    rapidocr = partial(rapidocr_onnxruntime.RapidOCR, inter_op_num_threads=1)
    analyze = nlp_processor.analyze_clinical_report
    with (patch.object(derived_text, "load", return_value=None), patch.object(derived_text, "save"),
          patch.object(ocr, "OCR_WORKERS", 1), patch.object(ocr, "OCR_THREADS_PER_ENGINE", 1),
          patch("concurrent.futures.ThreadPoolExecutor", lambda **_: ThreadPoolExecutor(max_workers=1)),
          patch.object(rapidocr_onnxruntime, "RapidOCR", rapidocr)):
        baseline = run_arm(cases, truth, analyze)
        with patch.object(ocr, "_read_page", read_candidate):
            candidate = run_arm(cases, truth, analyze)

    paths = {}
    for path in WRITERS:
        base_metrics = baseline["acceptance_metrics"][path]
        trial_metrics = candidate["acceptance_metrics"][path]
        checks = {
            "catalogued_fields_at_least_baseline": trial_metrics["catalogued_fields_found"] >= base_metrics["catalogued_fields_found"],
            "zero_wrong_values": trial_metrics["wrong_values"] == 0,
            "zero_assertion_reversals": trial_metrics["assertion_reversals"] == 0,
        }
        paths[path] = {"baseline": base_metrics, "candidate": trial_metrics, "checks": checks, "pass": all(checks.values())}
    invalid = any(run["error"] is not None for arm in (baseline, candidate) for run in arm["runs"])
    status = "INVALID" if invalid else "PASS" if all(path["pass"] for path in paths.values()) else "FAIL"
    report = {
        "schema_version": "medtwin.ocr-candidate-comparison.v1", "status": status,
        "protocol_sha256": hashlib.sha256(protocol).hexdigest(), "truth_sha256": truth_sha256,
        "baseline_engine": ocr.engine_version(), "candidate_adapter": adapter_name,
        "extractor_version": nlp_processor.EXTRACTOR_VERSION, "paths": paths,
        "arms": {"baseline": baseline, "candidate": candidate},
    }
    write_json(output / "report.json", report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--adapter", required=True, help="Trusted offline OCR adapter in module:function form.")
    parser.add_argument("--output", required=True, type=Path, help="New output directory for synthetic inputs and results.")
    args = parser.parse_args()
    report = compare(args.output.resolve(), args.adapter)
    print(json.dumps({"report": str(args.output / "report.json"), "status": report["status"], "paths": report["paths"]}, indent=2))
    return {"PASS": 0, "FAIL": 1, "INVALID": 2}[report["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
