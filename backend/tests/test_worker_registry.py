"""Synthetic availability, claim fencing and conservative expiry controls."""
from dataclasses import replace
from datetime import datetime, timedelta
import json
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest
from sqlalchemy import text, update
from sqlalchemy import event
from sqlalchemy.orm import Session

from app.database import Base, build_engine
from app.models.entities import QueuedJob, WorkerInstance
from app.services import job_queue, worker_registry as registry


@pytest.fixture
def engine(tmp_path, monkeypatch):
    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_REGISTRY", lambda db, job, context: {})
    value = build_engine(f"sqlite:///{(tmp_path/'registry.db').as_posix()}")
    Base.metadata.create_all(value)
    yield value
    value.dispose()


def availability(engine, mode="worker", cpu=1, gpu=1):
    with Session(engine) as db:
        return registry.availability(db, mode=mode, cpu_slots=cpu, gpu_slots=gpu)


def age(engine, identity, seconds):
    with engine.begin() as connection:
        connection.execute(update(WorkerInstance).where(WorkerInstance.id == identity.instance_id).values(
            heartbeat_at=datetime.utcnow()-timedelta(seconds=seconds)))


def test_no_worker_cannot_look_ready_but_inline_needs_none(engine):
    missing = availability(engine)
    assert not missing["ready"] and set(missing["missing_kinds"]) == set(registry.CANONICAL_KINDS)
    assert availability(engine, mode="inline")["ready"]


def test_presence_maintains_explicit_supervised_policy_and_cannot_revive_revoked_generation(engine, monkeypatch):
    monkeypatch.setattr(registry, "HEARTBEAT_SECONDS", .01)
    presence = registry.Presence(engine, ["UPLOAD_ANALYSIS"], execution_policy="SUPERVISED")
    assert presence.identity.execution_policy == "SUPERVISED"
    observed = threading.Event()
    pulse = registry.pulse
    def counted(*args, **kwargs):
        result = pulse(*args, **kwargs)
        if result: observed.set()
        return result
    monkeypatch.setattr(registry, "pulse", counted)
    presence.start()
    try:
        assert observed.wait(2)
        with Session(engine) as db:
            assert db.get(WorkerInstance, presence.identity.instance_id).execution_policy == "SUPERVISED"
        assert registry.stop(engine, presence.identity)
        assert presence.lost.wait(2)
        assert not presence.state("BUSY")
    finally:
        presence.close()


def test_split_workloads_cover_all_kinds_without_exposing_identity(engine):
    document = registry.register(engine, ["UPLOAD_ANALYSIS"])
    assert not availability(engine)["ready"]
    inference = registry.register(engine, list(set(registry.CANONICAL_KINDS)-{"UPLOAD_ANALYSIS"}))
    result = availability(engine)
    assert result["ready"] and result["fresh_compatible_instances"] == 2
    serialized = json.dumps(result)
    for identity in (document, inference):
        assert identity.instance_id not in serialized and identity.token not in serialized
        assert identity.token not in repr(identity)


@pytest.mark.parametrize("seconds", [registry.FRESH_SECONDS+2, -3600])
def test_stale_or_future_generation_cannot_revive_or_advertise(engine, seconds):
    identity = registry.register(engine, list(registry.CANONICAL_KINDS))
    age(engine, identity, seconds)
    assert not registry.pulse(engine, identity, "IDLE")
    assert not availability(engine)["ready"]
    assert registry.stop(engine, identity)


def test_forged_token_or_changed_kinds_cannot_touch_or_stop(engine):
    identity = registry.register(engine, ["UPLOAD_ANALYSIS"])
    for forged in (replace(identity, token="wrong"), replace(identity, kinds=("MULTIMODEL_INFERENCE",))):
        assert not registry.pulse(engine, forged, "BUSY")
        assert not registry.stop(engine, forged)
    assert registry.pulse(engine, identity, "BUSY")
    assert registry.stop(engine, identity)
    assert not registry.pulse(engine, identity, "IDLE")
    successor = registry.register(engine, ["UPLOAD_ANALYSIS"])
    assert successor.instance_id != identity.instance_id and successor.token != identity.token
    assert not registry.pulse(engine, identity)


@pytest.mark.parametrize("kinds", [[], ["bad kind"], [12], "UPLOAD_ANALYSIS", ["A"*49]])
def test_invalid_declarations_fail_before_registration(engine, kinds):
    with pytest.raises(ValueError, match="REGISTERED_KINDS"):
        registry.register(engine, kinds)
    with Session(engine) as db:
        assert db.query(WorkerInstance).count() == 0


