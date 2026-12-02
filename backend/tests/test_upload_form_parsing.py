"""Upload form fields are parsed by meaning, not by Python truthiness, and invalid input is refused before any bytes
are stored. Synthetic documents only."""

import pytest

from app.models.entities import UploadedFile
from tests.conftest import get_auth_headers

REPORT = b"Synthetic test report. Hemoglobin 13.2 g/dL (13.0-17.0)."


def _case(client, headers, suffix):
    reply = client.post("/api/v1/cases", json={"pseudonymous_id": f"CASE-FORM-PARSING-{suffix}"}, headers=headers)
    assert reply.status_code == 201, reply.text
    return reply.json()["id"]


def _upload(client, headers, case_id, name, form):
    return client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": (name, REPORT + name.encode(), "text/plain")},
                       data={"deidentified": "true", **form}, headers=headers)


@pytest.mark.parametrize("value, expected", [
    ("true", True), ("TRUE", True), (" yes ", True), ("1", True), ("on", True),
    ("false", False), ("False", False), ("no", False), ("0", False), ("off", False),
    ("", True), (None, True),  # empty or omitted: the documented default (associated), not False
])
def test_is_associated_is_parsed_by_meaning(client, test_users, value, expected):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _case(client, headers, f"{value!r}")
    reply = _upload(client, headers, case_id, f"form-{value!r}.txt", {} if value is None else {"is_associated": value})
    assert reply.status_code == 201, reply.text
    assert reply.json()["is_associated"] is expected


@pytest.mark.parametrize("value", ["maybe", "ture", "2", "-1", "falsey"])
def test_a_malformed_is_associated_is_refused_and_nothing_is_stored(client, db_session, test_users, value):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _case(client, headers, f"bad-{value}")
    reply = _upload(client, headers, case_id, f"bad-{value}.txt", {"is_associated": value})
    assert reply.status_code == 422 and value in reply.text
    assert db_session.query(UploadedFile).filter(UploadedFile.case_id == case_id).count() == 0


def test_an_examination_id_of_zero_is_checked_not_stored(client, db_session, test_users):
    """Before this fix, 0 skipped the ownership check and the commit then failed on the foreign key (500)."""
    headers = get_auth_headers(test_users["clinician_a"])
    case_id = _case(client, headers, "exam-zero")
    reply = _upload(client, headers, case_id, "exam-zero.txt", {"examination_id": "0"})
    assert reply.status_code == 404 and "does not belong" in reply.text
    assert db_session.query(UploadedFile).filter(UploadedFile.case_id == case_id).count() == 0


def test_another_cases_examination_is_refused(client, db_session, test_users):
    headers = get_auth_headers(test_users["clinician_a"])
    own, other = _case(client, headers, "exam-own"), _case(client, headers, "exam-other")
    exam = client.post(f"/api/v1/cases/{other}/examinations", json={"modality": "REPORT", "exam_date": "2026-11-01T00:00:00"},
                       headers=headers)
    assert exam.status_code == 201, exam.text
    reply = _upload(client, headers, own, "exam-cross.txt", {"examination_id": str(exam.json()["id"])})
    assert reply.status_code == 404
    assert db_session.query(UploadedFile).filter(UploadedFile.case_id == own).count() == 0


def test_an_upload_to_someone_elses_case_is_refused_before_parsing(client, db_session, test_users):
    """Authorization comes first: a malformed field on another user's case answers 403, not a parse error."""
    owner, other = get_auth_headers(test_users["clinician_a"]), get_auth_headers(test_users["clinician_b"])
    case_id = _case(client, owner, "foreign")
    reply = _upload(client, other, case_id, "foreign.txt", {"is_associated": "maybe"})
    assert reply.status_code == 403
    assert db_session.query(UploadedFile).filter(UploadedFile.case_id == case_id).count() == 0
