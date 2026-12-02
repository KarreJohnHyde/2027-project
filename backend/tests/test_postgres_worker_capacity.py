"""Actual PostgreSQL reservations, concurrency and additive schema controls."""
from concurrent.futures import ThreadPoolExecutor
import os
import threading
import time

import pytest
from sqlalchemy import delete, event, select, text, update
from sqlalchemy.orm import Session
from sqlalchemy.exc import OperationalError

from app.models.entities import QueuedJob, WorkerCapacityReservation, WorkerInstance
from app.services import job_queue, worker_capacity as capacity, worker_registry as registry
from tests.test_postgres_queue_concurrency import pg_queue

pytestmark = pytest.mark.skipif(not os.getenv("MEDTWIN_TEST_POSTGRES_URL"), reason="MEDTWIN_TEST_POSTGRES_URL is not set")


@pytest.mark.parametrize("coordination",["exclusive","none","shared"])
@pytest.mark.parametrize("mixed",[False,True])
def test_real_postgres_supervised_global_quota_and_terminal_hold(pg_queue, monkeypatch,coordination,mixed):
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 1)
    identities = [registry.register(pg_queue,["SYNTHETIC_CAPACITY"],
                  execution_policy="DIRECT" if mixed and index%2 else "SUPERVISED") for index in range(4)]
    if coordination!="exclusive":
        def unsafe(db):
            if coordination=="shared":
                db.execute(text("SELECT pg_advisory_xact_lock_shared(:namespace,:resource)"),
                    {"namespace":job_queue._CLAIM_LOCK_NAMESPACE,"resource":job_queue._CLAIM_LOCK_RESOURCE})
        monkeypatch.setattr(job_queue,"_lock_claim_transaction",unsafe)
    with Session(pg_queue) as db:
        rows = [QueuedJob(kind="SYNTHETIC_CAPACITY", resource="CPU", payload={}) for _ in range(4)]
        db.add_all(rows); db.commit(); identifiers = [row.id for row in rows]
    barrier = threading.Barrier(4, timeout=10)
    seen = set(); mutex = threading.Lock()
    def align(connection, cursor, statement, parameters, context, executemany):
        claiming=statement.startswith("UPDATE queued_jobs SET") and "started_at=" in statement
        if (coordination=="exclusive" and "pg_advisory_xact_lock(" in statement) or (coordination!="exclusive" and claiming):
            key = threading.get_ident()
            with mutex:
                first = key not in seen; seen.add(key)
            if first:
                barrier.wait()
    def pause_after_update(connection,cursor,statement,parameters,context,executemany):
        if statement.startswith("UPDATE queued_jobs SET") and "started_at=" in statement:
            # Keep the claim invisible to other statement snapshots until its
            # hold INSERT/commit. Different generations avoid a row-lock crutch.
            time.sleep(.25)
    event.listen(pg_queue, "before_cursor_execute", align)
    event.listen(pg_queue,"after_cursor_execute",pause_after_update)
    def claim(index):
        identity = identities[index]
        with registry.claiming_as(identity), Session(pg_queue) as db:
            row = job_queue._claim(db, identity.instance_id, job_id=identifiers[index])
            return row.id if row else None
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            outcomes = list(pool.map(claim, range(4)))
    finally:
        event.remove(pg_queue, "before_cursor_execute", align)
        event.remove(pg_queue,"after_cursor_execute",pause_after_update)
    count=sum(value is not None for value in outcomes)
    if coordination!="exclusive":
        assert count>1,"Sensitivity control must expose overbooking without exclusive coordination"
        with Session(pg_queue) as db:
            assert db.query(QueuedJob).filter_by(status="RUNNING").count()==count
            assert db.query(WorkerCapacityReservation).count()==(2 if mixed else 4)
        return
    assert count==1
    with Session(pg_queue) as db:
        holds=db.query(WorkerCapacityReservation).count()
        assert holds==1 or (mixed and holds==0)
        assert db.execute(select(capacity.occupancy("CPU"))).scalar_one() == 1
        db.execute(update(QueuedJob).where(QueuedJob.status == "RUNNING").values(status="SUCCEEDED", lease_owner=None))
        db.execute(update(WorkerCapacityReservation).values(state="CLEARED"))
        db.commit()
        if holds:
            assert job_queue._claim(db, "legacy-successor") is None
            assert capacity.held_summary(db)["awaiting_shutdown_clearance"]==1


def test_postgres_deleted_job_keeps_hold_and_reused_id_gets_new_execution_owner(pg_queue, monkeypatch):
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 2)
    identity = registry.register(pg_queue, ["SYNTHETIC_CAPACITY"], execution_policy="SUPERVISED")
    with registry.claiming_as(identity), Session(pg_queue,expire_on_commit=False) as db:
        row = QueuedJob(kind="SYNTHETIC_CAPACITY", resource="CPU", payload={})
        db.add(row); db.commit(); identifier = row.id
        assert job_queue._claim(db, identity.instance_id, job_id=identifier)
        old_owner = row.lease_owner
        authority=job_queue.claim_identity(row)
        old_attempt=row.attempts
        with Session(pg_queue) as successor:
            successor.execute(delete(QueuedJob).where(QueuedJob.id==identifier));successor.commit()
            replacement=QueuedJob(id=identifier,kind="SYNTHETIC_CAPACITY",resource="CPU",payload={})
            successor.add(replacement);successor.commit()
            assert job_queue._claim(successor,identity.instance_id,job_id=identifier)
            assert replacement.lease_owner!=old_owner
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue._finish(db,row,old_owner,attempt_number=old_attempt,execution_token=authority.execution_token,
                              reference=authority.reference,status="SUCCEEDED")
        db.refresh(row)
        assert row.status=="RUNNING" and row.lease_owner!=old_owner
        assert db.execute(select(capacity.occupancy("CPU"))).scalar_one() == 2


