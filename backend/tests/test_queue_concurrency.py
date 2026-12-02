"""Real independent SQLite connections, synthetic rows only; no handlers use GPU."""
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
import threading
import multiprocessing
import time

import pytest
from sqlalchemy import event, update
from sqlalchemy.orm import Session

from app.database import Base, build_engine, release_connection
from app.models.entities import QueuedJob
from app.services import job_queue, worker_registry
from tests.test_postgres_queue_concurrency import pg_queue  # same disposable PostgreSQL fixture


def _process_claim(database_path, identifier, barrier, results):
    engine = build_engine(f"sqlite:///{database_path}")
    def align(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE queued_jobs SET") and "started_at=" in statement:
            barrier.wait(timeout=15)
    event.listen(engine, "before_cursor_execute", align)
    try:
        with Session(engine) as db:
            row = job_queue._claim(db, f"process-{identifier}", job_id=identifier)
            results.put((identifier, row.id if row else None, None))
    except Exception as exc:
        results.put((identifier, None, type(exc).__name__))
    finally:
        engine.dispose()


@pytest.fixture
def queue_engine(tmp_path):
    engine = build_engine(f"sqlite:///{(tmp_path / 'synthetic-queue.db').as_posix()}")
    Base.metadata.create_all(engine)
    yield engine
    engine.dispose()


@pytest.fixture(params=["sqlite", "postgresql"])
def concurrent_engine(request, queue_engine):
    return queue_engine if request.param == "sqlite" else request.getfixturevalue("pg_queue")


@pytest.mark.parametrize("slots", [1, 2])
def test_independent_connections_cannot_overbook_gpu_slots(queue_engine, monkeypatch, slots):
    monkeypatch.setattr(job_queue, "GPU_SLOTS", slots)
    with Session(queue_engine) as db:
        db.add_all([QueuedJob(kind="SYNTHETIC_NO_GPU", resource="GPU", payload={}) for _ in range(4)])
        db.commit()
        ids = [job.id for job in db.query(QueuedJob).order_by(QueuedJob.id)]
    barrier = threading.Barrier(4, timeout=10)

    def before_claim(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE queued_jobs SET") and "started_at=" in statement:
            barrier.wait()

    event.listen(queue_engine, "before_cursor_execute", before_claim)
    def claim_one(identifier):
        with Session(queue_engine) as db:
            job = job_queue._claim(db, f"synthetic-{identifier}", job_id=identifier)
            return job.id if job else None
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            claimed = list(pool.map(claim_one, ids))
    finally:
        event.remove(queue_engine, "before_cursor_execute", before_claim)
    with Session(queue_engine) as db:
        jobs = db.query(QueuedJob).all()
        assert sum(job.status == "RUNNING" for job in jobs) == slots
        assert sum(job.attempts for job in jobs) == slots
        assert sum(identifier is not None for identifier in claimed) == slots


def test_independent_processes_cannot_overbook_gpu_slots(queue_engine, monkeypatch):
    monkeypatch.setenv("MEDTWIN_GPU_SLOTS", "1")
    with Session(queue_engine) as db:
        db.add_all([QueuedJob(kind="SYNTHETIC_NO_GPU", resource="GPU", payload={}) for _ in range(4)])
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
        assert sum(claimed is not None for _, claimed, _ in receipts) == 1
        with Session(queue_engine) as db:
            assert db.query(QueuedJob).filter_by(status="RUNNING", resource="GPU").count() == 1
    finally:
        for worker in workers:
            if worker.is_alive(): worker.terminate(); worker.join(timeout=5)
        results.close()


def test_full_gpu_window_does_not_starve_cpu(queue_engine, monkeypatch):
    monkeypatch.setattr(job_queue, "GPU_SLOTS", 1)
    with Session(queue_engine) as db:
        db.add(QueuedJob(kind="SYNTHETIC", resource="GPU", status="RUNNING", attempts=1,
                         lease_owner="busy", lease_expires_at=job_queue.now()+timedelta(minutes=5), payload={}))
        db.add_all([QueuedJob(kind="SYNTHETIC", resource="GPU", payload={}) for _ in range(25)])
        cpu = QueuedJob(kind="SYNTHETIC", resource="CPU", payload={})
        db.add(cpu); db.commit()
        claimed = job_queue._claim(db, "cpu-worker")
        assert claimed.id == cpu.id and claimed.resource == "CPU"


@pytest.mark.parametrize("interleaving", ["renew", "complete", "cancel"])
def test_reaper_uses_current_expiry_terminal_and_cancel_state(concurrent_engine, interleaving):
    queue_engine = concurrent_engine
    with Session(queue_engine) as db:
        row = QueuedJob(kind="SYNTHETIC", resource="GPU", status="RUNNING", attempts=1,
                        lease_owner="original", lease_expires_at=job_queue.now()-timedelta(seconds=5), payload={})
        db.add(row); db.commit(); identifier = row.id
    changed = False
    def intervene(connection, cursor, statement, parameters, context, executemany):
        nonlocal changed
        if not changed and statement.startswith("UPDATE queued_jobs SET") and "CASE" in statement:
            changed = True
            values = ({"lease_expires_at": job_queue.now()+timedelta(minutes=5)} if interleaving == "renew" else
                      {"status": "SUCCEEDED", "lease_owner": None, "result_ref": {"preserved": True}} if interleaving == "complete" else
                      {"cancel_requested": True})
            with Session(queue_engine) as other:
                other.execute(update(QueuedJob).where(QueuedJob.id == identifier).values(**values)); other.commit()
    event.listen(queue_engine, "before_cursor_execute", intervene)
    try:
        with Session(queue_engine) as db:
            count = job_queue.reap_expired(db)
            job = db.get(QueuedJob, identifier)
            assert changed
            assert count == (1 if interleaving == "cancel" else 0)
            assert job.status == {"renew": "RUNNING", "complete": "SUCCEEDED", "cancel": "CANCELLED"}[interleaving]
            if interleaving == "complete": assert job.result_ref == {"preserved": True}
    finally:
        event.remove(queue_engine, "before_cursor_execute", intervene)


@pytest.mark.parametrize("outcome", ["progress", "success", "failure", "retry"])
def test_reused_worker_id_does_not_allow_old_attempt_to_write(concurrent_engine, monkeypatch, outcome):
    queue_engine = concurrent_engine
    with Session(queue_engine) as db:
        row = QueuedJob(kind="SYNTHETIC_FENCE", payload={})
        db.add(row); db.commit()
        claimed = job_queue._claim(db, "reused-worker", job_id=row.id)
        identifier = claimed.id
        def stale_handler(session, job, context):
            with Session(queue_engine) as successor:
                successor.execute(update(QueuedJob).where(QueuedJob.id == identifier).values(
                    attempts=2, lease_owner="reused-worker", status="RUNNING", progress=11,
                    lease_expires_at=job_queue.now()+timedelta(minutes=5), result_ref={"successor": True}))
                successor.commit()
            if outcome == "progress": context.progress(99, "stale")
            if outcome == "failure": raise ValueError("synthetic stale failure")
            if outcome == "retry": raise job_queue.RetryableJobError("synthetic stale retry")
            return {"stale": True}
        monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_FENCE", stale_handler)
        monkeypatch.setattr(job_queue._LeaseKeeper, "start", lambda self: None)
        monkeypatch.setattr(job_queue._LeaseKeeper, "stop", lambda self: None)
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db,claimed,"reused-worker",execution_claim=job_queue.claim_identity(claimed))
        db.refresh(claimed)
        result=claimed
        assert result.status == "RUNNING" and result.attempts == 2
        assert result.progress == 11 and result.result_ref == {"successor": True}
        assert result.last_error is None and result.not_before is None


def test_cancel_and_duplicate_claim_preserve_terminal_state(queue_engine):
    with Session(queue_engine) as stale, Session(queue_engine) as other:
        job = QueuedJob(kind="SYNTHETIC", payload={})
        stale.add(job); stale.commit()
        identifier = job.id
        claimed = job_queue._claim(other, "winner", job_id=identifier)
        assert job_queue._claim(other, "duplicate", job_id=identifier) is None
        other.refresh(claimed); assert claimed.attempts == 1
        reference=job_queue.job_reference(job)
        job_queue.cancel(stale,job,reference=reference)  # stale previously QUEUED object must not erase RUNNING
        other.refresh(claimed)
        assert claimed.status == "RUNNING" and claimed.cancel_requested
        other.execute(update(QueuedJob).where(QueuedJob.id == identifier).values(status="SUCCEEDED")); other.commit()
        job_queue.cancel(stale,job,reference=reference)
        other.refresh(claimed); assert claimed.status == "SUCCEEDED"


@pytest.mark.parametrize("retry", [False, True])
def test_cancellation_wins_over_completion_or_transient_retry(concurrent_engine, monkeypatch, retry):
    queue_engine = concurrent_engine
    def cancel_in_flight(db, job, context):
        with Session(queue_engine) as other:
            current=other.get(QueuedJob,job.id)
            job_queue.cancel(other,current,reference=job_queue.job_reference(current))
        if retry: raise job_queue.RetryableJobError("synthetic temporary fault")
        return {"retained_derived_reference": True}
    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_CANCEL_RACE", cancel_in_flight)
    with Session(queue_engine) as db:
        job, _ = job_queue.enqueue(db, "SYNTHETIC_CANCEL_RACE", payload={}, requested_by=None)
        claimed=job_queue.claim_execution(db,"worker",job_id=job.id,expected_job=job_queue.job_reference(job))
        result=job_queue.run_claimed(db,claimed.job,"worker",execution_claim=claimed.identity)
        assert result.status == "CANCELLED" and result.finished_at is not None
        assert result.not_before is None
        assert job_queue._claim(db, "retry-worker", job_id=job.id) is None


def test_explicit_empty_kind_selection_never_claims_unrelated_work(queue_engine):
    with Session(queue_engine) as db:
        db.add(QueuedJob(kind="SYNTHETIC", payload={})); db.commit()
        assert job_queue._claim(db, "empty-selector", kinds=[]) is None
        assert db.query(QueuedJob).one().attempts == 0


def test_old_heartbeat_cannot_renew_same_worker_successor(concurrent_engine):
    with Session(concurrent_engine) as db:
        job = QueuedJob(kind="SYNTHETIC", payload={})
        db.add(job); db.commit()
        claimed = job_queue._claim(db, "reused", job_id=job.id)
        identifier, attempt, token = claimed.id, claimed.attempts, claimed.execution_token
        expected_expiry = job_queue.now()+timedelta(minutes=5)
        db.execute(update(QueuedJob).where(QueuedJob.id == identifier).values(attempts=attempt+1, lease_expires_at=expected_expiry))
        db.commit()
    keeper = job_queue._LeaseKeeper(concurrent_engine, identifier, "reused", 1, attempt, token)
    keeper.start()
    keeper.join(timeout=3)
    try:
        assert not keeper.is_alive() and keeper.renewals == 0
        with Session(concurrent_engine) as db:
            assert db.get(QueuedJob, identifier).lease_expires_at == expected_expiry
    finally:
        keeper.stop()


@pytest.mark.parametrize("output", [None, [], {"invalid": float("nan")}])
def test_invalid_completion_becomes_failed_without_reexecuting(queue_engine, monkeypatch, output):
    calls = []
    def invalid_handler(db, job, context):
        calls.append(job.id); return output
    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_INVALID_RESULT", invalid_handler)
    with Session(queue_engine) as db:
        job, _ = job_queue.enqueue(db, "SYNTHETIC_INVALID_RESULT", payload={}, requested_by=None)
        result = job_queue.process_next(db, "worker")
        assert result.id == job.id and result.status == "FAILED" and result.attempts == 1
        assert result.last_error == "JOB_COMPLETION_FAILED"
        assert job_queue.process_next(db, "worker") is None and calls == [job.id]


def test_completion_database_fault_is_recorded_with_safe_failure_code(queue_engine, monkeypatch):
    from sqlalchemy.exc import OperationalError
    original = job_queue._finish
    def fail_success_once(db, job, worker_id, **values):
        if values["status"] == "SUCCEEDED":
            raise OperationalError("synthetic", {}, RuntimeError("synthetic storage disconnect"))
        return original(db, job, worker_id, **values)
    monkeypatch.setattr(job_queue, "_finish", fail_success_once)
    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_STORAGE_FAULT", lambda db, job, context: {})
    with Session(queue_engine) as db:
        job_queue.enqueue(db, "SYNTHETIC_STORAGE_FAULT", payload={}, requested_by=None)
        result = job_queue.process_next(db, "worker")
        assert result.status == "FAILED" and result.attempts == 1
        assert result.last_error == "JOB_COMPLETION_FAILED"


def test_invalid_running_lease_is_quarantined_without_retry(queue_engine):
    with Session(queue_engine) as db:
        broken = QueuedJob(kind="SYNTHETIC", resource="GPU", status="RUNNING", payload={}, attempts=1)
        db.add(broken); db.commit()
        assert job_queue.reap_expired(db) == 1
        db.refresh(broken)
        assert broken.status == "FAILED" and broken.last_error.startswith("LEASE_METADATA_INVALID:")
        assert job_queue._claim(db, "next", job_id=broken.id) is None


def test_resource_spelling_cannot_bypass_gpu_quota(queue_engine, monkeypatch):
    monkeypatch.setattr(job_queue, "GPU_SLOTS", 1)
    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_RESOURCE", lambda db, job, context: {})
    with Session(queue_engine) as db:
        a, _ = job_queue.enqueue(db, "SYNTHETIC_RESOURCE", payload={}, requested_by=None, resource="GPU")
        b, _ = job_queue.enqueue(db, "SYNTHETIC_RESOURCE", payload={}, requested_by=None, resource=" gpu ")
        assert b.resource == "GPU"
        assert job_queue._claim(db, "a", job_id=a.id)
        assert job_queue._claim(db, "b", job_id=b.id) is None
        with pytest.raises(ValueError, match="JOB_RESOURCE_UNSUPPORTED"):
            job_queue.enqueue(db, "SYNTHETIC_RESOURCE", payload={}, requested_by=None, resource="OTHER")


@pytest.mark.parametrize("raw,expected", [("0",0),("2",2),("-1",0),("bad",0)])
def test_invalid_gpu_capacity_fails_closed_without_import_crash(monkeypatch, raw, expected):
    monkeypatch.setenv("MEDTWIN_GPU_SLOTS",raw)
    assert job_queue._configured_gpu_slots() == expected


@pytest.mark.parametrize("resource", [" GPU", "GPU ", "TPU", ""])
def test_legacy_running_resources_cannot_evade_gpu_occupancy(concurrent_engine, monkeypatch, resource):
    monkeypatch.setattr(job_queue, "GPU_SLOTS", 1)
    with Session(concurrent_engine) as db:
        db.add(QueuedJob(kind="SYNTHETIC", resource=resource, status="RUNNING", attempts=1, lease_owner="legacy",
                         lease_expires_at=job_queue.now()+timedelta(minutes=5), payload={}))
        waiting = QueuedJob(kind="SYNTHETIC", resource="GPU", payload={})
        cpu = QueuedJob(kind="SYNTHETIC", resource="CPU", payload={})
        db.add_all([waiting,cpu]); db.commit()
        assert job_queue._claim(db,"no-bypass",job_id=waiting.id) is None
        if resource.strip().upper() == "GPU":
            assert job_queue._claim(db,"cpu-progress",job_id=cpu.id).id == cpu.id
        else:
            # Unknown running work now occupies BOTH quotas. It cannot be
            # assumed safe for CPU admission merely because its type is corrupt.
            assert job_queue._claim(db,"cpu-no-bypass",job_id=cpu.id) is None
            db.refresh(cpu); assert cpu.attempts == 0
            legacy = db.query(QueuedJob).filter_by(lease_owner="legacy").one()
            job_queue._finish(db,legacy,"legacy",attempt_number=1,execution_token=None,
                              reference=job_queue.job_reference(legacy),status="FAILED")
            assert job_queue._claim(db,"cpu-recovered",job_id=cpu.id).id == cpu.id


@pytest.mark.parametrize("resource", ["TPU", ""])
def test_unknown_queued_resources_refuse_without_consuming_attempts(queue_engine, resource):
    with Session(queue_engine) as db:
        row = QueuedJob(kind="SYNTHETIC", resource=resource, payload={}); db.add(row); db.commit()
        assert job_queue._claim(db,"refuse",job_id=row.id) is None
        db.refresh(row); assert row.status == "QUEUED" and row.attempts == 0


def test_takeover_before_entry_never_executes_stale_handler(concurrent_engine, monkeypatch):
    calls=[]
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_STALE_ENTRY",lambda db,job,context: calls.append(job.id) or {})
    with Session(concurrent_engine,expire_on_commit=False) as db:
        job,_=job_queue.enqueue(db,"SYNTHETIC_STALE_ENTRY",payload={},requested_by=None)
        claimed=job_queue._claim(db,"reused",job_id=job.id)
        with Session(concurrent_engine) as other:
            other.execute(update(QueuedJob).where(QueuedJob.id==job.id).values(attempts=2,progress=11,result_ref={"successor":True}))
            other.commit()
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db,claimed,"reused",execution_claim=job_queue.claim_identity(claimed))
        db.refresh(claimed)
        result=claimed
        assert calls == [] and result.attempts == 2 and result.status == "RUNNING"
        assert result.progress == 11 and result.result_ref == {"successor":True}


