"""Regression tests for fail-closed input-abstention contracts across single-upload and DICOM-series inference.

All fixtures are synthetic (non-patient) images, DICOM slices, and isolated temporary SQLite databases.
These verify:
1. Inline DICOM-series network-stage refusals (e.g. all-slices-OOD head CT) return HTTP 400 + ABSTAIN (never HTTP 500)
   while keeping queued_jobs.last_error privacy-safe (JOB_HANDLER_FAILED).
2. Worker-mode DICOM-series OOD refusals persist ABSTAIN with zero Finding or ERROR rows and privacy-safe last_error.
3. InferenceNotPermitted raised inside run_model/run_prepared does not record a spurious ERROR InferenceRun alongside
   ABSTAIN and returns HTTP 400 in inline mode.
4. Skin IMAGE_QUALITY_* refusals persist ABSTAIN in both inline and worker modes with zero Finding rows.
5. Preflight series MODEL_INPUT_* refusals persist ABSTAIN with zero Finding rows.
"""

from __future__ import annotations

import io
from contextlib import contextmanager
from datetime import datetime, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image
from sqlalchemy.orm import sessionmaker

pytest.importorskip("torch")
pytest.importorskip("torchvision.models")

from app.database import Base, build_engine, get_db  # noqa: E402
from app.main import app  # noqa: E402
from app.models.entities import (  # noqa: E402
    Case,
    EvidenceStatus,
    Finding,
    InferenceRun,
    QueuedJob,
    UploadedFile,
    User,
    UserRole,
)
from app.services import job_queue, model_inference  # noqa: E402
from app.services.auth import get_password_hash  # noqa: E402
from tests.conftest import get_auth_headers  # noqa: E402
from tests.private_artifacts import require_model_artifacts
from tests.test_head_ct_series import MODEL_ID as SERIES_MODEL_ID, _upload_series, series_registry  # noqa: E402,F401


@contextmanager
def _isolated_app(tmp_path, monkeypatch, db_name: str):
    """Dedicated multi-session SQLite engine mirroring production API + worker session boundaries."""
    monkeypatch.setattr(job_queue.memory_admission, "check", lambda: {"allowed": True, "enabled": False})
    engine = build_engine(f"sqlite:///{(tmp_path / db_name).as_posix()}")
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
            username=f"clin_{db_name}",
            email=f"{db_name}@test.medtwin",
            hashed_password=get_password_hash("ContractTest123!"),
            full_name="Synthetic Contract Clinician",
            role=UserRole.CLINICIAN,
            is_active=True,
        )
        seed_db.add(clinician)
        seed_db.commit()
        seed_db.refresh(clinician)
        case = Case(pseudonymous_id=f"SYNTH-{db_name}", created_by_id=clinician.id)
        seed_db.add(case)
        seed_db.commit()
        seed_db.refresh(case)
        headers = get_auth_headers(clinician)
        case_id = case.id

    app.dependency_overrides[get_db] = override_get_db
    try:
        with TestClient(app) as client:
            yield client, SessionLocal, headers, case_id
    finally:
        app.dependency_overrides.clear()
        engine.dispose()
        model_inference._resident_networks.clear()
        model_inference._load.cache_clear()


def _tiny_png_bytes(size: tuple[int, int] = (16, 16)) -> bytes:
    arr = np.zeros((size[1], size[0], 3), dtype=np.uint8)
    arr[:, :, 0] = 180
    arr[:, :, 1] = 110
    arr[:, :, 2] = 90
    buf = io.BytesIO()
    Image.fromarray(arr, mode="RGB").save(buf, format="PNG")
    return buf.getvalue()


def _upload_png(client: TestClient, headers: dict, case_id: int, name: str, data: bytes) -> int:
    resp = client.post(
        f"/api/v1/cases/{case_id}/uploads",
        headers=headers,
        data={"deidentified": "true"},
        files={"file": (name, data, "image/png")},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()["id"]


def test_inline_head_ct_series_all_slices_ood_returns_400_and_persists_abstain_not_500(
    tmp_path, monkeypatch, series_registry  # noqa: F811
):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    with _isolated_app(tmp_path, monkeypatch, "inline_series_ood") as (client, SessionLocal, headers, case_id):
        flat_slices = [np.full((48, 48), 2000.0, np.float32) for _ in range(4)]
        ids = _upload_series(client, headers, case_id, flat_slices)
        resp = client.post(
            f"/api/v1/cases/{case_id}/dicom-series/research-inference",
            headers=headers,
            json={"upload_ids": ids, "model_id": SERIES_MODEL_ID, "declared_input_type": "HEAD_CT_SERIES"},
        )
        assert resp.status_code == 400, f"expected typed 400 refusal, got {resp.status_code}: {resp.text}"
        assert "MODEL_INPUT_OUT_OF_DISTRIBUTION" in resp.json()["detail"]

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.case_id == case_id).all()
            assert len(runs) == 1
            assert runs[0].status == EvidenceStatus.ABSTAIN
            assert "MODEL_INPUT_OUT_OF_DISTRIBUTION" in (runs[0].error_message or "")
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0
            jobs = db.query(QueuedJob).filter(QueuedJob.case_id == case_id).all()
            assert len(jobs) == 1 and jobs[0].status == "FAILED" and jobs[0].last_error == "JOB_HANDLER_FAILED"