def test_postgres_hold_insert_failure_rolls_back_claim_and_releases_locks(pg_queue,monkeypatch):
    monkeypatch.setattr(job_queue,"CPU_SLOTS",1)
    identity=registry.register(pg_queue,["SYNTHETIC_CAPACITY"],execution_policy="SUPERVISED")
    def fail(connection,cursor,statement,parameters,context,executemany):
        if statement.startswith("INSERT INTO worker_capacity_reservations"):
            raise OperationalError("SYNTHETIC_HOLD_INSERT",{},RuntimeError("synthetic"))
    with pg_queue.connect() as connection,Session(bind=connection) as db,registry.claiming_as(identity):
        row=QueuedJob(kind="SYNTHETIC_CAPACITY",resource="CPU",payload={})
        db.add(row);db.commit()
        backend_pid=db.execute(text("SELECT pg_backend_pid()")).scalar_one()
        event.listen(pg_queue,"before_cursor_execute",fail)
        try:
            with pytest.raises(OperationalError):job_queue._claim(db,identity.instance_id,job_id=row.id)
        finally:event.remove(pg_queue,"before_cursor_execute",fail)
        assert not db.in_transaction()
        with pg_queue.connect() as observer:
            assert observer.execute(text("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND pid=:pid"),
                                    {"pid":backend_pid}).scalar_one()==0
        db.refresh(row)
        assert row.status=="QUEUED" and row.attempts==0 and row.execution_token is None
        assert db.get(WorkerInstance,identity.instance_id).state=="IDLE"
        assert db.query(WorkerCapacityReservation).count()==0
        assert job_queue._claim(db,identity.instance_id,job_id=row.id)


def test_postgres_capacity_migration_preserves_existing_generation(pg_queue):
    from app.migrations import MIGRATIONS, run_migrations
    identity = registry.register(pg_queue, ["SYNTHETIC_CAPACITY"])
    with pg_queue.begin() as connection:
        before = connection.execute(text("SELECT id,token_sha256,kinds_sha256,state,started_at,heartbeat_at FROM worker_instances")).one()
        # This legacy fixture predates execution bindings; drop empty dependents
        # explicitly rather than weakening the new preservation foreign keys.
        connection.execute(text("DROP TABLE worker_native_exit_observations"))
        connection.execute(text("DROP TABLE worker_execution_bindings"))
        connection.execute(text("DROP TABLE worker_capacity_reservations"))
        connection.execute(text("ALTER TABLE worker_instances DROP COLUMN execution_policy"))
        connection.execute(text("CREATE TABLE schema_migrations (version VARCHAR(64) PRIMARY KEY, applied_at VARCHAR(40) NOT NULL)"))
        for version, _ in MIGRATIONS:
            if version != "2026_11_18_002_worker_capacity":
                connection.execute(text("INSERT INTO schema_migrations VALUES (:version, 'synthetic')"), {"version":version})
    assert run_migrations(pg_queue) == ["2026_11_18_002_worker_capacity"]
    assert run_migrations(pg_queue) == []
    with pg_queue.connect() as connection:
        assert connection.execute(text("SELECT id,token_sha256,kinds_sha256,state,started_at,heartbeat_at FROM worker_instances")).one() == before
        assert connection.execute(text("SELECT execution_policy FROM worker_instances WHERE id=:id"), {"id":identity.instance_id}).scalar_one() == "DIRECT"
    assert registry.pulse(pg_queue, identity)


def test_postgres_execution_token_migration_preserves_existing_job(pg_queue):
    from app.migrations import MIGRATIONS,run_migrations
    with Session(pg_queue) as db:
        db.add(QueuedJob(kind="SYNTHETIC_CAPACITY",resource="CPU",payload={"synthetic":True}));db.commit()
    with pg_queue.begin() as connection:
        before=connection.execute(text("SELECT id,status,payload,attempts,lease_owner FROM queued_jobs")).one()
        connection.execute(text("ALTER TABLE queued_jobs DROP COLUMN execution_token"))
        connection.execute(text("CREATE TABLE schema_migrations (version VARCHAR(64) PRIMARY KEY,applied_at VARCHAR(40) NOT NULL)"))
        for version,_ in MIGRATIONS:
            if version!="2026_11_18_003_job_execution_token":
                connection.execute(text("INSERT INTO schema_migrations VALUES (:version,'synthetic')"),{"version":version})
    assert run_migrations(pg_queue)==["2026_11_18_003_job_execution_token"]
    assert run_migrations(pg_queue)==[]
    with pg_queue.connect() as connection:
        assert connection.execute(text("SELECT id,status,payload,attempts,lease_owner FROM queued_jobs")).one()==before
        assert connection.execute(text("SELECT execution_token FROM queued_jobs")).scalar_one() is None