def test_entry_database_fault_leaves_handler_unexecuted_and_recoverable(queue_engine, monkeypatch):
    from sqlalchemy.exc import OperationalError
    calls=[]
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_ENTRY_DB_FAULT",lambda db,job,context: calls.append(job.id) or {})
    with Session(queue_engine) as db:
        job,_=job_queue.enqueue(db,"SYNTHETIC_ENTRY_DB_FAULT",payload={},requested_by=None)
        claimed=job_queue._claim(db,"worker",job_id=job.id)
        def fail_entry(*args,**kwargs):
            raise OperationalError("PRIVATE_SQL_SENTINEL",{"payload":"PRIVATE_PARAM_SENTINEL"},RuntimeError("synthetic"))
        monkeypatch.setattr(job_queue.JobContext,"progress",fail_entry)
        with pytest.raises(OperationalError):
            job_queue.run_claimed(db,claimed,"worker",execution_claim=job_queue.claim_identity(claimed))
        db.rollback(); db.refresh(claimed)
        assert calls == [] and claimed.status == "RUNNING" and claimed.last_error is None


def test_direct_expiry_wins_after_entry_reads_ownership(concurrent_engine, monkeypatch):
    kind = "SYNTHETIC_ENTRY_RACE"
    calls = []
    monkeypatch.setitem(job_queue.HANDLERS, kind, lambda db, job, context: calls.append(job.id) or {})
    prior = worker_registry.register(concurrent_engine, [kind])
    successor = worker_registry.register(concurrent_engine, [kind])
    with Session(concurrent_engine, expire_on_commit=False) as db:
        with worker_registry.claiming_as(prior):
            job, _ = job_queue.enqueue(db, kind, payload={}, requested_by=None)
            claim = job_queue.claim_execution(db, "reused-owner")
        job.lease_expires_at = job_queue.now() - timedelta(seconds=2)
        db.commit()

        def intervene(entry_session, _inputs):
            release_connection(entry_session)
            with Session(concurrent_engine) as other, worker_registry.claiming_as(successor):
                next_claim = job_queue.claim_execution(other, "reused-owner")
                assert next_claim.job.id == job.id and next_claim.job.attempts == 2
                result = job_queue.run_claimed(other, next_claim.job, "reused-owner", execution_claim=next_claim.identity)
                assert result.status == "SUCCEEDED"

        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db, claim.job, "reused-owner", execution_claim=claim.identity, input_validator=intervene)
        db.refresh(job)
        assert calls == [job.id]
        assert job.status == "SUCCEEDED" and job.attempts == 2 and job.handler_entry_pending is False


def test_handler_database_errors_never_store_sql_or_parameters(queue_engine, monkeypatch, caplog):
    from sqlalchemy.exc import OperationalError
    def fail(db,job,context):
        raise OperationalError("PRIVATE_SQL_SENTINEL",{"payload":"PRIVATE_PARAM_SENTINEL"},RuntimeError("synthetic"))
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_PRIVATE_DB_FAULT",fail)
    with Session(queue_engine) as db:
        job_queue.enqueue(db,"SYNTHETIC_PRIVATE_DB_FAULT",payload={},requested_by=None)
        result=job_queue.process_next(db,"worker")
        assert result.status == "FAILED" and result.last_error == "JOB_HANDLER_FAILED"
        assert result.attempts == 1 and result.result_ref is None
        observed = str(job_queue.serialize(result)) + caplog.text
        assert "PRIVATE_SQL_SENTINEL" not in observed and "PRIVATE_PARAM_SENTINEL" not in observed
