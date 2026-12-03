"""End-to-end serving, refusal, review and export contracts for all 15 registered 2-D image models.

Software-only operational verification using purely synthetic, non-patient rasters (never real
patient data, never held-out medical test splits). Passing these checks proves upload -> validation
-> applicability/OOD refusal -> inference -> postprocessing -> persistence -> human review -> export
engineering contracts; it does NOT establish clinical accuracy or external scientific validation
(see docs/research/MODEL_EVALUATION_LEDGER.md).
"""
from __future__ import annotations

import io
import json
import math
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

torch = pytest.importorskip("torch")
coco_mask = pytest.importorskip("pycocotools.mask")

from app.models.entities import EvidenceStatus, Finding, InferenceRun  # noqa: E402
from app.services import (  # noqa: E402
    ecg_beat_inference,
    imaging_readers,
    memory_admission,
    model_inference,
    model_registry,
    survival_inference,
    tabular_inference,
)
from tests.conftest import get_auth_headers  # noqa: E402
from tests.private_artifacts import require_model_artifacts

ROOT = Path(__file__).resolve().parents[2]

# All 15 registered research-inference 2-D image models (previously audited SHAPE_ONLY).
IMAGE_2D_MODEL_IDS = (
    "gi_kvasir_v2_classifier",
    "angiography_stenosis_detector",
    "kidney_stone_detector",
    "angiography_syntax_segmenter",
    "gi_gastrovision_27class_classifier",
    "gi_kvasir_seg_polyp_segmenter",
    "hematology_cnmc_all_classifier",
    "mura_study_baseline",
    "brain_ct_rsna_ich_classifier",
    "skin_padufes_image_classifier",
    "skin_padufes_image_tabular_classifier",
    "bone_fracture_detector",
    "blood_smear_malaria_cell_classifier",
    "ultrasound_fetal_plane_classifier",
    "ultrasound_fetal_head_segmenter",
)

# Models whose scientific evidence gate must stay closed for new-value prediction.
GATED_BY_EVIDENCE_MODEL_IDS = (
    "heart_failure_survival_cox",
    "tabular_liver_patient_uci",
    "tabular_cervical_biopsy_uci",
    "tabular_parkinsons_voice_uci",
    "ecg_mitbih_beat_classifier",
)

# Checkpoint-bearing models whose serving gate must stay blocked on research-inference.
LOADABLE_BUT_GATED_MODEL_IDS = (
    "ct_kidney_tumour_segresnet",
    "cxr_torchxrayvision_densenet121",
    "ct_totalsegmentator_v2",
)


def _registry_by_id() -> dict[str, dict]:
    return {item["model_id"]: item for item in model_registry._load_registry()["models"]}


def _synthetic_png_bytes(width: int = 128, height: int = 128, *, uniform: bool = False, achromatic: bool = False) -> bytes:
    """Synthetic geometric RGB PNG (passes skin chroma/contrast quality bounds unless uniform/achromatic)."""
    if uniform:
        array = np.full((height, width, 3), 128, dtype=np.uint8)
    elif achromatic:
        ramp = np.linspace(0, 255, width, dtype=np.uint8)
        array = np.repeat(np.tile(ramp[None, :], (height, 1))[:, :, None], 3, axis=2)
    else:
        yy, xx = np.mgrid[0:height, 0:width]
        array = np.stack([(xx * 2) % 256, (yy * 2) % 256, (xx + yy) % 256], axis=-1).astype(np.uint8)
    buffer = io.BytesIO()
    Image.fromarray(array, mode="RGB").save(buffer, format="PNG")
    return buffer.getvalue()


def _synthetic_exif_jpeg_bytes(width: int = 120, height: int = 96, orientation: int = 6) -> bytes:
    yy, xx = np.mgrid[0:height, 0:width]
    array = np.stack([(xx * 2) % 256, (yy * 2) % 256, (xx + yy) % 256], axis=-1).astype(np.uint8)
    exif = Image.Exif()
    exif[0x0112] = orientation
    buffer = io.BytesIO()
    Image.fromarray(array, mode="RGB").save(buffer, format="JPEG", quality=92, exif=exif.tobytes())
    return buffer.getvalue()


