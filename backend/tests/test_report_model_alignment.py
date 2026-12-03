"""Exercise source linking from a real extractor to a synthetic, explicitly identified native model output."""
from datetime import datetime
from io import BytesIO

from PIL import Image
import pytest

from app.models.entities import ClinicalReportStatement, ConcordanceRecord, EvidenceStatus, Finding, HumanReview, InferenceRun, ModalityType, UploadedFile
from app.routers.research_models import serialize_research_run
from app.services.cxr_research import MODEL_ID, WEIGHT_SHA256
from app.services.model_registry import _load_registry
from app.services.report_alignment import GASTROVISION_MODEL, native_claims
from tests.conftest import get_auth_headers


def gastrovision_output():
    model = next(model for model in _load_registry()["models"] if model["model_id"] == GASTROVISION_MODEL)
    classes = [{"class": label, "probability": 0.8 if label == "Esophagitis" else 0.2 / 26}
               for label in model["supported_classes"]]
    return {"type": "classification", "top_class": "Esophagitis", "top_probability": 0.8,
            "classes": classes,
            "input_content_check": {"status": "CLEAR", "distribution": {"status": "PASSED"}}}


@pytest.mark.parametrize("model_id,entity", [(MODEL_ID, "Pneumothorax"), (GASTROVISION_MODEL, "Esophagitis")])
def test_source_link_review_and_withdrawal(client, db_session, test_users, model_id, entity):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "QA-SOURCE-ALIGNMENT"}).json()["id"]
    base = f"/api/v1/cases/{case_id}"
    exams = [client.post(f"{base}/examinations", headers=headers,
                         json={"exam_date": date, "modality": "IMAGE"}).json()["id"]
             for date in ("2026-01-01T00:00:00", "2026-02-02T00:00:00")]
    image = BytesIO()
    Image.new("L", (48, 48), color=128).save(image, format="PNG")
    ids = []
    for name, data, mime in (("qa.txt", f"FINDINGS:\nNo {entity.lower()}.".encode(), "text/plain"), ("qa.png", image.getvalue(), "image/png")):
        response = client.post(f"{base}/uploads", headers=headers, files={"file": (name, data, mime)}, data={"deidentified": "true"})
        assert response.status_code == 201
        ids.append(response.json()["id"])
    report, scan = ids

    def link(upload, exam):
        assert client.patch(f"/api/v1/uploads/{upload}/examination", headers=headers,
                            json={"examination_id": exam, "same_patient_confirmed": True}).status_code == 200

    link(report, exams[0])
    link(scan, exams[1])
    assert client.post(f"/api/v1/uploads/{report}/analysis-jobs", headers=headers).status_code == 201
    stmt = db_session.query(ClinicalReportStatement).filter_by(case_id=case_id, entity=entity).one()
    source = db_session.get(UploadedFile, scan)
    checkpoint = WEIGHT_SHA256["classifier"] if model_id == MODEL_ID else "b" * 64
    output = {"type": "chest_radiograph_findings",
              "findings": [{"finding": entity, "above_operating_point": True, "score": 0.8, "weak": False}],
              "report_comparison": [{"report_quote": "Obsolete snapshot"}]} if model_id == MODEL_ID else gastrovision_output()
    run = InferenceRun(case_id=case_id, file_id=scan, modality=ModalityType.IMAGE, model_name=model_id,
                       model_version=checkpoint[:16], preprocessing_version="fixture",
                       status=EvidenceStatus.COMPLETED)
    db_session.add(run)
    db_session.flush()
    finding = Finding(case_id=case_id, inference_run_id=run.id, modality=ModalityType.IMAGE, category="QA research output",
                      label="Fixture score", mapping_status="L1", is_demo=False, evidence_provenance={
                          "source": "MODEL_INFERENCE", "model_id": model_id, "source_file_sha256": source.file_hash,
                          "checkpoint_sha256": checkpoint, "output": output})
    db_session.add(finding)
    db_session.commit()
    if model_id == MODEL_ID:
        assert serialize_research_run(run)["research_output"]["report_comparison"] == []
        public_finding = client.get(f"/api/v1/findings/{finding.id}", headers=headers).json()
        assert public_finding["evidence_provenance"]["output"]["report_comparison"] == []
        assert finding.evidence_provenance["output"]["report_comparison"] == [{"report_quote": "Obsolete snapshot"}]

    def current():
        response = client.get(f"{base}/concordance", headers=headers)
        assert response.status_code == 200
        return response.json()

    assert not current()["items"]
    link(scan, exams[0])
    result = current()
    assert result["total_comparisons"] == result["discordant_count"] == 1
    row = result["items"][0]
    assert row["report_statement_id"] == stmt.id and row["model_run_id"] == run.id
    assert row["model_label"] == entity and row["model_id"] == model_id and row["score"] == 0.8
    assert row["report_upload_id"] == report and row["model_upload_id"] == scan and row["examination_id"] == exams[0]
    assert row["report_status"] == "NEGATED" and row["report_quote"] == stmt.source_span
    assert row["id"] is None and db_session.query(ConcordanceRecord).count() == 0

    saved = client.post(f"{base}/concordance", headers=headers)
    assert saved.status_code == 200 and saved.json()["items"][0]["id"] is not None
    graph = client.get(f"{base}/evidence-graph", headers=headers).json()
    assert any(edge["relation"] == "COMPARED_WITHIN_EXAMINATION" for edge in graph["edges"])
    assert graph["conflicts"][0]["kind"] == "REPORT_MODEL_DISCORDANCE"
    assert client.get(f"{base}/stats", headers=headers).json()["concordance_flags_count"] == 1

    provenance = dict(finding.evidence_provenance)
    finding.evidence_provenance = {**provenance, "companion_file_id": report, "companion_file_sha256": "0" * 64}
    db_session.commit()
    assert current()["items"] == []
    finding.evidence_provenance = provenance
    db_session.commit()

    for attribute, value in (("laterality", "right"), ("anatomical_site", "apex"), ("temporality", "HISTORICAL"),
                             ("certainty", "UNCERTAIN"), ("experiencer", "FAMILY"), ("anatomy_system", "kidneys")):
        previous = getattr(stmt, attribute)
        setattr(stmt, attribute, value)
        db_session.commit()
        assert current()["items"] == [], attribute
        setattr(stmt, attribute, previous)
        db_session.commit()
    review = HumanReview(finding_id=stmt.finding_id, reviewer_id=test_users["clinician_a"].id, review_status="REJECTED")
    db_session.add(review)
    db_session.commit()
    assert not current()["items"]
    db_session.add(HumanReview(finding_id=stmt.finding_id, reviewer_id=test_users["clinician_a"].id, review_status="CONFIRMED"))
    db_session.commit()
    assert current()["discordant_count"] == 1
    source.withdrawn_at = datetime(2026, 5, 1)
    db_session.commit()
    assert not current()["items"]
    assert client.get(f"{base}/stats", headers=headers).json()["concordance_flags_count"] == 0
    assert not client.get(f"{base}/evidence-graph", headers=headers).json()["report_model_comparisons"]
    assert db_session.query(ConcordanceRecord).count() == 1
    assert stmt.negation == "NEGATED" and finding.label == "Fixture score"


