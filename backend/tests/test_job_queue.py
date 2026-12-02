"""Durable job queue: API modes, leases, cancellation, idempotency, quotas, and restart persistence.

All inputs are synthetic test fixtures."""

import json
import os
import sqlite3
import subprocess
import sys
import textwrap
from datetime import timedelta
from pathlib import Path

import pytest

from sqlalchemy import create_engine
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.database import Base
from app.models.entities import Case, ModalityType, QueuedJob, UploadedFile, User, UserRole
from app.services import job_queue
from app.services.auth import get_password_hash
from tests.conftest import get_auth_headers

BACKEND = Path(__file__).resolve().parents[1]


@job_queue.handler("TEST_NOOP")
def _noop(db, job, context):
    context.progress(50, "half way")
    return {"echo": job.payload.get("value")}


def _report_upload(client, headers, pseudonym="CASE-QUEUE"):
    case_id = client.post("/api/v1/cases", json={"pseudonymous_id": pseudonym}, headers=headers).json()["id"]
    body = f"Synthetic queue fixture {pseudonym}. Creatinine 1.0 mg/dL.".encode()
    upload = client.post(f"/api/v1/cases/{case_id}/uploads", files={"file": (f"{pseudonym}.txt", body, "text/plain")},
                         data={"deidentified": "true"}, headers=headers).json()
    return case_id, upload["id"]


def test_inline_mode_records_a_durable_job_for_every_analysis(client, test_users, db_session):
    headers = get_auth_headers(test_users["clinician_a"])
    case_id, upload_id = _report_upload(client, headers, "CASE-QUEUE-INLINE")
    response = client.post(f"/api/v1/uploads/{upload_id}/analysis-jobs", headers=headers)
    assert response.status_code == 201, response.text
    job = db_session.query(QueuedJob).filter(QueuedJob.file_id == upload_id).one()
    assert job.status == "SUCCEEDED" and job.attempts == 1 and job.result_ref["inference_run_id"] == response.json()["id"]
    listed = client.get(f"/api/v1/cases/{case_id}/jobs", headers=headers).json()
    assert [item["id"] for item in listed] == [job.id]


def test_worker_mode_queues_reuses_and_completes(client, test_users, db_session, monkeypatch):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    headers = get_auth_headers(test_users["clinician_a"])
    _case_id, upload_id = _report_upload(client, headers, "CASE-QUEUE-WORKER")
    first = client.post(f"/api/v1/uploads/{upload_id}/analysis-jobs", headers=headers)
    second = client.post(f"/api/v1/uploads/{upload_id}/analysis-jobs", headers=headers)
    assert first.status_code == second.status_code == 202
    job_id = first.json()["queued_job"]["id"]
    assert second.json()["queued_job"]["id"] == job_id, "a still-queued job is reused, not duplicated"
    assert client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()["status"] == "QUEUED"
    job = job_queue.process_next(db_session, "test-worker")
    assert job.id == job_id and job.status == "SUCCEEDED"
    run_id = client.get(f"/api/v1/jobs/{job_id}", headers=headers).json()["result_ref"]["inference_run_id"]
    assert client.get(f"/api/v1/analysis-jobs/{run_id}", headers=headers).json()["status"] == "COMPLETED"


def test_idempotency_key_returns_the_original_job(client, test_users, monkeypatch):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    headers = get_auth_headers(test_users["clinician_a"])
    _case_id, upload_id = _report_upload(client, headers, "CASE-QUEUE-IDEMPOTENT")
    keyed = {**headers, "Idempotency-Key": "retry-123"}
    ids = {client.post(f"/api/v1/uploads/{upload_id}/analysis-jobs", headers=keyed).json()["queued_job"]["id"] for _ in range(3)}
    assert len(ids) == 1


@pytest.mark.private_workspace
def test_cancellation_and_terminal_conflict(client, test_users, db_session, monkeypatch):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    headers = get_auth_headers(test_users["clinician_a"])
    _case_id, upload_id = _report_upload(client, headers, "CASE-QUEUE-CANCEL")
    job_id = client.post(f"/api/v1/uploads/{upload_id}/analysis-jobs", headers=headers).json()["queued_job"]["id"]
    assert client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers).json()["status"] == "CANCELLED"
    assert job_queue._claim(db_session, "test-worker") is None
    assert client.post(f"/api/v1/jobs/{job_id}/cancel", headers=headers).status_code == 409
    other = get_auth_headers(test_users["clinician_b"])
    assert client.get(f"/api/v1/jobs/{job_id}", headers=other).status_code in {403, 404}


