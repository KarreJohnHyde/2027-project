"""The third-party chest-radiograph research model: report comparison, summaries, the anatomy
input check and the endpoint's refusals. Images are synthetic; no radiograph is stored here."""

from io import BytesIO

import numpy as np
import pytest
from PIL import Image

from app.services import cxr_research
from app.services.report_alignment import align, native_claims
from tests.conftest import get_auth_headers


def _finding(name, score):
    return {"finding": name, "score": score, "above_operating_point": score > 0.5, "weak": abs(score - 0.5) < 0.1}


def _statement(statement_id, entity, negation="AFFIRMED", experiencer="PATIENT", system="lungs", certainty="CERTAIN"):
    return {"id": f"statement:{statement_id}", "kind": "statement", "label": entity,
            "assertion": negation, "source_file_id": 2, "examination_id": 1, "source_span": f"Fixture {entity}.",
            "details": {"active_evidence": True, "source_modality": "REPORT", "source_file_sha256": "report",
                        "category": "FINDING", "experiencer": experiencer, "anatomy_system": system,
                        "certainty": certainty, "temporality": "CURRENT"}}



def test_scores_are_compared_with_what_the_reports_state():
    findings = [_finding("Fibrosis", 0.82), _finding("Effusion", 0.71), _finding("Cardiomegaly", 0.52), _finding("Pneumothorax", 0.2),
                _finding("Lung Lesion", 0.2), _finding("Hernia", 0.8)]
    statements = [_statement(1, "Honeycombing"), _statement(2, "Pleural effusion", "NEGATED"), _statement(3, "Cardiomegaly", system="heart"),
                  _statement(4, "Pneumothorax", "NEGATED"), _statement(5, "Pleural effusion", experiencer="FAMILY"),
                  _statement(6, "Lesion", system=None),  # a thyroid lesion is not a lung lesion
                  _statement(7, "Hiatal hernia", system="intestines", certainty="HYPOTHETICAL")]  # "to rule out" states nothing
    node = {"id": "finding:1", "kind": "finding", "finding_id": 1, "source_file_id": 1, "examination_id": 1,
            "details": {"active_evidence": True, "category": "research", "run_id": 1, "source_file_sha256": "image",
                        "model_provenance": {"model_id": cxr_research.MODEL_ID},
                        "comparable_model_outputs": native_claims(cxr_research.MODEL_ID, {"type": "chest_radiograph_findings", "findings": findings})}}
    nodes = {item["id"]: item for item in [node, *statements]}
    items, truncated = align(nodes, 12)
    rows = {row["model_label"]: row for row in items}
    assert not truncated
    assert set(rows) == {"Fibrosis", "Effusion", "Pneumothorax"}
    assert rows["Fibrosis"]["review_flag"] == "CONCORDANT" and rows["Fibrosis"]["report_entity"] == "Honeycombing"
    assert rows["Effusion"]["review_flag"] == "REVIEW_DISCORDANCE" and rows["Effusion"]["report_statement_id"] == 2
    assert rows["Pneumothorax"]["review_flag"] == "CONCORDANT"


def test_the_summary_never_calls_a_weak_score_a_finding():
    weak = [_finding("Mass", 0.55), _finding("Fibrosis", 0.51), _finding("Edema", 0.1)]
    assert cxr_research.summarise(weak).startswith("No finding clearly above its operating point; highest Mass 0.55")
    assert cxr_research.summarise([_finding("Effusion", 0.74), *weak]) == "Above the operating point: Effusion 0.74"


def test_zones_split_each_lung_into_thirds_of_its_height():
    lung = np.zeros((12, 6), dtype=bool)
    lung[3:9, 1:4] = True
    zones = cxr_research._zone_masks(lung)
    assert [int(zones[zone].sum()) for zone in cxr_research.ZONES] == [6, 6, 6]
    assert not zones["upper"][5:].any() and not zones["lower"][:7].any()


def _upload(client, headers, case_id, name, image):
    buffer = BytesIO()
    image.save(buffer, format="PNG")
    return client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": (name, buffer.getvalue(), "image/png")},
                       data={"deidentified": "true"}, headers=headers).json()


