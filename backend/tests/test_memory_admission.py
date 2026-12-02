"""Headroom refusal and Linux controller parsing with explicit synthetic counters."""
import os
from types import SimpleNamespace

import pytest
from sqlalchemy.orm import Session

from app.models.entities import QueuedJob
from app.services import job_queue, memory_admission as memory
from tests.test_queue_concurrency import queue_engine
from tests.test_postgres_queue_concurrency import pg_queue
from tests.conftest import get_auth_headers

MIB = 1024 ** 2


def _cgroup(tmp_path, version=2, namespaced=False):
    proc = tmp_path / "proc"
    (proc / "self").mkdir(parents=True)
    mount = tmp_path / "cgroup mount"
    leaf = mount if namespaced else mount / "parent/child"
    leaf.mkdir(parents=True)
    root = "/host/limited" if namespaced else "/"
    group = "/" if namespaced else "/parent/child"
    kind = "cgroup2" if version == 2 else "cgroup"
    options = "rw" if version == 2 else "rw,memory"
    escaped = mount.as_posix().replace(" ", r"\040")
    (proc / "self/mountinfo").write_text(f"25 23 0:22 {root} {escaped} rw - {kind} cgroup {options}\n")
    (proc / "self/cgroup").write_text(("0::" if version == 2 else "5:cpu,memory:") + group + "\n")
    return proc, mount, leaf


def _counters(directory, limit, used, version=2):
    (directory / ("memory.max" if version == 2 else "memory.limit_in_bytes")).write_text(str(limit))
    (directory / ("memory.current" if version == 2 else "memory.usage_in_bytes")).write_text(str(used))
    (directory / "memory.stat").write_text(("inactive_file" if version == 2 else "total_inactive_file") + " 0\n")


@pytest.mark.parametrize("version", [1, 2])
def test_controller_headroom_respects_stricter_parent_and_mount_escapes(tmp_path, version):
    proc, _, leaf = _cgroup(tmp_path, version)
    _counters(leaf, 4096 * MIB, 512 * MIB, version)
    _counters(leaf.parent, 2000 * MIB, 1900 * MIB, version)
    budgets, scopes = memory.cgroup_headroom(proc)
    assert min(budgets) == 100 * MIB
    assert scopes == [f"VISIBLE_CGROUP_V{version}"]


def test_unlimited_leaf_cannot_override_parent_limit(tmp_path):
    proc, _, leaf = _cgroup(tmp_path)
    _counters(leaf, "max", 512 * MIB)
    _counters(leaf.parent, 2048 * MIB, 2000 * MIB)
    assert memory.cgroup_headroom(proc)[0] == [48 * MIB]


@pytest.mark.parametrize("version", [1, 2])
def test_inactive_file_cache_does_not_permanently_stall_container_admission(tmp_path, version):
    proc, _, leaf = _cgroup(tmp_path, version)
    _counters(leaf, 2048 * MIB, 2000 * MIB, version)
    key = "inactive_file" if version == 2 else "total_inactive_file"
    (leaf / "memory.stat").write_text(f"{key} {1500 * MIB}\n")
    assert memory.cgroup_headroom(proc)[0] == [1548 * MIB]


@pytest.mark.parametrize("membership_matches", [True, False])
def test_namespaced_mount_root_is_verified_before_using_its_counters(tmp_path, membership_matches):
    proc, mount, _ = _cgroup(tmp_path, namespaced=True)
    (mount / "cgroup.procs").write_text(str(os.getpid() if membership_matches else os.getpid() + 1000000))
    _counters(mount, 1024 * MIB, 900 * MIB)
    if membership_matches: assert memory.cgroup_headroom(proc)[0] == [124 * MIB]
    else:
        with pytest.raises(ValueError, match="NOT_VISIBLE"): memory.cgroup_headroom(proc)


