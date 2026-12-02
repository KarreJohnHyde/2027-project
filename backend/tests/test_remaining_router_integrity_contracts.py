"""RED/GREEN TDD contracts for remaining router IntegrityError handlers across PG and SQLite."""

from __future__ import annotations

import hashlib

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entities import (
    AnatomicalAsset,
    Case,
    CaseMembership,
    ReviewedDemographics,
    UploadedFile,
    User,
    UserRole,
    VerificationStatus,
)
from app.models.research_lab import ResearchArtifact, ResearchDecision
from app.services.auth import get_password_hash
from tests.conftest import get_auth_headers


class _FakePgDiag:
    def __init__(self, constraint_name: str | None) -> None:
        self.constraint_name = constraint_name


class _FakePgOrig(Exception):
    def __init__(self, sqlstate: str, constraint_name: str | None = None, message: str = "") -> None:
        super().__init__(message or f"pg sqlstate={sqlstate} constraint={constraint_name}")
        self.sqlstate = sqlstate
        self.diag = _FakePgDiag(constraint_name)


def _create_public_user(db_session: Session, username: str) -> User:
    user = User(
        username=username,
        email=f"{username}@test.medtwin",
        hashed_password=get_password_hash("Synthetic" + "Pass" + "987!"),
        full_name="Synthetic Public User",
        role=UserRole.PUBLIC,
        verification_status=VerificationStatus.UNVERIFIED,
        is_active=True,
    )
    db_session.add(user)
    db_session.commit()
    return user


def _inject_commit_error(monkeypatch, target_cls, orig_exc: BaseException, fn):
    orig_commit = Session.commit
    tripped = {"done": False}

    def _commit(self):
        if not tripped["done"] and any(isinstance(obj, target_cls) for obj in self.new):
            tripped["done"] = True
            raise IntegrityError("INSERT", {}, orig_exc)
        return orig_commit(self)

    monkeypatch.setattr(Session, "commit", _commit)
    try:
        return fn()
    finally:
        monkeypatch.setattr(Session, "commit", orig_commit)


def _inject_flush_error(monkeypatch, target_cls, orig_exc: BaseException, fn):
    orig_flush = Session.flush
    tripped = {"done": False}

    def _flush(self, objects=None):
        if not tripped["done"] and any(isinstance(obj, target_cls) for obj in self.new):
            tripped["done"] = True
            raise IntegrityError("SAVEPOINT FLUSH", {}, orig_exc)
        return orig_flush(self, objects=objects)

    monkeypatch.setattr(Session, "flush", _flush)
    try:
        return fn()
    finally:
        monkeypatch.setattr(Session, "flush", orig_flush)


@pytest.mark.parametrize(
    ("orig_exc", "expected_status"),
    [
        (_FakePgOrig("23505", "uq_demographics_case_revision"), 409),
        (_FakePgOrig("23505", "ix_unrelated_unique"), 500),
        (_FakePgOrig("23503", "fk_unrelated"), 500),
        (Exception("NOT NULL constraint failed: reviewed_demographics.reason"), 500),
    ],
)
def test_demographics_integrity_error_distinguishes_revision_conflict_from_unrelated_errors(
    client, test_users, monkeypatch, orig_exc, expected_status: int,
):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": f"CASE-DEMO-INT-{expected_status}"},
        headers=headers,
    ).json()["id"]

    resp = _inject_flush_error(
        monkeypatch,
        ReviewedDemographics,
        orig_exc,
        lambda: client.post(
            f"/api/v1/cases/{case_id}/demographics",
            headers=headers,
            json={
                "expected_revision": 0,
                "sex": "F",
                "date_of_birth": None,
                "source_file_id": None,
                "reason": "Reviewer attested context for race check.",
            },
        ),
    )
    assert resp.status_code == expected_status, resp.text


@pytest.mark.parametrize(
    ("orig_exc", "expected_status"),
    [
        (_FakePgOrig("23505", "uq_research_lab_reservation"), 409),
        (_FakePgOrig("23505", "ix_unrelated_unique"), 500),
        (_FakePgOrig("23503", "fk_unrelated"), 500),
    ],
)
def test_research_lab_create_integrity_error_distinguishes_reservation_conflict(
    client, db_session, test_users, monkeypatch, orig_exc, expected_status: int,
):
    owner = test_users["clinician_a"]
    headers = get_auth_headers(owner)
    case_id = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": f"CASE-RLAB-CREATE-{expected_status}"},
        headers=headers,
    ).json()["id"]
    up = client.post(
        f"/api/v1/cases/{case_id}/uploads",
        headers=headers,
        files={"file": ("lab-src.txt", b"Hemoglobin 13.4 g/dL\n", "text/plain")},
        data={"deidentified": "true"},
    )
    assert up.status_code == 201, up.text
    upload_id = up.json()["id"]

    resp = _inject_flush_error(
        monkeypatch,
        ResearchArtifact,
        orig_exc,
        lambda: client.post(
            f"/api/v1/cases/{case_id}/research-lab/records",
            headers=headers,
            json={
                "kind": "evidence_snapshot",
                "title": "Synthetic reservation check",
                "source_ids": [upload_id],
                "purpose": "summary",
            },
        ),
    )
    assert resp.status_code == expected_status, resp.text
    if expected_status == 409:
        assert resp.json()["detail"] == "RESEARCH_REPLAY_OR_CONCURRENT_DUPLICATE"