def test_worker_head_ct_series_all_slices_ood_persists_abstain_without_leaking_job_error(
    tmp_path, monkeypatch, series_registry  # noqa: F811
):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    with _isolated_app(tmp_path, monkeypatch, "worker_series_ood") as (client, SessionLocal, headers, case_id):
        flat_slices = [np.full((48, 48), 2000.0, np.float32) for _ in range(4)]
        ids = _upload_series(client, headers, case_id, flat_slices)
        queued = client.post(
            f"/api/v1/cases/{case_id}/dicom-series/research-inference",
            headers=headers,
            json={"upload_ids": ids, "model_id": SERIES_MODEL_ID, "declared_input_type": "HEAD_CT_SERIES"},
        )
        assert queued.status_code == 202, queued.text
        job_id = queued.json()["queued_job"]["id"]

        with SessionLocal() as worker_db:
            processed = job_queue.process_next(worker_db, "worker-series-ood", ["RESEARCH_SERIES_INFERENCE"])
            assert processed is not None and processed.id == job_id
            assert processed.status == "FAILED"
            assert processed.last_error == "JOB_HANDLER_FAILED"

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.case_id == case_id).all()
            assert len(runs) == 1
            assert runs[0].status == EvidenceStatus.ABSTAIN
            assert "MODEL_INPUT_OUT_OF_DISTRIBUTION" in (runs[0].error_message or "")
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0


def test_series_preflight_model_input_refusal_persists_abstain(
    tmp_path, monkeypatch, series_registry  # noqa: F811
):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    with _isolated_app(tmp_path, monkeypatch, "preflight_series") as (client, SessionLocal, headers, case_id):
        tilted = _upload_series(
            client, headers, case_id, [np.full((48, 48), 40.0, np.float32) for _ in range(4)], normal_tilt=80.0
        )
        resp = client.post(
            f"/api/v1/cases/{case_id}/dicom-series/research-inference",
            headers=headers,
            json={"upload_ids": tilted, "model_id": SERIES_MODEL_ID, "declared_input_type": "HEAD_CT_SERIES"},
        )
        assert resp.status_code == 400 and "NOT_AN_AXIAL_STACK" in resp.json()["detail"]

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.case_id == case_id).all()
            assert len(runs) == 1
            assert runs[0].status == EvidenceStatus.ABSTAIN
            assert "MODEL_INPUT_INCOMPATIBLE" in (runs[0].error_message or "")
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0


def test_run_model_inference_not_permitted_does_not_record_spurious_error_run(tmp_path, monkeypatch):
    require_model_artifacts("gi_kvasir_v2_classifier")
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    model_id = "gi_kvasir_v2_classifier"
    monkeypatch.setattr(model_inference, "check_document_photograph", lambda path: {"status": "PASSED"})
    monkeypatch.setattr(model_inference, "check_distribution", lambda model, path: {"status": "PASSED"})

    def refuse_during_run_model(model, image_path, options=None):
        raise model_inference.InferenceNotPermitted(
            "MODEL_INPUT_INCOMPATIBLE: synthetic corrupt raster encountered at execution."
        )

    monkeypatch.setattr(model_inference, "run_model", refuse_during_run_model)

    with _isolated_app(tmp_path, monkeypatch, "run_model_refusal") as (client, SessionLocal, headers, case_id):
        upload_id = _upload_png(client, headers, case_id, "synthetic.png", _tiny_png_bytes((64, 64)))
        resp = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers=headers,
            json={"model_id": model_id, "declared_input_type": "ENDOSCOPY"},
        )
        assert resp.status_code == 400, f"expected typed 400 refusal, got {resp.status_code}: {resp.text}"
        assert "MODEL_INPUT_INCOMPATIBLE" in resp.json()["detail"]

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).all()
            assert len(runs) == 1, f"expected only ABSTAIN run without spurious ERROR run, got {[r.status for r in runs]}"
            assert runs[0].status == EvidenceStatus.ABSTAIN
            assert "MODEL_INPUT_INCOMPATIBLE" in (runs[0].error_message or "")
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0
            jobs = db.query(QueuedJob).filter(QueuedJob.file_id == upload_id).all()
            assert len(jobs) == 1 and jobs[0].status == "FAILED" and jobs[0].last_error == "JOB_HANDLER_FAILED"


@pytest.mark.parametrize("execution_mode", ["inline", "worker"])
def test_skin_image_quality_refusal_persists_abstain_in_inline_and_worker_modes(
    tmp_path, monkeypatch, execution_mode
):
    require_model_artifacts("skin_padufes_image_classifier")
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", execution_mode)
    model_id = "skin_padufes_image_classifier"
    declared_input_type = model_inference.get_model(model_id)["supported_modalities"][0]
    with _isolated_app(tmp_path, monkeypatch, f"skin_quality_{execution_mode}") as (client, SessionLocal, headers, case_id):
        upload_id = _upload_png(client, headers, case_id, "tiny_skin.png", _tiny_png_bytes((16, 16)))
        resp = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers=headers,
            json={"model_id": model_id, "declared_input_type": declared_input_type},
        )
        if execution_mode == "inline":
            assert resp.status_code == 400 and "IMAGE_QUALITY_INSUFFICIENT_DIMENSIONS" in resp.json()["detail"]
        else:
            assert resp.status_code == 202, resp.text
            job_id = resp.json()["queued_job"]["id"]
            with SessionLocal() as worker_db:
                processed = job_queue.process_next(worker_db, f"worker-skin-{execution_mode}", ["RESEARCH_MODEL_INFERENCE"])
                assert processed is not None and processed.id == job_id
                assert processed.status == "FAILED" and processed.last_error == "JOB_HANDLER_FAILED"

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).all()
            assert len(runs) == 1
            assert runs[0].status == EvidenceStatus.ABSTAIN
            assert "IMAGE_QUALITY_INSUFFICIENT_DIMENSIONS" in (runs[0].error_message or "")
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0


