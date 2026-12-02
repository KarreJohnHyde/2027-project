import json
import subprocess
import sys

from scripts import ocr_candidate_compare as comparison


def fake_engine(image):
    from app.services.ocr import OcrPage, page_text

    lines = [
        {"text": "Creatinine 9.9 mg/dL", "box": [20, 20, 350, 40], "confidence": 0.9},
        {"text": "Pleural effusion is present.", "box": [20, 60, 450, 80], "confidence": 0.9},
    ]
    return OcrPage(page_text(lines), "synthetic fake OCR", len(lines), 0.9, *image.size, lines=lines)


def test_acceptance_metrics_count_matches_and_errors_independently():
    outcomes = [
        {"kind": "numeric", "catalogued": True, "outcome": "CORRECT"},
        {"kind": "numeric", "catalogued": False, "outcome": "INCORRECT"},
        {"kind": "numeric", "catalogued": True, "outcome": "SPURIOUS"},
        {"kind": "numeric", "catalogued": True, "outcome": "MISSED"},
        {"kind": "statement", "catalogued": True, "outcome": "INCORRECT",
         "assertion_reversals": 1},
    ]
    assert comparison.acceptance_metrics(outcomes) == {
        "catalogued_fields_found": 2, "catalogued_numeric_found": 1, "statements_found": 1,
        "wrong_values": 2, "assertion_reversals": 1,
    }


def test_later_contradictory_statement_counts_even_when_the_first_match_is_correct():
    truth = comparison.stress.truth_table()
    result = {"statements": [
        {"entity_text": "pleural effusion", "negation": "NEGATED", "certainty": "CERTAIN", "temporality": "CURRENT"},
        {"entity_text": "pleuraleffusion", "negation": "AFFIRMED", "certainty": "CERTAIN", "temporality": "CURRENT"},
    ]}
    outcomes = comparison.score_case(truth, result, "clinical-note", "PDF_SCAN")
    [field] = [row for row in outcomes if row["analyte"] == "pleural effusion"]
    assert field["outcome"] == "CORRECT"
    assert comparison.acceptance_metrics(outcomes)["assertion_reversals"] == 1


def test_fake_adapter_runs_beside_rapidocr_without_changing_text_controls(tmp_path):
    output = tmp_path / "comparison"
    completed = subprocess.run(
        [sys.executable, "-m", "scripts.ocr_candidate_compare", "--adapter",
         "scripts.tests.test_ocr_candidate_compare:fake_engine", "--output", str(output)],
        cwd=comparison.stress.ROOT, capture_output=True, text=True, timeout=240,
    )
    assert completed.returncode == 1, completed.stdout + completed.stderr
    report = json.loads((output / "report.json").read_text(encoding="utf-8"))
    assert report["status"] == "FAIL"
    assert set(report["paths"]) == {"TXT", "PDF_TEXT", "PDF_SCAN"}
    for path in ("TXT", "PDF_TEXT"):
        assert report["paths"][path]["baseline"] == report["paths"][path]["candidate"]
    scan = report["paths"]["PDF_SCAN"]
    assert scan["checks"] == {
        "catalogued_fields_at_least_baseline": False,
        "zero_wrong_values": False,
        "zero_assertion_reversals": False,
    }
    assert scan["candidate"]["assertion_reversals"] == 1
    baseline_runs = report["arms"]["baseline"]["runs"]
    candidate_runs = report["arms"]["candidate"]["runs"]
    for baseline, candidate in zip(baseline_runs, candidate_runs, strict=True):
        assert candidate["source_sha256"] == baseline["source_sha256"]
        if candidate["path"] == "PDF_SCAN":
            assert candidate["ocr_engines"] == ["synthetic fake OCR"]
            assert baseline["ocr_engines"] == [report["baseline_engine"]]
        else:
            assert not candidate["ocr_engines"] and not baseline["ocr_engines"]
