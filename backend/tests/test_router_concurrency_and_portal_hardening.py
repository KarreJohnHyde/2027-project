"""TDD regression tests for router concurrency IntegrityError handling and portal document hardening.

1. Portal document download quotes unsafe filename characters, excludes superseded rows even if
   still associated, and returns 404 without logging PORTAL_DOCUMENT_DOWNLOADED when bytes are missing.
2. Concurrent CorrectionDecision unique collision returns 409 CORRECTION_ALREADY_DECIDED (not 500).
3. Concurrent Case pseudonymous_id collision returns 400 (not 500).
4. Concurrent CaseMembership, Caregiver, and AnatomicalAsset seed IntegrityError races degrade cleanly.
"""

from __future__ import annotations

from pathlib import Path

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entities import (
    AnatomicalAsset,
    AuditEvent,
    Case,
    CaseMembership,
    CorrectionDecision,
    Finding,
    UploadedFile,
    User,
    UserRole,
    VerificationStatus,
)
from app.services.auth import get_password_hash
from tests.conftest import get_auth_headers


def _create_public_user(db_session: Session, username: str) -> User:
    user = User(
        username=username,
        email=f"{username}@test.medtwin",
        hashed_password=get_password_hash("PersonalPass1!"),
        full_name="Synthetic Public User",
        role=UserRole.PUBLIC,
        verification_status=VerificationStatus.UNVERIFIED,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    return user


def test_portal_download_missing_file_returns_404_without_false_audit_and_quotes_filename(
    client, db_session,
):
    patient_user = _create_public_user(db_session, "portal_harden_user")
    headers = get_auth_headers(patient_user)

    case_resp = client.post("/api/v1/portal/cases", headers=headers)
    assert case_resp.status_code == 201, case_resp.text
    case_id = case_resp.json()["case_id"]

    up1 = client.post(
        f"/api/v1/portal/cases/{case_id}/documents",
        files={"file": ("report-v1.txt", b"Hemoglobin 13.5 g/dL\n", "text/plain")},
        data={"deidentified": "true"},
        headers=headers,
    )
    assert up1.status_code == 201, up1.text
    file1_id = up1.json()["id"]

    up2 = client.post(
        f"/api/v1/portal/cases/{case_id}/documents",
        files={"file": ("report-v2.txt", b"Hemoglobin 13.8 g/dL\n", "text/plain")},
        data={"deidentified": "true"},
        headers=headers,
    )
    assert up2.status_code == 201, up2.text
    file2_id = up2.json()["id"]

    # Superseded files must be excluded from portal listing and download even if is_associated is still True.
    row1 = db_session.get(UploadedFile, file1_id)
    row1.superseded_by_file_id = file2_id
    row1.is_associated = True
    row2 = db_session.get(UploadedFile, file2_id)
    row2.filename = 'lab "quoted" report.txt'
    db_session.commit()

    listed = client.get(f"/api/v1/portal/cases/{case_id}", headers=headers)
    assert listed.status_code == 200, listed.text
    assert [doc["id"] for doc in listed.json()["documents"]] == [file2_id]

    sup_dl = client.get(f"/api/v1/portal/cases/{case_id}/documents/{file1_id}", headers=headers)
    assert sup_dl.status_code == 404

    # Unsafe filename quotes must be URL-encoded in Content-Disposition.
    quoted_dl = client.get(f"/api/v1/portal/cases/{case_id}/documents/{file2_id}", headers=headers)
    assert quoted_dl.status_code == 200
    assert quoted_dl.headers["content-disposition"] == 'attachment; filename="lab%20%22quoted%22%20report.txt"'

    # Missing stored bytes must return 404 and must NOT record PORTAL_DOCUMENT_DOWNLOADED.
    before_count = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "PORTAL_DOCUMENT_DOWNLOADED")
        .count()
    )
    Path(row2.file_path).unlink(missing_ok=True)
    missing_dl = client.get(f"/api/v1/portal/cases/{case_id}/documents/{file2_id}", headers=headers)
    assert missing_dl.status_code == 404
    after_count = (
        db_session.query(AuditEvent)
        .filter(AuditEvent.action == "PORTAL_DOCUMENT_DOWNLOADED")
        .count()
    )
    assert after_count == before_count


