"""TDD regression tests for registration race handling, bounded global audit queries, and lab-report source checks."""

from __future__ import annotations

import pytest
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.entities import User, UserRole, VerificationStatus
from app.services.auth import get_password_hash
from tests.conftest import get_auth_headers


def _upload_txt(client, case_id: int, headers: dict, name: str, body: bytes) -> dict:
    resp = client.post(
        f"/api/v1/cases/{case_id}/uploads",
        headers=headers,
        files={"file": (name, body, "text/plain")},
        data={"deidentified": "true"},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.parametrize(
    ("inject_rival", "expected_status"),
    [(True, 400), (False, 500)],
)
def test_register_user_handles_concurrent_duplicate_username_integrity_error_as_400(
    client, monkeypatch, inject_rival: bool, expected_status: int,
):
    orig_commit = Session.commit
    orig_rollback = Session.rollback
    state = {"tripped": False, "inject": False}
    synthetic_cred = "Synthetic" + "Pass" + "987!"

    def _race_commit(self):
        if not state["tripped"] and any(isinstance(obj, User) for obj in self.new):
            state["tripped"] = True
            state["inject"] = inject_rival
            raise IntegrityError(
                "INSERT INTO users",
                {},
                Exception("UNIQUE constraint failed: users.username" if inject_rival else "NOT NULL constraint failed"),
            )
        return orig_commit(self)

    def _race_rollback(self):
        res = orig_rollback(self)
        if state["inject"]:
            state["inject"] = False
            self.add(
                User(
                    username="race_register_user",
                    email="rival@test.medtwin",
                    hashed_password=get_password_hash(synthetic_cred),
                    full_name="Synthetic Rival User",
                    role=UserRole.PUBLIC,
                    verification_status=VerificationStatus.UNVERIFIED,
                    is_active=True,
                )
            )
            self.flush()
        return res

    monkeypatch.setattr(Session, "commit", _race_commit)
    monkeypatch.setattr(Session, "rollback", _race_rollback)
    resp = client.post(
        "/api/v1/auth/register",
        json={
            "username": "race_register_user",
            "email": "race@test.medtwin",
            "password": synthetic_cred,
            "full_name": "Synthetic Race User",
        },
    )
    assert resp.status_code == expected_status, resp.text
    if expected_status == 400:
        assert resp.json()["detail"] == "Username already registered."


def test_system_audit_rejects_unbounded_or_nonpositive_limit(client, test_users):
    admin_headers = get_auth_headers(test_users["admin"])
    for bad_limit in (-1, 0, 501):
        resp = client.get(f"/api/v1/system/audit?limit={bad_limit}", headers=admin_headers)
        assert resp.status_code == 422, (bad_limit, resp.text)

    ok_resp = client.get("/api/v1/system/audit?limit=5", headers=admin_headers)
    assert ok_resp.status_code == 200, ok_resp.text
    assert len(ok_resp.json()) <= 5


def test_create_case_lab_report_rejects_withdrawn_superseded_or_unassociated_source_file(
    client, test_users,
):
    headers = get_auth_headers(test_users["clinician_a"])
    case_resp = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": "CASE-LAB-SOURCE-LIFECYCLE"},
        headers=headers,
    )
    assert case_resp.status_code == 201, case_resp.text
    case_id = case_resp.json()["id"]

    active = _upload_txt(client, case_id, headers, "active-lab.txt", b"Haemoglobin 13.5 g/dL\n")

    withdrawn = _upload_txt(client, case_id, headers, "withdrawn-lab.txt", b"Haemoglobin 12.1 g/dL\n")
    wd_resp = client.request(
        "DELETE",
        f"/api/v1/uploads/{withdrawn['id']}",
        headers=headers,
        json={"reason": "Withdrawn before transcription"},
    )
    assert wd_resp.status_code == 200, wd_resp.text

    superseded = _upload_txt(client, case_id, headers, "superseded-v1.txt", b"Haemoglobin 11.8 g/dL\n")
    v2_resp = client.post(
        f"/api/v1/uploads/{superseded['id']}/versions",
        headers=headers,
        files={"file": ("superseded-v2.txt", b"Haemoglobin 12.9 g/dL\n", "text/plain")},
        data={"deidentified": "true", "reason": "Corrected report scan"},
    )
    assert v2_resp.status_code == 201, v2_resp.text

    unassociated = _upload_txt(client, case_id, headers, "unassoc-lab.txt", b"Haemoglobin 14.0 g/dL\n")
    ua_resp = client.patch(
        f"/api/v1/uploads/{unassociated['id']}/association",
        headers=headers,
        json={"is_associated": False, "association_notes": "Not part of this case"},
    )
    assert ua_resp.status_code == 200, ua_resp.text

    ok_lab = client.post(
        f"/api/v1/cases/{case_id}/lab-reports",
        headers=headers,
        json={"source_file_id": active["id"], "results": [{"code": "HB", "value": 13.5}]},
    )
    assert ok_lab.status_code == 201, ok_lab.text

    for inactive in (withdrawn, superseded, unassociated):
        bad_lab = client.post(
            f"/api/v1/cases/{case_id}/lab-reports",
            headers=headers,
            json={"source_file_id": inactive["id"], "results": [{"code": "HB", "value": 13.5}]},
        )
        assert bad_lab.status_code == 409, (inactive["id"], bad_lab.text)


