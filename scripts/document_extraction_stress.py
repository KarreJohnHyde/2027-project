"""Field-level stress test of the production report extractor on generated synthetic reports.

Truth comes only from the generator's structured specification below. It is written and hashed before any
extraction runs and is never derived from MedTwin output. Each report is written three ways and read
through the production path (derived_text -> nlp_processor.analyze_clinical_report):

    TXT        plain text file
    PDF_TEXT   born-digital PDF with an embedded text layer (production reads that layer)
    PDF_SCAN   image-only PDF at 200 dpi (production renders it at 300 dpi and runs local OCR)

Per numeric field the outcome is CORRECT or a list of failed checks (value as printed, unit, comparator,
reference interval, printed flag); a field without a prediction of the same analyte on its page is MISSED,
and a prediction without a truth field is SPURIOUS. Statements are checked for negation, certainty and
temporality. Outputs go to a new git-ignored directory and contain synthetic content only.

These documents were written to exercise known layouts and formats; the rates are software evidence about
those formats, not an accuracy estimate for real reports. No real report, patient data or network is used.

    python scripts/document_extraction_stress.py --output artifacts/document-extraction-stress-2026-11-17
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCHEMA = "medtwin.document-extraction-stress.v1"
HEADER = "SYNTHETIC SOFTWARE TEST DOCUMENT - NOT A PATIENT RECORD"


def F(analyte, value, unit="", comparator="=", low=None, high=None, flag=None, features=(), catalogued=True):
    """A numeric truth field exactly as printed."""
    return {"kind": "numeric", "analyte": analyte, "value": value, "unit": unit, "comparator": comparator,
            "reference_low": low, "reference_high": high, "flag": flag, "features": list(features), "catalogued": catalogued}


def S(keyword, negation="AFFIRMED", certainty="CERTAIN", temporality="CURRENT", features=()):
    """A statement truth: the entity keyword and its context as written."""
    return {"kind": "statement", "keyword": keyword, "negation": negation, "certainty": certainty,
            "temporality": temporality, "features": list(features)}


# Column x positions (PDF points) for table rows; text rows start at the first column.
COLUMNS = (40, 230, 300, 400)
WIDTHS = (30, 10, 14)

# Each document: pages -> rows; a row is (text or cells, [truth fields]). Analytes use the catalogue keys of
# backend/app/services/terminology.py (plus the blood-pressure, liver-span and body-measure rules).
DOCUMENTS = {
    "biochemistry-table": [[
        (HEADER, []), ("Department of Biochemistry", []), ("Specimen: Serum", []),
        ("Collected: 2026-03-07    Reported: 2026-03-07", []),
        (("Test", "Result", "Unit", "Reference Interval"), []),
        (("Glucose, Fasting", "98", "mg/dL", "70 - 100"), [F("glucose", "98", "mg/dL", low="70", high="100", features=["table"])]),
        (("Creatinine", "1.1", "mg/dL", "0.7 - 1.3"), [F("creatinine", "1.1", "mg/dL", low="0.7", high="1.3", features=["table"])]),
        (("Urea", "28", "mg/dL", "15 - 40"), [F("urea", "28", "mg/dL", low="15", high="40", features=["table"])]),
        (("Sodium", "139", "mmol/L", "135 - 145"), [F("sodium", "139", "mmol/L", low="135", high="145", features=["table"])]),
        (("Potassium", "5.6 H", "mmol/L", "3.5 - 5.1"), [F("potassium", "5.6", "mmol/L", low="3.5", high="5.1", flag="HIGH", features=["table", "flag"])]),
        (("Total Cholesterol", "182", "mg/dL", "< 200"), [F("cholesterol_total", "182", "mg/dL", high="200", features=["table", "one_sided_interval"])]),
        (("HDL Cholesterol", "48", "mg/dL", "> 40"), [F("hdl_cholesterol", "48", "mg/dL", low="40", features=["table", "one_sided_interval"])]),
        (("LDL Cholesterol", "110", "mg/dL", "< 130"), [F("ldl_cholesterol", "110", "mg/dL", high="130", features=["table", "one_sided_interval"])]),
        (("Triglycerides", "150", "mg/dL", "< 150"), [F("triglycerides", "150", "mg/dL", high="150", features=["table", "one_sided_interval"])]),
        (("Total Cholesterol/HDL Ratio", "3.8", "", "< 5.0"), [F("cholesterol_hdl_ratio", "3.8", "", high="5.0", features=["table", "ratio", "unitless"])]),
        (("ALT (SGPT)", "32", "U/L", "7 - 56"), [F("alt", "32", "U/L", low="7", high="56", features=["table", "parenthesized_alias"])]),
        (("AST (SGOT)", "28", "U/L", "5 - 40"), [F("ast", "28", "U/L", low="5", high="40", features=["table", "parenthesized_alias"])]),
        (("Bilirubin, Total", "0.8", "mg/dL", "0.3 - 1.2"), [F("bilirubin_total", "0.8", "mg/dL", low="0.3", high="1.2", features=["table"])]),
        (("Albumin", "4.2", "g/dL", "3.5 - 5.0"), [F("albumin", "4.2", "g/dL", low="3.5", high="5.0", features=["table"])]),
        (("eGFR", "> 90", "mL/min/1.73m2", "> 60"), [F("egfr_documented", "90", "mL/min/1.73m2", ">", low="60", features=["table", "comparator", "one_sided_interval"])]),
        (("C-Reactive Protein", "< 0.5", "mg/L", "0 - 5"), [F("c_reactive_protein", "0.5", "mg/L", "<", low="0", high="5", features=["table", "comparator"])]),
        (("Uric Acid", "6.2", "mg/dL", "3.5 - 7.2"), [F("uric_acid", "6.2", "mg/dL", low="3.5", high="7.2", features=["table"])]),
    ]],
    "haematology-table": [[
        (HEADER, []), ("Haematology - Complete Blood Count", []), ("Specimen: Whole blood", []),
        (("Test", "Result", "Unit", "Reference Interval"), []),
        (("Haemoglobin", "13.2", "g/dL", "13.0 - 17.0"), [F("hemoglobin", "13.2", "g/dL", low="13.0", high="17.0", features=["table", "spelling_variant"])]),
        (("Total WBC Count", "7,800", "/cumm", "4,000 - 11,000"), [F("white_blood_cell_count", "7800", "/cumm", low="4000", high="11000", features=["table", "thousands_separator"])]),
        (("Platelet Count", "2.5", "lakhs/cumm", "1.5 - 4.1"), [F("platelet_count", "2.5", "lakhs/cumm", low="1.5", high="4.1", features=["table", "lakh_unit"])]),
        (("RBC Count", "4.6", "million/cumm", "4.5 - 5.5"), [F("red_blood_cell_count", "4.6", "million/cumm", low="4.5", high="5.5", features=["table"])]),
        (("Haematocrit (PCV)", "40.1", "%", "40 - 50"), [F("hematocrit", "40.1", "%", low="40", high="50", features=["table", "spelling_variant", "parenthesized_alias"])]),
        (("MCV", "88", "fL", "83 - 101"), [F("mcv", "88", "fL", low="83", high="101", features=["table", "abbreviation"])]),
        (("MCH", "29", "pg", "27 - 32"), [F("mch", "29", "pg", low="27", high="32", features=["table", "abbreviation"])]),
        (("MCHC", "33", "g/dL", "31.5 - 34.5"), [F("mchc", "33", "g/dL", low="31.5", high="34.5", features=["table", "abbreviation"])]),
        (("RDW-CV", "13.5", "%", "11.6 - 14.0"), [F("rdw", "13.5", "%", low="11.6", high="14.0", features=["table", "abbreviation"])]),
        (("Neutrophils", "62", "%", "40 - 80"), [F("neutrophils_percent", "62", "%", low="40", high="80", features=["table"])]),
        (("Lymphocytes", "30", "%", "20 - 40"), [F("lymphocytes_percent", "30", "%", low="20", high="40", features=["table"])]),
        (("ESR", "12", "mm/hr", "0 - 15"), [F("esr", "12", "mm/hr", low="0", high="15", features=["table", "abbreviation"])]),
        (("HbA1c", "6.1", "%", "4.0 - 5.6"), [F("hba1c", "6.1", "%", low="4.0", high="5.6", features=["table", "abbreviation"])]),
    ]],
    "inline-endocrine": [[
        (HEADER, []), ("Endocrinology and vitamins", []), ("Specimen: Serum", []),
        ("TSH: 2.35 \u00b5IU/mL (0.27 - 4.20)", [F("tsh", "2.35", "\u00b5IU/mL", low="0.27", high="4.20", features=["inline_colon", "micro_sign", "parenthesized_interval"])]),
        ("Free T4: 1.2 ng/dL (0.9 - 1.7)", [F("free_t4", "1.2", "ng/dL", low="0.9", high="1.7", features=["inline_colon", "parenthesized_interval"])]),
        ("Vitamin D (25-OH): 18.4 ng/mL (30 - 100) L", [F("vitamin_d_25oh", "18.4", "ng/mL", low="30", high="100", flag="LOW", features=["inline_colon", "parenthesized_interval", "flag", "parenthesized_alias"])]),
        ("Vitamin B12: 450 pg/mL (200 - 900)", [F("vitamin_b12", "450", "pg/mL", low="200", high="900", features=["inline_colon", "parenthesized_interval"])]),
        ("Ferritin: 85 ng/mL (30 - 400)", [F("ferritin", "85", "ng/mL", low="30", high="400", features=["inline_colon", "parenthesized_interval"])]),
    ]],
    "clinical-note": [[
        (HEADER, []), ("Clinical note", []),
        ("Blood pressure 130/85 mmHg, heart rate 72 bpm, SpO2 98 %.", [
            F("systolic_blood_pressure", "130", "mmHg", features=["prose", "compound_bp"]),
            F("diastolic_blood_pressure", "85", "mmHg", features=["prose", "compound_bp"]),
            F("heart_rate", "72", "bpm", features=["prose"]),
            F("oxygen_saturation", "98", "%", features=["prose"])]),
        ("Temperature 37.8 \u00b0C. Weight 72.5 kg. Height 170 cm.", [
            F("temperature", "37.8", "\u00b0C", features=["prose", "degree_sign"]),
            F("body_weight", "72.5", "kg", features=["prose"]),
            F("body_height", "170", "cm", features=["prose"])]),
        ("No evidence of pleural effusion.", [S("pleural effusion", negation="NEGATED", features=["negation"])]),
        ("Rule out pulmonary embolism.", [S("pulmonary embolism", certainty="HYPOTHETICAL", features=["hypothetical"])]),
        ("History of hypertension.", [S("hypertension", temporality="HISTORICAL", features=["historical"])]),
        ("Mild hepatomegaly is present. Liver span 16.2 cm.", [
            S("hepatomegaly", features=["affirmed"]),
            F("liver_span", "16.2", "cm", features=["prose", "unit_conversion"])]),
        ("Possible early cholecystitis.", [S("cholecystitis", certainty="UNCERTAIN", features=["uncertain"])]),
        ("Ejection fraction 55 %.", [F("ejection_fraction", "55", "%", features=["prose"])]),
    ]],
    "urinalysis": [[
        (HEADER, []), ("URINE ROUTINE EXAMINATION", []),
        (("Protein", "Nil", "", ""), [S("protein", negation="NEGATED", features=["qualitative"])]),
        (("Glucose", "Negative", "", ""), [S("glucose", negation="NEGATED", features=["qualitative"])]),
        (("Ketones", "Absent", "", ""), [S("ketones", negation="NEGATED", features=["qualitative"])]),
        (("pH", "6.0", "", "4.5 - 8.0"), [F("urine_ph", "6.0", "", low="4.5", high="8.0", features=["table", "uncatalogued"], catalogued=False)]),
        (("Specific Gravity", "1.015", "", "1.005 - 1.030"), [F("urine_specific_gravity", "1.015", "", low="1.005", high="1.030", features=["table", "uncatalogued"], catalogued=False)]),
    ]],
    "two-page-panel": [
        [(HEADER, []), ("Glucose tolerance and pancreas", []), ("Specimen: Plasma", []),
         (("Test", "Result", "Unit", "Reference Interval"), []),
         (("Glucose (Post Prandial)", "142 H", "mg/dL", "< 140"), [F("glucose", "142", "mg/dL", high="140", flag="HIGH", features=["table", "flag", "repeated_analyte", "one_sided_interval"])]),
         (("Lipase", "45", "U/L", "13 - 60"), [F("lipase", "45", "U/L", low="13", high="60", features=["table"])]),
         (("Amylase", "80", "U/L", "28 - 100"), [F("amylase", "80", "U/L", low="28", high="100", features=["table"])])],
        [(HEADER, []), ("Continued", []),
         (("Test", "Result", "Unit", "Reference Interval"), []),
         (("Glucose (Fasting)", "92", "mg/dL", "70 - 100"), [F("glucose", "92", "mg/dL", low="70", high="100", features=["table", "repeated_analyte", "second_page"])]),
         (("Calcium", "9.4", "mg/dL", "8.6 - 10.2"), [F("calcium", "9.4", "mg/dL", low="8.6", high="10.2", features=["table", "second_page"])]),
         (("Magnesium", "2.0", "mg/dL", "1.7 - 2.4"), [F("magnesium", "2.0", "mg/dL", low="1.7", high="2.4", features=["table", "second_page"])]),
         (("Phosphate", "3.5", "mg/dL", "2.5 - 4.5"), [F("phosphate", "3.5", "mg/dL", low="2.5", high="4.5", features=["table", "second_page"])]),
         (("Chloride", "101", "mmol/L", "98 - 107"), [F("chloride", "101", "mmol/L", low="98", high="107", features=["table", "second_page"])]),
         (("INR", "1.1", "", "0.8 - 1.2"), [F("inr", "1.1", "", low="0.8", high="1.2", features=["table", "unitless", "second_page"])])],
    ],
}

# Units that denote the same printed quantity (fixed here, independent of the extractor's own normaliser).
UNIT_CLASSES = [
    {"mg/dl"}, {"g/dl", "gm/dl"}, {"mmol/l"}, {"u/l", "iu/l"}, {"ml/min/1.73m2", "ml/min/1.73m^2", "ml/min/1.73m\u00b2"}, {"mg/l"},
    {"/cumm", "/ul", "cells/ul", "/mm3", "cells/cumm"}, {"lakhs/cumm", "lakh/cumm"}, {"million/cumm", "millions/cumm", "10^6/ul", "x10^6/ul"},
    {"%"}, {"fl"}, {"pg"}, {"mm/hr", "mm/h", "mm/1sthr"}, {"uiu/ml", "miu/l"}, {"ng/dl"}, {"ng/ml"}, {"pg/ml"}, {"mmhg"},
    {"bpm", "/min", "beats/min"}, {"\u00b0c", "degc", "c"}, {"kg"}, {"cm"}, {"mm"}, {""},
]


def unit_class(raw) -> str:
    compact = "".join(str(raw or "").casefold().split()).replace("\u03bc", "u").replace("\u00b5", "u")
    if compact.startswith("{") and compact.endswith("}"):
        compact = ""  # a UCUM annotation such as {ratio} stands for a result printed without a unit
    for index, members in enumerate(UNIT_CLASSES):
        if compact in members:
            return f"class-{index}"
    return compact


def decimal_equal(a, b) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return Decimal(str(a).replace(",", "")) == Decimal(str(b).replace(",", ""))
    except (InvalidOperation, ValueError):
        return False


def row_text(row) -> str:
    if isinstance(row, str):
        return row
    return "".join(cell.ljust(width) for cell, width in zip(row, WIDTHS + (0,))).rstrip()


def write_txt(pages, path: Path) -> None:
    # Pages are separated by a form feed, the plain-text page break.
    path.write_text("\f".join("\n".join(row_text(row) for row, _ in page) for page in pages) + "\n", encoding="utf-8")


def _pdf_escape(text: str) -> bytes:
    return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)").encode("cp1252")


def write_text_pdf(pages, path: Path) -> None:
    """A minimal born-digital PDF: Helvetica (standard font, WinAnsi), table cells placed at fixed x positions."""
    objects: list[bytes] = [b"", b"", b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>"]
    page_ids = []
    for page in pages:
        commands = [b"BT", b"/F1 10 Tf"]
        y = 800
        for row, _ in page:
            cells = (row,) if isinstance(row, str) else row
            for x, cell in zip(COLUMNS, cells):
                if cell:
                    commands.append(b"1 0 0 1 %d %d Tm (" % (x, y) + _pdf_escape(cell) + b") Tj")
            y -= 16
        commands.append(b"ET")
        stream = b"\n".join(commands)
        objects.append(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        content_id = len(objects)
        objects.append(b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 3 0 R >> >> /Contents %d 0 R >>" % content_id)
        page_ids.append(len(objects))
    objects[0] = b"<< /Type /Catalog /Pages 2 0 R >>"
    objects[1] = b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % number for number in page_ids) + b"] /Count %d >>" % len(page_ids)
    out = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += b"%d 0 obj\n" % number + body + b"\nendobj\n"
    xref = len(out)
    out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1)
    out += b"".join(b"%010d 00000 n \n" % offset for offset in offsets)
    out += b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, xref)
    path.write_bytes(bytes(out))


def write_scan_pdf(pages, path: Path, dpi: int = 200) -> None:
    """An image-only PDF (no text layer): each page drawn with Arial at the PDF layout's positions."""
    from PIL import Image, ImageDraw, ImageFont

    scale = dpi / 72
    font = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", round(10 * scale)) if Path(r"C:\Windows\Fonts\arial.ttf").is_file() \
        else ImageFont.load_default(size=round(10 * scale))
    images = []
    for page in pages:
        image = Image.new("L", (round(595 * scale), round(842 * scale)), 255)
        draw = ImageDraw.Draw(image)
        y = 800
        for row, _ in page:
            cells = (row,) if isinstance(row, str) else row
            for x, cell in zip(COLUMNS, cells):
                if cell:
                    draw.text((x * scale, (842 - y - 10) * scale), cell, fill=0, font=font)
            y -= 16
        images.append(image.convert("RGB"))
    images[0].save(path, "PDF", resolution=dpi, save_all=True, append_images=images[1:])