@pytest.mark.parametrize("fault", ["negative", "malformed", "missing_current", "outside_mount"])
def test_corrupt_or_unresolvable_controller_measurements_are_not_ignored(tmp_path, fault):
    proc, _, leaf = _cgroup(tmp_path)
    _counters(leaf, 1024 * MIB, 100 * MIB)
    if fault == "negative": (leaf / "memory.current").write_text("-1")
    elif fault == "malformed": (leaf / "memory.max").write_text("PRIVATE_SENTINEL")
    elif fault == "missing_current": (leaf / "memory.current").unlink()
    else: (proc / "self/cgroup").write_text("0::/../outside\n")
    with pytest.raises((ValueError, OSError)): memory.cgroup_headroom(proc)


@pytest.mark.parametrize("available,allowed", [(1023, False), (1024, True), (4096, True)])
def test_host_headroom_boundary(monkeypatch, available, allowed):
    monkeypatch.setattr(memory, "PLATFORM", "win32")
    monkeypatch.setattr(memory, "MIN_AVAILABLE_MEMORY_MIB", 1024)
    monkeypatch.setattr(memory.psutil, "virtual_memory", lambda: SimpleNamespace(available=available * MIB, total=8192 * MIB))
    assert memory.check()["allowed"] is allowed


def test_container_headroom_caps_large_host_counter(monkeypatch):
    monkeypatch.setattr(memory, "PLATFORM", "linux")
    monkeypatch.setattr(memory, "MIN_AVAILABLE_MEMORY_MIB", 1024)
    monkeypatch.setattr(memory.psutil, "virtual_memory", lambda: SimpleNamespace(available=65536 * MIB, total=131072 * MIB))
    monkeypatch.setattr(memory, "cgroup_headroom", lambda: ([256 * MIB], ["VISIBLE_CGROUP_V2"]))
    result = memory.check()
    assert result["allowed"] is False and result["effective_available_mib"] == 256


@pytest.mark.parametrize("floor,allowed,reason", [(None, False, "CONFIG_INVALID"), (0, True, "DISABLED_BY_OPERATOR"), (1024, False, "UNAVAILABLE")])
def test_explicit_disable_differs_from_invalid_configuration_or_failed_probe(monkeypatch, floor, allowed, reason):
    monkeypatch.setattr(memory, "MIN_AVAILABLE_MEMORY_MIB", floor)
    def fail(): raise RuntimeError("PRIVATE_SENTINEL_WITH_PATH")
    monkeypatch.setattr(memory.psutil, "virtual_memory", fail)
    result = memory.check()
    assert result["allowed"] is allowed and reason in result["reason_code"]
    assert "SENTINEL" not in str(result)


@pytest.mark.parametrize("raw,expected", [("0", 0), ("1024", 1024), ("-1", None), ("NaN", None), ("", None)])
def test_invalid_floor_never_silently_disables_guard(monkeypatch, raw, expected):
    monkeypatch.setenv("MEDTWIN_MIN_AVAILABLE_MEMORY_MIB", raw)
    assert memory.configured_floor_mib() == expected


@pytest.mark.parametrize("drop_after_first_probe", [False, True])
def test_memory_deferral_preserves_attempts_and_releases_transaction(queue_engine, monkeypatch, drop_after_first_probe):
    values = iter([True, False] if drop_after_first_probe else [False])
    monkeypatch.setattr(memory, "check", lambda: {"allowed": next(values)})
    with Session(queue_engine) as db:
        row = QueuedJob(kind="SYNTHETIC", resource="CPU", payload={"preserved": True})
        db.add(row); db.commit()
        assert job_queue._claim(db, "memory-deferred", job_id=row.id) is None
        assert not db.in_transaction()
        db.refresh(row)
        assert row.status == "QUEUED" and row.attempts == 0 and row.payload == {"preserved": True}
        monkeypatch.setattr(memory, "check", lambda: {"allowed": True})
        assert job_queue._claim(db, "memory-recovered", job_id=row.id).attempts == 1