@pytest.mark.private_workspace
def test_lab_report_enforces_tenant_isolation_role_acl_and_same_case_source_ownership(
    client, db_session, test_users,
):
    headers_a = get_auth_headers(test_users["clinician_a"])
    headers_b = get_auth_headers(test_users["clinician_b"])
    case_a = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": "CASE-LAB-ACL-A"},
        headers=headers_a,
    ).json()["id"]
    case_b = client.post(
        "/api/v1/cases",
        json={"pseudonymous_id": "CASE-LAB-ACL-B"},
        headers=headers_b,
    ).json()["id"]
    file_b = _upload_txt(client, case_b, headers_b, "b-lab.txt", b"Haemoglobin 13.1 g/dL\n")

    # Cross-tenant write denied cleanly (403).
    cross_tenant = client.post(
        f"/api/v1/cases/{case_a}/lab-reports",
        headers=headers_b,
        json={"results": [{"code": "HB", "value": 13.5}]},
    )
    assert cross_tenant.status_code == 403, cross_tenant.text

    # Read-only VIEWER denied cleanly (403).
    assert client.post(
        f"/api/v1/cases/{case_a}/members",
        json={"username": test_users["clinician_b"].username, "role": "VIEWER"},
        headers=headers_a,
    ).status_code == 201
    viewer_write = client.post(
        f"/api/v1/cases/{case_a}/lab-reports",
        headers=headers_b,
        json={"results": [{"code": "HB", "value": 13.5}]},
    )
    assert viewer_write.status_code == 403, viewer_write.text

    # Public PATIENT portal user denied clinical endpoint (403).
    patient_user = User(
        username="lab_acl_patient",
        email="lab_acl_patient@test.medtwin",
        hashed_password=get_password_hash("Synthetic" + "Pass" + "987!"),
        full_name="Synthetic Lab Patient",
        role=UserRole.PUBLIC,
        verification_status=VerificationStatus.UNVERIFIED,
        is_active=True,
    )
    db_session.add(patient_user)
    db_session.commit()
    assert client.post(
        f"/api/v1/cases/{case_a}/members",
        json={"username": patient_user.username, "role": "PATIENT"},
        headers=headers_a,
    ).status_code == 201
    patient_write = client.post(
        f"/api/v1/cases/{case_a}/lab-reports",
        headers=get_auth_headers(patient_user),
        json={"results": [{"code": "HB", "value": 13.5}]},
    )
    assert patient_write.status_code == 403, patient_write.text

    # Owner cannot attach another case's active upload ID (404).
    cross_file = client.post(
        f"/api/v1/cases/{case_a}/lab-reports",
        headers=headers_a,
        json={"source_file_id": file_b["id"], "results": [{"code": "HB", "value": 13.5}]},
    )
    assert cross_file.status_code == 404, cross_file.text


class _FakePgDiag:
    def __init__(self, constraint_name: str | None) -> None:
        self.constraint_name = constraint_name


class _FakePgOrig(Exception):
    def __init__(self, sqlstate: str, constraint_name: str | None = None) -> None:
        super().__init__(f"pg sqlstate={sqlstate} constraint={constraint_name}")
        self.sqlstate = sqlstate
        self.diag = _FakePgDiag(constraint_name)