def test_running_job_cancels_at_its_next_checkpoint(db_session, test_users):
    job, _ = job_queue.enqueue(db_session, "TEST_NOOP", payload={"value": 1}, requested_by=test_users["admin"])
    claimed = job_queue._claim(db_session, "w1", job_id=job.id)
    job_queue.cancel(db_session,claimed,reference=job_queue.job_reference(claimed))
    assert job_queue.run_claimed(db_session,claimed,"w1",execution_claim=job_queue.claim_identity(claimed)).status=="CANCELLED"


def test_expired_lease_is_reclaimed_then_failed_after_max_attempts(db_session, test_users):
    job, _ = job_queue.enqueue(db_session, "TEST_NOOP", payload={"value": 7}, requested_by=test_users["admin"], max_attempts=2)
    job_queue._claim(db_session, "crashed-worker", job_id=job.id)
    job.lease_expires_at = job_queue.now() - timedelta(seconds=1)
    db_session.commit()
    reclaimed = job_queue._claim(db_session, "new-worker", job_id=job.id)
    assert reclaimed is not None and reclaimed.attempts == 2 and reclaimed.lease_owner == "new-worker"
    reclaimed.lease_expires_at = job_queue.now() - timedelta(seconds=1)
    db_session.commit()
    assert job_queue._claim(db_session, "third-worker", job_id=job.id) is None
    db_session.refresh(job)
    assert job.status == "FAILED" and job.last_error.startswith("LEASE_EXPIRED")


def test_a_job_is_claimed_once_and_gpu_quota_is_respected(db_session, test_users, monkeypatch):
    monkeypatch.setattr(job_queue, "GPU_SLOTS", 1)
    gpu_a, _ = job_queue.enqueue(db_session, "TEST_NOOP", payload={"value": "a"}, requested_by=test_users["admin"], resource="GPU")
    gpu_b, _ = job_queue.enqueue(db_session, "TEST_NOOP", payload={"value": "b"}, requested_by=test_users["admin"], resource="GPU")
    cpu, _ = job_queue.enqueue(db_session, "TEST_NOOP", payload={"value": "c"}, requested_by=test_users["admin"])
    claimed_a=job_queue.claim_execution(db_session,"w1",job_id=gpu_a.id,expected_job=job_queue.job_reference(gpu_a))
    assert claimed_a.identity.job_id==gpu_a.id
    assert job_queue._claim(db_session, "w2", job_id=gpu_a.id) is None
    assert job_queue._claim(db_session, "w2", job_id=gpu_b.id) is None, "only one GPU job may run at a time"
    assert job_queue._claim(db_session, "w2").id == cpu.id
    finished=job_queue.run_claimed(db_session,claimed_a.job,"w1",execution_claim=claimed_a.identity)
    assert finished.status == "SUCCEEDED" and finished.result_ref == {"echo": "a"}
    assert job_queue._claim(db_session, "w2", job_id=gpu_b.id) is not None


SEED = textwrap.dedent("""
    import sys
    from pathlib import Path
    from app.database import Base, SessionLocal, engine
    from app.models.entities import Case, UploadedFile, User, UserRole, ModalityType
    from app.services.auth import get_password_hash
    from app.services import job_handlers, job_queue

    upload_dir = Path(sys.argv[1]); scenario = sys.argv[2]
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        user = User(username="queue_user", email="queue@test.medtwin", hashed_password=get_password_hash("QueueUser123!"),
                    full_name="Queue Test", role=UserRole.CLINICIAN, is_active=True)
        db.add(user); db.commit()
        case = Case(pseudonymous_id="CASE-RESTART", created_by_id=user.id); db.add(case); db.commit()
        upload_dir.mkdir(parents=True, exist_ok=True)
        stored = upload_dir / "fixture.txt"
        stored.write_text("Synthetic restart fixture. Hemoglobin 13.2 g/dL. No evidence of effusion.", encoding="utf-8")
        record = UploadedFile(case_id=case.id, filename="fixture.txt", stored_filename="fixture.txt", file_path=str(stored),
                              file_hash="0" * 64, file_size_bytes=stored.stat().st_size, mime_type="text/plain", modality=ModalityType.REPORT)
        db.add(record); db.commit()
        job, _ = job_queue.enqueue(db, "UPLOAD_ANALYSIS", payload={"file_id": record.id}, requested_by=user, case_id=case.id, file_id=record.id)
        if scenario == "crashed":
            from datetime import timedelta
            job_queue._claim(db, "crashed-worker", job_id=job.id)
            job.lease_expires_at = job_queue.now() - timedelta(seconds=5)
            db.commit()
        print(job.id)
""")