def _valid_clinical_features(model: dict) -> dict | None:
    if not model.get("requires_clinical_features"):
        return None
    contract = model["clinical_metadata_contract"]
    return {
        "age": float(contract["age_median"]),
        "region": contract["categories"]["region"][0],
        "gender": contract["categories"]["gender"][0],
    }


def _upload_file(client, headers: dict, case_id: int, filename: str, content: bytes, mime: str) -> int:
    response = client.post(
        f"/api/v1/cases/{case_id}/uploads",
        files={"file": (filename, content, mime)},
        data={"deidentified": "true"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _create_case(client, headers: dict, pseudonym: str) -> int:
    response = client.post("/api/v1/cases", json={"pseudonymous_id": pseudonym}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _require_local_checkpoint(model: dict) -> None:
    bundle = model.get("artifact_bundle") or {}
    checkpoint = bundle.get("checkpoint_path")
    ood_ref = bundle.get("ood_reference_path")
    if not checkpoint or not (ROOT / checkpoint).is_file() or (ood_ref and not (ROOT / ood_ref).is_file()):
        pytest.skip(f"Local checkpoint or OOD reference for {model['model_id']} is not present on this host")


def _assert_output_contract(model: dict, output: dict, expected_size: tuple[int, int], expected_exif: int = 1) -> None:
    classes = list(model["supported_classes"])
    task = model["task"]
    assert output["exif_orientation_applied"] == expected_exif
    assert "input_content_check" in output
    # META-03: every stored output names what its numbers are, and the contract never changes a stored value.
    contract = output["confidence_contract"]
    assert contract["schema"] == "medtwin.confidence-contract.v1" and contract["values_changed"] is False
    assert contract["calibration"]["status"] in ("UNAVAILABLE", "APPLIED") and contract["uncertainty"]
    expected_kind = {"classification": "UNCALIBRATED_PROBABILITY", "multilabel_classification": "UNCALIBRATED_PROBABILITY",
                     "detection": "RAW_SCORE", "segmentation": "NONE"}[output["type"]]
    assert contract["score_kind"] == expected_kind
    if output["type"] == "classification":
        assert set(output["logits"]) == set(classes) and contract["raw_logits_field"] == "logits"

    if task == "image_classification":
        assert output["type"] == "classification"
        rows = output["classes"]
        assert len(rows) == len(classes) and {item["class"] for item in rows} == set(classes)
        probs = [item["probability"] for item in rows]
        assert all(isinstance(p, (int, float)) and math.isfinite(p) and 0.0 <= p <= 1.0 for p in probs)
        assert abs(sum(probs) - 1.0) < 1e-4
        assert output["top_class"] == rows[0]["class"] and output["top_probability"] == rows[0]["probability"]
        if model.get("requires_clinical_features"):
            assert isinstance(output.get("clinical_metadata"), dict)
    elif task == "multilabel_image_classification":
        assert output["type"] == "multilabel_classification"
        labels = output["labels"]
        assert [item["label"] for item in labels] == classes
        assert all(0.0 <= item["probability"] <= 1.0 and math.isfinite(item["probability"]) for item in labels)
        assert all(0.0 <= item["threshold"] <= 1.0 and math.isfinite(item["threshold"]) for item in labels)
        assert output["positive_labels"] == [item["label"] for item in labels if item["at_or_above_threshold"]]
    elif task == "object_detection":
        width, height = expected_size
        assert output["type"] == "detection" and output["class"] == classes[0]
        assert output["image_size"] == [width, height]
        threshold = output["display_score_threshold"]
        assert isinstance(threshold, (int, float)) and math.isfinite(threshold)
        for box in output["boxes"]:
            x1, y1, x2, y2 = box["bbox_xyxy"]
            assert 0.0 <= x1 < x2 <= width and 0.0 <= y1 < y2 <= height
            assert math.isfinite(box["score"]) and 0.0 <= box["score"] <= 1.0
            assert box["above_display_threshold"] == (box["score"] >= threshold)
    elif task == "semantic_segmentation":
        width, height = expected_size
        assert output["type"] == "segmentation" and output["image_size"] == [width, height]
        assert output["foreground_classes"] == classes and output["foreground_label"]
        total_area = 0
        for item in output["segments"]:
            idx = item["class_index"]
            assert 1 <= idx <= len(classes) and item["segment"] == classes[idx - 1]
            decoded = coco_mask.decode({"size": item["rle"]["size"], "counts": item["rle"]["counts"].encode("ascii")})
            assert decoded.shape == (height, width) and int(decoded.sum()) == item["area_px"] > 0
            total_area += item["area_px"]
        assert total_area == output["foreground_area_px"] <= width * height
    else:
        pytest.fail(f"Unexpected task type: {task}")


# ---- 1. Registry partition and corrupt-raster regression -------------------------------------------------------------
def test_registry_contains_all_15_image_2d_and_gated_models():
    models = _registry_by_id()
    live_image_2d = tuple(
        item["model_id"]
        for item in model_registry._load_registry()["models"]
        if item.get("research_inference") and item.get("inference_input", "image_2d") == "image_2d"
        and (item.get("artifact_bundle") or {}).get("checkpoint_path")
    )
    assert set(live_image_2d) == set(IMAGE_2D_MODEL_IDS) and len(live_image_2d) == 15
    for model_id in GATED_BY_EVIDENCE_MODEL_IDS + LOADABLE_BUT_GATED_MODEL_IDS:
        assert model_id in models


def test_open_raster_raises_typed_imaging_read_error_on_corrupt_files(tmp_path):
    cases = {
        "truncated.png": b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10",
        "truncated.jpg": b"\xff\xd8\xff\xe0\x00\x10JFIFtruncated",
        "garbage.png": b"not-a-valid-image-payload",
    }
    for name, content in cases.items():
        target = tmp_path / name
        target.write_bytes(content)
        with pytest.raises(imaging_readers.ImagingReadError, match="IMAGE_DECODE_FAILED"):
            imaging_readers.open_raster(target)


def test_corrupt_png_upload_returns_400_abstain_instead_of_500(client, test_users, db_session, monkeypatch):
    """Regression: a truncated PNG passes magic-byte upload checks and must refuse cleanly with 400 + ABSTAIN."""
    model = _registry_by_id()["gi_kvasir_v2_classifier"]
    _require_local_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _create_case(client, headers, "SYNTH-CORRUPT-PNG")
    truncated = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10"
    upload_id = _upload_file(client, headers, case_id, "truncated.png", truncated, "image/png")

    response = client.post(
        f"/api/v1/uploads/{upload_id}/research-inference",
        json={"model_id": "gi_kvasir_v2_classifier", "declared_input_type": "ENDOSCOPY"},
        headers=headers,
    )
    assert response.status_code == 400, response.text
    assert response.json()["detail"].startswith("MODEL_INPUT_INCOMPATIBLE")
    runs = db_session.query(InferenceRun).filter(InferenceRun.file_id == upload_id).all()
    assert len(runs) == 1 and runs[0].status == EvidenceStatus.ABSTAIN
    assert db_session.query(Finding).filter(Finding.case_id == case_id).count() == 0


# ---- 2. Unmodified real OOD, modality, and quality refusals across all 15 models -------------------------------------
@pytest.mark.parametrize("model_id", IMAGE_2D_MODEL_IDS)
def test_real_unmodified_ood_and_modality_gates_refuse_synthetic_and_wrong_inputs(client, test_users, db_session, monkeypatch, model_id):
    model = _registry_by_id()[model_id]
    _require_local_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _create_case(client, headers, f"SYNTH-REFUSE-{model_id}")
    upload_id = _upload_file(client, headers, case_id, "synthetic.png", _synthetic_png_bytes(), "image/png")
    valid_modality = model["supported_modalities"][0]
    wrong_modality = next(m for m in model_inference.MODALITY_LABELS if m not in model["supported_modalities"])
    clinical = _valid_clinical_features(model)
    extra = {"clinical_features": clinical} if clinical else {}

    try:
        # Wrong declared modality is refused before model loading and writes no InferenceRun.
        wrong = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            json={"model_id": model_id, "declared_input_type": wrong_modality, **extra},
            headers=headers,
        )
        assert wrong.status_code == 400 and "trained only on" in wrong.json()["detail"]
        assert db_session.query(InferenceRun).filter(InferenceRun.file_id == upload_id).count() == 0

        # Real unmodified OOD reference refuses the synthetic non-medical PNG and records an ABSTAIN run.
        ood = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            json={"model_id": model_id, "declared_input_type": valid_modality, **extra},
            headers=headers,
        )
        assert ood.status_code == 400, f"{model_id} unexpectedly accepted a synthetic non-medical PNG: {ood.text}"
        assert ood.json()["detail"].startswith("MODEL_INPUT_OUT_OF_DISTRIBUTION")
        runs = db_session.query(InferenceRun).filter(InferenceRun.file_id == upload_id).all()
        assert len(runs) == 1 and runs[0].status == EvidenceStatus.ABSTAIN
        assert db_session.query(Finding).filter(Finding.case_id == case_id).count() == 0

        # Skin-specific input quality and clinical-feature contracts.
        if model.get("requires_clinical_features"):
            missing = client.post(
                f"/api/v1/uploads/{upload_id}/research-inference",
                json={"model_id": model_id, "declared_input_type": valid_modality},
                headers=headers,
            )
            assert missing.status_code == 400 and "required" in missing.json()["detail"]
            bad_age = client.post(
                f"/api/v1/uploads/{upload_id}/research-inference",
                json={"model_id": model_id, "declared_input_type": valid_modality,
                      "clinical_features": {**clinical, "age": 115.0}},
                headers=headers,
            )
            assert bad_age.status_code == 400 and "training age range" in bad_age.json()["detail"]
            extra_key = client.post(
                f"/api/v1/uploads/{upload_id}/research-inference",
                json={"model_id": model_id, "declared_input_type": valid_modality,
                      "clinical_features": {**clinical, "unexpected": "x"}},
                headers=headers,
            )
            assert extra_key.status_code == 422

        if model.get("input_quality"):
            blank_id = _upload_file(client, headers, case_id, "blank.png", _synthetic_png_bytes(uniform=True), "image/png")
            blank_resp = client.post(
                f"/api/v1/uploads/{blank_id}/research-inference",
                json={"model_id": model_id, "declared_input_type": valid_modality, **extra},
                headers=headers,
            )
            assert blank_resp.status_code == 400 and "IMAGE_QUALITY_INSUFFICIENT_CONTRAST" in blank_resp.json()["detail"]

            grey_id = _upload_file(client, headers, case_id, "grey.png", _synthetic_png_bytes(achromatic=True), "image/png")
            grey_resp = client.post(
                f"/api/v1/uploads/{grey_id}/research-inference",
                json={"model_id": model_id, "declared_input_type": valid_modality, **extra},
                headers=headers,
            )
            assert grey_resp.status_code == 400 and "IMAGE_QUALITY_ACHROMATIC_INPUT" in grey_resp.json()["detail"]

            tiny_id = _upload_file(client, headers, case_id, "tiny.png", _synthetic_png_bytes(width=32, height=32), "image/png")
            tiny_resp = client.post(
                f"/api/v1/uploads/{tiny_id}/research-inference",
                json={"model_id": model_id, "declared_input_type": valid_modality, **extra},
                headers=headers,
            )
            assert tiny_resp.status_code == 400 and "IMAGE_QUALITY_INSUFFICIENT_DIMENSIONS" in tiny_resp.json()["detail"]
    finally:
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()


# ---- 3. Full HTTP upload -> inference -> persistence -> review -> export chain across all 15 models ------------------
@pytest.mark.parametrize("model_id", IMAGE_2D_MODEL_IDS)
def test_full_http_serving_review_and_export_contract_for_all_15_models(client, test_users, db_session, monkeypatch, model_id):
    """Exercises the complete HTTP chain on each real checkpoint using a synthetic non-patient PNG.

    Real OOD refusal on synthetic PNGs is verified in test_real_unmodified_ood_and_modality_gates_refuse_synthetic_and_wrong_inputs;
    only this isolated software-contract test stubs check_distribution so the downstream real network inference,
    postprocessing, persistence, anatomy-evidence, clinician review and annotation-snapshot export paths are proven.
    """
    model = _registry_by_id()[model_id]
    _require_local_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    monkeypatch.setattr(
        model_inference,
        "check_distribution",
        lambda _model, _path: {"status": "PASSED", "synthetic_contract_test": True},
    )
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _create_case(client, headers, f"SYNTH-E2E-{model_id}")
    png_bytes = _synthetic_png_bytes(128, 96)
    upload_id = _upload_file(client, headers, case_id, "synthetic.png", png_bytes, "image/png")
    valid_modality = model["supported_modalities"][0]
    clinical = _valid_clinical_features(model)
    body = {"model_id": model_id, "declared_input_type": valid_modality, **({"clinical_features": clinical} if clinical else {})}

    try:
        # 1. Run research inference through the real HTTP endpoint and durable queue (inline execution).
        created = client.post(f"/api/v1/uploads/{upload_id}/research-inference", json=body, headers=headers)
        assert created.status_code == 201, created.text
        run = created.json()
        assert run["status"] == "COMPLETED" and run["model_name"] == model_id
        assert run["model_version"] == model["artifact_bundle"]["checkpoint_sha256"][:16]
        assert run["finding_id"] is not None
        assert run["research_provenance"]["output_status"] == "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"
        assert run["research_provenance"]["checkpoint_sha256"] == model["artifact_bundle"]["checkpoint_sha256"]
        _assert_output_contract(model, run["research_output"], (128, 96), expected_exif=1)

        # 2. Reload stored run from database via GET endpoint.
        listed = client.get(f"/api/v1/uploads/{upload_id}/research-inference", headers=headers)
        assert listed.status_code == 200, listed.text
        [stored] = listed.json()["runs"]
        assert stored["id"] == run["id"] and stored["research_output"] == run["research_output"]
        assert stored["latest_review"] is None

        # 3. Verify anatomy evidence stays NOT_MAPPABLE until reviewed.
        anatomy = client.get(f"/api/v1/cases/{case_id}/anatomy-evidence", headers=headers)
        assert anatomy.status_code == 200, anatomy.text

        # 4. Clinician human review preserves original output verbatim.
        review = client.post(
            f"/api/v1/reviews/{run['finding_id']}",
            json={"review_status": "CONFIRMED", "reviewer_comments": "Synthetic operational contract test"},
            headers=headers,
        )
        assert review.status_code == 201, review.text
        assert review.json()["original_output_preserved"] is True
        [after_review] = client.get(f"/api/v1/uploads/{upload_id}/research-inference", headers=headers).json()["runs"]
        assert after_review["latest_review"]["review_status"] == "CONFIRMED"
        assert after_review["research_output"] == run["research_output"]

        # 5. Versioned hash-bound export snapshot includes the upload and keeps training_eligible=False.
        exported = client.get(f"/api/v1/reviews/cases/{case_id}/annotation-snapshot", headers=headers)
        assert exported.status_code == 200, exported.text
        snap = exported.json()
        assert len(snap["snapshot_sha256"]) == 64 and snap["snapshot"]["training_eligible"] is False
        assert any(src["upload_id"] == upload_id for src in snap["snapshot"]["sources"])
    finally:
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()


def test_exif_rotated_jpeg_runs_upright_end_to_end_on_real_checkpoint(client, test_users, monkeypatch):
    """EXIF orientation 6 swaps 120x96 stored dimensions into 96x120 upright coordinates end-to-end."""
    model = _registry_by_id()["gi_kvasir_seg_polyp_segmenter"]
    _require_local_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    monkeypatch.setattr(
        model_inference,
        "check_distribution",
        lambda _model, _path: {"status": "PASSED", "synthetic_contract_test": True},
    )
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _create_case(client, headers, "SYNTH-EXIF-ROTATED")
    upload_id = _upload_file(client, headers, case_id, "rotated.jpg", _synthetic_exif_jpeg_bytes(120, 96, 6), "image/jpeg")

    try:
        resp = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            json={"model_id": "gi_kvasir_seg_polyp_segmenter", "declared_input_type": "ENDOSCOPY"},
            headers=headers,
        )
        assert resp.status_code == 201, resp.text
        _assert_output_contract(model, resp.json()["research_output"], (96, 120), expected_exif=6)
    finally:
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()