def truth_table() -> list[dict]:
    rows = []
    for document, pages in DOCUMENTS.items():
        occurrence = Counter()
        for page_number, page in enumerate(pages, 1):
            for row_number, (row, fields) in enumerate(page, 1):
                for field in fields:
                    name = field.get("analyte") or field.get("keyword")
                    occurrence[(field["kind"], name)] += 1
                    rows.append({"document": document, "page": page_number, "row": row_number, "line": row_text(row),
                                 "label": row if isinstance(row, str) else row[0],
                                 "occurrence": occurrence[(field["kind"], name)], **field})
    return rows


def isolate(work: Path) -> None:
    """Disposable settings, applied before any application module is imported."""
    os.environ.update(ENVIRONMENT="test", DEV_SEED_ENABLED="false", DATABASE_URL=f"sqlite:///{(work / 'stress.db').as_posix()}",
                      UPLOAD_DIR=str(work / "uploads"), MEDTWIN_STORAGE_ENCRYPTION="off", MEDTWIN_DB_ENCRYPTION="off",
                      MEDTWIN_SCISPACY="off", MEDTWIN_CLINICAL_NLP="off", MEDTWIN_RADGRAPH="off", SECRET_KEY=secrets.token_hex(32),
                      CUDA_VISIBLE_DEVICES="-1")
    for name in ("MEDTWIN_STORAGE_KEYS", "MEDTWIN_STORAGE_KEY_FILE", "MEDTWIN_DB_KEY", "MEDTWIN_DB_KEY_FILE", "BLOB_READ_WRITE_TOKEN"):
        os.environ.pop(name, None)
    sys.path.insert(0, str(ROOT / "backend"))