def test_modified_declaration_is_not_advertised(engine):
    identity = registry.register(engine, list(registry.CANONICAL_KINDS))
    with engine.begin() as connection:
        connection.execute(update(WorkerInstance).where(WorkerInstance.id == identity.instance_id).values(
            supported_kinds=["UPLOAD_ANALYSIS"]))
    assert not availability(engine)["ready"]


def test_capacity_pauses_are_explicit(engine):
    registry.register(engine, list(registry.CANONICAL_KINDS))
    paused = availability(engine, cpu=0, gpu=0)
    assert not paused["ready"] and paused["status"] == "CAPACITY_PAUSED"
    partial = availability(engine, gpu=0)
    assert partial["ready"] and partial["status"] == "READY_PARTIAL_CAPACITY_PAUSE"
    assert partial["paused_resources"] == ["GPU"]


@pytest.mark.parametrize("mode", ["inline", "worker"])
def test_retained_claim_degrades_readiness_even_with_fresh_workers(engine, mode):
    identity = registry.register(engine, list(registry.CANONICAL_KINDS))
    with Session(engine) as db:
        db.add(QueuedJob(kind="UPLOAD_ANALYSIS", resource="CPU", payload={}, status="RUNNING",
                         worker_instance_id=identity.instance_id, lease_owner="synthetic",
                         lease_expires_at=datetime.utcnow()-timedelta(seconds=5)))
        db.commit()
    result = availability(engine, mode=mode)
    assert not result["ready"] and result["status"] == "RECOVERY_REQUIRED"
    assert result["retained_expired_claims"] == 1 and result["recovery_required_resources"] == ["CPU"]
    assert identity.instance_id not in json.dumps(result)


def test_unknown_resource_recovery_holds_both_quotas(engine):
    identity = registry.register(engine, list(registry.CANONICAL_KINDS))
    with Session(engine) as db:
        db.add(QueuedJob(kind="UPLOAD_ANALYSIS", resource="unknown", payload={}, status="RUNNING",
                         worker_instance_id=identity.instance_id, lease_owner=None, lease_expires_at=None))
        db.commit()
    assert availability(engine)["recovery_required_resources"] == ["CPU", "GPU"]


def test_production_handlers_and_availability_contract_stay_in_sync():
    command = [sys.executable, "-c", "import json; from app.services import job_handlers, job_queue; print(json.dumps(sorted(job_queue.HANDLERS)))"]
    result = subprocess.run(command, cwd=Path(__file__).resolve().parents[1],
                            env={**os.environ, "CUDA_VISIBLE_DEVICES":"-1"}, capture_output=True, text=True, timeout=30)
    assert result.returncode == 0
    actual = json.loads(result.stdout.strip().splitlines()[-1])
    assert set(actual) == set(registry.CANONICAL_KINDS)
    assert registry._kinds(actual) == tuple(actual)


@pytest.mark.parametrize("entry_state,invalid_lease", [(False, False), (None, False), (True, True)])
def test_expired_registered_claim_retains_capacity_and_attempt(engine, monkeypatch, entry_state, invalid_lease):
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 1)
    identity = registry.register(engine, ["SYNTHETIC_REGISTRY"])
    with Session(engine) as db:
        first, _ = job_queue.enqueue(db, "SYNTHETIC_REGISTRY", payload={}, requested_by=None, max_attempts=1)
        second, _ = job_queue.enqueue(db, "SYNTHETIC_REGISTRY", payload={}, requested_by=None)
        with registry.claiming_as(identity):
            claimed = job_queue._claim(db, "owned-generation", job_id=first.id)
        assert claimed.worker_instance_id == identity.instance_id
        assert db.get(WorkerInstance, identity.instance_id).state == "BUSY"
        if entry_state is False:
            context = job_queue.JobContext(db, claimed, "owned-generation", 60,
                                           execution_claim=job_queue.claim_identity(claimed))
            context.progress(0)
        elif entry_state is None:
            claimed.handler_entry_pending = None  # claim created by an older worker
        claimed.lease_expires_at = job_queue.now()-timedelta(seconds=2)
        claimed.cancel_requested = True
        if invalid_lease:
            claimed.lease_owner = None
        db.commit()
        assert registry.stop(engine, identity, faulted=True)
        assert job_queue.reap_expired(db) == 0
        assert job_queue._claim(db, "successor", job_id=second.id) is None
        db.refresh(first); db.refresh(second)
        assert first.status == "RUNNING" and first.attempts == 1
        assert second.status == "QUEUED" and second.attempts == 0


