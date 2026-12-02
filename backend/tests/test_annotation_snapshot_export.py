import hashlib
import json
import pytest
from app.models.entities import CorrectionDecision, EvidenceStatus, Finding, HumanReview, InferenceRun, ModalityType
from tests.conftest import get_auth_headers


@pytest.mark.private_workspace
def test_annotation_snapshot_is_stable_private_and_only_flags_independently_approved_corrections(client, db_session, test_users):
    owner, reviewer = test_users["clinician_a"], test_users["clinician_b"]
    headers = get_auth_headers(owner)
    case = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-ANNOTATION-SNAPSHOT"}).json()["id"]
    upload = client.post(f"/api/v1/cases/{case}/uploads", headers=headers, data={"deidentified": "true"}, files={"file": ("synthetic.txt", b"SYNTHETIC SOFTWARE FIXTURE\nGlucose 90 mg/dL.", "text/plain")}).json()
    run = InferenceRun(case_id=case, file_id=upload["id"], modality=ModalityType.REPORT, model_name="fixture", model_version="synthetic", preprocessing_version="fixture", status=EvidenceStatus.COMPLETED)
    db_session.add(run); db_session.flush()
    finding = Finding(case_id=case, inference_run_id=run.id, modality=ModalityType.REPORT, category="Synthetic", label="Fixture", mapping_status="NONE", is_demo=True, evidence_provenance={"original": True})
    db_session.add(finding); db_session.flush()
    review = HumanReview(finding_id=finding.id, reviewer_id=owner.id, review_status="MODIFIED", correction_payload={"schema_version": "1.0", "entity_corrections": [], "measurement_corrections": []}, original_output_preserved=True)
    db_session.add(review); db_session.flush()
    db_session.add(CorrectionDecision(review_id=review.id, decided_by_id=reviewer.id, decision="APPROVED", rationale="Synthetic software fixture")); db_session.commit()
    endpoint = f"/api/v1/reviews/cases/{case}/annotation-snapshot"
    assert client.get(endpoint, headers=get_auth_headers(reviewer)).status_code in {403, 404}
    a = client.get(endpoint, headers=headers); b = client.get(endpoint, headers=headers)
    assert a.status_code == 200, a.text
    assert a.json() == b.json()
    result = a.json(); content = result["snapshot"]
    assert hashlib.sha256(json.dumps(content, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()).hexdigest() == result["snapshot_sha256"]
    assert content["corrections"][0]["adjudicated_correction"] is True
    assert content["training_eligible"] is False
    assert finding.evidence_provenance == {"original": True}