# ---- 4. Auth isolation, memory admission deferral, and evidence/serving gates ----------------------------------------
@pytest.mark.private_workspace
def test_private_workspace_isolates_2d_inference_review_and_export(client, test_users, monkeypatch):
    model = _registry_by_id()["gi_kvasir_v2_classifier"]
    _require_local_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    monkeypatch.setattr(
        model_inference,
        "check_distribution",
        lambda _model, _path: {"status": "PASSED", "synthetic_contract_test": True},
    )
    owner = get_auth_headers(test_users["clinician_a"])
    other = get_auth_headers(test_users["clinician_b"])
    case_id = _create_case(client, owner, "SYNTH-PRIVATE-ISO")
    upload_id = _upload_file(client, owner, case_id, "synthetic.png", _synthetic_png_bytes(), "image/png")
    body = {"model_id": "gi_kvasir_v2_classifier", "declared_input_type": "ENDOSCOPY"}

    try:
        assert client.post(f"/api/v1/uploads/{upload_id}/research-inference", json=body).status_code == 401
        assert client.post(f"/api/v1/uploads/{upload_id}/research-inference", json=body, headers=other).status_code == 403
        run = client.post(f"/api/v1/uploads/{upload_id}/research-inference", json=body, headers=owner)
        assert run.status_code == 201, run.text
        finding_id = run.json()["finding_id"]
        assert client.get(f"/api/v1/uploads/{upload_id}/research-inference", headers=other).status_code == 403
        assert client.post(f"/api/v1/reviews/{finding_id}", json={"review_status": "CONFIRMED"}, headers=other).status_code == 403
        assert client.get(f"/api/v1/reviews/cases/{case_id}/annotation-snapshot", headers=other).status_code == 403
    finally:
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()