@pytest.mark.parametrize("scenario", ["queued", "crashed"])
def test_jobs_survive_process_restarts(tmp_path, scenario):
    database = tmp_path / "queue.db"
    env = {**os.environ, "ENVIRONMENT": "test", "DEV_SEED_ENABLED": "false", "DATABASE_URL": f"sqlite:///{database.as_posix()}",
           "UPLOAD_DIR": str(tmp_path / "uploads"), "MEDTWIN_STORAGE_ENCRYPTION": "off", "SECRET_KEY": "test-only-secret-key-at-least-32-characters",
           "PYTHONPATH": str(BACKEND)}
    seed = tmp_path / "seed.py"
    seed.write_text(SEED, encoding="utf-8")
    # Process 1 enqueues (and for "crashed" claims) the job, then exits.
    created = subprocess.run([sys.executable, str(seed), str(tmp_path / "uploads"), scenario], cwd=BACKEND, env=env, capture_output=True, text=True, timeout=120)
    assert created.returncode == 0, created.stderr
    job_id = int(created.stdout.strip().splitlines()[-1])
    with sqlite3.connect(database) as connection:
        status_before = connection.execute("SELECT status FROM queued_jobs WHERE id = ?", (job_id,)).fetchone()[0]
    assert status_before == ("QUEUED" if scenario == "queued" else "RUNNING")
    # Process 2 is a fresh worker that finds the persisted job and completes it.
    worker = subprocess.run([sys.executable, "-m", "app.worker", "--drain", "--worker-id", "fresh-worker"], cwd=BACKEND, env=env,
                            capture_output=True, text=True, timeout=180)
    assert worker.returncode == 0, worker.stderr
    with sqlite3.connect(database) as connection:
        status, attempts, result_ref = connection.execute("SELECT status, attempts, result_ref FROM queued_jobs WHERE id = ?", (job_id,)).fetchone()
        measurements = connection.execute("SELECT name FROM medical_measurements").fetchall()
    assert status == "SUCCEEDED", worker.stderr
    assert attempts == (1 if scenario == "queued" else 2)
    assert json.loads(result_ref)["inference_run_id"] > 0
    assert measurements == [("hemoglobin",)]


class _FakePgDiag:
    def __init__(self, constraint_name: str | None) -> None:
        self.constraint_name = constraint_name


class _FakePgOrig(Exception):
    def __init__(self, sqlstate: str, constraint_name: str | None = None, message: str = "") -> None:
        super().__init__(message or f"pg sqlstate={sqlstate} constraint={constraint_name}")
        self.sqlstate = sqlstate
        self.diag = _FakePgDiag(constraint_name)


def _setup_isolated_queue_db(tmp_path):
    db_path = tmp_path / "enqueue_race.db"
    engine = create_engine(f"sqlite:///{db_path.as_posix()}")
    Base.metadata.create_all(bind=engine)
    session = Session(bind=engine)
    user = User(
        username="race_user",
        email="race@test.medtwin",
        hashed_password=get_password_hash("SyntheticPass123!"),
        full_name="Race Test",
        role=UserRole.CLINICIAN,
        is_active=True,
    )
    session.add(user)
    session.commit()
    case = Case(pseudonymous_id="CASE-QUEUE-RACE", created_by_id=user.id)
    session.add(case)
    session.commit()
    upload = UploadedFile(
        case_id=case.id,
        filename="race.txt",
        stored_filename="race.txt",
        file_path="race.txt",
        file_hash="0" * 64,
        file_size_bytes=12,
        mime_type="text/plain",
        modality=ModalityType.REPORT,
    )
    session.add(upload)
    session.commit()
    return engine, session, user, case, upload


def _run_with_race_flush_error(
    monkeypatch,
    *,
    orig_exc: BaseException,
    rival_factory,
    fn,
):
    orig_flush = Session.flush
    orig_rollback = Session.rollback
    state = {"tripped": False, "inject": False}

    def _race_flush(self, objects=None):
        if not state["tripped"] and any(isinstance(obj, QueuedJob) for obj in self.new):
            state["tripped"] = True
            state["inject"] = True
            raise IntegrityError("INSERT INTO queued_jobs", {}, orig_exc)
        return orig_flush(self, objects=objects)

    def _race_rollback(self):
        res = orig_rollback(self)
        if state["inject"]:
            state["inject"] = False
            self.add(rival_factory())
            self.commit()
        return res

    monkeypatch.setattr(Session, "flush", _race_flush)
    monkeypatch.setattr(Session, "rollback", _race_rollback)
    return fn()