def test_ct_organ_corrupt_nifti_returns_400_and_persists_abstain_not_500(tmp_path, monkeypatch):
    from app.services import ct_organ_research

    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    monkeypatch.setattr(ct_organ_research, "availability", lambda: {"available": True, "fast": True, "full_resolution": True})

    with _isolated_app(tmp_path, monkeypatch, "ct_organ_corrupt") as (client, SessionLocal, headers, case_id):
        # Valid gzip magic bytes followed by truncated garbage so upload signature passes, NIfTI decode fails.
        corrupt_gz = b"\x1f\x8b\x08\x00\x00\x00\x00\x00\x00\xffcorrupt-nifti-body"
        up = client.post(
            f"/api/v1/cases/{case_id}/uploads",
            headers=headers,
            data={"deidentified": "true"},
            files={"file": ("corrupt.nii.gz", corrupt_gz, "application/gzip")},
        )
        assert up.status_code == 201, up.text
        upload_id = up.json()["id"]

        resp = client.post(
            f"/api/v1/uploads/{upload_id}/ct-organ-segmentation",
            headers=headers,
            json={"attest_ct_volume": True, "fast": True},
        )
        assert resp.status_code == 400, f"expected typed 400 refusal, got {resp.status_code}: {resp.text}"
        assert "MODEL_INPUT_INCOMPATIBLE" in resp.json()["detail"]

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).all()
            assert len(runs) == 1
            assert runs[0].model_name == ct_organ_research.MODEL_ID
            assert runs[0].status == EvidenceStatus.ABSTAIN
            assert "MODEL_INPUT_INCOMPATIBLE" in (runs[0].error_message or "")
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0


def test_ct_organ_worker_refusal_persists_abstain_without_leaking_job_error(tmp_path, monkeypatch):
    import nibabel as nib
    from app.models.entities import UploadedFile
    from app.services import ct_organ_research

    pytest.importorskip("totalsegmentator")
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    monkeypatch.setattr(ct_organ_research, "availability", lambda: {"available": True, "fast": True, "full_resolution": True})

    with _isolated_app(tmp_path, monkeypatch, "ct_organ_worker_abstain") as (client, SessionLocal, headers, case_id):
        ct = np.full((36, 36, 12), -1000, dtype=np.int16)
        ct[10:26, 10:26, 3:9] = 40
        nifti_path = tmp_path / "valid_ct.nii.gz"
        nib.save(nib.Nifti1Image(ct, np.diag([1.5, 1.5, 3.0, 1.0])), str(nifti_path))
        up = client.post(
            f"/api/v1/cases/{case_id}/uploads",
            headers=headers,
            data={"deidentified": "true"},
            files={"file": ("valid_ct.nii.gz", nifti_path.read_bytes(), "application/gzip")},
        )
        assert up.status_code == 201, up.text
        upload_id = up.json()["id"]

        queued = client.post(
            f"/api/v1/uploads/{upload_id}/ct-organ-segmentation",
            headers=headers,
            json={"attest_ct_volume": True, "fast": True},
        )
        assert queued.status_code == 202, queued.text
        job_id = queued.json()["queued_job"]["id"]

        # Disassociate the upload after enqueue so the worker triggers CtNotApplicable.
        with SessionLocal() as mutate_db:
            rec = mutate_db.get(UploadedFile, upload_id)
            rec.is_associated = False
            mutate_db.commit()

        with SessionLocal() as worker_db:
            processed = job_queue.process_next(worker_db, "worker-ct-abstain", ["CT_ORGAN_SEGMENTATION"])
            assert processed is not None and processed.id == job_id
            assert processed.status == "FAILED"
            assert processed.last_error == "JOB_HANDLER_FAILED"

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).all()
            assert len(runs) == 1
            assert runs[0].model_name == ct_organ_research.MODEL_ID
            assert runs[0].status == EvidenceStatus.ABSTAIN
            assert "MODEL_INPUT_INCOMPATIBLE" in (runs[0].error_message or "")
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0


def test_cxr_corrupt_raster_returns_400_and_persists_abstain(tmp_path, monkeypatch):
    from app.services import cxr_research

    with _isolated_app(tmp_path, monkeypatch, "cxr_corrupt") as (client, SessionLocal, headers, case_id):
        # Valid PNG header + truncated payload.
        corrupt_png = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x10"
        upload_id = _upload_png(client, headers, case_id, "corrupt_cxr.png", corrupt_png)

        resp = client.post(
            f"/api/v1/uploads/{upload_id}/chest-radiograph-analysis",
            headers=headers,
            json={"attest_frontal_chest_radiograph": True},
        )
        assert resp.status_code == 400, f"expected typed 400 refusal, got {resp.status_code}: {resp.text}"
        assert "MODEL_INPUT_INCOMPATIBLE" in resp.json()["detail"]

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).all()
            assert len(runs) == 1
            assert runs[0].model_name == cxr_research.MODEL_ID
            assert runs[0].status == EvidenceStatus.ABSTAIN
            assert "MODEL_INPUT_INCOMPATIBLE" in (runs[0].error_message or "")
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0