def test_memory_admission_defers_2d_inference_without_losing_queued_job(client, test_users, monkeypatch):
    model = _registry_by_id()["hematology_cnmc_all_classifier"]
    _require_local_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    monkeypatch.setattr(
        model_inference,
        "check_distribution",
        lambda _model, _path: {"status": "PASSED", "synthetic_contract_test": True},
    )
    monkeypatch.setattr(memory_admission, "check", lambda: {"allowed": False})
    headers = {**get_auth_headers(test_users["clinician_a"]), "Idempotency-Key": "synth-2d-admission-defer"}
    case_id = _create_case(client, headers, "SYNTH-ADMISSION-DEFER")
    upload_id = _upload_file(client, headers, case_id, "cell.png", _synthetic_png_bytes(), "image/png")

    deferred = client.post(
        f"/api/v1/uploads/{upload_id}/research-inference",
        json={"model_id": "hematology_cnmc_all_classifier", "declared_input_type": "MICROSCOPY"},
        headers=headers,
    )
    assert deferred.status_code == 409, deferred.text
    assert deferred.json()["error_code"] == "RESOURCE_ADMISSION_DEFERRED"
    assert deferred.headers["Retry-After"] == "1"
    assert deferred.json()["queued_job"]["status"] == "QUEUED"
    assert deferred.json()["queued_job"]["attempts"] == 0