@pytest.mark.parametrize(
    "orig_exc",
    [
        _FakePgOrig("23505", "uq_queued_jobs_identity"),
        _FakePgOrig("23503", "queued_jobs_case_id_fkey"),
        _FakePgOrig("23502", None),
        Exception("UNIQUE constraint failed: queued_jobs.job_identity"),
        Exception("FOREIGN KEY constraint failed"),
        Exception("NOT NULL constraint failed: queued_jobs.kind"),
    ],
)
def test_enqueue_reraises_unrelated_integrity_errors_even_when_rival_job_exists(
    tmp_path, monkeypatch, orig_exc: BaseException,
):
    engine, session, user, case, upload = _setup_isolated_queue_db(tmp_path)
    payload = {"value": "race"}
    active = job_queue.active_key("TEST_NOOP", upload.id, payload)
    try:
        with pytest.raises(IntegrityError):
            _run_with_race_flush_error(
                monkeypatch,
                orig_exc=orig_exc,
                rival_factory=lambda: QueuedJob(
                    kind="TEST_NOOP",
                    status="QUEUED",
                    resource="CPU",
                    case_id=case.id,
                    file_id=upload.id,
                    payload=payload,
                    idempotency_key="idem-existing",
                    active_key=active,
                    requested_by_id=user.id,
                ),
                fn=lambda: job_queue.enqueue(
                    session,
                    "TEST_NOOP",
                    payload=payload,
                    requested_by=user,
                    case_id=case.id,
                    file_id=upload.id,
                    idempotency_key="idem-existing",
                    reuse_active=True,
                ),
            )
    finally:
        session.close()
        engine.dispose()


@pytest.mark.parametrize(
    ("orig_exc", "idempotency_key", "reuse_active", "rival_idem"),
    [
        (_FakePgOrig("23505", "queued_jobs_idempotency_key_key"), "idem-race", False, "idem-race"),
        (_FakePgOrig("23505", "ix_queued_jobs_idempotency_key"), "idem-race", False, "idem-race"),
        (_FakePgOrig("23505", "uq_queued_jobs_active_key"), None, True, None),
        (Exception("UNIQUE constraint failed: queued_jobs.idempotency_key"), "idem-race", False, "idem-race"),
        (Exception("UNIQUE constraint failed: queued_jobs.active_key"), None, True, None),
    ],
)
def test_enqueue_reuses_concurrent_job_on_expected_unique_violation(
    tmp_path, monkeypatch, orig_exc: BaseException, idempotency_key: str | None, reuse_active: bool, rival_idem: str | None,
):
    engine, session, user, case, upload = _setup_isolated_queue_db(tmp_path)
    payload = {"value": "race"}
    active = job_queue.active_key("TEST_NOOP", upload.id, payload)
    try:
        returned, created = _run_with_race_flush_error(
            monkeypatch,
            orig_exc=orig_exc,
            rival_factory=lambda: QueuedJob(
                kind="TEST_NOOP",
                status="QUEUED",
                resource="CPU",
                case_id=case.id,
                file_id=upload.id,
                payload=payload,
                idempotency_key=rival_idem,
                active_key=active,
                requested_by_id=user.id,
            ),
            fn=lambda: job_queue.enqueue(
                session,
                "TEST_NOOP",
                payload=payload,
                requested_by=user,
                case_id=case.id,
                file_id=upload.id,
                idempotency_key=idempotency_key,
                reuse_active=reuse_active,
            ),
        )
        assert created is False
        assert returned.file_id == upload.id
        assert returned.idempotency_key == rival_idem
    finally:
        session.close()
        engine.dispose()


@pytest.mark.parametrize(
    "orig_exc",
    [
        _FakePgOrig("23505", "queued_jobs_idempotency_key_key"),
        Exception("UNIQUE constraint failed: queued_jobs.idempotency_key"),
    ],
)
def test_enqueue_does_not_fall_back_to_active_job_on_idempotency_violation(
    tmp_path, monkeypatch, orig_exc: BaseException,
):
    engine, session, user, case, upload = _setup_isolated_queue_db(tmp_path)
    payload = {"value": "race"}
    active = job_queue.active_key("TEST_NOOP", upload.id, payload)
    try:
        with pytest.raises(IntegrityError):
            _run_with_race_flush_error(
                monkeypatch,
                orig_exc=orig_exc,
                rival_factory=lambda: QueuedJob(
                    kind="TEST_NOOP",
                    status="QUEUED",
                    resource="CPU",
                    case_id=case.id,
                    file_id=upload.id,
                    payload=payload,
                    idempotency_key="idem-other",
                    active_key=active,
                    requested_by_id=user.id,
                ),
                fn=lambda: job_queue.enqueue(
                    session,
                    "TEST_NOOP",
                    payload=payload,
                    requested_by=user,
                    case_id=case.id,
                    file_id=upload.id,
                    idempotency_key="idem-missing",
                    reuse_active=True,
                ),
            )
    finally:
        session.close()
        engine.dispose()