def test_idempotent_replay_of_inline_abstained_job_returns_400_not_500(tmp_path, monkeypatch):
    require_model_artifacts("gi_kvasir_v2_classifier")
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    model_id = "gi_kvasir_v2_classifier"
    monkeypatch.setattr(model_inference, "check_document_photograph", lambda path: {"status": "PASSED"})
    monkeypatch.setattr(model_inference, "check_distribution", lambda model, path: {"status": "PASSED"})

    def refuse_during_run_model(model, image_path, options=None):
        raise model_inference.InferenceNotPermitted(
            "MODEL_INPUT_INCOMPATIBLE: synthetic corrupt raster encountered at execution."
        )

    monkeypatch.setattr(model_inference, "run_model", refuse_during_run_model)

    with _isolated_app(tmp_path, monkeypatch, "idempotent_replay_abstain") as (client, SessionLocal, headers, case_id):
        upload_id = _upload_png(client, headers, case_id, "replay.png", _tiny_png_bytes((64, 64)))
        req_headers = {**headers, "Idempotency-Key": "replay-abstain-k1"}
        payload = {"model_id": model_id, "declared_input_type": "ENDOSCOPY"}

        first = client.post(f"/api/v1/uploads/{upload_id}/research-inference", headers=req_headers, json=payload)
        assert first.status_code == 400 and "MODEL_INPUT_INCOMPATIBLE" in first.json()["detail"]

        replay = client.post(f"/api/v1/uploads/{upload_id}/research-inference", headers=req_headers, json=payload)
        assert replay.status_code == 400, f"expected 400 on idempotent replay, got {replay.status_code}: {replay.text}"
        assert "MODEL_INPUT_INCOMPATIBLE" in replay.json()["detail"]

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).all()
            jobs = db.query(QueuedJob).filter(QueuedJob.file_id == upload_id).all()
            assert len(runs) == 1 and runs[0].status == EvidenceStatus.ABSTAIN
            assert len(jobs) == 1 and jobs[0].status == "FAILED" and jobs[0].last_error == "JOB_HANDLER_FAILED"


def test_evidence_synthesis_omits_spurious_job_handler_failed_when_abstain_run_exists(tmp_path, monkeypatch):
    require_model_artifacts("skin_padufes_image_classifier")
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    model_id = "skin_padufes_image_classifier"
    declared_input_type = model_inference.get_model(model_id)["supported_modalities"][0]

    with _isolated_app(tmp_path, monkeypatch, "synthesis_worker_abstain") as (client, SessionLocal, headers, case_id):
        upload_id = _upload_png(client, headers, case_id, "tiny_skin.png", _tiny_png_bytes((16, 16)))
        queued = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers=headers,
            json={"model_id": model_id, "declared_input_type": declared_input_type},
        )
        assert queued.status_code == 202, queued.text
        with SessionLocal() as worker_db:
            processed = job_queue.process_next(worker_db, "worker-synth", ["RESEARCH_MODEL_INFERENCE"])
            assert processed is not None and processed.status == "FAILED" and processed.last_error == "JOB_HANDLER_FAILED"

        synthesis = client.get(f"/api/v1/cases/{case_id}/evidence-synthesis", headers=headers)
        assert synthesis.status_code == 200, synthesis.text
        abstentions = synthesis.json()["abstentions"]
        assert len(abstentions) == 1, f"expected single ABSTAIN entry without spurious JOB_HANDLER_FAILED, got {abstentions}"
        assert abstentions[0]["status"] == "ABSTAIN"
        assert "IMAGE_QUALITY_INSUFFICIENT_DIMENSIONS" in abstentions[0]["reason"]

        # A FAILED job that never wrote a corresponding InferenceRun must still be surfaced as ERROR.
        with SessionLocal() as db:
            db.add(
                QueuedJob(
                    kind="RESEARCH_MODEL_INFERENCE",
                    status="FAILED",
                    resource="GPU",
                    case_id=case_id,
                    file_id=upload_id,
                    payload={"model_id": "gi_kvasir_v2_classifier"},
                    last_error="JOB_HANDLER_FAILED",
                )
            )
            db.commit()

        after = client.get(f"/api/v1/cases/{case_id}/evidence-synthesis", headers=headers).json()["abstentions"]
        statuses = {(a["model_id"], a["status"], a["reason"]) for a in after}
        assert ("gi_kvasir_v2_classifier", "ERROR", "JOB_HANDLER_FAILED") in statuses


def test_ct_organ_missing_file_raises_storage_error_not_ct_not_applicable(tmp_path):
    from app.services import ct_organ_research

    with pytest.raises(FileNotFoundError):
        ct_organ_research._load_checked(tmp_path / "does-not-exist.nii.gz")


def test_research_model_evaluation_includes_registry_dataset_license_fallback(tmp_path, monkeypatch):
    with _isolated_app(tmp_path, monkeypatch, "eval_license_fallback") as (client, _SessionLocal, headers, _case_id):
        resp = client.get("/api/v1/research-models/skin_padufes_image_classifier/evaluation", headers=headers)
        assert resp.status_code == 200, resp.text
        body = resp.json()
        assert "dataset_license" in body
        assert "CC BY 4.0" in (body["dataset_license"] or "")


def test_series_preflight_abstention_uses_ordered_first_slice_file_id(
    tmp_path, monkeypatch, series_registry  # noqa: F811
):
    from app.routers import modalities as modalities_router

    with _isolated_app(tmp_path, monkeypatch, "series_ordered_first") as (client, SessionLocal, headers, case_id):
        upload_ids = _upload_series(client, headers, case_id, [np.full((48, 48), 20.0, np.float32) for _ in range(2)])
        id1, id2 = upload_ids[0], upload_ids[1]
        monkeypatch.setattr(
            modalities_router,
            "load_series",
            lambda records, ref, load_pixels=True, phase=None: {
                "ordered_upload_ids": [id2, id1],
                "upload_ids": [id1, id2],
                "series_reference": "0123456789abcdef",
            },
        )
        monkeypatch.setattr(
            model_inference,
            "prepare_series",
            lambda *args, **kwargs: (_ for _ in ()).throw(
                model_inference.InferenceNotPermitted("MODEL_INPUT_INCOMPATIBLE: synthetic series axis mismatch")
            ),
        )
        resp = client.post(
            f"/api/v1/cases/{case_id}/dicom-series/research-inference",
            headers=headers,
            json={"upload_ids": [id1, id2], "model_id": SERIES_MODEL_ID, "declared_input_type": "HEAD_CT_SERIES"},
        )
        assert resp.status_code == 400 and "MODEL_INPUT_INCOMPATIBLE" in resp.json()["detail"]
        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.case_id == case_id).all()
            assert len(runs) == 1
            assert runs[0].file_id == id2
            assert runs[0].status == EvidenceStatus.ABSTAIN