def page_of(item: dict) -> int:
    return int(item.get("source_page") or 1)


def _plain(text) -> str:
    return "".join(character for character in str(text or "").casefold() if character.isalnum())


def pair(rows: list[dict], candidates: list[dict]) -> list[tuple[dict, dict | None]]:
    """Pairs truth rows of one analyte on one page with predictions of it. A prediction whose quoted source span
    contains a row's printed label belongs to that row; the rest are paired in source order. Values are never used."""
    assigned: dict[int, dict] = {}
    remaining = []
    for item in candidates:
        span = _plain(item.get("source_span"))
        owners = [index for index, row in enumerate(rows) if index not in assigned and _plain(row["label"]) and _plain(row["label"]) in span]
        if len(owners) == 1:
            assigned[owners[0]] = item
        else:
            remaining.append(item)
    for index in range(len(rows)):
        if index not in assigned and remaining:
            assigned[index] = remaining.pop(0)
    return [(row, assigned.get(index)) for index, row in enumerate(rows)]


def score(truth_rows: list[dict], result: dict, document: str, path_kind: str) -> list[dict]:
    """Field-level outcomes for one document read through one acquisition path."""
    outcomes = []
    measurements = [m for m in result.get("measurements", []) if isinstance(m, dict)]
    statements = [s for s in result.get("statements", []) if isinstance(s, dict)]
    by_key = defaultdict(list)
    for item in measurements:
        by_key[(page_of(item), item.get("name"))].append(item)
    for items in by_key.values():
        items.sort(key=lambda item: item.get("source_span_start") or 0)
    # A plain-text report has no page structure: when the reading has one page, every truth field is on page 1.
    single_page = (result.get("provenance") or {}).get("page_count") == 1
    truth_rows = [{**row, "page": 1} if single_page else row for row in truth_rows]
    numeric_truth = [row for row in truth_rows if row["document"] == document and row["kind"] == "numeric"]
    expected = defaultdict(list)
    for row in numeric_truth:
        expected[(row["page"], row["analyte"])].append(row)
    used = set()
    for key, rows in expected.items():
        for row, item in pair(rows, by_key.get(key, [])):
            base = {"document": document, "path": path_kind, "page": row["page"], "row": row["row"], "kind": "numeric",
                    "analyte": row["analyte"], "catalogued": row["catalogued"], "features": row["features"],
                    "truth_value": row["value"], "truth_unit": row["unit"], "truth_comparator": row["comparator"],
                    "truth_reference": [row["reference_low"], row["reference_high"]], "truth_flag": row["flag"]}
            if item is None:
                outcomes.append({**base, "outcome": "MISSED", "failed_checks": ["presence"]})
                continue
            used.add(id(item))
            printed_value = item.get("raw_value") if item.get("raw_value") not in (None, "") else item.get("value")
            printed_unit = item.get("raw_unit") if item.get("raw_unit") not in (None, "") else item.get("unit")
            checks = {
                "value": decimal_equal(printed_value, row["value"]),
                "unit": unit_class(printed_unit) == unit_class(row["unit"]),
                "comparator": (item.get("result_operator") or "=") == row["comparator"],
                "reference_interval": decimal_equal(item.get("reference_low"), row["reference_low"]) and decimal_equal(item.get("reference_high"), row["reference_high"]),
                "flag": (item.get("documented_flag") or None) == row["flag"],
            }
            failed = [name for name, passed in checks.items() if not passed]
            outcomes.append({**base, "outcome": "CORRECT" if not failed else "INCORRECT", "failed_checks": failed,
                             "predicted_value": printed_value, "predicted_unit": printed_unit, "predicted_comparator": item.get("result_operator"),
                             "predicted_reference": [item.get("reference_low"), item.get("reference_high")], "predicted_flag": item.get("documented_flag"),
                             "conversion_status": item.get("conversion_status")})
    for item in measurements:
        if id(item) not in used:
            outcomes.append({"document": document, "path": path_kind, "page": page_of(item), "kind": "numeric", "analyte": item.get("name"),
                             "outcome": "SPURIOUS", "failed_checks": ["precision"], "features": [], "catalogued": True,
                             "predicted_value": item.get("raw_value") or item.get("value"), "predicted_unit": item.get("raw_unit") or item.get("unit"),
                             "source_quote": (item.get("source_span") or "")[:80]})
    # A missed field whose printed value appears in a spurious prediction on the same page was read under another name.
    for outcome in outcomes:
        if outcome["outcome"] == "MISSED":
            for other in outcomes:
                if other["outcome"] == "SPURIOUS" and other["page"] == outcome["page"] and decimal_equal(other.get("predicted_value"), outcome["truth_value"]):
                    outcome["read_under_other_name"] = other["analyte"]
                    break
    for row in (r for r in truth_rows if r["document"] == document and r["kind"] == "statement"):
        keyword = row["keyword"].casefold()
        match = next((s for s in statements if keyword in (s.get("entity_text") or s.get("entity") or "").casefold()), None)
        glued = False
        if match is None:
            # OCR can drop the spaces of the printed line itself; the extractor then quotes that span exactly
            # ("pleuraleffusion"). Accept the keyword's letters in order without spaces, and say so on the outcome
            # and in the summary. Negation, certainty and temporality are still checked unchanged.
            compact = "".join(keyword.split())
            match = next((s for s in statements if compact in "".join((s.get("entity_text") or "").casefold().split())), None)
            glued = match is not None
        base = {"document": document, "path": path_kind, "page": row["page"], "row": row["row"], "kind": "statement", "analyte": row["keyword"],
                "catalogued": True, "features": row["features"], "truth_negation": row["negation"], "truth_certainty": row["certainty"],
                "truth_temporality": row["temporality"], "matched_on_glued_source": glued}
        if match is None:
            outcomes.append({**base, "outcome": "MISSED", "failed_checks": ["presence"]})
            continue
        checks = {"negation": match.get("negation") == row["negation"], "certainty": match.get("certainty") == row["certainty"],
                  "temporality": match.get("temporality") == row["temporality"]}
        failed = [name for name, passed in checks.items() if not passed]
        outcomes.append({**base, "outcome": "CORRECT" if not failed else "INCORRECT", "failed_checks": failed,
                         "predicted_negation": match.get("negation"), "predicted_certainty": match.get("certainty"),
                         "predicted_temporality": match.get("temporality"), "predicted_category": match.get("category")})
    return outcomes


