"""Double annotation and adjudication on generated synthetic annotation bundles (no real report content)."""
import copy

import pytest

from scripts import adjudicate_document_annotations as adjudication
from scripts.review_document_annotations import finalize, validate

SHA = "a" * 64


def field(analyte, value, box, unit="mg/dL", **extra):
    return {"analyte": analyte, "value_state": "READABLE", "value": value, "unit": unit, "specimen": None, "comparator": None,
            "collection_date": None, "report_date": None, "reference_interval": None, "assertion": "CERTAIN",
            "negation": "AFFIRMED", "temporality": "CURRENT", "source_bbox": box, **extra}


def bundle(fields, text="Creatinine 1.1 mg/dL\nUrea 28 mg/dL"):
    page = {"document_id": "synthetic-doc", "page": 1, "source_image_sha256": SHA, "width": 1000, "height": 1400, "deidentified": True,
            "permission_scope": "Generated synthetic test page", "evidence_type": "SYNTHETIC", "readability": "READABLE",
            "gold_text": text, "unreadable_reason": None, "fields": fields, "entities": [],
            "review": {"status": "DRAFT", "annotator_id": None, "reviewer_id": None, "independently_transcribed": False,
                       "critical_fields_checked": False, "reviewed_at": None, "reviewed_content_sha256": None}}
    result = {"schema_version": "medtwin.review-document-annotation.v1", "pages": [page]}
    validate(result)
    return result


BASE = [field("creatinine", "1.1", [100, 100, 400, 130]), field("urea", "28", [100, 140, 400, 170])]


def test_identical_annotations_agree_and_leave_nothing_to_adjudicate():
    agreement, worksheet = adjudication.compare(bundle(BASE), bundle(copy.deepcopy(BASE)), "1" * 64, "2" * 64, "annotator-a", "annotator-b")
    assert agreement["field_presence_f1"] == 1 and agreement["worksheet_items"] == 0 and worksheet["items"] == []
    assert agreement["attribute_agreement"]["value"] == 1 and agreement["values_included"] is False
    assert agreement["transcription_character_disagreement_rate"] == 0


def test_disagreements_are_itemised_adjudicated_and_finalizable():
    other = [field("creatinine", "1.2", [110, 102, 330, 128]),  # same region drawn tighter, different value
             field("glucose", "98", [100, 200, 400, 230])]       # B's extra field; B missed urea
    a, b = bundle(copy.deepcopy(BASE)), bundle(other, text="Creatinine 1.2 mg/dL\nGlucose 98 mg/dL")
    agreement, worksheet = adjudication.compare(a, b, "1" * 64, "2" * 64, "annotator-a", "annotator-b")
    kinds = sorted(item["kind"] for item in worksheet["items"])
    assert kinds == ["FIELD_ATTRIBUTE", "FIELD_ONLY_A", "FIELD_ONLY_B", "PAGE_TEXT"]
    assert agreement["fields_paired"] == 1 and agreement["field_presence_f1"] == 0.5
    choices = {"FIELD_ATTRIBUTE": "B", "FIELD_ONLY_A": "KEEP", "FIELD_ONLY_B": "KEEP", "PAGE_TEXT": "EDIT"}
    decisions = {"schema_version": adjudication.DECISIONS, "worksheet_sha256": "w" * 64, "adjudicator_id": "adjudicator-c",
                 "decisions": [{"item_id": item["item_id"], "choice": choices[item["kind"]], "rationale": "Checked against the source page.",
                                **({"edit": "Creatinine 1.2 mg/dL\nUrea 28 mg/dL\nGlucose 98 mg/dL"} if item["kind"] == "PAGE_TEXT" else {})}
                               for item in worksheet["items"]]}
    merged = adjudication.merge(a, b, worksheet, decisions, "1" * 64, "2" * 64, "w" * 64)
    page = merged["pages"][0]
    assert [(f["analyte"], f["value"]) for f in page["fields"]] == [("creatinine", "1.2"), ("urea", "28"), ("glucose", "98")]
    assert page["review"]["status"] == "DRAFT" and merged["adjudication"]["decided_items"] == 4
    finalized = finalize(merged, "adjudicator-c", "final-reviewer-d", manual=True, checked=True)
    assert validate(finalized, require_finalized=True)["finalized_synthetic_pages"] == 1


def test_merge_refuses_incomplete_unexplained_or_conflicted_decisions():
    a = bundle(copy.deepcopy(BASE))
    b = bundle([field("creatinine", "1.2", [100, 100, 400, 130]), field("urea", "28", [100, 140, 400, 170])])
    _agreement, worksheet = adjudication.compare(a, b, "1" * 64, "2" * 64, "annotator-a", "annotator-b")
    item = worksheet["items"][0]
    good = {"schema_version": adjudication.DECISIONS, "worksheet_sha256": "w" * 64, "adjudicator_id": "adjudicator-c",
            "decisions": [{"item_id": item["item_id"], "choice": "A", "rationale": "Source shows 1.1."}]}
    assert adjudication.merge(a, b, worksheet, good, "1" * 64, "2" * 64, "w" * 64)["pages"][0]["fields"][0]["value"] == "1.1"
    for mutation in ("missing", "no_rationale", "annotator_adjudicates", "other_worksheet", "bad_choice"):
        bad = copy.deepcopy(good)
        if mutation == "missing": bad["decisions"] = []
        if mutation == "no_rationale": bad["decisions"][0]["rationale"] = " "
        if mutation == "annotator_adjudicates": bad["adjudicator_id"] = "Annotator-A"
        if mutation == "other_worksheet": bad["worksheet_sha256"] = "x" * 64
        if mutation == "bad_choice": bad["decisions"][0]["choice"] = "KEEP"
        with pytest.raises(ValueError):
            adjudication.merge(a, b, worksheet, bad, "1" * 64, "2" * 64, "w" * 64)
    with pytest.raises(ValueError):
        adjudication.compare(a, b, "1" * 64, "2" * 64, "same-person", "Same-Person")


def test_value_bearing_outputs_must_stay_private(tmp_path):
    assert adjudication.private_output(tmp_path / "worksheet")
    assert not adjudication.private_output(adjudication.ROOT / "docs" / "worksheet.json")
    assert adjudication.private_output(adjudication.ROOT / "artifacts" / "annotation-adjudication-test")
