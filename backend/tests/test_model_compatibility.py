import pytest
from app.services import model_compatibility as compat, model_inference
from app.routers import research_models as router
from tests.conftest import get_auth_headers
from tests.private_artifacts import require_model_artifacts


def test_specialist_resolution_preserves_actual_checkpoint_and_input_scope():
    # Each upload-handled provider resolved below must pass the research gate, which needs its private checkpoint.
    require_model_artifacts("brain_ct_rsna_ich_classifier", "brain_mri_glioma_segresnet",
                            "gi_kvasir_seg_polyp_segmenter", "angiography_stenosis_detector")
    result = compat.resolve("brain_imaging_adapter", "HEAD_CT", "classification")
    assert result["provider_id"] == "brain_ct_rsna_ich_classifier"
    assert "non-contrast" in result["input_contract"]
    assert "FLAIR, T1, post-contrast T1 and T2" in compat.resolve("brain_imaging_adapter", "BRAIN_MRI_MULTISEQUENCE", "segmentation")["input_contract"]
    assert result["requested_adapter_id"] == "brain_imaging_adapter" and not result["original_architecture_available"]
    assert compat.resolve("lung_imaging_adapter", "CHEST_XRAY", "classification")["handler"] == "chest"
    assert compat.resolve("gi_endoscopy_adapter", "ENDOSCOPY", "segmentation")["provider_id"] == "gi_kvasir_seg_polyp_segmenter"
    assert compat.resolve("deepsa_angiography_adapter", "ANGIOGRAPHY", "detection")["provider_id"] == "angiography_stenosis_detector"


@pytest.mark.parametrize("source,task,provider", [("ENDOSCOPY", "classification", None), ("CT", "segmentation", None), ("ENDOSCOPY", "segmentation", "kidney_stone_detector")])
def test_ambiguous_or_wrong_task_never_guesses_provider(source, task, provider):
    with pytest.raises(model_inference.InferenceNotPermitted): compat.resolve("gi_endoscopy_adapter", source, task, provider)


def test_research_gate_rechecked_at_dispatch(monkeypatch):
    def blocked(identity): raise model_inference.InferenceNotPermitted("CHECKPOINT_HASH_MISMATCH")
    monkeypatch.setattr(model_inference, "get_model", blocked)
    with pytest.raises(model_inference.InferenceNotPermitted, match="HASH_MISMATCH"):
        compat.resolve("brain_imaging_adapter", "HEAD_CT", "classification")


def test_authenticated_dispatch_uses_existing_handler_and_requires_attestation(client, db_session, test_users, monkeypatch):
    require_model_artifacts("brain_ct_rsna_ich_classifier")
    headers = get_auth_headers(test_users["clinician_a"])
    assert client.get("/api/v1/research-models/brain_imaging_adapter/compatibility-contract").status_code == 401
    spec = client.get("/api/v1/research-models/brain_imaging_adapter/compatibility-contract", headers=headers).json()
    assert len(spec["routes"]) == 3
    case = client.post("/api/v1/cases", headers=headers, json={"pseudonymous_id": "SYNTHETIC-DISPATCH"}).json()
    upload = client.post(f"/api/v1/cases/{case['id']}/uploads", headers=headers,
        files={"file": ("synthetic.txt", b"Original synthetic routing control", "text/plain")}, data={"deidentified": "true"}).json()
    calls = []
    def existing_handler(file_id, request, *args):
        calls.append(request)
        return {"model_name": request.model_id, "status": "SOFTWARE_DISPATCH_CONTROL_ONLY"}
    monkeypatch.setattr(router, "run_research_inference", existing_handler)
    url = f"/api/v1/uploads/{upload['id']}/compatibility-inference"
    body = {"model_id": "brain_imaging_adapter", "task": "classification", "declared_input_type": "HEAD_CT"}
    assert client.post(url, headers=headers, json=body).status_code == 400
    response = client.post(url, headers=headers, json={**body, "attest_source_input": True})
    assert response.status_code == 200, response.text
    assert calls[0].model_id == "brain_ct_rsna_ich_classifier"
    assert response.json()["compatibility_dispatch"]["requested_adapter_id"] == "brain_imaging_adapter"
    from app.models.entities import UploadedFile
    from datetime import datetime, timezone
    db_session.get(UploadedFile, upload["id"]).withdrawn_at = datetime.now(timezone.utc)
    db_session.commit()
    assert client.post(url, headers=headers, json={**body, "attest_source_input": True}).status_code == 409
    assert len(calls) == 1
