"""Real PostgreSQL worker-generation fences in owned disposable schemas."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import os
import threading
import time

import pytest
from sqlalchemy import event, text, update
from sqlalchemy.orm import Session

from app.models.entities import QueuedJob, WorkerInstance
from app.services import job_queue, worker_registry as registry
from tests.test_postgres_queue_concurrency import pg_queue  # same owned-schema fixture

pytestmark = pytest.mark.skipif(not os.getenv("MEDTWIN_TEST_POSTGRES_URL"), reason="MEDTWIN_TEST_POSTGRES_URL is not set")


def test_postgres_presence_uses_advancing_utc_server_clock(pg_queue):
    with pg_queue.begin() as connection:
        connection.execute(text("SET TIME ZONE 'Pacific/Honolulu'"))
    identity = registry.register(pg_queue, list(registry.CANONICAL_KINDS))
    with Session(pg_queue) as db:
        assert db.execute(text("SHOW TimeZone")).scalar_one() == "Pacific/Honolulu"
        observed = db.get(WorkerInstance, identity.instance_id)
        assert abs((observed.heartbeat_at-datetime.utcnow()).total_seconds()) < 3
        assert registry.availability(db, mode="worker", cpu_slots=1, gpu_slots=1)["ready"]
    with pg_queue.begin() as connection:
        connection.execute(update(WorkerInstance).values(heartbeat_at=datetime.utcnow()-timedelta(seconds=32)))
    assert not registry.pulse(pg_queue, identity)
    # The freshness clock advances inside an existing transaction too.
    with pg_queue.connect() as connection:
        first = connection.execute(text("SELECT timezone('UTC', clock_timestamp())")).scalar_one()
        connection.execute(text("SELECT pg_sleep(0.04)"))
        second = connection.execute(text("SELECT timezone('UTC', clock_timestamp())")).scalar_one()
        assert second > first


@pytest.mark.parametrize("remove_generation_lock", [False, True])
def test_retirement_serializes_with_atomic_queue_claim_and_sensitivity(pg_queue, monkeypatch, remove_generation_lock):
    identity = registry.register(pg_queue, ["SYNTHETIC_REGISTRY"])
    with Session(pg_queue) as db:
        row = QueuedJob(kind="SYNTHETIC_REGISTRY", resource="CPU", payload={})
        db.add(row); db.commit(); identifier = row.id
    if remove_generation_lock:
        monkeypatch.setattr(registry, "lock_claim_generation", lambda db: True)
    at_claim = threading.Event(); release_claim = threading.Event(); at_stop = threading.Event()
    stop_pid = []
    def before_sql(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE queued_jobs SET") and "started_at=" in statement:
            at_claim.set()
            assert release_claim.wait(5)
        if statement.startswith("UPDATE worker_instances SET"):
            stop_pid.append(connection.connection.driver_connection.info.backend_pid)
            at_stop.set()
    event.listen(pg_queue, "before_cursor_execute", before_sql)
    def claim():
        with registry.claiming_as(identity), Session(pg_queue) as db:
            result = job_queue._claim(db, "synthetic-generation", job_id=identifier)
            return result is not None
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            claiming = pool.submit(claim)
            assert at_claim.wait(5)
            retiring = pool.submit(registry.stop, pg_queue, identity)
            try:
                assert at_stop.wait(5)
                deadline = time.monotonic()+2
                blocked = False
                while time.monotonic() < deadline:
                    with pg_queue.connect() as observer:
                        blocked = observer.execute(text(
                            "SELECT wait_event_type='Lock' FROM pg_stat_activity WHERE pid=:pid"
                        ), {"pid": stop_pid[0]}).scalar_one_or_none() is True
                    if blocked or retiring.done():
                        break
                    time.sleep(.02)
                assert blocked is (not remove_generation_lock)
                if remove_generation_lock:
                    assert retiring.result(timeout=2)
            finally:
                release_claim.set()
            assert claiming.result(timeout=5) is (not remove_generation_lock)
            assert retiring.result(timeout=5)
    finally:
        release_claim.set()
        event.remove(pg_queue, "before_cursor_execute", before_sql)
    with Session(pg_queue) as db:
        job = db.get(QueuedJob, identifier)
        assert job.attempts == (0 if remove_generation_lock else 1)
        assert db.get(WorkerInstance, identity.instance_id).state == "STOPPED"


def test_real_postgres_expiry_keeps_entered_registered_capacity_occupied(pg_queue, monkeypatch):
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 1)
    identity = registry.register(pg_queue, ["SYNTHETIC_REGISTRY"])
    with Session(pg_queue) as db:
        first = QueuedJob(kind="SYNTHETIC_REGISTRY", resource="CPU", payload={})
        second = QueuedJob(kind="SYNTHETIC_REGISTRY", resource="CPU", payload={})
        db.add_all([first, second]); db.commit()
        with registry.claiming_as(identity):
            claimed = job_queue.claim_execution(db, "owned-generation")
        assert claimed.job.id == first.id
        context = job_queue.JobContext(db, claimed.job, "owned-generation", 60, execution_claim=claimed.identity)
        context.progress(0)
        assert first.handler_entry_pending is False
        first.lease_expires_at = job_queue.now()-timedelta(seconds=5)
        db.commit()
        assert job_queue.reap_expired(db) == 0
        assert job_queue._claim(db, "successor", job_id=second.id) is None
        db.refresh(first); db.refresh(second)
        assert first.status == "RUNNING" and first.worker_instance_id == identity.instance_id
        assert second.status == "QUEUED" and second.attempts == 0


def test_generation_becomes_stale_during_actual_row_lock_wait(pg_queue, monkeypatch):
    # Wide enough that a slow step before the lock does not make the worker stale too early.
    monkeypatch.setattr(registry, "FRESH_SECONDS", 10)
    identity = registry.register(pg_queue, ["SYNTHETIC_REGISTRY"])
    with Session(pg_queue) as db:
        row = QueuedJob(kind="SYNTHETIC_REGISTRY", resource="CPU", payload={})
        db.add(row); db.commit(); identifier = row.id
    waiting = threading.Event(); decisions = []
    original = registry.lock_claim_generation
    def observed(db):
        decision = original(db)
        decisions.append(decision)
        return decision
    monkeypatch.setattr(registry, "lock_claim_generation", observed)
    def before_sql(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("SELECT worker_instances.id") and "FOR UPDATE" in statement:
            waiting.set()
    event.listen(pg_queue, "before_cursor_execute", before_sql)
    def claim():
        with registry.claiming_as(identity), Session(pg_queue) as db:
            return job_queue._claim(db, "synthetic-waiting", job_id=identifier) is not None
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with pg_queue.begin() as blocker:
                blocker.execute(update(WorkerInstance).where(WorkerInstance.id == identity.instance_id).values(
                    heartbeat_at=registry._clock(pg_queue)-timedelta(seconds=9.6)))
                future = pool.submit(claim)
                assert waiting.wait(3)
                time.sleep(.65)
            assert not future.result(timeout=3)
    finally:
        event.remove(pg_queue, "before_cursor_execute", before_sql)
    assert decisions == [False]  # rejected at generation check, before memory-snapshot age check
    with Session(pg_queue) as db:
        assert db.get(QueuedJob, identifier).attempts == 0


def test_generation_lock_timeout_is_admission_deferral_without_attempt(pg_queue):
    identity = registry.register(pg_queue, ["SYNTHETIC_REGISTRY"])
    with Session(pg_queue) as db:
        row = QueuedJob(kind="SYNTHETIC_REGISTRY", resource="CPU", payload={})
        db.add(row); db.commit(); identifier = row.id
    def claim():
        with registry.claiming_as(identity), Session(pg_queue) as db:
            assert job_queue._claim(db, "synthetic-timeout", job_id=identifier) is None
            assert not db.in_transaction()
    with ThreadPoolExecutor(max_workers=1) as pool:
        with pg_queue.begin() as blocker:
            blocker.execute(text("SELECT id FROM worker_instances WHERE id=:id FOR UPDATE"), {"id":identity.instance_id})
            pool.submit(claim).result(timeout=8)
    with Session(pg_queue) as db:
        assert db.get(QueuedJob, identifier).attempts == 0