@pytest.mark.parametrize(("cancelled", "max_attempts", "expected"), [
    (False, 2, "QUEUED"), (True, 2, "CANCELLED"), (False, 1, "FAILED"),
])
def test_unentered_direct_claim_recovers_and_fences_old_authority(engine, monkeypatch, cancelled, max_attempts, expected):
    executed = []
    monkeypatch.setitem(job_queue.HANDLERS, "SYNTHETIC_REGISTRY", lambda db, job, context: executed.append(job.id) or {})
    identity = registry.register(engine, ["SYNTHETIC_REGISTRY"])
    with Session(engine) as db:
        job, _ = job_queue.enqueue(db, "SYNTHETIC_REGISTRY", payload={}, requested_by=None, max_attempts=max_attempts)
        with registry.claiming_as(identity):
            claim = job_queue.claim_execution(db, "old-worker")
        assert claim.job.handler_entry_pending is True
        assert job_queue.reap_expired(db) == 0  # still leased
        claim.job.lease_expires_at = job_queue.now() - timedelta(seconds=2)
        claim.job.cancel_requested = cancelled
        db.commit()
        assert job_queue.reap_expired(db) == 1
        db.refresh(job)
        assert job.status == expected and job.attempts == 1
        assert job.handler_entry_pending is None and job.lease_owner is None
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db, claim.job, "old-worker", execution_claim=claim.identity)
        assert executed == []
        assert job_queue.reap_expired(db) == 0
        if expected == "QUEUED":
            successor = registry.register(engine, ["SYNTHETIC_REGISTRY"])
            with registry.claiming_as(successor):
                result = job_queue.process_next(db, "successor")
            assert result.status == "SUCCEEDED" and result.attempts == 2
            assert executed == [job.id]
        elif expected == "FAILED":
            assert job.last_error == "JOB_ENTRY_ATTEMPTS_EXHAUSTED"


def test_generation_is_rechecked_inside_atomic_claim(engine, monkeypatch):
    identity = registry.register(engine, ["SYNTHETIC_REGISTRY"])
    calls = []
    def probe():
        calls.append(1)
        if len(calls) == 2:
            registry.stop(engine, identity)
        return {"allowed": True, "enabled": True}
    monkeypatch.setattr(job_queue.memory_admission, "check", probe)
    with Session(engine) as db:
        row, _ = job_queue.enqueue(db, "SYNTHETIC_REGISTRY", payload={}, requested_by=None)
        with registry.claiming_as(identity):
            assert job_queue._claim(db, "stopped-between-probes") is None
        db.refresh(row)
        assert len(calls) == 2 and row.attempts == 0 and row.status == "QUEUED"
    assert registry.current() is None


def test_worker_cannot_claim_kind_outside_its_declaration(engine):
    identity = registry.register(engine, ["UPLOAD_ANALYSIS"])
    with Session(engine) as db:
        row, _ = job_queue.enqueue(db, "MULTIMODEL_INFERENCE", payload={}, requested_by=None)
        with registry.claiming_as(identity):
            assert job_queue._claim(db, "wrong-kind") is None
        db.refresh(row)
        assert row.attempts == 0


def test_unavailable_registry_degrades_worker_readiness_with_static_error(client, monkeypatch):
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    def unavailable(*args, **kwargs):
        raise RuntimeError("PRIVATE_SENTINEL")
    monkeypatch.setattr(registry, "availability", unavailable)
    result = client.get("/api/v1/system/readiness").json()
    assert not result["ready"]
    assert result["checks"]["workers"]["status"] == "WORKER_REGISTRY_UNAVAILABLE"
    assert "PRIVATE_SENTINEL" not in json.dumps(result)
    assert client.get("/health").status_code == 200


def test_presence_heartbeat_fault_is_private_and_never_revives(engine, monkeypatch, caplog):
    from sqlalchemy.exc import OperationalError
    presence = registry.Presence(engine, ["UPLOAD_ANALYSIS"])
    monkeypatch.setattr(registry, "HEARTBEAT_SECONDS", .01)
    monkeypatch.setattr(registry, "FRESH_SECONDS", .03)
    def fail(*args, **kwargs):
        raise OperationalError("PRIVATE_SQL_SENTINEL", {"value": "PRIVATE_PARAM_SENTINEL"}, RuntimeError("private"))
    monkeypatch.setattr(registry, "pulse", fail)
    presence.start()
    assert presence.lost.wait(2)
    assert not presence.state("IDLE")
    presence.close()
    assert not presence.thread.is_alive()
    assert "OperationalError" in caplog.text and "SENTINEL" not in caplog.text
    with Session(engine) as db:
        assert db.get(WorkerInstance, presence.identity.instance_id).state == "FAULTED"