def v1_crosscheck(truth: list[dict], predictions: dict, path_kind: str) -> dict:
    """Scores the same predictions with the repository's medtwin.document-fields.v1 evaluator.

    Field keys follow that schema's convention: analyte plus occurrence number on the page, assigned to the truth
    from the generator and to predictions by their own source order (never by looking at the truth)."""
    from app.services.document_field_evaluation import Artifact, evaluate

    def document(name, fields, pages):
        return {"document_id": name, "source_sha256": hashlib.sha256(name.encode()).hexdigest(), "subject_group": f"synthetic-{name}",
                "site": "synthetic-site", "split": "test", "pages": pages, "source_type": "PRIMARY_DOCUMENT", "fields": fields}

    gold_docs, predicted_docs = [], []
    for name, pages in DOCUMENTS.items():
        single = predictions[name]["page_count"] == 1
        gold_fields, counter = [], Counter()
        for row in (r for r in truth if r["document"] == name and r["kind"] == "numeric" and r["catalogued"]):
            page = 1 if single else row["page"]
            counter[(page, row["analyte"])] += 1
            gold_fields.append({"field_key": f"{row['analyte']}:{counter[(page, row['analyte'])]}", "page": page, "value": row["value"],
                                "unit": row["unit"], "operator": row["comparator"]})
        predicted_fields, counter = [], Counter()
        for item in sorted(predictions[name]["measurements"], key=lambda m: (m["page"], m["offset"])):
            counter[(item["page"], item["name"])] += 1
            predicted_fields.append({"field_key": f"{item['name']}:{counter[(item['page'], item['name'])]}", "page": item["page"],
                                     "value": str(item["raw_value"] if item["raw_value"] not in (None, "") else item["value"]).replace(",", ""),
                                     "unit": item["raw_unit"] or item["unit"] or "",
                                     "operator": item["operator"] if item["operator"] in {"=", "<", ">", "<=", ">="} else "="})
        page_count = 1 if single else len(pages)
        gold_docs.append(document(name, gold_fields, page_count))
        predicted_docs.append(document(name, predicted_fields, page_count))
    common = {"schema_version": "medtwin.document-fields.v1", "evidence_kind": "SYNTHETIC_SOFTWARE_TEST", "dataset_id": "synthetic-extraction-stress",
              "dataset_version": "1", "reviewer_ids": ["generator-specification"]}
    try:
        result = evaluate(Artifact.model_validate({**common, "role": "gold", "producer_id": "generator-specification", "documents": gold_docs}),
                          Artifact.model_validate({**common, "role": "prediction", "producer_id": f"medtwin-{path_kind.lower()}", "documents": predicted_docs}))
    except Exception as exc:  # the cross-check records a refusal instead of failing the run
        return {"status": "REFUSED", "error": f"{type(exc).__name__}: {exc}"[:300]}
    return {key: result[key] for key in ("status", "reference_fields", "predicted_fields", "matched_fields", "presence_precision", "presence_recall",
                                         "joint_correct", "joint_precision", "joint_recall", "matched_field_accuracy", "unmatched_predictions", "missed_reference_fields")}