@pytest.mark.parametrize("model,output,expected", [
    ("gi_kvasir_v2_classifier", {"type": "classification", "top_class": "polyps", "top_probability": .87}, ["polyps"]),
    ("gi_kvasir_v2_classifier", {"type": "classification", "top_class": "normal-cecum", "top_probability": .97}, []),
    ("bone_fracture_detector", {"type": "detection", "class": "fracture", "boxes": [{"score": .64, "above_display_threshold": True}]}, ["fracture"]),
    ("bone_fracture_detector", {"type": "detection", "class": "fracture", "boxes": []}, []),
    (MODEL_ID, {"type": "chest_radiograph_findings", "findings": [None, {"finding": "Pneumothorax", "score": float("nan"), "above_operating_point": True, "weak": False}]}, []),
    ("unregistered", {"type": "classification", "top_class": "polyps", "top_probability": .99}, []),
])
def test_only_explicit_native_labels_are_comparable(model, output, expected):
    assert [row["label"] for row in native_claims(model, output)] == expected


@pytest.mark.parametrize("overrides", [
    {"top_class": "Normal esophagus"},
    {"top_class": "Colon polyps"},
    {"top_probability": True},
    {"top_probability": float("nan")},
    {"top_probability": 0.9},
    {"input_content_check": None},
    {"input_content_check": {"distribution": {"status": "REFUSED"}}},
    {"weak": True},
    {"classes": [{"class": "Normal esophagus", "probability": 1}]},
])
def test_gastrovision_abstains_for_unmapped_classes_and_inconsistent_records(overrides):
    assert native_claims(GASTROVISION_MODEL, {**gastrovision_output(), **overrides}) == []


def test_gastrovision_abstains_when_another_native_class_ties():
    output = gastrovision_output()
    next(item for item in output["classes"] if item["class"] == "Normal esophagus")["probability"] = 0.8
    assert native_claims(GASTROVISION_MODEL, output) == []