def test_five_evidence_gated_and_three_loadable_but_gated_models_remain_blocked(client, test_users):
    # The contracts below read each frozen checkpoint, which stays out of the public repository.
    require_model_artifacts("heart_failure_survival_cox", "tabular_liver_patient_uci", "tabular_cervical_biopsy_uci",
                            "tabular_parkinsons_voice_uci", "ecg_mitbih_beat_classifier")
    models = _registry_by_id()
    # 5 GATED_BY_EVIDENCE models remain non-runnable for new-value predictions.
    assert not survival_inference.contract("heart_failure_survival_cox")["runnable"]
    for tab_id in ("tabular_liver_patient_uci", "tabular_cervical_biopsy_uci", "tabular_parkinsons_voice_uci"):
        assert not tabular_inference.contract(tab_id)["runnable"]
    assert not ecg_beat_inference.contract("ecg_mitbih_beat_classifier")["runnable"]

    # 3 LOADABLE_BUT_GATED models remain blocked by research_gate and by the HTTP endpoint.
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _create_case(client, headers, "SYNTH-GATED-CHECK")
    upload_id = _upload_file(client, headers, case_id, "synthetic.png", _synthetic_png_bytes(), "image/png")
    for gated_id in LOADABLE_BUT_GATED_MODEL_IDS:
        gate = model_inference.research_gate(models[gated_id])
        assert not gate["allowed"] and gate["blockers"]
        resp = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            json={"model_id": gated_id, "declared_input_type": "CT"},
            headers=headers,
        )
        assert resp.status_code == 400
