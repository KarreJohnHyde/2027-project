"""Regression tests for upload association lifecycle and modality/series error contracts.

Covers five concrete backend integrity and error-handling defects:
1. PATCH /uploads/{id}/association must refuse re-associating a withdrawn upload (409).
2. PATCH /uploads/{id}/association must refuse re-associating a superseded upload (409).
3. DICOM series assembly must refuse superseded uploads even if is_associated is forced true (409).
4. DICOM series loading must preserve HTTPException storage/crypto errors instead of masking them as 422.
5. GET /uploads/{id}/wsi/region on non-imaging uploads must return 400 (not 500), and
   GET /uploads/{id}/pages/1/film-assessment on corrupt PDFs must return 422 (not 500).
"""

from __future__ import annotations

from fastapi import HTTPException

from app.models.entities import Case, UploadedFile
from app.services import upload_store
from tests.conftest import get_auth_headers


def _upload(client, case_id: int, user, content: bytes, name: str, content_type: str) -> dict:
    response = client.post(
        f"/api/v1/cases/{case_id}/uploads",
        headers=get_auth_headers(user),
        files={"file": (name, content, content_type)},
        data={"deidentified": "true"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def test_withdrawn_and_superseded_files_cannot_be_reassociated(client, db_session, test_users):
    owner = test_users["clinician_a"]
    case = Case(pseudonymous_id="ASSOC-GUARD-TEST", created_by_id=owner.id)
    db_session.add(case)
    db_session.commit()

    # Active upload can still be unassociated and re-associated cleanly.
    active = _upload(client, case.id, owner, b"Haemoglobin 13.5 g/dL\n", "active.txt", "text/plain")
    off = client.patch(
        f"/api/v1/uploads/{active['id']}/association",
        headers=get_auth_headers(owner),
        json={"is_associated": False, "association_notes": "Temporarily excluded"},
    )
    assert off.status_code == 200 and off.json()["is_associated"] is False
    on = client.patch(
        f"/api/v1/uploads/{active['id']}/association",
        headers=get_auth_headers(owner),
        json={"is_associated": True, "association_notes": "Confirmed relevant"},
    )
    assert on.status_code == 200 and on.json()["is_associated"] is True

    # Withdrawn upload must reject is_associated=True with 409 FILE_WITHDRAWN.
    withdrawn_upload = _upload(client, case.id, owner, b"Creatinine 0.9 mg/dL\n", "withdraw.txt", "text/plain")
    wd = client.request(
        "DELETE",
        f"/api/v1/uploads/{withdrawn_upload['id']}",
        headers=get_auth_headers(owner),
        json={"reason": "Wrong patient upload"},
    )
    assert wd.status_code == 200 and wd.json()["is_associated"] is False
    resurrect_wd = client.patch(
        f"/api/v1/uploads/{withdrawn_upload['id']}/association",
        headers=get_auth_headers(owner),
        json={"is_associated": True},
    )
    assert resurrect_wd.status_code == 409, resurrect_wd.text
    assert resurrect_wd.json()["detail"]["code"] == "FILE_WITHDRAWN"
    db_session.expire_all()
    assert db_session.get(UploadedFile, withdrawn_upload["id"]).is_associated is False

    # Superseded upload must reject is_associated=True with 409 FILE_SUPERSEDED.
    v1 = _upload(client, case.id, owner, b"Platelets 210 x10^9/L\n", "report-v1.txt", "text/plain")
    v2_resp = client.post(
        f"/api/v1/uploads/{v1['id']}/versions",
        headers=get_auth_headers(owner),
        files={"file": ("report-v2.txt", b"Platelets 225 x10^9/L\n", "text/plain")},
        data={"deidentified": "true", "reason": "Corrected lab copy"},
    )
    assert v2_resp.status_code == 201, v2_resp.text
    v2 = v2_resp.json()

    resurrect_sup = client.patch(
        f"/api/v1/uploads/{v1['id']}/association",
        headers=get_auth_headers(owner),
        json={"is_associated": True},
    )
    assert resurrect_sup.status_code == 409, resurrect_sup.text
    assert resurrect_sup.json()["detail"]["code"] == "FILE_SUPERSEDED"
    assert resurrect_sup.json()["detail"]["latest_successor_id"] == v2["id"]
    db_session.expire_all()
    assert db_session.get(UploadedFile, v1["id"]).is_associated is False


def test_dicom_series_rejects_superseded_upload_and_preserves_storage_http_errors(client, db_session, test_users, monkeypatch):
    owner = test_users["clinician_a"]
    case = Case(pseudonymous_id="SERIES-GUARD-TEST", created_by_id=owner.id)
    db_session.add(case)
    db_session.commit()

    f1 = _upload(client, case.id, owner, b"slice-one-placeholder\n", "s1.txt", "text/plain")
    f2 = _upload(client, case.id, owner, b"slice-two-placeholder\n", "s2.txt", "text/plain")
    v2_resp = client.post(
        f"/api/v1/uploads/{f1['id']}/versions",
        headers=get_auth_headers(owner),
        files={"file": ("s1-v2.txt", b"slice-one-replacement\n", "text/plain")},
        data={"deidentified": "true", "reason": "Replacement"},
    )
    assert v2_resp.status_code == 201

    # Even if a legacy/corrupted row still had is_associated=True alongside superseded_by_file_id,
    # series_records must refuse it as UPLOADS_NOT_CASE_BOUND (409).
    row = db_session.get(UploadedFile, f1["id"])
    row.is_associated = True
    db_session.commit()

    sup_resp = client.post(
        f"/api/v1/cases/{case.id}/dicom-series/assemble",
        headers=get_auth_headers(owner),
        json={"upload_ids": [f1["id"], f2["id"]]},
    )
    assert sup_resp.status_code == 409, sup_resp.text
    assert sup_resp.json()["detail"]["code"] == "UPLOADS_NOT_CASE_BOUND"
    assert f1["id"] in sup_resp.json()["detail"]["upload_ids"]

    # Storage outage (503 HTTPException from upload_store.materialize) must NOT be masked as 422.
    f3 = _upload(client, case.id, owner, b"slice-three-placeholder\n", "s3.txt", "text/plain")

    def _boom(_path):
        raise HTTPException(status_code=503, detail="OBJECT_STORE_UNAVAILABLE")

    monkeypatch.setattr(upload_store, "materialize", _boom)
    outage_resp = client.post(
        f"/api/v1/cases/{case.id}/dicom-series/assemble",
        headers=get_auth_headers(owner),
        json={"upload_ids": [f2["id"], f3["id"]]},
    )
    assert outage_resp.status_code == 503, outage_resp.text
    assert outage_resp.json()["detail"] == "OBJECT_STORE_UNAVAILABLE"


def test_wsi_region_and_corrupt_pdf_film_endpoints_return_typed_4xx_not_500(client, db_session, test_users):
    owner = test_users["clinician_a"]
    case = Case(pseudonymous_id="MODALITY-4XX-TEST", created_by_id=owner.id)
    db_session.add(case)
    db_session.commit()

    txt = _upload(client, case.id, owner, b"Not a whole slide image\n", "note.txt", "text/plain")
    wsi_resp = client.get(
        f"/api/v1/uploads/{txt['id']}/wsi/region?level=0&x=0&y=0&width=64&height=64",
        headers=get_auth_headers(owner),
    )
    assert wsi_resp.status_code == 400, wsi_resp.text
    assert wsi_resp.json()["detail"] == "NOT_A_WHOLE_SLIDE_IMAGE"

    # A corrupt PDF (valid %PDF- header so upload magic check passes, invalid body so pdfium fails).
    bad_pdf = _upload(client, case.id, owner, b"%PDF-1.4\ncorrupt-truncated-body", "corrupt.pdf", "application/pdf")
    film_resp = client.get(
        f"/api/v1/uploads/{bad_pdf['id']}/pages/1/film-assessment",
        headers=get_auth_headers(owner),
    )
    assert film_resp.status_code == 422, film_resp.text
    assert "PDF_UNREADABLE" in str(film_resp.json()["detail"])


def test_beat_and_survival_refusals_record_audit_events(client, db_session, test_users):
    from app.models.entities import AuditEvent

    owner = test_users["clinician_a"]
    beat_resp = client.post(
        "/api/v1/research-models/ecg_mitbih_beat_classifier/annotated-beat-inference",
        headers=get_auth_headers(owner),
        json={
            "samples_mv": [0.0] * 256,
            "previous_rr_s": 0.8,
            "next_rr_s": 0.8,
            "local_mean_rr_s": 0.8,
            "reference_annotations_confirmed": True,
            "lead": "MLII",
            "sampling_rate_hz": 360,
        },
    )
    assert beat_resp.status_code == 400
    assert (
        db_session.query(AuditEvent)
        .filter_by(action="ANNOTATED_BEAT_RESEARCH_INFERENCE_REFUSED", resource_id="ecg_mitbih_beat_classifier")
        .first()
        is not None
    )

    surv_resp = client.post(
        "/api/v1/research-models/heart_failure_survival_cox/survival-inference",
        headers=get_auth_headers(owner),
        json={"values": {"age": 65.0}, "population_confirmed": True},
    )
    assert surv_resp.status_code == 400
    assert (
        db_session.query(AuditEvent)
        .filter_by(action="SURVIVAL_RESEARCH_INFERENCE_REFUSED", resource_id="heart_failure_survival_cox")
        .first()
        is not None
    )