def test_stale_dispatch_snapshot_defers_without_consuming_attempt(queue_engine, monkeypatch):
    monkeypatch.setattr(memory, "check", lambda: {"allowed": True, "enabled": True})
    clock = iter([0, 2])
    monkeypatch.setattr(job_queue, "time", SimpleNamespace(monotonic=lambda: next(clock)))
    with Session(queue_engine) as db:
        row = QueuedJob(kind="SYNTHETIC", resource="CPU", payload={})
        db.add(row); db.commit()
        assert job_queue._claim(db, "stale-snapshot", job_id=row.id) is None
        assert not db.in_transaction()
        db.refresh(row); assert row.attempts == 0 and row.status == "QUEUED"


def test_memory_probe_never_holds_a_database_transaction(queue_engine, monkeypatch):
    with Session(queue_engine) as db:
        row = QueuedJob(kind="SYNTHETIC", resource="CPU", payload={})
        db.add(row); db.commit()
        calls = []
        def probe():
            assert not db.in_transaction()
            calls.append(1)
            return {"allowed": True}
        monkeypatch.setattr(memory, "check", probe)
        assert job_queue._claim(db, "short-transactions", job_id=row.id) is not None
        assert len(calls) == 2


def test_inline_analysis_deferral_and_resume_are_recoverable_and_idempotent(client, db_session, test_users, monkeypatch):
    from app.models.entities import Finding
    owner = get_auth_headers(test_users["clinician_a"])
    case = client.post("/api/v1/cases", json={"pseudonymous_id": "SYNTHETIC-ADMISSION"}, headers=owner).json()
    upload = client.post(f"/api/v1/cases/{case['id']}/uploads", files={"file": ("synthetic.txt", b"SYNTHETIC ONLY\nCreatinine: 1.2 mg/dL\n", "text/plain")},
        data={"deidentified": "true"}, headers=owner).json()
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    monkeypatch.setattr(memory, "check", lambda: {"allowed": False})
    endpoint = f"/api/v1/uploads/{upload['id']}/analysis-jobs"
    deferred = client.post(endpoint, headers=owner)
    assert deferred.status_code == 409 and deferred.json()["error_code"] == "RESOURCE_ADMISSION_DEFERRED"
    assert deferred.headers["Retry-After"] == "1"
    job = deferred.json()["queued_job"]
    assert job["attempts"] == 0
    again = client.post(endpoint, headers=owner)
    assert again.status_code == 409 and again.json()["queued_job"]["id"] == job["id"]
    resume = f"/api/v1/jobs/{job['id']}/resume"
    assert client.post(resume, headers=owner).status_code == 409
    monkeypatch.setattr(memory, "check", lambda: {"allowed": True})
    completed = client.post(resume, headers=owner)
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "SUCCEEDED" and completed.json()["attempts"] == 1
    finding_count = db_session.query(Finding).filter_by(case_id=case["id"]).count()
    assert finding_count > 0
    assert client.post(resume, headers=owner).json()["attempts"] == 1
    assert db_session.query(Finding).filter_by(case_id=case["id"]).count() == finding_count


@pytest.mark.private_workspace
def test_resume_checks_case_write_access(client, db_session, test_users, monkeypatch):
    from app.models.entities import Case
    owner = get_auth_headers(test_users["clinician_a"])
    other = get_auth_headers(test_users["clinician_b"])
    case = Case(pseudonymous_id="SYNTHETIC-RESUME-PRIVATE", created_by_id=test_users["clinician_a"].id)
    db_session.add(case); db_session.flush()
    row = QueuedJob(kind="SYNTHETIC", resource="CPU", case_id=case.id, requested_by_id=test_users["clinician_a"].id, payload={})
    db_session.add(row); db_session.commit()
    endpoint = f"/api/v1/jobs/{row.id}/resume"
    assert client.post(endpoint, headers=other).status_code == 403
    assert client.post(f"/api/v1/cases/{case.id}/members", headers=owner, json={"username": "clinician_b", "role": "VIEWER"}).status_code == 201
    assert client.post(endpoint, headers=other).status_code == 403