def test_transient_metadata_fault_retries_within_window_without_restarting_worker(engine, monkeypatch, caplog):
    from sqlalchemy.exc import OperationalError
    presence = registry.Presence(engine, ["UPLOAD_ANALYSIS"])
    original = registry.pulse
    recovered = threading.Event()
    calls = []
    def pulse(*args, **kwargs):
        calls.append(1)
        if len(calls) == 1:
            raise OperationalError("PRIVATE_SQL_SENTINEL", {}, RuntimeError("synthetic"))
        result = original(*args, **kwargs)
        recovered.set()
        return result
    monkeypatch.setattr(registry, "HEARTBEAT_SECONDS", .01)
    monkeypatch.setattr(registry, "pulse", pulse)
    presence.start()
    try:
        assert recovered.wait(2) and not presence.lost.is_set()
    finally:
        presence.close()
    assert len(calls) >= 2 and "SENTINEL" not in caplog.text
    with Session(engine) as db:
        assert db.get(WorkerInstance, presence.identity.instance_id).state == "STOPPED"


def test_idle_worker_poll_does_not_rewrite_busy_idle_state(engine, monkeypatch):
    from sqlalchemy.orm import sessionmaker
    from app import database, migrations, worker
    from app.services import upload_store
    monkeypatch.setattr(database, "engine", engine)
    monkeypatch.setattr(database, "SessionLocal", sessionmaker(bind=engine))
    monkeypatch.setattr(migrations, "run_migrations", lambda engine: [])
    monkeypatch.setattr(upload_store, "startup_cleanup", lambda: 0)
    monkeypatch.setattr(worker.signal, "signal", lambda *args: None)
    monkeypatch.setattr(registry, "HEARTBEAT_SECONDS", 100)
    updates = []
    def before(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE worker_instances SET"):
            updates.append(1)
    event.listen(engine, "before_cursor_execute", before)
    try:
        assert worker.main(["--once"]) == 0
        with Session(engine) as db:
            assert db.query(WorkerInstance).one().state == "STOPPED"
        assert updates == [1]  # retirement only; no per-poll BUSY/IDLE writes
    finally:
        event.remove(engine, "before_cursor_execute", before)


def test_additive_migration_preserves_legacy_rows_and_cipher_restore(tmp_path):
    from app.migrations import MIGRATIONS, run_migrations
    pending = [
        "2026_11_18_001_worker_instances", "2026_11_18_002_worker_capacity",
        "2026_11_18_003_job_execution_token", "2026_11_18_004_job_identity",
        "2026_11_18_005_execution_bindings", "2026_11_19_001_handler_entry_pending",
    ]
    key = "x'"+"38"*32+"'"
    path = tmp_path/"legacy.db"
    value = build_engine(f"sqlite:///{path.as_posix()}", "sqlcipher", key)
    with value.begin() as connection:
        connection.execute(text("CREATE TABLE queued_jobs (id INTEGER PRIMARY KEY, status VARCHAR(16), payload JSON)"))
        connection.execute(text("INSERT INTO queued_jobs VALUES (1,'SUCCEEDED',:payload)"),
                           {"payload": '{"synthetic":true}'})
        connection.execute(text("CREATE TABLE schema_migrations (version VARCHAR(64) PRIMARY KEY, applied_at VARCHAR(40))"))
        for version, _ in MIGRATIONS:
            if version in pending:
                continue
            connection.execute(text("INSERT INTO schema_migrations VALUES (:version, 'synthetic')"), {"version": version})
    value.dispose()
    backup = path.read_bytes()
    assert not backup.startswith(b"SQLite format 3")
    assert run_migrations(value) == pending
    assert run_migrations(value) == []
    with value.connect() as connection:
        assert connection.execute(text("SELECT id,status,payload,worker_instance_id,handler_entry_pending FROM queued_jobs")).one() == (
            1, "SUCCEEDED", '{"synthetic":true}', None, None)
        assert connection.execute(text("PRAGMA integrity_check")).scalar() == "ok"
        assert connection.execute(text("PRAGMA foreign_key_check")).all() == []
    value.dispose()
    restored = tmp_path/"restored.db"
    restored.write_bytes(backup)
    recovery = build_engine(f"sqlite:///{restored.as_posix()}", "sqlcipher", key)
    with recovery.connect() as connection:
        assert connection.execute(text("SELECT id,status,payload FROM queued_jobs")).one() == (
            1, "SUCCEEDED", '{"synthetic":true}')
        assert "worker_instance_id" not in {row[1] for row in connection.execute(text("PRAGMA table_info(queued_jobs)"))}
    recovery.dispose()