def _setup_review_for_decision(client, db_session, test_users, suffix: str):
    proposer = test_users["clinician_a"]
    decider = test_users["clinician_b"]
    proposer_headers = get_auth_headers(proposer)
    decider_headers = get_auth_headers(decider)

    case_resp = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": f"CASE-RACE-CORRECTION-{suffix}"},
        headers=proposer_headers,
    )
    assert case_resp.status_code == 201, case_resp.text
    case_id = case_resp.json()["id"]
    client.post(
        f"/api/v1/cases/{case_id}/members",
        json={"username": decider.username, "role": "EDITOR"},
        headers=proposer_headers,
    )

    up_resp = client.post(
        f"/api/v1/cases/{case_id}/uploads",
        files={"file": (f"race-review-{suffix}.txt", b"No pleural effusion.", "text/plain")},
        data={"deidentified": "true", "is_associated": "true"},
        headers=proposer_headers,
    )
    assert up_resp.status_code == 201, up_resp.text
    job_resp = client.post(
        f"/api/v1/uploads/{up_resp.json()['id']}/analysis-jobs",
        headers=proposer_headers,
    )
    assert job_resp.status_code == 201, job_resp.text
    finding_id = job_resp.json()["findings"][0]["id"]
    finding = db_session.get(Finding, finding_id)
    stmt_id = finding.report_statements[0].id

    mod_resp = client.post(
        f"/api/v1/reviews/{finding_id}",
        json={
            "review_status": "MODIFIED",
            "reviewer_comments": "Synthetic correction race fixture",
            "correction_payload": {
                "schema_version": "1.0",
                "status": "PROPOSED_NOT_APPLIED",
                "entity_corrections": [
                    {
                        "target_statement_id": stmt_id,
                        "action": "AMEND",
                        "corrected_entity": "Trace effusion",
                    }
                ],
                "measurement_corrections": [],
            },
        },
        headers=proposer_headers,
    )
    assert mod_resp.status_code == 201, mod_resp.text
    return mod_resp.json()["id"], decider, decider_headers


def test_decide_correction_handles_concurrent_integrity_error_as_409(
    client, db_session, test_users, monkeypatch,
):
    review_id, decider, decider_headers = _setup_review_for_decision(client, db_session, test_users, "DUP")
    decider_id = decider.id

    orig_commit = Session.commit
    orig_rollback = Session.rollback
    state = {"tripped": False, "inject": False}

    def _race_commit(self):
        if not state["tripped"] and any(isinstance(obj, CorrectionDecision) for obj in self.new):
            state["tripped"] = True
            state["inject"] = True
            raise IntegrityError("INSERT INTO correction_decisions", {}, Exception("UNIQUE constraint failed"))
        return orig_commit(self)

    def _race_rollback(self):
        res = orig_rollback(self)
        if state["inject"]:
            state["inject"] = False
            self.execute(text("PRAGMA foreign_keys = OFF"))
            self.add(
                CorrectionDecision(
                    review_id=review_id,
                    decided_by_id=decider_id,
                    decision="APPROVED",
                    rationale="Rival concurrent decision.",
                )
            )
            self.flush()
        return res

    monkeypatch.setattr(Session, "commit", _race_commit)
    monkeypatch.setattr(Session, "rollback", _race_rollback)
    try:
        raced = client.post(
            f"/api/v1/reviews/corrections/{review_id}/decision",
            json={"decision": "APPROVED", "rationale": "Concurrent decision race check."},
            headers=decider_headers,
        )
        assert raced.status_code == 409, raced.text
        assert raced.json()["detail"]["code"] == "CORRECTION_ALREADY_DECIDED"
    finally:
        monkeypatch.undo()
        db_session.rollback()
        db_session.connection().exec_driver_sql("PRAGMA foreign_keys = ON")
        db_session.rollback()


def test_decide_correction_unrelated_integrity_error_stays_500(
    client, db_session, test_users, monkeypatch,
):
    review_id, _decider, decider_headers = _setup_review_for_decision(client, db_session, test_users, "OTHER")
    orig_commit = Session.commit
    state = {"tripped": False}

    def _race_commit(self):
        if not state["tripped"] and any(isinstance(obj, CorrectionDecision) for obj in self.new):
            state["tripped"] = True
            raise IntegrityError("INSERT INTO correction_decisions", {}, Exception("NOT NULL constraint failed"))
        return orig_commit(self)

    monkeypatch.setattr(Session, "commit", _race_commit)
    other_err = client.post(
        f"/api/v1/reviews/corrections/{review_id}/decision",
        json={"decision": "APPROVED", "rationale": "Unrelated constraint error check."},
        headers=decider_headers,
    )
    assert other_err.status_code == 500, other_err.text