@pytest.mark.parametrize("winner", ["RUNNING", "SUCCEEDED", "CANCELLED"])
def test_inline_response_refreshes_after_a_concurrent_claim_wins(client, test_users, monkeypatch, winner):
    owner = get_auth_headers(test_users["clinician_a"])
    case = client.post("/api/v1/cases", json={"pseudonymous_id": "SYNTHETIC-CLAIM-WINNER"}, headers=owner).json()
    upload = client.post(f"/api/v1/cases/{case['id']}/uploads", files={"file": ("synthetic.txt", b"SYNTHETIC ONLY\nCreatinine: 1.2 mg/dL\n", "text/plain")},
        data={"deidentified": "true"}, headers=owner).json()
    original = job_queue._claim
    def competing(db, _worker_id, **kwargs):
        job = original(db, "competing-worker", **kwargs)
        assert job is not None
        if winner == "SUCCEEDED": job_queue.run_claimed(db,job,"competing-worker",execution_claim=job_queue.claim_identity(job))
        elif winner == "CANCELLED":
            authority=job_queue.claim_identity(job)
            job_queue._finish(db,job,"competing-worker",attempt_number=authority.attempt_number,
                              execution_token=authority.execution_token,reference=authority.reference,status="CANCELLED")
        return None
    monkeypatch.setattr(job_queue, "_claim", competing)
    response = client.post(f"/api/v1/uploads/{upload['id']}/analysis-jobs", headers=owner)
    assert response.status_code == {"RUNNING": 202, "SUCCEEDED": 201, "CANCELLED": 409}[winner], response.text
    assert response.json().get("error_code") != "RESOURCE_ADMISSION_DEFERRED"


def test_retry_backoff_has_its_own_status_and_wait_header(client, db_session, test_users, monkeypatch):
    from datetime import timedelta
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "inline")
    owner = test_users["clinician_a"]
    row = QueuedJob(kind="SYNTHETIC_BACKOFF", resource="CPU", payload={}, requested_by_id=owner.id,
        not_before=job_queue.now() + timedelta(seconds=60))
    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_BACKOFF", lambda *_: {})
    db_session.add(row); db_session.commit()
    response = client.post(f"/api/v1/jobs/{row.id}/resume", headers=get_auth_headers(owner))
    assert response.status_code == 409 and response.json()["error_code"] == "JOB_RETRY_BACKOFF"
    assert int(response.headers["Retry-After"]) >= 58
    db_session.refresh(row); assert row.attempts == 0


def test_postgres_memory_probes_are_outside_coordination_transactions(pg_queue, monkeypatch):
    with Session(pg_queue) as db:
        row = QueuedJob(kind="SYNTHETIC", resource="CPU", payload={})
        db.add(row); db.commit()
        calls = []
        def probe():
            assert not db.in_transaction()
            calls.append(1)
            return {"allowed": True}
        monkeypatch.setattr(memory, "check", probe)
        assert job_queue._claim(db, "short-postgres-locks", job_id=row.id) is not None
        assert len(calls) == 2 and not db.in_transaction()


def test_postgres_lock_contention_defers_and_recovers_without_attempt_burn(pg_queue):
    from sqlalchemy import event, text
    with Session(pg_queue) as db:
        row = QueuedJob(kind="SYNTHETIC", resource="CPU", payload={})
        db.add(row); db.commit(); identifier = row.id
    def short_fault_window(connection, cursor, statement, parameters, context, executemany):
        if statement == "SET LOCAL lock_timeout = '5s'": statement = "SET LOCAL lock_timeout = '100ms'"
        return statement, parameters
    event.listen(pg_queue, "before_cursor_execute", short_fault_window, retval=True)
    try:
        with pg_queue.begin() as blocker:
            blocker.execute(text("SELECT pg_advisory_xact_lock(:namespace,:resource)"),
                {"namespace": job_queue._CLAIM_LOCK_NAMESPACE, "resource": job_queue._CLAIM_LOCK_RESOURCE})
            with Session(pg_queue) as db:
                assert job_queue._claim(db, "contended", job_id=identifier) is None
                assert not db.in_transaction()
                queued = db.get(QueuedJob, identifier)
                assert queued.status == "QUEUED" and queued.attempts == 0
        with Session(pg_queue) as db:
            assert job_queue._claim(db, "recovered", job_id=identifier).attempts == 1
    finally: event.remove(pg_queue, "before_cursor_execute", short_fault_window)