def test_video_frame_analysis_corrupt_video_returns_400_and_persists_abstain(tmp_path, monkeypatch):
    require_model_artifacts("gi_kvasir_v2_classifier")
    cv2 = pytest.importorskip("cv2")
    from app.services import video_frames

    clip_path = tmp_path / "valid.avi"
    writer = cv2.VideoWriter(str(clip_path), cv2.VideoWriter_fourcc(*"MJPG"), 10.0, (64, 48))
    assert writer.isOpened()
    for _ in range(4):
        writer.write(np.full((48, 64, 3), 40, dtype=np.uint8))
    writer.release()

    with _isolated_app(tmp_path, monkeypatch, "video_corrupt_abstain") as (client, SessionLocal, headers, case_id):
        up = client.post(
            f"/api/v1/cases/{case_id}/uploads",
            headers=headers,
            data={"deidentified": "true"},
            files={"file": ("clip.avi", clip_path.read_bytes(), "video/x-msvideo")},
        )
        assert up.status_code == 201, up.text
        upload_id = up.json()["id"]

        monkeypatch.setattr(
            video_frames,
            "probe",
            lambda _plain: (_ for _ in ()).throw(video_frames.VideoError("VIDEO_CORRUPT: cannot decode video stream.")),
        )

        resp = client.post(
            f"/api/v1/uploads/{upload_id}/video-frame-analysis",
            headers=headers,
            json={"model_id": "gi_kvasir_v2_classifier", "attest_gi_endoscopy_video": True},
        )
        assert resp.status_code == 400, f"expected 400 on corrupt video, got {resp.status_code}: {resp.text}"
        assert "MODEL_INPUT_INCOMPATIBLE" in resp.json()["detail"]
        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).all()
            assert len(runs) == 1
            assert runs[0].model_name == "gi_kvasir_v2_classifier"
            assert runs[0].status == EvidenceStatus.ABSTAIN
            assert "MODEL_INPUT_INCOMPATIBLE" in (runs[0].error_message or "")
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0


def test_overlapping_error_and_abstain_idempotent_replays_do_not_cross_attribute(tmp_path, monkeypatch):
    require_model_artifacts("gi_kvasir_v2_classifier")
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    model_id = "gi_kvasir_v2_classifier"
    monkeypatch.setattr(model_inference, "check_document_photograph", lambda path: {"status": "PASSED"})
    monkeypatch.setattr(model_inference, "check_distribution", lambda model, path: {"status": "PASSED"})

    behavior = {"mode": "error"}

    def controlled_run_model(model, image_path, options=None):
        if behavior["mode"] == "error":
            raise RuntimeError("synthetic runtime failure")
        raise model_inference.InferenceNotPermitted("MODEL_INPUT_INCOMPATIBLE: synthetic corrupt raster.")

    monkeypatch.setattr(model_inference, "run_model", controlled_run_model)

    with _isolated_app(tmp_path, monkeypatch, "overlap_replay") as (client, SessionLocal, headers, case_id):
        upload_id = _upload_png(client, headers, case_id, "overlap.png", _tiny_png_bytes((64, 64)))
        payload = {"model_id": model_id, "declared_input_type": "ENDOSCOPY"}

        r_err = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers={**headers, "Idempotency-Key": "k-err"},
            json=payload,
        )
        assert r_err.status_code == 500, r_err.text

        behavior["mode"] = "abstain"
        r_abs = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers={**headers, "Idempotency-Key": "k-abs"},
            json=payload,
        )
        assert r_abs.status_code == 400 and "MODEL_INPUT_INCOMPATIBLE" in r_abs.json()["detail"]

        with SessionLocal() as db:
            runs = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).order_by(InferenceRun.id).all()
            jobs = db.query(QueuedJob).filter(QueuedJob.file_id == upload_id).order_by(QueuedJob.id).all()
            assert [r.status for r in runs] == [EvidenceStatus.ERROR, EvidenceStatus.ABSTAIN]
            err_run, abs_run = runs[0], runs[1]
            job1, job2 = jobs[0], jobs[1]
            assert job1.result_ref == {"inference_run_id": err_run.id, "run_status": "ERROR"}
            assert job2.result_ref == {"inference_run_id": abs_run.id, "run_status": "ABSTAIN"}
            # Shift job2 timestamps by 2h to simulate clock skew; exact result_ref must still resolve.
            job2.created_at = (job2.created_at or datetime(2026, 1, 1)) - timedelta(hours=2)
            job2.finished_at = (job2.finished_at or datetime(2026, 1, 1)) - timedelta(hours=2)
            db.commit()

        replay_err = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers={**headers, "Idempotency-Key": "k-err"},
            json=payload,
        )
        assert replay_err.status_code == 500, f"ERROR job replay must stay 500, got {replay_err.status_code}: {replay_err.text}"
        assert replay_err.json()["detail"] == "Research inference failed; the error state was recorded in provenance."

        replay_abs = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers={**headers, "Idempotency-Key": "k-abs"},
            json=payload,
        )
        assert replay_abs.status_code == 400 and "MODEL_INPUT_INCOMPATIBLE" in replay_abs.json()["detail"]