def test_attention_marks_are_in_source_pixels_and_follow_the_fixed_rule():
    pytest.importorskip("scipy")
    full = np.zeros((512, 512), dtype=np.float32)
    full[100:140, 200:260] = 0.9
    full[120, 230] = 2.0  # the peak; the 0.9 block is below half of it
    full[400:420, 400:420] = 0.9
    marks = cxr_research.attention_marks(full, (100, 0, 1024))  # a 1224 x 1024 image read as its centre 1024 square
    scale = 1024 / 512
    assert marks["peak_xy"] == [round(100 + 230.5 * scale, 1), round(120.5 * scale, 1)]
    assert marks["region_box_xyxy"] == [100 + 230 * scale, 120 * scale, 100 + 231 * scale, 121 * scale], "only the peak reaches half of 2.0"
    full[120, 230] = 0.9  # now the whole block is at the maximum; the separate area is not connected to it
    marks = cxr_research.attention_marks(full, (100, 0, 1024))
    assert marks["region_box_xyxy"] == [100 + 200 * scale, 100 * scale, 100 + 260 * scale, 140 * scale]
    assert cxr_research.attention_marks(np.zeros((512, 512), np.float32), (0, 0, 512))["peak_xy"] is None


def test_the_endpoint_needs_an_attested_image_upload(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", json={"pseudonymous_id": "CASE-CXR-INPUT"}, headers=headers).json()["id"]
    report = client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": ("note.txt", b"SOFTWARE TEST FIXTURE", "text/plain")},
                         data={"deidentified": "true"}, headers=headers).json()
    assert client.post(f"/api/v1/uploads/{report['id']}/chest-radiograph-analysis", json={"attest_frontal_chest_radiograph": True},
                       headers=headers).status_code == 400
    image = _upload(client, headers, case_id, "frame.png", Image.new("L", (64, 64), 128))
    assert client.post(f"/api/v1/uploads/{image['id']}/chest-radiograph-analysis", json={}, headers=headers).status_code == 422
    card = client.get("/api/v1/chest-radiograph-model", headers=headers).json()
    assert card["model_id"] == cxr_research.MODEL_ID and card["output_status"] == cxr_research.OUTPUT_STATUS


@pytest.mark.skipif(not cxr_research.availability()["available"], reason="TorchXRayVision weights are not fetched here")
def test_an_image_without_chest_anatomy_is_refused_before_any_score(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", json={"pseudonymous_id": "CASE-CXR-REFUSED"}, headers=headers).json()["id"]
    gradient = Image.fromarray(np.tile(np.linspace(0, 255, 512, dtype=np.uint8), (512, 1)))
    image = _upload(client, headers, case_id, "gradient.png", gradient)
    response = client.post(f"/api/v1/uploads/{image['id']}/chest-radiograph-analysis", json={"attest_frontal_chest_radiograph": True}, headers=headers)
    assert response.status_code == 400 and "No frontal chest anatomy was recognised" in response.json()["detail"]
    findings = client.get(f"/api/v1/cases/{case_id}/findings", headers=headers).json()
    assert not any((item.get("evidence_provenance") or {}).get("model_id") == cxr_research.MODEL_ID for item in findings)


def test_a_stored_run_says_what_its_scores_mean_and_audits_the_calibration_state(client, db_session, test_users, monkeypatch):
    from app.models.entities import AuditEvent, UploadedFile

    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post("/api/v1/cases", json={"pseudonymous_id": "CASE-CXR-CONTRACT"}, headers=headers).json()["id"]
    image = _upload(client, headers, case_id, "frame.png", Image.new("L", (64, 64), 128))
    monkeypatch.setattr("app.services.model_usage_policy.registered_model_usage_gate", lambda model_id: {"allowed": True, "blockers": []})
    monkeypatch.setattr(cxr_research, "analyse", lambda picture: {
        "type": "chest_radiograph_findings", "operating_point": 0.5, "findings": [_finding("Effusion", 0.74)],
        "input_checks": {}, "summary": "Above the operating point: Effusion 0.74"})
    run = cxr_research.execute(db_session, db_session.get(UploadedFile, image["id"]), None)
    contract = run.findings[0].evidence_provenance["output"]["confidence_contract"]
    assert contract["score_kind"] == "RAW_SCORE" and contract["score_fields"] == ["findings[].score"]
    details = db_session.query(AuditEvent).filter_by(action="RESEARCH_INFERENCE_COMPLETED", resource_id=str(run.id)).one().details
    assert details["confidence"] == {"score_kind": "RAW_SCORE", "calibration_status": "UNAVAILABLE", "calibration_artifact_sha256": None,
                                     "selective_decision": "NOT_APPLIED"}