def test_resume_refuses_a_source_withdrawn_while_waiting(client, db_session, test_users, monkeypatch):
    from app.models.entities import UploadedFile
    owner = get_auth_headers(test_users["clinician_a"])
    case = client.post("/api/v1/cases", json={"pseudonymous_id": "SYNTHETIC-WITHDRAWN-WAITING"}, headers=owner).json()
    upload = client.post(f"/api/v1/cases/{case['id']}/uploads", files={"file": ("synthetic.txt", b"SYNTHETIC ONLY\nCreatinine: 1.2 mg/dL\n", "text/plain")},
        data={"deidentified": "true"}, headers=owner).json()
    monkeypatch.setattr(memory, "check", lambda: {"allowed": False})
    deferred = client.post(f"/api/v1/uploads/{upload['id']}/analysis-jobs", headers=owner).json()["queued_job"]
    source = db_session.get(UploadedFile, upload["id"])
    source.withdrawn_at = job_queue.now(); db_session.commit()
    monkeypatch.setattr(memory, "check", lambda: {"allowed": True})
    refused = client.post(f"/api/v1/jobs/{deferred['id']}/resume", headers=owner)
    assert refused.status_code == 409 and refused.json()["detail"] == "RESUME_SOURCE_INACTIVE"
    row = db_session.get(QueuedJob, deferred["id"])
    assert row.status == "QUEUED" and row.attempts == 0


def test_handler_rechecks_withdrawal_between_resume_preflight_and_claim(client, db_session, test_users, monkeypatch):
    from sqlalchemy import update
    from app.models.entities import UploadedFile, InferenceRun
    owner = get_auth_headers(test_users["clinician_a"])
    case = client.post("/api/v1/cases", json={"pseudonymous_id": "SYNTHETIC-WITHDRAWAL-RACE"}, headers=owner).json()
    upload = client.post(f"/api/v1/cases/{case['id']}/uploads", files={"file": ("synthetic.txt", b"SYNTHETIC ONLY\nCreatinine: 1.2 mg/dL\n", "text/plain")},
        data={"deidentified": "true"}, headers=owner).json()
    monkeypatch.setattr(memory, "check", lambda: {"allowed": False})
    queued = client.post(f"/api/v1/uploads/{upload['id']}/analysis-jobs", headers=owner).json()["queued_job"]
    original = job_queue._claim
    def withdraw_after_preflight(db, worker, **kwargs):
        db.execute(update(UploadedFile).where(UploadedFile.id == upload["id"]).values(withdrawn_at=job_queue.now()),
            execution_options={"synchronize_session": False})
        db.commit()
        return original(db, worker, **kwargs)
    monkeypatch.setattr(job_queue, "_claim", withdraw_after_preflight)
    monkeypatch.setattr(memory, "check", lambda: {"allowed": True})
    result = client.post(f"/api/v1/jobs/{queued['id']}/resume", headers=owner)
    assert result.status_code == 200 and result.json()["status"] == "FAILED"
    assert result.json()["last_error"] == "JOB_HANDLER_FAILED"
    assert result.json()["attempts"] == 1
    assert db_session.get(UploadedFile, upload["id"], populate_existing=True).withdrawn_at is not None
    assert db_session.query(InferenceRun).filter_by(case_id=case["id"]).count() == 0
    assert job_queue.process_next(db_session, "synthetic-no-replay") is None
