"""Model/capability registry contract and activation-gate tests."""

from copy import deepcopy
import hashlib
import pytest

from app.services.model_registry import _load_registry, activation_gate, list_models
from tests.conftest import get_auth_headers


def _manifest_hash_fixture(tmp_path):
    paths = {}
    for name in ('weights', 'split', 'predictions', 'report', 'card'):
        path = tmp_path / name; path.write_bytes(b'generated software control'); paths[name] = str(path)
    return {'model_id': 'generated_manifest_hash_control', 'status': 'VALIDATED', 'validated': True,
        'artifact_bundle': {'dataset_version': 'generated-control', 'dataset_license': 'GENERATED_TEST_ONLY',
            'split_manifest_path': paths['split'], 'task_definition': 'generated control', 'label_definition': {'classes':['control']},
            'preprocessing_version': 'control-v1', 'checkpoint_path': paths['weights'],
            'checkpoint_sha256': hashlib.sha256(b'generated software control').hexdigest(),
            'calibration': {'method':'none'}, 'decision_thresholds': {'score':.5}, 'abstention_thresholds': {'state':'defined'},
            'held_out_predictions_path':paths['predictions'],'evaluation_report_path':paths['report'],'model_card_path':paths['card']}}


def test_declared_split_manifest_hash_is_checked_on_every_gate_access(tmp_path):
    import os
    from pathlib import Path
    model = _manifest_hash_fixture(tmp_path); bundle = model['artifact_bundle']
    manifest = Path(bundle['split_manifest_path']); stamp = manifest.stat()
    bundle['split_manifest_sha256'] = hashlib.sha256(manifest.read_bytes()).hexdigest().upper()
    gate = activation_gate(model)
    assert gate['eligible'] and gate['split_manifest_hash_matches'] is True
    manifest.write_bytes(b'X' * stamp.st_size); os.utime(manifest, ns=(stamp.st_atime_ns, stamp.st_mtime_ns))
    changed = activation_gate(model)
    assert not changed['eligible'] and changed['split_manifest_hash_matches'] is False
    assert 'SPLIT_MANIFEST_HASH_MISMATCH' in changed['blockers']


@pytest.mark.parametrize('value', ['bad','g'*64,'',42])
def test_invalid_declared_split_manifest_hash_cannot_activate(tmp_path, value):
    model = _manifest_hash_fixture(tmp_path); model['artifact_bundle']['split_manifest_sha256'] = value
    assert 'SPLIT_MANIFEST_HASH_INVALID' in activation_gate(model)['blockers']


def test_legacy_missing_manifest_hash_is_reported_as_undeclared(tmp_path):
    model = _manifest_hash_fixture(tmp_path)
    assert activation_gate(model)['split_manifest_hash_matches'] is None


def test_model_registry_requires_authentication(client):
    assert client.get("/api/v1/models").status_code == 401
    assert client.get("/api/v1/capabilities").status_code == 401


def test_registry_exposes_truthful_non_activatable_statuses(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    response = client.get("/api/v1/models", headers=headers)

    assert response.status_code == 200
    payload = response.json()
    assert payload["schema_version"] == "1.0.0"
    assert payload["model_count"] >= 10
    assert payload["activatable_count"] == 0

    models = {item["model_id"]: item for item in payload["models"]}
    assert models["clinical_rules_v1"]["status"] == "READY_UNVALIDATED"
    assert models["clinical_rules_v1"]["processor_only"] is True
    assert models["brain_imaging_adapter"]["status"] == "WEIGHTS_MISSING"
    # Trained on MURA v1.1 (ml_training/classify.py) after the owner confirmed the Stanford agreement: research only.
    assert models["mura_study_baseline"]["status"] == "READY_UNVALIDATED"
    assert models["mura_study_baseline"]["validated"] is False
    # Trained on PTB-XL 1.0.1 (ml_training/ecg.py): research evidence, never clinically activatable.
    assert models["ptbxl_ecg_baseline"]["status"] == "READY_UNVALIDATED"
    assert models["ptbxl_ecg_baseline"]["validated"] is False
    assert models["ptbxl_ecg_baseline"]["inference_input"] == "ecg_12lead"
    assert models["medcat_adapter"]["status"] == "WEIGHTS_MISSING"  # installed; only the 2-concept example pack exists
    assert models["medspacy_context_adapter"]["status"] == "READY_UNVALIDATED"
    assert models["monai_runtime"]["status"] == "READY_UNVALIDATED"
    assert models["monai_runtime"]["processor_only"] is True
    assert models["monai_runtime"]["validated"] is False
    assert models["monai_runtime"]["artifact_bundle"]["checkpoint_path"] is None
    assert "PROCESSOR_ONLY_NOT_ACTIVATABLE_AS_MODEL" in models["monai_runtime"]["activation"]["blockers"]
    assert all(not item["activation"]["eligible"] for item in models.values())


def test_model_detail_and_activation_explain_missing_bundle(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])

    detail = client.get("/api/v1/models/brain_imaging_adapter", headers=headers)
    assert detail.status_code == 200
    assert "checkpoint_path" in detail.json()["activation"]["missing_fields"]

    activation = client.get(
        "/api/v1/models/brain_imaging_adapter/activation", headers=headers
    )
    assert activation.status_code == 200
    assert activation.json()["activation"]["eligible"] is False
    assert "ARTIFACT_BUNDLE_INCOMPLETE" in activation.json()["activation"]["blockers"]

    assert client.get("/api/v1/models/not-registered", headers=headers).status_code == 404


