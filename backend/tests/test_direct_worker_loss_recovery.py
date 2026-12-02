"""A DIRECT worker that died during execution: its job ends (never auto-re-queued) only when the death is proven.

Synthetic rows only. Ledger item 4 (docs/implementation/2026-11-19/DIRECT_WORKER_LOSS_RECOVERY.md); the failed
actual-crash demonstration is artifacts/implementation-2026-11-19/recovery-demo/proof.json.
"""
from datetime import datetime, timedelta, timezone
import socket
import subprocess
import sys

import psutil
import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.database import Base, build_engine
from app.models.entities import QueuedJob, WorkerCapacityReservation, WorkerInstance
from app.services import job_queue, worker_registry as registry
from tests.test_postgres_queue_concurrency import pg_queue  # noqa: F401 - fixture


@pytest.fixture(params=["sqlite", "sqlcipher", "postgresql"])
def store(request, tmp_path, monkeypatch):
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 1)
    monkeypatch.setattr(job_queue, "GPU_SLOTS", 1)
    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_LOSS", lambda db, job, context: {})
    # Dispatch-time memory admission is not under test here (test_memory_admission.py covers it).
    monkeypatch.setattr(job_queue.memory_admission, "check", lambda: {"allowed": True, "enabled": False})
    if request.param == "postgresql":
        yield request.getfixturevalue("pg_queue")
        return
    mode = "sqlcipher" if request.param == "sqlcipher" else "off"
    engine = build_engine(f"sqlite:///{(tmp_path / 'loss.db').as_posix()}", mode, "x'" + "51" * 32 + "'" if mode == "sqlcipher" else None)
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()


def exited_pid() -> int:
    child = subprocess.Popen([sys.executable, "-c", "pass"])
    child.wait(timeout=30)
    return child.pid


def running_entered_job(engine, owner, *, cancel=False, registered_at=None, stale=True, state="BUSY"):
    """A RUNNING, handler-entered job of a registered DIRECT worker whose lease has expired."""
    identity = registry.register(engine, ["SYNTHETIC_LOSS"])
    with Session(engine) as db:
        job, _ = job_queue.enqueue(db, "SYNTHETIC_LOSS", payload={}, requested_by=None, max_attempts=3)
        with registry.claiming_as(identity):
            claimed = job_queue._claim(db, owner, job_id=job.id)
        assert claimed is not None and claimed.worker_instance_id == identity.instance_id
        job_id = claimed.id
        db.execute(update(QueuedJob).where(QueuedJob.id == job_id).values(
            handler_entry_pending=False, cancel_requested=cancel, lease_expires_at=job_queue.now() - timedelta(seconds=5)))
        values = {"state": state}
        if stale:
            values["heartbeat_at"] = datetime.utcnow() - timedelta(seconds=registry.FRESH_SECONDS + 30)
        if registered_at is not None:
            values["started_at"] = registered_at
        db.execute(update(WorkerInstance).where(WorkerInstance.id == identity.instance_id).values(**values))
        db.commit()
    return job_id


def reap(engine):
    with Session(engine) as db:
        return job_queue.reap_expired(db)


def job_row(engine, job_id):
    with Session(engine) as db:
        return db.get(QueuedJob, job_id)


def local(pid):
    return f"{socket.gethostname()}:{pid}"


def test_proven_dead_worker_job_fails_without_rerun_and_frees_capacity(store):
    job_id = running_entered_job(store, local(exited_pid()))
    assert reap(store) == 1
    job = job_row(store, job_id)
    assert job.status == "FAILED" and job.attempts == 1 and job.last_error == job_queue.WORKER_LOST_CODE
    assert job.lease_owner is None and job.lease_expires_at is None and job.finished_at is not None
    assert "retry" in job.message.lower()
    assert reap(store) == 0
    # The CPU slot the lost job occupied is free again for new work.
    with Session(store) as db:
        follower, _ = job_queue.enqueue(db, "SYNTHETIC_LOSS", payload={}, requested_by=None)
        successor = registry.register(store, ["SYNTHETIC_LOSS"])
        with registry.claiming_as(successor):
            assert job_queue._claim(db, local(1), job_id=follower.id) is not None


def test_cancel_request_on_a_lost_job_becomes_cancelled(store):
    job_id = running_entered_job(store, local(exited_pid()), cancel=True)
    assert reap(store) == 1
    assert job_row(store, job_id).status == "CANCELLED"


@pytest.mark.parametrize("case", ["live_original", "fresh_heartbeat", "other_host", "custom_worker_id"])
def test_unproven_loss_keeps_the_claim(store, case):
    me = psutil.Process()
    owner, kwargs = local(exited_pid()), {}
    if case == "live_original":  # this test process predates the registration below, so it counts as the worker
        owner = local(me.pid)
    elif case == "fresh_heartbeat":
        kwargs["stale"] = False
    elif case == "other_host":
        owner = "another-host.invalid:4242"
    else:
        owner = "owned-generation"
    job_id = running_entered_job(store, owner, **kwargs)
    assert reap(store) == 0
    job = job_row(store, job_id)
    assert job.status == "RUNNING" and job.lease_owner == owner


def test_reused_pid_created_after_registration_proves_the_worker_gone(store):
    me = psutil.Process()
    registered = datetime.fromtimestamp(me.create_time() - 60, tz=timezone.utc).replace(tzinfo=None)
    job_id = running_entered_job(store, local(me.pid), registered_at=registered)
    assert reap(store) == 1
    assert job_row(store, job_id).status == "FAILED"


def test_stopped_or_faulted_generation_with_a_dead_process_is_recovered(store):
    job_id = running_entered_job(store, local(exited_pid()), stale=False, state="FAULTED")
    assert reap(store) == 1
    assert job_row(store, job_id).status == "FAILED"


def test_capacity_hold_keeps_the_existing_gate(store):
    job_id = running_entered_job(store, local(exited_pid()))
    with Session(store) as db:
        job = db.get(QueuedJob, job_id)
        db.add(WorkerCapacityReservation(worker_instance_id=job.worker_instance_id, job_id=job.id, original_job_id=job.id,
                                         attempt_number=job.attempts, resource="CPU", execution_owner=job.lease_owner,
                                         state="HELD", acquired_at=datetime.utcnow()))
        db.commit()
    assert reap(store) == 0
    assert job_row(store, job_id).status == "RUNNING"


def test_lease_renewed_between_check_and_write_is_not_overwritten(store, monkeypatch):
    job_id = running_entered_job(store, local(exited_pid()))
    proven = job_queue._owner_process_gone

    def renewed_during_check(owner, registered_at):
        # Another connection renews the lease after the candidate read and before the conditional write.
        with Session(store) as other:
            other.execute(update(QueuedJob).where(QueuedJob.id == job_id).values(lease_expires_at=job_queue.now() + timedelta(minutes=5)))
            other.commit()
        return proven(owner, registered_at)

    monkeypatch.setattr(job_queue, "_owner_process_gone", renewed_during_check)
    assert reap(store) == 0
    assert job_row(store, job_id).status == "RUNNING"