def test_evidence_synthesis_keeps_unlinked_prerun_failed_job_alongside_owned_abstain_run(tmp_path, monkeypatch):
    require_model_artifacts("skin_padufes_image_classifier")
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    model_id = "skin_padufes_image_classifier"
    declared_input_type = model_inference.get_model(model_id)["supported_modalities"][0]

    with _isolated_app(tmp_path, monkeypatch, "synth_owned_vs_prerun") as (client, SessionLocal, headers, case_id):
        upload_id = _upload_png(client, headers, case_id, "tiny_skin.png", _tiny_png_bytes((16, 16)))
        queued = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers=headers,
            json={"model_id": model_id, "declared_input_type": declared_input_type},
        )
        assert queued.status_code == 202, queued.text
        with SessionLocal() as worker_db:
            processed = job_queue.process_next(worker_db, "worker-owned", ["RESEARCH_MODEL_INFERENCE"])
            assert processed is not None and processed.status == "FAILED"
            assert processed.result_ref is not None

        with SessionLocal() as db:
            run = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).one()
            job_b = db.get(QueuedJob, processed.id)
            assert job_b.result_ref == {"inference_run_id": run.id, "run_status": "ABSTAIN"}
            # Inject an unlinked pre-run FAILED job with the EXACT SAME timestamp on the SAME (upload, model).
            db.add(
                QueuedJob(
                    kind="RESEARCH_MODEL_INFERENCE",
                    status="FAILED",
                    resource="GPU",
                    case_id=case_id,
                    file_id=upload_id,
                    payload={"model_id": model_id},
                    last_error="JOB_HANDLER_FAILED",
                    result_ref=None,
                    created_at=run.started_at,
                    finished_at=run.started_at,
                )
            )
            db.commit()

        abstentions = client.get(f"/api/v1/cases/{case_id}/evidence-synthesis", headers=headers).json()["abstentions"]
        statuses = {(a["model_id"], a["status"], a["reason"]) for a in abstentions}
        assert (model_id, "ABSTAIN", next(a["reason"] for a in abstentions if a["status"] == "ABSTAIN")) in statuses
        assert (model_id, "ERROR", "JOB_HANDLER_FAILED") in statuses


def test_worker_series_fallback_aligns_abstention_file_id_to_job_file_id_when_ordered_ids_missing(
    tmp_path, monkeypatch, series_registry  # noqa: F811
):
    from app.routers import modalities as modalities_router
    from app.services import job_handlers

    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    with _isolated_app(tmp_path, monkeypatch, "worker_series_fallback") as (client, SessionLocal, headers, case_id):
        upload_ids = _upload_series(client, headers, case_id, [np.full((48, 48), 20.0, np.float32) for _ in range(2)])
        id1, id2 = upload_ids[0], upload_ids[1]

        monkeypatch.setattr(
            modalities_router,
            "load_series",
            lambda records, ref, load_pixels=True, phase=None: {
                "ordered_upload_ids": [id2, id1],
                "upload_ids": [id1, id2],
                "series_reference": "0123456789abcdef",
            },
        )
        monkeypatch.setattr(model_inference, "prepare_series", lambda *args, **kwargs: None)

        queued = client.post(
            f"/api/v1/cases/{case_id}/dicom-series/research-inference",
            headers=headers,
            json={"upload_ids": [id1, id2], "model_id": SERIES_MODEL_ID, "declared_input_type": "HEAD_CT_SERIES"},
        )
        assert queued.status_code == 202, queued.text
        job_id = queued.json()["queued_job"]["id"]

        # During worker execution, ordered_upload_ids is empty; fallback must still use job.file_id (id2).
        monkeypatch.setattr(
            modalities_router,
            "load_series",
            lambda records, ref, load_pixels=True, phase=None: {
                "ordered_upload_ids": [],
                "upload_ids": [id1, id2],
                "series_reference": "0123456789abcdef",
            },
        )
        monkeypatch.setattr(
            job_handlers,
            "execute_research_inference",
            lambda *args, **kwargs: (_ for _ in ()).throw(
                model_inference.InferenceNotPermitted("MODEL_INPUT_INCOMPATIBLE: worker series fallback check")
            ),
        )

        with SessionLocal() as worker_db:
            processed = job_queue.process_next(worker_db, "worker-series-fb", ["RESEARCH_SERIES_INFERENCE"])
            assert processed is not None and processed.id == job_id
            assert processed.status == "FAILED" and processed.last_error == "JOB_HANDLER_FAILED"

        with SessionLocal() as db:
            job = db.get(QueuedJob, job_id)
            run = db.query(InferenceRun).filter(InferenceRun.case_id == case_id).one()
            assert job.file_id == id2
            assert run.file_id == id2 == job.file_id
            assert run.status == EvidenceStatus.ABSTAIN
            assert job.result_ref == {"inference_run_id": run.id, "run_status": "ABSTAIN"}

        abstentions = client.get(f"/api/v1/cases/{case_id}/evidence-synthesis", headers=headers).json()["abstentions"]
        assert len(abstentions) == 1 and abstentions[0]["status"] == "ABSTAIN"


