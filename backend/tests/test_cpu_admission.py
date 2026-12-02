"""Real synthetic CPU quota contention. No inference or GPU handlers run."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import multiprocessing
import threading

import pytest
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.models.entities import QueuedJob
from app.services import job_queue
from tests.test_queue_concurrency import queue_engine, _process_claim
from tests.test_postgres_queue_concurrency import pg_queue


@pytest.fixture(params=["sqlite", "postgresql"])
def admission_engine(request, queue_engine):
    return queue_engine if request.param == "sqlite" else request.getfixturevalue("pg_queue")


@pytest.mark.parametrize("slots", [1, 2])
@pytest.mark.parametrize("remove_quota", [False, True])
def test_cpu_capacity_and_broken_predicate_control(admission_engine, monkeypatch, slots, remove_quota):
    engine = admission_engine
    monkeypatch.setattr(job_queue, "CPU_SLOTS", slots)
    if remove_quota:
        monkeypatch.setattr(job_queue, "_capacity_predicate", lambda: QueuedJob.resource == "CPU")
    with Session(engine) as db:
        db.add_all([QueuedJob(kind="SYNTHETIC_CPU", resource="CPU", payload={}) for _ in range(4)])
        db.commit(); identifiers = [row.id for row in db.query(QueuedJob)]
    barrier = threading.Barrier(4, timeout=12)
    seen = set(); lock = threading.Lock()
    def overlap(connection, cursor, statement, parameters, context, executemany):
        if engine.dialect.name == "postgresql" and "pg_advisory_xact_lock(" in statement:
            identity = threading.get_ident()
            with lock:
                first = identity not in seen; seen.add(identity)
            if first: barrier.wait()
        if statement.startswith("UPDATE queued_jobs SET") and "started_at=" in statement:
            if engine.dialect.name == "sqlite": barrier.wait()
            else: statement = statement.replace(" RETURNING ", " AND (SELECT true FROM pg_sleep(0.15)) RETURNING ")
        return statement, parameters
    event.listen(engine, "before_cursor_execute", overlap, retval=True)
    def claim(identifier):
        with Session(engine) as db:
            row = job_queue._claim(db, f"cpu-{identifier}", job_id=identifier)
            assert not db.in_transaction()
            return row.id if row else None
    try:
        with ThreadPoolExecutor(max_workers=4) as pool: claimed = list(pool.map(claim, identifiers))
    finally: event.remove(engine, "before_cursor_execute", overlap)
    expected = 4 if remove_quota else slots
    assert sum(value is not None for value in claimed) == expected
    with Session(engine) as db:
        assert db.query(QueuedJob).filter_by(status="RUNNING").count() == expected
        assert sum(row.attempts for row in db.query(QueuedJob)) == expected


@pytest.mark.parametrize("slots", [1, 2])
def test_cpu_quota_is_shared_by_independent_processes(queue_engine, monkeypatch, slots):
    monkeypatch.setenv("MEDTWIN_CPU_SLOTS", str(slots))
    with Session(queue_engine) as db:
        db.add_all([QueuedJob(kind="SYNTHETIC_CPU", resource="CPU", payload={}) for _ in range(4)])
        db.commit(); identifiers = [row.id for row in db.query(QueuedJob)]
    context = multiprocessing.get_context("spawn")
    barrier, results = context.Barrier(4), context.Queue()
    workers = [context.Process(target=_process_claim, args=(queue_engine.url.database, identifier, barrier, results)) for identifier in identifiers]
    try:
        for worker in workers: worker.start()
        for worker in workers: worker.join(timeout=30)
        assert all(worker.exitcode == 0 for worker in workers)
        receipts = [results.get(timeout=3) for _ in workers]
        assert all(error is None for _, _, error in receipts)
        assert sum(claimed is not None for _, claimed, _ in receipts) == slots
    finally:
        for worker in workers:
            if worker.is_alive(): worker.terminate(); worker.join(timeout=5)
        results.close()


@pytest.mark.parametrize("blocked,other", [("CPU", "GPU"), ("GPU", "CPU")])
def test_blocked_resource_does_not_hide_other_resource(admission_engine, monkeypatch, blocked, other):
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 1)
    monkeypatch.setattr(job_queue, "GPU_SLOTS", 1)
    with Session(admission_engine) as db:
        db.add(QueuedJob(kind="SYNTHETIC", resource=blocked, status="RUNNING", attempts=1,
            lease_owner="busy", lease_expires_at=job_queue.now() + timedelta(minutes=5), payload={}))
        db.add_all([QueuedJob(kind="SYNTHETIC", resource=blocked, payload={}) for _ in range(25)])
        available = QueuedJob(kind="SYNTHETIC", resource=other, payload={})
        db.add(available); db.commit()
        claimed = job_queue._claim(db, "other-worker")
        assert claimed.id == available.id and claimed.resource == other
        assert sum(row.attempts for row in db.query(QueuedJob).filter_by(status="QUEUED")) == 0


@pytest.mark.parametrize("resource", ["CPU", " cpu ", "cpu"])
def test_legacy_cpu_spellings_share_quota_and_pause_does_not_consume_attempts(admission_engine, monkeypatch, resource):
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 1)
    with Session(admission_engine) as db:
        running = QueuedJob(kind="SYNTHETIC", resource=resource, status="RUNNING", attempts=1,
            lease_owner="busy", lease_expires_at=job_queue.now() + timedelta(minutes=5), payload={})
        waiting = QueuedJob(kind="SYNTHETIC", resource="CPU", payload={})
        db.add_all([running, waiting]); db.commit()
        db.refresh(running)
        reference=job_queue.job_reference(running)
        assert job_queue._claim(db, "deferred", job_id=waiting.id) is None
        job_queue.cancel(db,running,reference=reference)
        assert job_queue._claim(db, "still-deferred", job_id=waiting.id) is None  # running cancellation retains capacity
        job_queue._finish(db,running,"busy",attempt_number=1,execution_token=None,
                          reference=reference,status="CANCELLED")
        monkeypatch.setattr(job_queue, "CPU_SLOTS", 0)
        assert job_queue._claim(db, "paused", job_id=waiting.id) is None
        db.refresh(waiting); assert waiting.attempts == 0
        monkeypatch.setattr(job_queue, "CPU_SLOTS", 1)
        assert job_queue._claim(db, "resumed", job_id=waiting.id).id == waiting.id


@pytest.mark.parametrize("raw,expected", [("0", 0), ("2", 2), ("-1", 0), ("unlimited", 0), ("", 0), (str(2**100), 0)])
def test_cpu_slot_configuration_fails_closed_without_echoing_values(monkeypatch, caplog, raw, expected):
    monkeypatch.setenv("MEDTWIN_CPU_SLOTS", raw)
    assert job_queue._configured_cpu_slots() == expected
    assert "unlimited" not in caplog.text