def test_create_case_handles_concurrent_duplicate_pseudonymous_id_as_400(
    client, test_users, monkeypatch,
):
    owner = test_users["clinician_a"]
    owner_id = owner.id
    owner_headers = get_auth_headers(owner)
    orig_commit = Session.commit
    orig_rollback = Session.rollback
    state = {"tripped": False, "inject": False}

    def _race_commit(self):
        if not state["tripped"] and any(isinstance(obj, Case) for obj in self.new):
            state["tripped"] = True
            state["inject"] = True
            raise IntegrityError("INSERT INTO cases", {}, Exception("UNIQUE constraint failed: cases.pseudonymous_id"))
        return orig_commit(self)

    def _race_rollback(self):
        res = orig_rollback(self)
        if state["inject"]:
            state["inject"] = False
            self.add(Case(pseudonymous_id="CASE-RACE-DUP", created_by_id=None))
            self.flush()
        return res

    monkeypatch.setattr(Session, "commit", _race_commit)
    monkeypatch.setattr(Session, "rollback", _race_rollback)
    resp = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": "CASE-RACE-DUP"},
        headers=owner_headers,
    )
    assert resp.status_code == 400, resp.text
    assert "already exists" in resp.json()["detail"]


def test_create_case_unrelated_integrity_error_stays_500(
    client, test_users, monkeypatch,
):
    owner_headers = get_auth_headers(test_users["clinician_a"])
    orig_commit = Session.commit
    state = {"tripped": False}

    def _race_commit(self):
        if not state["tripped"] and any(isinstance(obj, Case) for obj in self.new):
            state["tripped"] = True
            raise IntegrityError("INSERT INTO cases", {}, Exception("NOT NULL constraint failed"))
        return orig_commit(self)

    monkeypatch.setattr(Session, "commit", _race_commit)
    other_err = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": "CASE-OTHER-ERR"},
        headers=owner_headers,
    )
    assert other_err.status_code == 500, other_err.text


def test_membership_caregiver_and_anatomy_seed_handle_concurrent_integrity_errors(
    client, db_session, test_users, monkeypatch,
):
    owner = test_users["clinician_a"]
    other = test_users["clinician_b"]
    owner_headers = get_auth_headers(owner)

    case_resp = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": "CASE-RACE-MEMBERS"},
        headers=owner_headers,
    )
    assert case_resp.status_code == 201, case_resp.text
    case_id = case_resp.json()["id"]

    orig_commit = Session.commit
    member_tripped = {"done": False}

    def _race_member_commit(self):
        if not member_tripped["done"] and any(isinstance(obj, CaseMembership) for obj in self.new):
            member_tripped["done"] = True
            raise IntegrityError("INSERT INTO case_memberships", {}, Exception("UNIQUE constraint failed"))
        return orig_commit(self)

    monkeypatch.setattr(Session, "commit", _race_member_commit)
    mem_resp = client.post(
        f"/api/v1/cases/{case_id}/members",
        json={"username": other.username, "role": "VIEWER"},
        headers=owner_headers,
    )
    assert mem_resp.status_code == 409, mem_resp.text

    # Portal caregiver add IntegrityError recovery -> 409 rather than unhandled 500.
    patient = _create_public_user(db_session, "race_portal_patient")
    caregiver = _create_public_user(db_session, "race_portal_caregiver")
    patient_headers = get_auth_headers(patient)
    pcase_id = client.post("/api/v1/portal/cases", headers=patient_headers).json()["case_id"]
    caregiver_tripped = {"done": False}

    def _race_caregiver_commit(self):
        if not caregiver_tripped["done"] and any(isinstance(obj, CaseMembership) for obj in self.new):
            caregiver_tripped["done"] = True
            raise IntegrityError("INSERT INTO case_memberships", {}, Exception("UNIQUE constraint failed"))
        return orig_commit(self)

    monkeypatch.setattr(Session, "commit", _race_caregiver_commit)
    cg_resp = client.post(
        f"/api/v1/portal/cases/{pcase_id}/caregivers",
        json={"username": caregiver.username},
        headers=patient_headers,
    )
    assert cg_resp.status_code == 409, cg_resp.text

    # Anatomy asset seeding race -> rolls back cleanly and returns 200 list.
    anatomy_tripped = {"done": False}

    def _race_anatomy_commit(self):
        if not anatomy_tripped["done"] and any(isinstance(obj, AnatomicalAsset) for obj in self.new):
            anatomy_tripped["done"] = True
            raise IntegrityError("INSERT INTO anatomical_assets", {}, Exception("UNIQUE constraint failed"))
        return orig_commit(self)

    monkeypatch.setattr(Session, "commit", _race_anatomy_commit)
    anat_resp = client.get("/api/v1/assets/anatomy", headers=owner_headers)
    assert anat_resp.status_code == 200, anat_resp.text
    assert isinstance(anat_resp.json(), list)
