"""End-to-end HTTP serving, refusal, review and export contracts for all 14 runnable non-2D models
(4 volumetric 3-D MRI, 2 12-lead ECG, 1 EchoNet video, 6 tabular ML, 1 survival) plus the 5
evidence-gated non-2D models.

Software-only operational verification using purely synthetic, non-patient fixtures (never real
patient data, never held-out medical test splits). Passing these checks proves upload/API ->
envelope/input validation -> applicability/OOD refusal -> inference -> postprocessing ->
persistence/privacy -> human review -> export engineering contracts; it does NOT establish
clinical accuracy or external scientific validation (see docs/research/MODEL_EVALUATION_LEDGER.md).
"""
from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

torch = pytest.importorskip("torch")
nib = pytest.importorskip("nibabel")
pytest.importorskip("monai")
for _tab_mod in ("pandas", "sklearn", "joblib"):
    pytest.importorskip(_tab_mod)

from app.models.entities import AuditEvent, EvidenceStatus, Finding, InferenceRun  # noqa: E402
from app.services import (  # noqa: E402
    ecg_inference,
    echo_inference,
    model_inference,
    model_registry,
)
from app.services.ecg_inference import PTBXL_LEADS  # noqa: E402
from tests.conftest import get_auth_headers  # noqa: E402
from tests.test_signal_and_volume_inference import _signal, _wfdb  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]

# All 6 runnable tabular classification models.
TABULAR_RUNNABLE_MODEL_IDS = (
    "tabular_breast_fna_uci",
    "tabular_ckd_uci",
    "tabular_diabetes_readmission_uci",
    "tabular_heart_disease_uci",
    "tabular_hepatitis_mortality_uci",
    "tabular_hypothyroid_uci",
)

# All 3 evidence-gated tabular classification models.
TABULAR_GATED_MODEL_IDS = (
    "tabular_liver_patient_uci",
    "tabular_cervical_biopsy_uci",
    "tabular_parkinsons_voice_uci",
)

# Survival models (1 runnable, 1 evidence-gated).
SURVIVAL_RUNNABLE_MODEL_ID = "pbc_mayo_survival_cox"
SURVIVAL_GATED_MODEL_ID = "heart_failure_survival_cox"

# Evidence-gated annotated-beat ECG model.
BEAT_GATED_MODEL_ID = "ecg_mitbih_beat_classifier"

# All 4 runnable volumetric 3-D MRI NIfTI models.
VOLUME_NIFTI_MODEL_IDS = (
    "acdc_cardiac_mri_3d_unet",
    "brain_mri_stroke_lesion_segresnet",
    "brain_mri_glioma_segresnet",
    "mri_hippocampus_segresnet",
)

# Both runnable 12-lead ECG models.
ECG_12LEAD_MODEL_IDS = (
    "ptbxl_ecg_baseline",
    "ptbxl_ecg_demographic_fusion",
)

# EchoNet LVEF video regression model.
ECHO_VIDEO_MODEL_ID = "echonet_ef_r2plus1d"


def _registry_by_id() -> dict[str, dict]:
    return {item["model_id"]: item for item in model_registry._load_registry()["models"]}


def _require_checkpoint(model: dict) -> None:
    bundle = model.get("artifact_bundle") or {}
    checkpoint = bundle.get("checkpoint_path")
    if not checkpoint or not (ROOT / checkpoint).is_file():
        pytest.skip(f"Local checkpoint for {model['model_id']} is not present on this host")