def test_capability_registry_separates_processing_from_inference(client, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    response = client.get("/api/v1/capabilities", headers=headers)

    assert response.status_code == 200
    capabilities = {
        item["capability_id"]: item for item in response.json()["capabilities"]
    }
    assert capabilities["document_parsing"]["operational"] is True
    assert capabilities["clinical_text_rules"]["verification_status"] == "IMPLEMENTED_NOT_VALIDATED"
    assert capabilities["image_preprocessing"]["inference_operational"] is False
    assert capabilities["ecg_quality_preview"]["inference_operational"] is False
    fusion = capabilities["multimodal_fusion"]
    # Operational only with a runnable registered fusion model, and then its held-out comparison is stated.
    assert fusion["operational"] == bool(fusion.get("runnable_models"))
    if fusion["operational"]:
        assert fusion["verification_status"] == "INTERNAL_HELD_OUT_EVALUATION_ONLY"
        assert any("against the ECG network alone" in item for item in fusion["limitations"])
    else:
        assert fusion["verification_status"] == "PROPOSED_ONLY"
    assert capabilities["reviewer_mask_corrections"]["operational"] is True


@pytest.mark.parametrize("installed", [True, False])
def test_monai_capability_reports_current_dependency_without_model_validation(monkeypatch, installed):
    from app.services import model_registry

    # Exercise status reporting without loading or hashing trained models.
    monkeypatch.setattr(model_registry, "list_models", model_registry._load_registry)
    monkeypatch.setattr(model_registry, "_module_available", lambda module: installed if module == "monai" else False)
    monkeypatch.setattr(model_registry, "_research_image_models_capability", lambda: {"capability_id": "research_image_models", "operational": False})
    monkeypatch.setattr(model_registry, "_research_volume_models_capability", lambda: {"capability_id": "research_volume_models", "operational": False})
    monkeypatch.setattr(model_registry, "_multimodal_fusion_capability", lambda: {"capability_id": "multimodal_fusion", "operational": False})
    monkeypatch.setattr(model_registry, "_attention_localisation_capability", lambda: {"capability_id": "attention_localisation", "operational": False})
    monkeypatch.setattr(model_registry, "scispacy_enabled", lambda: False)
    capabilities = {item["capability_id"]: item for item in model_registry.get_capabilities()["capabilities"]}
    monai = capabilities["monai_framework"]
    assert monai["operational"] is installed
    assert monai["verification_status"] == ("INTEGRATED_NOT_CLINICALLY_VALIDATED" if installed else "DEPENDENCY_MISSING")
    assert "not a trained or clinically validated" in " ".join(monai["limitations"])


def test_research_image_capability_describes_limited_ood_gate(monkeypatch):
    from app.services import model_inference, model_registry

    monkeypatch.setattr(model_inference, "inference_models", lambda: [
        {"model_id": "image-allowed", "gate": {"allowed": True}, "inference_input": "image_2d"},
        {"model_id": "image-blocked", "gate": {"allowed": False}, "inference_input": "image_2d"},
        {"model_id": "ecg-allowed", "gate": {"allowed": True}, "inference_input": "ecg_12lead"},
    ])
    capability = model_registry._research_image_models_capability()
    assert capability["runnable_models"] == ["image-allowed"]
    limits = " ".join(capability["limitations"])
    assert "checkpoint-bound feature-space out-of-distribution gate" in limits
    assert "can accept unsuitable images and reject suitable ones" in limits
    assert "no external or clinical validation" in limits
    assert "no out-of-distribution detection" not in limits


def test_complete_bundle_requires_matching_checkpoint_hash(tmp_path):
    artifact_paths = {}
    for name in ("split.json", "checkpoint.pt", "predictions.json", "evaluation.json", "model-card.md"):
        path = tmp_path / name
        path.write_text(name, encoding="utf-8")
        artifact_paths[name] = str(path)

    base = deepcopy(list_models()["models"][0])
    base.update({"status": "VALIDATED", "validated": True, "processor_only": False})
    base["artifact_bundle"] = {
        "dataset_version": "test-v1",
        "dataset_license": "TEST-ONLY",
        "split_manifest_path": artifact_paths["split.json"],
        "task_definition": "Synthetic gate unit test only.",
        "label_definition": {"negative": 0, "positive": 1},
        "preprocessing_version": "test-v1",
        "checkpoint_path": artifact_paths["checkpoint.pt"],
        "checkpoint_sha256": hashlib.sha256(b"checkpoint.pt").hexdigest(),
        "calibration": {"method": "temperature", "parameters": {"temperature": 1.0}},
        "decision_thresholds": {"positive": 0.5},
        "abstention_thresholds": {"minimum_confidence": 0.7},
        "held_out_predictions_path": artifact_paths["predictions.json"],
        "evaluation_report_path": artifact_paths["evaluation.json"],
        "model_card_path": artifact_paths["model-card.md"],
    }

    passed = activation_gate(base)
    assert passed["eligible"] is True
    assert passed["checkpoint_hash_matches"] is True

    base["artifact_bundle"]["checkpoint_sha256"] = "0" * 64
    failed = activation_gate(base)
    assert failed["eligible"] is False
    assert "CHECKPOINT_HASH_MISMATCH" in failed["blockers"]


@pytest.mark.parametrize("model_id,mask_name", [
    ("angiography_syntax_segmenter", "mask.png"),
    ("gi_kvasir_seg_polyp_segmenter", "mask.png"),
    ("acdc_cardiac_mri_3d_unet", "mask.nii.gz"),
])
def test_segmentation_prediction_directories_are_present_but_not_validated(tmp_path, model_id, mask_name):
    model = deepcopy(next(item for item in _load_registry()["models"] if item["model_id"] == model_id))
    model["artifact_bundle"]["held_out_predictions_path"] = str(tmp_path)

    # An empty directory or an unrelated metadata file is not prediction evidence.
    assert "held_out_predictions_path" in activation_gate(model)["missing_artifacts"]
    (tmp_path / "notes.txt").write_text("not a prediction", encoding="utf-8")
    mask = tmp_path / mask_name
    mask.touch()
    assert "held_out_predictions_path" in activation_gate(model)["missing_artifacts"]

    # This is a presence check, not a claim that synthetic bytes form a valid mask.
    mask.write_bytes(b"synthetic nonempty prediction fixture")
    gate = activation_gate(model)
    assert "held_out_predictions_path" not in gate["missing_artifacts"]
    assert gate["eligible"] is False
    assert "STATUS_NOT_VALIDATED" in gate["blockers"]
    assert "VALIDATION_FLAG_FALSE" in gate["blockers"]

    model["artifact_bundle"]["checkpoint_path"] = str(tmp_path)
    model["artifact_bundle"]["evaluation_report_path"] = str(tmp_path)
    strict_gate = activation_gate(model)
    assert "checkpoint_path" in strict_gate["missing_artifacts"]
    assert "evaluation_report_path" in strict_gate["missing_artifacts"]


def test_classification_predictions_cannot_use_mask_directory(tmp_path):
    model = deepcopy(next(item for item in _load_registry()["models"] if item["model_id"] == "gi_kvasir_v2_classifier"))
    (tmp_path / "mask.png").write_bytes(b"synthetic fixture")
    model["artifact_bundle"]["held_out_predictions_path"] = str(tmp_path)
    assert "held_out_predictions_path" in activation_gate(model)["missing_artifacts"]
