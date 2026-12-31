"""Concept linking with the real Mondo, Uberon and Disease Ontology index installed on this host.

Software acceptance, not accuracy: the sentences are synthetic. Measured accuracy is in
docs/validation/OPEN_CONCEPT_LINKING.md. The index is a local file (scripts/build_concept_index.py), so public CI skips
this module and private validation fails without it.
"""

import hashlib
import sys
from pathlib import Path

import pytest

PROJECT = Path(__file__).resolve().parents[2]
if str(PROJECT) not in sys.path:
    sys.path.insert(0, str(PROJECT))

from app.services import concept_index, concept_linker, nlp_processor
from private_artifacts import require_files

from scripts import build_concept_index as builder


@pytest.fixture(autouse=True)
def installed(monkeypatch):
    require_files(concept_index.DEFAULT_PATH)
    monkeypatch.setattr(concept_index, "DB_PATH", concept_index.DEFAULT_PATH)
    monkeypatch.setenv("MEDTWIN_CONCEPT_LINKER", "auto")


def _linked(text):
    return {item["text"]: item["link"]["name"] for item in concept_linker.find_mentions(text) if item["link"]["status"] == "LINKED"}


def test_the_installed_index_comes_from_the_reviewed_releases():
    status = concept_index.status()
    assert status["available"] is True
    assert {item["name"]: item["sha256"] for item in status["sources"]} == {builder.SOURCES[key]["name"]: digest for key, digest in builder.EXPECTED.items()}
    assert {item["licence"] for item in status["sources"]} == {"CC-BY-4.0", "CC-BY-3.0", "CC0-1.0"}
    left_out = {concept_index.phrase_key(token.key for token in concept_index.tokens(item["name"])) for item in status["names_left_out"]}
    assert {"hypophysis", "papilledema", "dysplastic nevus", "sterile"} <= left_out, "built by the current builder"


@pytest.mark.parametrize(("text", "found"), [
    ("Adenocarcinoma of the lung.", {"Adenocarcinoma of the lung": "lung adenocarcinoma"}),
    ("Known hypertension and type 2 diabetes mellitus.", {"hypertension": "hypertensive disorder", "type 2 diabetes mellitus": "type 2 diabetes mellitus"}),
    ("Graves' disease.", {"Graves' disease": "Graves disease"}),
    ("Acute kidney injury (AKI). AKI resolved.", {"Acute kidney injury": "acute kidney injury", "AKI": "acute kidney injury"})])
def test_common_names_link(text, found):
    assert _linked(text) == found


@pytest.mark.parametrize("text", [
    "ST depression of 2 mm in V5.", "Subcutaneous emphysema.", "Subdural hygroma.", "Performed under sterile technique.", "Silver staining was negative.",
    "Papilloedema is present.", "There is still disease present.", "Her disease is stable.", "Allergies: none known.", "Colonic mass seen.", "COPD", "MS"])
def test_phrases_that_only_resemble_a_disease_name_do_not_link(text):
    assert _linked(text) == {}


def test_the_report_pipeline_uses_the_installed_index(tmp_path):
    path = tmp_path / "synthetic.txt"
    path.write_text("Synthetic fixture. IMPRESSION: No evidence of lung adenocarcinoma. Possible aortic stenosis.", encoding="utf-8")
    result = nlp_processor.analyze_clinical_report(path, hashlib.sha256(path.read_bytes()).hexdigest())
    found = {item["entity"]: item for item in result["statements"] if item["category"] == "MODEL_CONCEPT"}
    assert found["lung adenocarcinoma"]["negation"] == "NEGATED" and found["aortic stenosis"]["certainty"] == "UNCERTAIN"
    links = result["provenance"]["secondary_concept_links"]
    assert links["status"] == "COMPLETED" and links["index_sha256"] == concept_index.status()["index_sha256"]