def test_worker_series_refuses_superseded_slice(
    tmp_path, monkeypatch, series_registry  # noqa: F811
):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    with _isolated_app(tmp_path, monkeypatch, "worker_series_superseded") as (client, SessionLocal, headers, case_id):
        upload_ids = _upload_series(client, headers, case_id, [np.full((48, 48), 20.0, np.float32) for _ in range(4)])
        queued = client.post(
            f"/api/v1/cases/{case_id}/dicom-series/research-inference",
            headers=headers,
            json={"upload_ids": upload_ids, "model_id": SERIES_MODEL_ID, "declared_input_type": "HEAD_CT_SERIES"},
        )
        assert queued.status_code == 202, queued.text
        job_id = queued.json()["queued_job"]["id"]

        with SessionLocal() as db:
            rec = db.get(UploadedFile, upload_ids[1])
            rec.superseded_by_file_id = upload_ids[0]
            db.commit()

        with SessionLocal() as worker_db:
            processed = job_queue.process_next(worker_db, "worker-series-sup", ["RESEARCH_SERIES_INFERENCE"])
            assert processed is not None and processed.id == job_id
            assert processed.status == "FAILED" and processed.last_error == "JOB_HANDLER_FAILED"

        with SessionLocal() as db:
            assert db.query(Finding).filter(Finding.case_id == case_id).count() == 0
            assert (
                db.query(InferenceRun)
                .filter(InferenceRun.case_id == case_id, InferenceRun.status == EvidenceStatus.COMPLETED)
                .count()
                == 0
            )


def test_legacy_unlinked_error_replay_does_not_steal_claimed_abstain_run(tmp_path, monkeypatch):
    require_model_artifacts("gi_kvasir_v2_classifier")
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    model_id = "gi_kvasir_v2_classifier"
    monkeypatch.setattr(model_inference, "check_document_photograph", lambda path: {"status": "PASSED"})
    monkeypatch.setattr(model_inference, "check_distribution", lambda model, path: {"status": "PASSED"})

    mode = {"val": "error"}

    def controlled_run(*args, **kwargs):
        if mode["val"] == "error":
            raise RuntimeError("synthetic runtime failure")
        raise model_inference.InferenceNotPermitted("MODEL_INPUT_INCOMPATIBLE: synthetic claimed abstain")

    monkeypatch.setattr(model_inference, "run_model", controlled_run)

    with _isolated_app(tmp_path, monkeypatch, "legacy_unlinked_claim") as (client, SessionLocal, headers, case_id):
        upload_id = _upload_png(client, headers, case_id, "claim.png", _tiny_png_bytes((64, 64)))
        payload = {"model_id": model_id, "declared_input_type": "ENDOSCOPY"}

        r_err = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers={**headers, "Idempotency-Key": "k-legacy"},
            json=payload,
        )
        assert r_err.status_code == 500, r_err.text

        mode["val"] = "abstain"
        r_abs = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers={**headers, "Idempotency-Key": "k-abs"},
            json=payload,
        )
        assert r_abs.status_code == 400 and "MODEL_INPUT_INCOMPATIBLE" in r_abs.json()["detail"]

        with SessionLocal() as db:
            jobs = db.query(QueuedJob).filter(QueuedJob.file_id == upload_id).order_by(QueuedJob.id).all()
            runs = db.query(InferenceRun).filter(InferenceRun.file_id == upload_id).order_by(InferenceRun.id).all()
            assert len(jobs) == 2 and len(runs) == 2
            job_legacy, job_abs = jobs[0], jobs[1]
            abs_run = runs[1]
            assert job_abs.result_ref == {"inference_run_id": abs_run.id, "run_status": "ABSTAIN"}
            # Strip result_ref on job_legacy and move its timestamps right onto abs_run (after job_legacy originally ran).
            job_legacy.result_ref = None
            job_legacy.created_at = abs_run.started_at
            job_legacy.finished_at = abs_run.started_at
            db.commit()

        replay_legacy = client.post(
            f"/api/v1/uploads/{upload_id}/research-inference",
            headers={**headers, "Idempotency-Key": "k-legacy"},
            json=payload,
        )
        assert replay_legacy.status_code == 500, f"expected 500 for unlinked legacy ERROR job, got {replay_legacy.status_code}: {replay_legacy.text}"
        assert replay_legacy.json()["detail"] == "Research inference failed; the error state was recorded in provenance."