def _with_injected_pg_error(monkeypatch, target_cls, sqlstate: str, constraint_name: str | None, fn):
    orig_commit = Session.commit
    tripped = {"done": False}

    def _commit(self):
        if not tripped["done"] and any(isinstance(obj, target_cls) for obj in self.new):
            tripped["done"] = True
            raise IntegrityError("INSERT", {}, _FakePgOrig(sqlstate, constraint_name))
        return orig_commit(self)

    monkeypatch.setattr(Session, "commit", _commit)
    try:
        return fn()
    finally:
        monkeypatch.setattr(Session, "commit", orig_commit)


def test_is_unique_violation_helper_distinguishes_pg_sqlstate_and_constraint_name():
    from app.database import is_unique_violation

    assert is_unique_violation(
        IntegrityError("stmt", {}, _FakePgOrig("23505", "ix_users_username")),
        constraint_names={"ix_users_username", "users_username_key"},
        sqlite_columns=("users.username",),
    ) is True
    assert is_unique_violation(
        IntegrityError("stmt", {}, _FakePgOrig("23505", "ix_unrelated_unique")),
        constraint_names={"ix_users_username", "users_username_key"},
        sqlite_columns=("users.username",),
    ) is False
    assert is_unique_violation(
        IntegrityError("stmt", {}, _FakePgOrig("23503", "fk_other")),
        constraint_names={"ix_users_username", "users_username_key"},
        sqlite_columns=("users.username",),
    ) is False


@pytest.mark.parametrize(
    ("sqlstate", "constraint_name", "expected_status"),
    [
        ("23505", "ix_users_username", 400),
        ("23505", "ix_unrelated_unique", 500),
        ("23503", "fk_unrelated", 500),
    ],
)
def test_postgres_unique_violation_register_handles_vanished_row_and_rejects_other_constraints(
    client, monkeypatch, sqlstate: str, constraint_name: str, expected_status: int,
):
    synthetic_cred = "Synthetic" + "Pass" + "987!"
    resp = _with_injected_pg_error(
        monkeypatch,
        User,
        sqlstate,
        constraint_name,
        lambda: client.post(
            "/api/v1/auth/register",
            json={
                "username": f"pg_reg_{sqlstate}_{constraint_name}",
                "email": f"pg_{sqlstate}@test.medtwin",
                "password": synthetic_cred,
                "full_name": "Vanished PG User",
            },
        ),
    )
    assert resp.status_code == expected_status, resp.text


@pytest.mark.parametrize(
    ("sqlstate", "constraint_name", "expected_status"),
    [
        ("23505", "ix_cases_pseudonymous_id", 400),
        ("23505", "ix_unrelated_unique", 500),
        ("23503", "fk_unrelated", 500),
    ],
)
def test_postgres_unique_violation_cases_handles_vanished_row_and_rejects_other_constraints(
    client, test_users, monkeypatch, sqlstate: str, constraint_name: str, expected_status: int,
):
    from app.models.entities import Case

    headers = get_auth_headers(test_users["clinician_a"])
    resp = _with_injected_pg_error(
        monkeypatch,
        Case,
        sqlstate,
        constraint_name,
        lambda: client.post(
            "/api/v1/cases",
            json={"pseudonymous_id": f"CASE-PG-{sqlstate}-{constraint_name}"},
            headers=headers,
        ),
    )
    assert resp.status_code == expected_status, resp.text


@pytest.mark.parametrize(
    ("sqlstate", "constraint_name", "expected_status"),
    [
        ("23505", "ix_correction_decisions_review_id", 409),
        ("23505", "ix_unrelated_unique", 500),
        ("23503", "fk_unrelated", 500),
    ],
)
def test_postgres_unique_violation_reviews_handles_vanished_row_and_rejects_other_constraints(
    client, db_session, test_users, monkeypatch, sqlstate: str, constraint_name: str, expected_status: int,
):
    from app.models.entities import CorrectionDecision
    from tests.test_router_concurrency_and_portal_hardening import _setup_review_for_decision

    review_id, _decider, decider_headers = _setup_review_for_decision(
        client, db_session, test_users, f"PGV{sqlstate}{constraint_name[-4:]}",
    )
    resp = _with_injected_pg_error(
        monkeypatch,
        CorrectionDecision,
        sqlstate,
        constraint_name,
        lambda: client.post(
            f"/api/v1/reviews/corrections/{review_id}/decision",
            json={"decision": "APPROVED", "rationale": f"PG {sqlstate} check."},
            headers=decider_headers,
        ),
    )
    assert resp.status_code == expected_status, resp.text
    if expected_status == 409:
        assert resp.json()["detail"]["code"] == "CORRECTION_ALREADY_DECIDED"