def _create_case(client, headers: dict, pseudonym: str) -> int:
    response = client.post("/api/v1/cases", json={"pseudonymous_id": pseudonym}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _upload_file(client, headers: dict, case_id: int, filename: str, content: bytes, mime: str) -> int:
    response = client.post(
        f"/api/v1/cases/{case_id}/uploads",
        files={"file": (filename, content, mime)},
        data={"deidentified": "true"},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _valid_tabular_values(fields: list[dict]) -> dict:
    values = {}
    for field in fields:
        if field["type"] == "number":
            values[field["name"]] = field["allowed_values"][0] if field.get("allowed_values") else (field["min"] + field["max"]) / 2
        else:
            values[field["name"]] = field["categories"][0]
    return values


def _valid_survival_values(fields: list[dict]) -> dict:
    values = {}
    for field in fields:
        if field.get("allowed_values"):
            values[field["name"]] = field["allowed_values"][0]
        else:
            values[field["name"]] = float((field["minimum"] + field["maximum"]) / 2)
    return values


def _volume_plan(envelope: dict) -> dict:
    """In-envelope synthetic geometry read from the model's own envelope (never patient data)."""
    matrix = envelope.get("matrix") or {}
    shape = tuple(int(matrix.get(axis, {}).get("min", 32)) for axis in "ijk")
    middle = lambda bounds: (bounds["min"] + bounds["max"]) / 2  # noqa: E731
    in_plane, slice_ = middle(envelope["in_plane_spacing_mm"]), middle(envelope["slice_spacing_mm"])
    if envelope.get("slice_axis_last", True) and slice_ <= in_plane:
        slice_ = in_plane * 1.5
    occupancy = envelope.get("nonzero_fraction")
    background = 0.0
    if occupancy is None:
        filled = 0.3
    elif occupancy["min"] > 0.9:
        filled, background = 0.5, 10.0
    else:
        filled = (occupancy["min"] + min(occupancy["max"], 0.5)) / 2
    return {
        "shape": shape,
        "spacing": (in_plane, in_plane, slice_),
        "channels": len(envelope.get("channels") or [None]),
        "axcodes": (envelope.get("orientations") or ["RAS"])[0],
        "filled": filled,
        "background": background,
    }


def _synthetic_nifti_bytes(
    tmp_path: Path,
    name: str,
    shape: tuple[int, int, int],
    spacing: tuple[float, float, float],
    *,
    channels: int = 1,
    axcodes: str = "RAS",
    filled_fraction: float = 0.3,
    background: float = 0.0,
) -> bytes:
    signs = {"R": 1.0, "L": -1.0, "A": 1.0, "P": -1.0, "S": 1.0, "I": -1.0}
    affine = np.diag([signs[axcodes[0]] * spacing[0], signs[axcodes[1]] * spacing[1], signs[axcodes[2]] * spacing[2], 1.0])
    grids = np.meshgrid(*[np.linspace(-1.0, 1.0, size) for size in shape], indexing="ij")
    radius = (filled_fraction * 6 / np.pi) ** (1 / 3)
    distance = np.sqrt(sum(grid ** 2 for grid in grids)) / radius
    volumes = []
    for channel in range(channels):
        inside = 100.0 + 40.0 * np.cos(3 * grids[0] + channel) * np.sin(2 * grids[1]) + 20.0 * grids[2]
        volumes.append(np.where(distance <= 1.0, inside, background).astype(np.float32))
    data = volumes[0] if channels == 1 else np.stack(volumes, axis=-1)
    image = nib.Nifti1Image(data, affine)
    image.header.set_xyzt_units(xyz="mm")
    target = tmp_path / f"{name}.nii.gz"
    nib.save(image, str(target))
    return target.read_bytes()


def _synthetic_echo_avi_bytes(tmp_path: Path, name: str, *, size: int = 112, fps: float = 50.0, frames: int = 80, coloured: bool = False) -> bytes:
    import cv2

    target = tmp_path / f"{name}.avi"
    writer = cv2.VideoWriter(str(target), cv2.VideoWriter_fourcc(*"MJPG"), fps, (size, size))
    try:
        for index in range(frames):
            frame = np.zeros((size, size, 3), dtype=np.uint8)
            axes = (int(size * (0.25 + 0.05 * np.sin(index / 5))), int(size * 0.35))
            colour = (40, 80, 230) if coloured else (180, 180, 180)
            cv2.ellipse(frame, (size // 2, size // 2), axes, 0, 0, 360, colour, -1)
            writer.write(frame)
    finally:
        writer.release()
    return target.read_bytes()


def _synthetic_beat_samples() -> list[float]:
    return [1.2 * math.exp(-((index - 90) / 4.0) ** 2) + 0.05 * math.sin(index / 20.0) for index in range(256)]


# ---- 1. Registry completeness check across all 19 non-2D loadable models ---------------------------------------------
def test_registry_partition_covers_all_14_runnable_and_5_gated_non_2d_models():
    models = _registry_by_id()
    non_2d_live = {
        item["model_id"]
        for item in model_registry._load_registry()["models"]
        if item.get("research_inference")
        and item.get("inference_input", "image_2d") != "image_2d"
        and item.get("status") != "FAILED"
        and (item.get("artifact_bundle") or {}).get("checkpoint_path")
    }
    expected = set(
        TABULAR_RUNNABLE_MODEL_IDS
        + TABULAR_GATED_MODEL_IDS
        + (SURVIVAL_RUNNABLE_MODEL_ID, SURVIVAL_GATED_MODEL_ID, BEAT_GATED_MODEL_ID)
        + VOLUME_NIFTI_MODEL_IDS
        + ECG_12LEAD_MODEL_IDS
        + (ECHO_VIDEO_MODEL_ID,)
    )
    assert non_2d_live == expected and len(expected) == 19
    assert all(mid in models for mid in expected)


# ---- 2. All 6 runnable tabular ML models + 3 gated tabular ML models -------------------------------------------------
@pytest.mark.parametrize("model_id", TABULAR_RUNNABLE_MODEL_IDS)
def test_all_6_runnable_tabular_models_http_contract_refusals_and_privacy(client, db_session, test_users, model_id):
    _require_checkpoint(_registry_by_id()[model_id])
    headers = get_auth_headers(test_users["clinician_a"])

    # Unauthenticated rejected.
    assert client.get(f"/api/v1/research-models/{model_id}/tabular-contract").status_code == 401
    assert client.post(f"/api/v1/research-models/{model_id}/tabular-inference", json={"values": {}}).status_code == 401

    # Contract endpoint.
    contract_resp = client.get(f"/api/v1/research-models/{model_id}/tabular-contract", headers=headers)
    assert contract_resp.status_code == 200, contract_resp.text
    spec = contract_resp.json()
    assert spec["runnable"] is True and spec["fields"]
    assert spec["output_status"] == "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"

    # Valid synthetic in-envelope prediction.
    values = _valid_tabular_values(spec["fields"])
    pred_resp = client.post(f"/api/v1/research-models/{model_id}/tabular-inference", json={"values": values}, headers=headers)
    assert pred_resp.status_code == 200, pred_resp.text
    result = pred_resp.json()
    assert isinstance(result["probability"], (int, float)) and math.isfinite(result["probability"])
    assert 0.0 <= result["probability"] <= 1.0
    assert result["stored"] is False and result["output_status"] == "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"
    assert result["at_or_above_threshold"] == (result["probability"] >= result["threshold"])

    # Audit log never stores raw input values.
    events = db_session.query(AuditEvent).filter(
        AuditEvent.action == "TABULAR_RESEARCH_INFERENCE",
        AuditEvent.resource_id == model_id,
    ).all()
    assert events and all("values" not in (event.details or {}) for event in events)

    # Refusal: unknown field.
    bad_field = client.post(
        f"/api/v1/research-models/{model_id}/tabular-inference",
        json={"values": {**values, "not_a_registered_field": 1}},
        headers=headers,
    )
    assert bad_field.status_code == 400 and "UNKNOWN_FIELD" in bad_field.json()["detail"]

    # Refusal: numeric out-of-development-range (when a continuous numeric field exists).
    numeric = next((field for field in spec["fields"] if field["type"] == "number" and not field.get("allowed_values")), None)
    if numeric is not None:
        far_value = float(numeric["max"]) + abs(float(numeric["max"]) - float(numeric["min"])) + 100.0
        bad_range = client.post(
            f"/api/v1/research-models/{model_id}/tabular-inference",
            json={"values": {**values, numeric["name"]: far_value}},
            headers=headers,
        )
        assert bad_range.status_code == 400 and "OUT_OF_DEVELOPMENT_RANGE" in bad_range.json()["detail"]


@pytest.mark.parametrize("model_id", TABULAR_GATED_MODEL_IDS)
def test_all_3_evidence_gated_tabular_models_refuse_http_prediction(client, test_users, model_id):
    _require_checkpoint(_registry_by_id()[model_id])
    headers = get_auth_headers(test_users["clinician_a"])
    spec = client.get(f"/api/v1/research-models/{model_id}/tabular-contract", headers=headers)
    assert spec.status_code == 200 and spec.json()["runnable"] is False
    refused = client.post(
        f"/api/v1/research-models/{model_id}/tabular-inference",
        json={"values": _valid_tabular_values(spec.json()["fields"])},
        headers=headers,
    )
    assert refused.status_code == 400 and "EXPLORATORY_ONLY" in refused.json()["detail"]


# ---- 3. Survival models (1 runnable + 1 gated) and gated annotated-beat ECG model ------------------------------------
def test_survival_and_annotated_beat_http_contracts_and_gates(client, db_session, test_users):
    for mid in (SURVIVAL_RUNNABLE_MODEL_ID, SURVIVAL_GATED_MODEL_ID, BEAT_GATED_MODEL_ID):
        _require_checkpoint(_registry_by_id()[mid])
    headers = get_auth_headers(test_users["clinician_a"])

    # Runnable survival model (pbc_mayo_survival_cox).
    assert client.post(
        f"/api/v1/research-models/{SURVIVAL_RUNNABLE_MODEL_ID}/survival-inference",
        json={"values": {}, "population_confirmed": True},
    ).status_code == 401
    pbc_contract = client.get(f"/api/v1/research-models/{SURVIVAL_RUNNABLE_MODEL_ID}/survival-contract", headers=headers)
    assert pbc_contract.status_code == 200 and pbc_contract.json()["runnable"] is True
    pbc_values = _valid_survival_values(pbc_contract.json()["fields"])
    pbc_run = client.post(
        f"/api/v1/research-models/{SURVIVAL_RUNNABLE_MODEL_ID}/survival-inference",
        json={"values": pbc_values, "population_confirmed": True},
        headers=headers,
    )
    assert pbc_run.status_code == 200, pbc_run.text
    probs = [item["survival_probability"] for item in pbc_run.json()["estimates"]]
    assert probs and all(0.0 <= p <= 1.0 and math.isfinite(p) for p in probs) and probs == sorted(probs, reverse=True)
    assert pbc_run.json()["stored"] is False and pbc_run.json()["clinical_activation"] is False

    unconfirmed = client.post(
        f"/api/v1/research-models/{SURVIVAL_RUNNABLE_MODEL_ID}/survival-inference",
        json={"values": pbc_values, "population_confirmed": False},
        headers=headers,
    )
    assert unconfirmed.status_code == 400 and "POPULATION" in unconfirmed.json()["detail"]

    # Gated survival model (heart_failure_survival_cox).
    hf_contract = client.get(f"/api/v1/research-models/{SURVIVAL_GATED_MODEL_ID}/survival-contract", headers=headers)
    assert hf_contract.status_code == 200 and hf_contract.json()["runnable"] is False
    hf_refused = client.post(
        f"/api/v1/research-models/{SURVIVAL_GATED_MODEL_ID}/survival-inference",
        json={"values": _valid_survival_values(hf_contract.json()["fields"]), "population_confirmed": True},
        headers=headers,
    )
    assert hf_refused.status_code == 400 and "BRIER_SKILL" in hf_refused.json()["detail"]

    # Gated annotated-beat ECG model (ecg_mitbih_beat_classifier).
    beat_payload = {
        "samples_mv": _synthetic_beat_samples(),
        "previous_rr_s": 0.8,
        "next_rr_s": 0.8,
        "local_mean_rr_s": 0.8,
        "reference_annotations_confirmed": True,
        "lead": "MLII",
        "sampling_rate_hz": 360,
    }
    assert client.post(f"/api/v1/research-models/{BEAT_GATED_MODEL_ID}/annotated-beat-inference", json=beat_payload).status_code == 401
    beat_contract = client.get(f"/api/v1/research-models/{BEAT_GATED_MODEL_ID}/annotated-beat-contract", headers=headers)
    assert beat_contract.status_code == 200 and beat_contract.json()["runnable"] is False
    assert "INSUFFICIENT_HELD_OUT_CLASS_DETECTION" in beat_contract.json()["blockers"]
    beat_refused = client.post(
        f"/api/v1/research-models/{BEAT_GATED_MODEL_ID}/annotated-beat-inference",
        json=beat_payload,
        headers=headers,
    )
    assert beat_refused.status_code == 400 and "INSUFFICIENT_HELD_OUT_CLASS_DETECTION" in beat_refused.json()["detail"]


# ---- 4. All 4 volumetric 3-D MRI NIfTI models via HTTP upload -> inference -> surfaces -> review -> export -----------
@pytest.mark.parametrize("model_id", VOLUME_NIFTI_MODEL_IDS)
def test_all_4_volumetric_mri_models_http_serving_surfaces_refusals_and_review(
    client, test_users, monkeypatch, tmp_path, model_id
):
    model = _registry_by_id()[model_id]
    _require_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _create_case(client, headers, f"SYNTH-VOL-{model_id}")

    envelope = model_inference._input_envelope(model)
    plan = _volume_plan(envelope)
    valid_modality = model["supported_modalities"][0]
    wrong_modality = next(m for m in model_inference.MODALITY_LABELS if m not in model["supported_modalities"])

    valid_bytes = _synthetic_nifti_bytes(
        tmp_path, "valid", plan["shape"], plan["spacing"],
        channels=plan["channels"], axcodes=plan["axcodes"],
        filled_fraction=plan["filled"], background=plan["background"],
    )
    upload_id = _upload_file(client, headers, case_id, "synthetic.nii.gz", valid_bytes, "application/gzip")
    url = f"/api/v1/uploads/{upload_id}/research-inference"

    try:
        # 1. Wrong modality refused before inference.
        wrong = client.post(url, json={"model_id": model_id, "declared_input_type": wrong_modality}, headers=headers)
        assert wrong.status_code == 400 and "trained only on" in wrong.json()["detail"]

        # 2. Out-of-envelope wide in-plane spacing refused with 400.
        wide_bytes = _synthetic_nifti_bytes(
            tmp_path, "wide", plan["shape"],
            (plan["spacing"][0] * 3.0, plan["spacing"][1] * 3.0, plan["spacing"][2]),
            channels=plan["channels"], axcodes=plan["axcodes"],
            filled_fraction=plan["filled"], background=plan["background"],
        )
        wide_id = _upload_file(client, headers, case_id, "wide.nii.gz", wide_bytes, "application/gzip")
        wide_resp = client.post(
            f"/api/v1/uploads/{wide_id}/research-inference",
            json={"model_id": model_id, "declared_input_type": valid_modality},
            headers=headers,
        )
        assert wide_resp.status_code == 400 and "IN_PLANE_SPACING_OUTSIDE_DEVELOPMENT_RANGE" in wide_resp.json()["detail"]

        # 3. Wrong channel count refused with 400.
        bad_channels = 1 if plan["channels"] > 1 else (2 if envelope.get("channels") else 3)
        expected_code = "CHANNEL_COUNT_MISMATCH" if (plan["channels"] > 1 or envelope.get("channels")) else "FOUR_D_VOLUME"
        ch_bytes = _synthetic_nifti_bytes(
            tmp_path, "badch", plan["shape"], plan["spacing"],
            channels=bad_channels, axcodes=plan["axcodes"],
            filled_fraction=plan["filled"], background=plan["background"],
        )
        ch_id = _upload_file(client, headers, case_id, "badch.nii.gz", ch_bytes, "application/gzip")
        ch_resp = client.post(
            f"/api/v1/uploads/{ch_id}/research-inference",
            json={"model_id": model_id, "declared_input_type": valid_modality},
            headers=headers,
        )
        assert ch_resp.status_code == 400 and expected_code in ch_resp.json()["detail"]

        # 4. Valid in-envelope synthetic NIfTI executes full HTTP inference chain.
        created = client.post(url, json={"model_id": model_id, "declared_input_type": valid_modality}, headers=headers)
        assert created.status_code == 201, created.text
        run = created.json()
        assert run["status"] == "COMPLETED" and run["model_name"] == model_id
        assert run["model_version"] == model["artifact_bundle"]["checkpoint_sha256"][:16]
        assert run["research_provenance"]["output_status"] == "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"
        output = run["research_output"]
        assert output["type"] == "volume_segmentation"
        assert tuple(output["volume_shape_ijk"]) == plan["shape"]
        assert len(output["slices"]) == plan["shape"][2]
        assert all(item["class_index"] > 0 and item["voxels"] >= 0 and math.isfinite(item["volume_ml"]) for item in output["structures"])

        # 5. Reload via GET + extract unregistered patient-derived voxel surfaces.
        listed = client.get(url, headers=headers)
        assert listed.status_code == 200 and listed.json()["runs"][0]["id"] == run["id"]
        surfaces = client.get(f"/api/v1/research-inference/{run['id']}/surfaces?space=voxel", headers=headers)
        assert surfaces.status_code == 200, surfaces.text
        surf_body = surfaces.json()
        assert surf_body["registered_to_atlas"] is False
        assert surf_body["anatomy_link_level"] == "PATIENT_DERIVED_NATIVE_FRAME_UNREGISTERED"

        # 6. Clinician review preserves original output + versioned snapshot export works.
        review = client.post(
            f"/api/v1/reviews/{run['finding_id']}",
            json={"review_status": "CONFIRMED", "reviewer_comments": "Synthetic volumetric contract test"},
            headers=headers,
        )
        assert review.status_code == 201 and review.json()["original_output_preserved"] is True
        snapshot = client.get(f"/api/v1/reviews/cases/{case_id}/annotation-snapshot", headers=headers)
        assert snapshot.status_code == 200 and snapshot.json()["snapshot"]["training_eligible"] is False
    finally:
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()


# ---- 5. Both 12-lead ECG models via HTTP upload -> inference -> review -> export -------------------------------------
@pytest.mark.parametrize("model_id", ECG_12LEAD_MODEL_IDS)
def test_both_12lead_ecg_models_http_serving_refusals_and_review(client, test_users, monkeypatch, model_id):
    model = _registry_by_id()[model_id]
    _require_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _create_case(client, headers, f"SYNTH-ECG-{model_id}")

    header_bytes, signal_bytes = _wfdb(_signal(seed=7), PTBXL_LEADS)
    header_id = _upload_file(client, headers, case_id, "rec.hea", header_bytes, "text/plain")
    signal_id = _upload_file(client, headers, case_id, "rec.dat", signal_bytes, "application/octet-stream")
    url = f"/api/v1/uploads/{header_id}/research-inference"
    extra = {"age_years": 62.0, "sex": "F"} if model.get("demographic_inputs") else {}

    try:
        # 1. Missing companion .dat file refused.
        no_dat = client.post(url, json={"model_id": model_id, "declared_input_type": "ECG", **extra}, headers=headers)
        assert no_dat.status_code == 400 and "WFDB_SIGNAL_FILE_REQUIRED" in no_dat.json()["detail"]

        # 2. Fusion model refuses missing demographics.
        if model.get("demographic_inputs"):
            no_dem = client.post(
                url,
                json={"model_id": model_id, "declared_input_type": "ECG", "companion_upload_id": signal_id},
                headers=headers,
            )
            assert no_dem.status_code == 400 and "DEMOGRAPHICS_REQUIRED" in no_dem.json()["detail"]

        # 3. Wrong sampling rate (500 Hz) refused.
        fast_hea, fast_dat = _wfdb(_signal(seed=8, samples=5000), PTBXL_LEADS, fs=500)
        fast_h_id = _upload_file(client, headers, case_id, "fast.hea", fast_hea, "text/plain")
        fast_d_id = _upload_file(client, headers, case_id, "fast.dat", fast_dat, "application/octet-stream")
        fast_resp = client.post(
            f"/api/v1/uploads/{fast_h_id}/research-inference",
            json={"model_id": model_id, "declared_input_type": "ECG", "companion_upload_id": fast_d_id, **extra},
            headers=headers,
        )
        assert fast_resp.status_code == 400 and "SAMPLING_RATE_OUT_OF_SCOPE" in fast_resp.json()["detail"]

        # 4. Flatline lead refused.
        flat_sig = _signal(seed=9)
        flat_sig[:, 0] = 0.0
        flat_hea, flat_dat = _wfdb(flat_sig, PTBXL_LEADS)
        flat_h_id = _upload_file(client, headers, case_id, "flat.hea", flat_hea, "text/plain")
        flat_d_id = _upload_file(client, headers, case_id, "flat.dat", flat_dat, "application/octet-stream")
        flat_resp = client.post(
            f"/api/v1/uploads/{flat_h_id}/research-inference",
            json={"model_id": model_id, "declared_input_type": "ECG", "companion_upload_id": flat_d_id, **extra},
            headers=headers,
        )
        assert flat_resp.status_code == 400 and "SIGNAL_QUALITY_FLATLINE" in flat_resp.json()["detail"]

        # 5. Valid 12-lead synthetic ECG succeeds end-to-end.
        created = client.post(
            url,
            json={"model_id": model_id, "declared_input_type": "ECG", "companion_upload_id": signal_id, **extra},
            headers=headers,
        )
        assert created.status_code == 201, created.text
        run = created.json()
        assert run["status"] == "COMPLETED" and run["model_name"] == model_id
        output = run["research_output"]
        assert output["type"] == "ecg_multilabel"
        assert [item["class"] for item in output["classes"]] == ["NORM", "MI", "STTC", "CD", "HYP"]
        assert all(0.0 <= item["probability"] <= 1.0 and math.isfinite(item["probability"]) for item in output["classes"])
        if model.get("demographic_inputs"):
            assert output["demographic_inputs"]["age_years"] == 62.0 and output["demographic_inputs"]["sex"] == "F"

        # 6. Clinician review & export snapshot.
        review = client.post(
            f"/api/v1/reviews/{run['finding_id']}",
            json={"review_status": "CONFIRMED", "reviewer_comments": "Synthetic ECG contract test"},
            headers=headers,
        )
        assert review.status_code == 201 and review.json()["original_output_preserved"] is True
        snapshot = client.get(f"/api/v1/reviews/cases/{case_id}/annotation-snapshot", headers=headers)
        assert snapshot.status_code == 200 and snapshot.json()["snapshot"]["training_eligible"] is False
    finally:
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()


# ---- 6. EchoNet EF video regression model: unmodified OOD + format refusals + isolated E2E serving contract ----------
def test_echonet_video_http_unmodified_ood_and_format_refusals(client, db_session, test_users, monkeypatch, tmp_path):
    model = _registry_by_id()[ECHO_VIDEO_MODEL_ID]
    _require_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _create_case(client, headers, "SYNTH-ECHO-REFUSE")

    try:
        # Format refusals before inference: wrong size, short clip, coloured pixels.
        for name, kwargs, expected in (
            ("wide", {"size": 128}, "112 x 112"),
            ("short", {"frames": 30}, "at least 63"),
            ("colour", {"coloured": True}, "coloured"),
        ):
            vid_bytes = _synthetic_echo_avi_bytes(tmp_path, name, **kwargs)
            vid_id = _upload_file(client, headers, case_id, f"{name}.avi", vid_bytes, "video/x-msvideo")
            resp = client.post(
                f"/api/v1/uploads/{vid_id}/research-inference",
                json={"model_id": ECHO_VIDEO_MODEL_ID, "declared_input_type": "ECHO"},
                headers=headers,
            )
            assert resp.status_code == 400 and expected in resp.json()["detail"], resp.text

        # Valid-format synthetic pulsating ellipse is refused by real unmodified EchoNet OOD reference.
        valid_bytes = _synthetic_echo_avi_bytes(tmp_path, "valid_ood")
        valid_id = _upload_file(client, headers, case_id, "valid_ood.avi", valid_bytes, "video/x-msvideo")
        ood = client.post(
            f"/api/v1/uploads/{valid_id}/research-inference",
            json={"model_id": ECHO_VIDEO_MODEL_ID, "declared_input_type": "ECHO"},
            headers=headers,
        )
        assert ood.status_code == 400, f"Synthetic non-echo AVI unexpectedly passed OOD: {ood.text}"
        assert ood.json()["detail"].startswith("MODEL_INPUT_OUT_OF_DISTRIBUTION")
        runs = db_session.query(InferenceRun).filter(InferenceRun.file_id == valid_id).all()
        assert len(runs) == 1 and runs[0].status == EvidenceStatus.ABSTAIN
        assert db_session.query(Finding).filter(Finding.case_id == case_id).count() == 0
    finally:
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()


def test_echonet_video_http_full_serving_review_and_export_contract(client, test_users, monkeypatch, tmp_path):
    """Isolated downstream serving contract: stubs only check_echo_distribution (real OOD verified above)
    so the real R(2+1)D network, clip aggregation, persistence, clinician review and snapshot export are proven."""
    model = _registry_by_id()[ECHO_VIDEO_MODEL_ID]
    _require_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    monkeypatch.setattr(
        model_inference,
        "check_echo_distribution",
        lambda _model, _video: {"status": "PASSED", "synthetic_contract_test": True},
    )
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _create_case(client, headers, "SYNTH-ECHO-E2E")
    vid_bytes = _synthetic_echo_avi_bytes(tmp_path, "valid_e2e", frames=80, fps=50.0)
    vid_id = _upload_file(client, headers, case_id, "valid_e2e.avi", vid_bytes, "video/x-msvideo")

    try:
        created = client.post(
            f"/api/v1/uploads/{vid_id}/research-inference",
            json={"model_id": ECHO_VIDEO_MODEL_ID, "declared_input_type": "ECHO"},
            headers=headers,
        )
        assert created.status_code == 201, created.text
        run = created.json()
        assert run["status"] == "COMPLETED" and run["model_name"] == ECHO_VIDEO_MODEL_ID
        output = run["research_output"]
        assert output["type"] == "regression" and output["target"] == "left_ventricular_ejection_fraction"
        assert isinstance(output["ef_percent"], (int, float)) and math.isfinite(output["ef_percent"])
        assert len(output["clip_ef_percent"]) == len(echo_inference.clip_starts(80))
        assert run["research_provenance"]["output_status"] == "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"

        review = client.post(
            f"/api/v1/reviews/{run['finding_id']}",
            json={"review_status": "CONFIRMED", "reviewer_comments": "Synthetic EchoNet contract test"},
            headers=headers,
        )
        assert review.status_code == 201 and review.json()["original_output_preserved"] is True
        snapshot = client.get(f"/api/v1/reviews/cases/{case_id}/annotation-snapshot", headers=headers)
        assert snapshot.status_code == 200 and snapshot.json()["snapshot"]["training_eligible"] is False
    finally:
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()


def test_worker_mode_ood_refusal_persists_abstain_without_leaking_raw_error(monkeypatch, tmp_path):
    """In MEDTWIN_JOB_EXECUTION=worker mode, OOD checks run inside the background worker rather than API preflight.
    Using a dedicated SQLite engine with separate API and worker sessions (matching production app.worker),
    verify that refused OOD inputs persist an EvidenceStatus.ABSTAIN InferenceRun while keeping job.last_error
    privacy-safe (JOB_HANDLER_FAILED)."""
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from app.database import Base, build_engine, get_db
    from app.main import app
    from app.models.entities import User, UserRole
    from app.services import job_queue
    from app.services.auth import get_password_hash

    model = _registry_by_id()[ECHO_VIDEO_MODEL_ID]
    _require_checkpoint(model)
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    monkeypatch.setattr(job_queue.memory_admission, "check", lambda: {"allowed": True, "enabled": False})

    engine = build_engine(f"sqlite:///{(tmp_path / 'worker-ood.db').as_posix()}")
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

    def override_get_db():
        session = SessionLocal()
        try:
            yield session
        finally:
            session.close()

    with SessionLocal() as seed_db:
        clinician = User(
            username="worker_ood_clinician",
            email="worker_ood@test.medtwin",
            hashed_password=get_password_hash("WorkerTest123!"),
            full_name="Worker Test Clinician",
            role=UserRole.CLINICIAN,
            is_active=True,
        )
        seed_db.add(clinician)
        seed_db.commit()
        seed_db.refresh(clinician)
        headers = get_auth_headers(clinician)

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as isolated_client:
            case_id = _create_case(isolated_client, headers, "SYNTH-ECHO-WORKER-OOD")
            vid_bytes = _synthetic_echo_avi_bytes(tmp_path, "worker_ood")
            vid_id = _upload_file(isolated_client, headers, case_id, "worker_ood.avi", vid_bytes, "video/x-msvideo")

            queued = isolated_client.post(
                f"/api/v1/uploads/{vid_id}/research-inference",
                json={"model_id": ECHO_VIDEO_MODEL_ID, "declared_input_type": "ECHO"},
                headers=headers,
            )
            assert queued.status_code == 202, queued.text
            job_id = queued.json()["queued_job"]["id"]

        with SessionLocal() as worker_db:
            processed = job_queue.process_next(worker_db, "worker-ood-test", ["RESEARCH_MODEL_INFERENCE"])
            assert processed is not None and processed.id == job_id
            assert processed.status == "FAILED"
            assert processed.last_error == "JOB_HANDLER_FAILED"

        with SessionLocal() as verify_db:
            runs = verify_db.query(InferenceRun).filter(InferenceRun.file_id == vid_id).all()
            assert len(runs) == 1 and runs[0].status == EvidenceStatus.ABSTAIN
            assert (runs[0].error_message or "").startswith("MODEL_INPUT_OUT_OF_DISTRIBUTION")
            assert verify_db.query(Finding).filter(Finding.case_id == case_id).count() == 0
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()