def summarise(outcomes: list[dict]) -> dict:
    def rates(rows):
        truth = [r for r in rows if r["outcome"] != "SPURIOUS"]
        correct = sum(r["outcome"] == "CORRECT" for r in truth)
        found = sum(r["outcome"] != "MISSED" for r in truth)
        spurious = sum(r["outcome"] == "SPURIOUS" for r in rows)
        return {"truth_fields": len(truth), "correct": correct, "incorrect": sum(r["outcome"] == "INCORRECT" for r in truth),
                "missed": sum(r["outcome"] == "MISSED" for r in truth), "spurious": spurious,
                "field_recall_presence": round(found / len(truth), 4) if truth else None,
                "field_recall_all_checks": round(correct / len(truth), 4) if truth else None,
                "presence_precision": round(found / (found + spurious), 4) if found + spurious else None,
                "failed_checks": dict(Counter(check for r in truth if r["outcome"] == "INCORRECT" for check in r["failed_checks"]))}

    numeric = [r for r in outcomes if r["kind"] == "numeric" and (r["outcome"] == "SPURIOUS" or r["catalogued"])]
    summary = {"numeric_catalogued_by_path": {path: rates([r for r in numeric if r["path"] == path]) for path in sorted({r["path"] for r in outcomes})},
               "statements_by_path": {path: rates([r for r in outcomes if r["kind"] == "statement" and r["path"] == path]) for path in sorted({r["path"] for r in outcomes})},
               "uncatalogued_numeric": rates([r for r in outcomes if r["kind"] == "numeric" and r["outcome"] != "SPURIOUS" and not r["catalogued"]]),
               "statements_matched_on_glued_source": {path: sum(bool(r.get("matched_on_glued_source")) for r in outcomes if r["kind"] == "statement" and r["path"] == path)
                                                      for path in sorted({r["path"] for r in outcomes})}}
    features = sorted({feature for r in outcomes if r["outcome"] != "SPURIOUS" for feature in r["features"]})
    summary["by_feature"] = {feature: {path: rates([r for r in outcomes if feature in r["features"] and r["path"] == path and r["outcome"] != "SPURIOUS"])
                                       for path in sorted({r["path"] for r in outcomes})} for feature in features}
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--output", type=Path, required=True, help="A new directory (git-ignored or outside the repository).")
    parser.add_argument("--paths", default="TXT,PDF_TEXT,PDF_SCAN")
    args = parser.parse_args()
    output = args.output.resolve()
    if output.exists():
        parser.error("Use a new output directory; earlier results are never overwritten.")
    if output.is_relative_to(ROOT) and subprocess.run(["git", "check-ignore", "-q", output.relative_to(ROOT).as_posix() + "/x"], cwd=ROOT).returncode != 0:
        parser.error("Inside the repository the output must be git-ignored (for example under artifacts/).")
    output.mkdir(parents=True)
    work = Path(tempfile.mkdtemp(prefix="medtwin-extraction-stress-"))
    isolate(work)
    truth = truth_table()
    truth_path = output / "truth.json"
    truth_path.write_text(json.dumps({"schema_version": "medtwin.document-extraction-stress-truth.v1", "source": "GENERATOR_SPECIFICATION",
                                      "documents": list(DOCUMENTS), "fields": truth}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    truth_sha256 = hashlib.sha256(truth_path.read_bytes()).hexdigest()  # frozen before any extraction
    from app.services import nlp_processor, ocr

    writers = {"TXT": (".txt", write_txt), "PDF_TEXT": (".pdf", write_text_pdf), "PDF_SCAN": (".pdf", write_scan_pdf)}
    outcomes, runs = [], []
    predictions: dict[str, dict] = defaultdict(dict)  # path -> document -> compact predictions (synthetic content)
    try:
        for document, pages in DOCUMENTS.items():
            for path_kind in args.paths.split(","):
                suffix, writer = writers[path_kind]
                source = output / "documents" / f"{document}-{path_kind.lower()}{suffix}"
                source.parent.mkdir(exist_ok=True)
                writer(pages, source)
                data = source.read_bytes()
                started = time.perf_counter()
                try:
                    result = nlp_processor.analyze_clinical_report(source, hashlib.sha256(data).hexdigest())
                    error = None
                except Exception as exc:  # recorded as a whole-document failure; synthetic content only
                    result, error = {}, f"{type(exc).__name__}: {exc}"[:300]
                seconds = round(time.perf_counter() - started, 3)
                predictions[path_kind][document] = {
                    "page_count": (result.get("provenance") or {}).get("page_count"),
                    "measurements": [{"name": m.get("name"), "page": page_of(m), "offset": m.get("source_span_start") or 0,
                                      "raw_value": m.get("raw_value"), "value": m.get("value"), "raw_unit": m.get("raw_unit"), "unit": m.get("unit"),
                                      "operator": m.get("result_operator"), "reference_low": m.get("reference_low"),
                                      "reference_high": m.get("reference_high"), "flag": m.get("documented_flag"), "span": m.get("source_span")}
                                     for m in result.get("measurements", []) if isinstance(m, dict)],
                    "statements": [{"entity_text": s.get("entity_text"), "category": s.get("category"), "negation": s.get("negation"),
                                    "certainty": s.get("certainty"), "temporality": s.get("temporality")}
                                   for s in result.get("statements", []) if isinstance(s, dict)]}
                scored = score(truth, result, document, path_kind)
                outcomes.extend(scored)
                methods = Counter(meta.get("method") for meta in (result.get("provenance") or {}).get("pages", []) or [] if isinstance(meta, dict))
                runs.append({"document": document, "path": path_kind, "source_sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data),
                             "seconds": seconds, "error": error, "measurements": len(result.get("measurements", [])),
                             "statements": len(result.get("statements", [])), "page_methods": dict(methods)})
                print(json.dumps({"document": document, "path": path_kind, "seconds": seconds, "error": error,
                                  "outcomes": dict(Counter(o["outcome"] for o in scored))}), flush=True)
        crosscheck = {path_kind: v1_crosscheck(truth, by_document, path_kind) for path_kind, by_document in predictions.items()}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    (output / "predictions.json").write_text(json.dumps(predictions, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    with (output / "field_outcomes.csv").open("w", newline="", encoding="utf-8") as handle:
        columns = ["document", "path", "page", "row", "kind", "analyte", "catalogued", "outcome", "failed_checks", "features",
                   "truth_value", "predicted_value", "truth_unit", "predicted_unit", "truth_comparator", "predicted_comparator",
                   "truth_reference", "predicted_reference", "truth_flag", "predicted_flag", "truth_negation", "predicted_negation",
                   "truth_certainty", "predicted_certainty", "truth_temporality", "predicted_temporality", "read_under_other_name",
                   "matched_on_glued_source", "source_quote"]
        writer = csv.DictWriter(handle, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        for row in outcomes:
            writer.writerow({key: ";".join(value) if isinstance(value, list) and key in ("failed_checks", "features") else value for key, value in row.items()})
    report = {"schema_version": SCHEMA, "generated_at": datetime.now(timezone.utc).isoformat(), "evidence_type": "SYNTHETIC_SOFTWARE_TEST",
              "truth_sha256_frozen_before_extraction": truth_sha256, "truth_source": "GENERATOR_SPECIFICATION_NOT_SYSTEM_OUTPUT",
              "production_entrypoint": "app.services.nlp_processor.analyze_clinical_report (derived_text, de-identification, rules)",
              "optional_secondary_nlp": "DISABLED (scispaCy, clinical NLP, RadGraph)", "ocr_engine_available": ocr.ocr_available(),
              "extractor_version": nlp_processor.EXTRACTOR_VERSION, "runs": runs, "summary": summarise(outcomes),
              "document_fields_v1_crosscheck": crosscheck,
              "predictions_sha256": hashlib.sha256((output / "predictions.json").read_bytes()).hexdigest(),
              "field_outcomes_sha256": hashlib.sha256((output / "field_outcomes.csv").read_bytes()).hexdigest(),
              "code_sha256": {name: hashlib.sha256((ROOT / name).read_bytes()).hexdigest() for name in
                              ("scripts/document_extraction_stress.py", "backend/app/services/nlp_processor.py", "backend/app/services/terminology.py",
                               "backend/app/services/document_parser.py", "backend/app/services/derived_text.py", "backend/app/services/ocr.py")},
              "limitations": ["Synthetic documents written to exercise known layouts; rates are not accuracy estimates for real reports.",
                              "Truth uses the extractor's catalogue keys for analyte identity; values, units, comparators, intervals and flags come from the generator.",
                              "Occurrences of one analyte on one page are paired in source order; value agreement is never used to choose a pair.",
                              "Secondary NLP integrations were disabled; only the rule baseline is measured."]}
    (output / "report.json").write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "truth_sha256": truth_sha256, "summary": report["summary"]["numeric_catalogued_by_path"]}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