def test_abstention_for_failed_job_enforces_case_boundary_on_result_ref(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.routers.research_models import _abstention_for_failed_job

    with _isolated_app(tmp_path, monkeypatch, "case_boundary_ref") as (client, SessionLocal, headers, case1_id):
        upload1_id = _upload_png(client, headers, case1_id, "case1.png", _tiny_png_bytes((32, 32)))
        with SessionLocal() as db:
            user = db.query(User).first()
            case2 = Case(pseudonymous_id="SYNTH-case2", created_by_id=user.id)
            db.add(case2)
            db.commit()
            db.refresh(case2)
            run2 = model_inference.record_abstention(
                db, db.get(UploadedFile, upload1_id), "gi_kvasir_v2_classifier", "MODEL_INPUT_INCOMPATIBLE: synthetic cross-case", user
            )
            # Force run2 onto case2 to test case_id defense-in-depth inside _abstention_for_failed_job
            run2.case_id = case2.id
            db.commit()
            job_case1 = SimpleNamespace(
                id=999,
                case_id=case1_id,
                file_id=upload1_id,
                result_ref={"inference_run_id": run2.id, "run_status": "ABSTAIN"},
                created_at=run2.started_at,
                finished_at=run2.started_at,
            )
            resolved = _abstention_for_failed_job(
                db, upload1_id, "gi_kvasir_v2_classifier", job_case1, created=False, prior_run_id=0
            )
            assert resolved is None


def test_evidence_synthesis_ignores_cross_file_or_cross_model_result_ref_pointer(tmp_path, monkeypatch):
    model_a = "gi_kvasir_v2_classifier"
    model_b = "skin_padufes_image_classifier"

    with _isolated_app(tmp_path, monkeypatch, "synth_cross_ptr") as (client, SessionLocal, headers, case_id):
        up1_id = _upload_png(client, headers, case_id, "u1.png", _tiny_png_bytes((32, 32)))
        up2_id = _upload_png(client, headers, case_id, "u2.png", _tiny_png_bytes((40, 40)))
        assert up1_id != up2_id
        with SessionLocal() as db:
            user = db.query(User).first()
            u1 = db.get(UploadedFile, up1_id)
            run1 = model_inference.record_abstention(db, u1, model_a, "MODEL_INPUT_INCOMPATIBLE: u1 only", user)
            # Cross-file pointer (belongs to u2, points to run1 on u1)
            db.add(
                QueuedJob(
                    kind="RESEARCH_MODEL_INFERENCE",
                    status="FAILED",
                    resource="GPU",
                    case_id=case_id,
                    file_id=up2_id,
                    payload={"model_id": model_a},
                    last_error="JOB_HANDLER_FAILED",
                    result_ref={"inference_run_id": run1.id, "run_status": "ABSTAIN"},
                    created_at=run1.started_at,
                    finished_at=run1.started_at,
                )
            )
            # Cross-model pointer (same file u1, different model_b, points to run1 for model_a)
            db.add(
                QueuedJob(
                    kind="RESEARCH_MODEL_INFERENCE",
                    status="FAILED",
                    resource="GPU",
                    case_id=case_id,
                    file_id=up1_id,
                    payload={"model_id": model_b},
                    last_error="JOB_HANDLER_FAILED",
                    result_ref={"inference_run_id": run1.id, "run_status": "ABSTAIN"},
                    created_at=run1.started_at,
                    finished_at=run1.started_at,
                )
            )
            db.commit()

        abstentions = client.get(f"/api/v1/cases/{case_id}/evidence-synthesis", headers=headers).json()["abstentions"]
        summary = {(a["upload_id"], a["model_id"], a["status"]) for a in abstentions}
        assert (up1_id, model_a, "ABSTAIN") in summary
        assert (up2_id, model_a, "ERROR") in summary
        assert (up1_id, model_b, "ERROR") in summary


def test_research_inference_and_ct_organ_refuse_superseded_upload(tmp_path, monkeypatch):
    import gzip
    from app.services import ct_organ_research

    monkeypatch.setattr(
        ct_organ_research,
        "availability",
        lambda: {"available": True, "fast": True, "full_resolution": True},
    )
    with _isolated_app(tmp_path, monkeypatch, "superseded_single") as (client, SessionLocal, headers, case_id):
        png_id = _upload_png(client, headers, case_id, "old.png", _tiny_png_bytes((64, 64)))
        nii_resp = client.post(
            f"/api/v1/cases/{case_id}/uploads",
            headers=headers,
            data={"deidentified": "true"},
            files={"file": ("old.nii.gz", gzip.compress(b"not-a-valid-nifti"), "application/gzip")},
        )
        assert nii_resp.status_code == 201, nii_resp.text
        nii_id = nii_resp.json()["id"]

        with SessionLocal() as db:
            db.get(UploadedFile, png_id).superseded_by_file_id = nii_id
            db.get(UploadedFile, nii_id).superseded_by_file_id = png_id
            db.commit()

        r_png = client.post(
            f"/api/v1/uploads/{png_id}/research-inference",
            headers=headers,
            json={"model_id": "gi_kvasir_v2_classifier", "declared_input_type": "ENDOSCOPY"},
        )
        assert r_png.status_code == 400, f"expected 400 on superseded PNG, got {r_png.status_code}: {r_png.text}"

        r_nii = client.post(
            f"/api/v1/uploads/{nii_id}/ct-organ-segmentation",
            headers=headers,
            json={"fast": True, "attest_ct_volume": True},
        )
        assert r_nii.status_code == 400, f"expected 400 on superseded NIfTI, got {r_nii.status_code}: {r_nii.text}"
        assert "superseded" in r_nii.json()["detail"].lower()


def test_worker_handlers_reject_cross_case_file_mismatch(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from app.services import job_handlers
    from app.services.analysis_runner import AnalysisNotPermitted

    with _isolated_app(tmp_path, monkeypatch, "worker_cross_case") as (client, SessionLocal, headers, case1_id):
        up1_id = _upload_png(client, headers, case1_id, "c1.png", _tiny_png_bytes((32, 32)))
        with SessionLocal() as db:
            user = db.query(User).first()
            case2 = Case(pseudonymous_id="SYNTH-worker-c2", created_by_id=user.id)
            db.add(case2)
            db.commit()
            db.refresh(case2)
            ctx = SimpleNamespace(progress=lambda *args, **kwargs: None)
            snap_model = SimpleNamespace(
                id=1,
                case_id=case2.id,
                file_id=up1_id,
                requested_by_id=user.id,
                payload={"model_id": "gi_kvasir_v2_classifier", "declared_input_type": "ENDOSCOPY"},
            )
            snap_ct = SimpleNamespace(
                id=2,
                case_id=case2.id,
                file_id=up1_id,
                requested_by_id=user.id,
                payload={"fast": True},
            )
            with pytest.raises(AnalysisNotPermitted):
                job_handlers.research_model_inference(db, snap_model, ctx)
            with pytest.raises(AnalysisNotPermitted):
                job_handlers.ct_organ_segmentation(db, snap_ct, ctx)