@pytest.mark.parametrize(
    ("orig_exc", "expected_status"),
    [
        (_FakePgOrig("23505", "uq_research_lab_decision"), 409),
        (_FakePgOrig("23505", "ix_unrelated_unique"), 500),
        (_FakePgOrig("23503", "fk_unrelated"), 500),
    ],
)
def test_research_lab_decision_integrity_error_distinguishes_decision_conflict(
    client, test_users, monkeypatch, orig_exc, expected_status: int,
):
    owner = test_users["clinician_a"]
    decider = test_users["clinician_b"]
    headers_a = get_auth_headers(owner)
    headers_b = get_auth_headers(decider)
    case_id = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": f"CASE-RLAB-DEC-{expected_status}"},
        headers=headers_a,
    ).json()["id"]
    assert client.post(
        f"/api/v1/cases/{case_id}/members",
        json={"username": decider.username, "role": "EDITOR"},
        headers=headers_a,
    ).status_code == 201
    up = client.post(
        f"/api/v1/cases/{case_id}/uploads",
        headers=headers_a,
        files={"file": ("lab-dec.txt", b"Hemoglobin 13.4 g/dL\n", "text/plain")},
        data={"deidentified": "true"},
    )
    assert up.status_code == 201, up.text
    rec = client.post(
        f"/api/v1/cases/{case_id}/research-lab/records",
        headers=headers_a,
        json={
            "kind": "evidence_snapshot",
            "title": "Synthetic decision check",
            "source_ids": [up.json()["id"]],
            "purpose": "summary",
        },
    )
    assert rec.status_code == 201, rec.text
    artifact_id = rec.json()["id"]

    resp = _inject_commit_error(
        monkeypatch,
        ResearchDecision,
        orig_exc,
        lambda: client.post(
            f"/api/v1/cases/{case_id}/research-lab/records/{artifact_id}/decision",
            headers=headers_b,
            json={"decision": "APPROVED", "rationale": "Independent check"},
        ),
    )
    assert resp.status_code == expected_status, resp.text
    if expected_status == 409:
        assert resp.json()["detail"] == "RESEARCH_RECORD_ALREADY_DECIDED"


@pytest.mark.parametrize(
    ("orig_exc", "expected_status"),
    [
        (_FakePgOrig("23505", "uq_case_membership"), 409),
        (_FakePgOrig("23503", "fk_unrelated"), 500),
    ],
)
def test_members_grant_distinguishes_membership_unique_violation_from_unrelated_errors(
    client, test_users, monkeypatch, orig_exc, expected_status: int,
):
    owner_headers = get_auth_headers(test_users["clinician_a"])
    other = test_users["clinician_b"]
    case_id = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": f"CASE-MEM-INT-{expected_status}"},
        headers=owner_headers,
    ).json()["id"]

    resp = _inject_commit_error(
        monkeypatch,
        CaseMembership,
        orig_exc,
        lambda: client.post(
            f"/api/v1/cases/{case_id}/members",
            json={"username": other.username, "role": "VIEWER"},
            headers=owner_headers,
        ),
    )
    assert resp.status_code == expected_status, resp.text


@pytest.mark.parametrize(
    ("orig_exc", "expected_status"),
    [
        (_FakePgOrig("23505", "uq_case_membership"), 409),
        (_FakePgOrig("23503", "fk_unrelated"), 500),
    ],
)
def test_portal_caregiver_distinguishes_membership_unique_violation_from_unrelated_errors(
    client, db_session, monkeypatch, orig_exc, expected_status: int,
):
    patient = _create_public_user(db_session, f"pg_cg_pt_{expected_status}")
    caregiver = _create_public_user(db_session, f"pg_cg_user_{expected_status}")
    patient_headers = get_auth_headers(patient)
    case_id = client.post("/api/v1/portal/cases", headers=patient_headers).json()["case_id"]

    resp = _inject_commit_error(
        monkeypatch,
        CaseMembership,
        orig_exc,
        lambda: client.post(
            f"/api/v1/portal/cases/{case_id}/caregivers",
            json={"username": caregiver.username},
            headers=patient_headers,
        ),
    )
    assert resp.status_code == expected_status, resp.text


@pytest.mark.parametrize(
    ("orig_exc", "expected_status"),
    [
        (_FakePgOrig("23505", "anatomical_assets_name_key"), 200),
        (_FakePgOrig("23502", None), 500),
    ],
)
def test_anatomy_seed_recovers_on_unique_conflict_and_reraises_non_unique_integrity_error(
    client, db_session, test_users, monkeypatch, orig_exc, expected_status: int,
):
    db_session.query(AnatomicalAsset).delete()
    db_session.commit()
    headers = get_auth_headers(test_users["clinician_a"])

    resp = _inject_commit_error(
        monkeypatch,
        AnatomicalAsset,
        orig_exc,
        lambda: client.get("/api/v1/assets/anatomy", headers=headers),
    )
    assert resp.status_code == expected_status, resp.text
