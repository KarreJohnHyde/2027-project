"""Independent attempt holds: terminal/deleted/corrupt jobs never free capacity."""
from dataclasses import replace

import pytest
from sqlalchemy import delete, event, select, update
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from app.database import Base, build_engine
from app.models.entities import Case, User, QueuedJob, WorkerCapacityReservation, WorkerInstance
from app.services import job_queue, worker_capacity as capacity, worker_registry as registry


@pytest.fixture(params=["sqlite", "sqlcipher"])
def store(tmp_path, monkeypatch, request):
    mode = "sqlcipher" if request.param == "sqlcipher" else "off"
    engine = build_engine(f"sqlite:///{(tmp_path/'synthetic.db').as_posix()}", mode,
                          "x'"+"39"*32+"'" if mode == "sqlcipher" else None)
    Base.metadata.create_all(engine)
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 1)
    monkeypatch.setattr(job_queue, "GPU_SLOTS", 1)
    identity = registry.register(engine, ["SYNTHETIC_CAPACITY"], execution_policy="SUPERVISED")
    yield engine, identity
    engine.dispose()


def queued(db, resource="CPU"):
    row = QueuedJob(kind="SYNTHETIC_CAPACITY", resource=resource, payload={})
    db.add(row); db.commit()
    return row


def claim(db, identity, job):
    with registry.claiming_as(identity):
        return job_queue._claim(db, identity.instance_id, job_id=job.id)


def test_claim_and_hold_commit_together_without_double_count(store, monkeypatch):
    engine, identity = store
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 2)
    with Session(engine) as db:
        first, second, third = [queued(db) for _ in range(3)]
        assert claim(db, identity, first) and claim(db, identity, second)
        assert claim(db, identity, third) is None
        assert db.execute(select(capacity.occupancy("CPU"))).scalar_one() == 2
        assert db.execute(select(capacity.occupancy("GPU"))).scalar_one() == 0
        assert db.query(WorkerCapacityReservation).count() == 2


@pytest.mark.parametrize("status", ["SUCCEEDED", "FAILED", "CANCELLED", "QUEUED"])
def test_job_status_cannot_release_or_reclaim_held_attempt(store, status, monkeypatch):
    engine, identity = store
    with Session(engine) as db:
        first, second = queued(db), queued(db)
        assert claim(db, identity, first)
        db.execute(update(QueuedJob).where(QueuedJob.id == first.id).values(status=status, lease_owner=None, lease_expires_at=None))
        db.commit()
        assert claim(db, identity, second) is None
        # Even spare capacity cannot re-execute the same held job.
        monkeypatch.setattr(job_queue, "CPU_SLOTS", 2)
        assert claim(db, identity, first) is None
        assert claim(db, identity, second)
        assert db.query(WorkerCapacityReservation).filter_by(state="HELD").count() == 2
        summary = registry.availability(db, mode="inline", cpu_slots=2, gpu_slots=1)
        assert not summary["ready"] and summary["status"] == "RECOVERY_REQUIRED"


def test_deleted_job_preserves_orphan_hold_and_reused_numeric_id_is_not_authority(store):
    engine, identity = store
    with Session(engine) as db:
        first = queued(db)
        old_id = first.id
        assert claim(db, identity, first)
        hold_id = db.query(WorkerCapacityReservation.id).scalar()
        db.execute(delete(QueuedJob).where(QueuedJob.id == old_id)); db.commit()
        hold = db.get(WorkerCapacityReservation, hold_id, populate_existing=True)
        assert hold.job_id is None and hold.original_job_id == old_id and hold.state == "HELD"
        new = queued(db)
        assert claim(db, identity, new) is None
        assert capacity.held_summary(db)["awaiting_shutdown_clearance"] == 1
        assert db.execute(select(capacity.occupancy("CPU"))).scalar_one() == 1


def test_missing_lease_generation_or_attempt_cannot_reap_or_restart_reserved_job(store, monkeypatch):
    engine, identity = store
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 2)
    with Session(engine) as db:
        job = queued(db)
        assert claim(db, identity, job)
        db.execute(update(QueuedJob).where(QueuedJob.id == job.id).values(
            worker_instance_id=None, lease_owner=None, lease_expires_at=None, attempts=17))
        db.commit()
        assert job_queue.reap_expired(db) == 0
        assert claim(db, identity, job) is None
        assert capacity.held_summary(db)["awaiting_shutdown_clearance"] == 1


def test_resource_mutation_conservatively_counts_original_and_new_work(store):
    engine, identity = store
    with Session(engine) as db:
        job = queued(db)
        assert claim(db, identity, job)
        db.execute(update(QueuedJob).where(QueuedJob.id == job.id).values(resource="GPU")); db.commit()
        assert db.execute(select(capacity.occupancy("CPU"))).scalar_one() == 1
        assert db.execute(select(capacity.occupancy("GPU"))).scalar_one() == 1


def test_failed_hold_insert_rolls_back_claim_attempt_and_worker_state(store):
    engine, identity = store
    def fail(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("INSERT INTO worker_capacity_reservations"):
            raise OperationalError("SYNTHETIC_HOLD_INSERT", {}, RuntimeError("synthetic"))
    with Session(engine) as db:
        job = queued(db)
        event.listen(engine, "before_cursor_execute", fail)
        try:
            with pytest.raises(OperationalError):
                claim(db, identity, job)
        finally:
            event.remove(engine, "before_cursor_execute", fail)
        db.refresh(job)
        assert job.status == "QUEUED" and job.attempts == 0 and job.worker_instance_id is None
        assert db.get(WorkerInstance, identity.instance_id).state == "IDLE"
        assert db.query(WorkerCapacityReservation).count() == 0


def test_forged_policy_and_reused_alias_cannot_claim_supervised_work(store):
    engine, identity = store
    with Session(engine) as db:
        job = queued(db)
        with registry.claiming_as(identity), pytest.raises(ValueError, match="GENERATION_OWNER"):
            job_queue._claim(db, "reusable-alias", job_id=job.id)
        forged = replace(identity, execution_policy="DIRECT")
        with registry.claiming_as(forged):
            assert job_queue._claim(db, "forged", job_id=job.id) is None
        db.refresh(job)
        assert job.attempts == 0
        direct=registry.register(engine,["SYNTHETIC_CAPACITY"])
        with registry.claiming_as(replace(direct,execution_policy="SUPERVISED")):
            assert job_queue._claim(db,direct.instance_id,job_id=job.id) is None


def test_direct_workers_retain_existing_outcome_contract(store):
    engine, _ = store
    direct = registry.register(engine, ["SYNTHETIC_CAPACITY"])
    with Session(engine) as db:
        first, second = queued(db), queued(db)
        assert claim(db, direct, first)
        db.execute(update(QueuedJob).where(QueuedJob.id == first.id).values(status="SUCCEEDED")); db.commit()
        assert claim(db, direct, second)
        assert db.query(WorkerCapacityReservation).count() == 0


def test_worker_generation_with_hold_cannot_be_deleted(store):
    engine, identity = store
    with Session(engine) as db:
        job = queued(db)
        assert claim(db, identity, job)
        with pytest.raises(IntegrityError):
            db.execute(delete(WorkerInstance).where(WorkerInstance.id == identity.instance_id)); db.commit()
        db.rollback()
        assert db.query(WorkerCapacityReservation).one().state == "HELD"


def test_case_cascade_keeps_reservation_without_patient_content(store):
    engine, identity = store
    with Session(engine) as db:
        user = User(username="synthetic-capacity-owner", email="capacity@example.invalid",
                    full_name="Synthetic capacity control", hashed_password="not-a-login")
        db.add(user); db.flush()
        case = Case(pseudonymous_id="SYNTHETIC-CAPACITY-CASCADE", created_by_id=user.id)
        db.add(case); db.flush()
        job = QueuedJob(kind="SYNTHETIC_CAPACITY", resource="CPU", case_id=case.id, payload={})
        db.add(job); db.commit()
        identifier = job.id
        assert claim(db, identity, job)
        db.execute(delete(Case).where(Case.id == case.id)); db.commit()
        hold = db.query(WorkerCapacityReservation).one()
        assert hold.job_id is None and hold.original_job_id == identifier and hold.state == "HELD"
        assert db.execute(select(capacity.occupancy("CPU"))).scalar_one() == 1


def test_unknown_hold_metadata_fails_closed_for_both_resources(store):
    engine, identity = store
    with Session(engine) as db:
        job = queued(db)
        assert claim(db, identity, job)
        db.execute(update(QueuedJob).where(QueuedJob.id == job.id).values(status="FAILED"))
        db.execute(update(WorkerCapacityReservation).values(state="UNKNOWN", resource="unknown")); db.commit()
        assert claim(db, identity, queued(db)) is None
        assert claim(db, identity, queued(db, "GPU")) is None
        assert capacity.held_summary(db)["resources"] == ["CPU", "GPU"]
        assert capacity.held_summary(db)["awaiting_shutdown_clearance"] == 1


def test_cleared_label_without_shutdown_evidence_cannot_release_capacity(store):
    engine, identity = store
    with Session(engine) as db:
        first, second = queued(db), queued(db)
        assert claim(db, identity, first)
        db.execute(update(QueuedJob).where(QueuedJob.id == first.id).values(status="SUCCEEDED"))
        db.execute(update(WorkerCapacityReservation).values(state="CLEARED")); db.commit()
        assert claim(db, identity, second) is None
        assert capacity.held_summary(db)["awaiting_shutdown_clearance"] == 1


def test_old_finisher_cannot_write_reused_job_id_or_attempt_in_same_generation(store, monkeypatch):
    engine, identity = store
    monkeypatch.setattr(job_queue, "CPU_SLOTS", 2)
    with Session(engine, expire_on_commit=False) as original:
        first = queued(original)
        assert claim(original, identity, first)
        old_id, old_owner, old_attempt = first.id, first.lease_owner, first.attempts
        authority=job_queue.claim_identity(first)
        with Session(engine) as successor:
            successor.execute(delete(QueuedJob).where(QueuedJob.id == old_id)); successor.commit()
            replacement = QueuedJob(id=old_id, kind="SYNTHETIC_CAPACITY", resource="CPU", payload={})
            successor.add(replacement); successor.commit()
            assert claim(successor, identity, replacement)
            assert replacement.lease_owner != old_owner and replacement.attempts == old_attempt
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue._finish(original,first,old_owner,attempt_number=old_attempt,execution_token=authority.execution_token,
                              reference=authority.reference,status="SUCCEEDED")
        original.refresh(first)
        assert first.status == "RUNNING" and first.lease_owner != old_owner
        assert original.query(WorkerCapacityReservation).count() == 2


@pytest.mark.parametrize("policy",["SUPERVISED","DIRECT"])
def test_old_execution_cannot_overwrite_reused_terminal_job_diagnostics(store, monkeypatch,policy,caplog):
    from copy import deepcopy
    engine, identity = store
    if policy=="DIRECT":identity=registry.register(engine,["SYNTHETIC_CAPACITY"])
    monkeypatch.setattr(job_queue,"CPU_SLOTS",2)
    expected=[]
    def handler(db, job, context):
        if job.payload.get("replacement"):
            context.progress(50)
            return {"synthetic":"replacement"}
        with Session(engine) as successor:
            identifier=job.id
            successor.execute(delete(QueuedJob).where(QueuedJob.id==identifier));successor.commit()
            replacement=QueuedJob(id=identifier,kind="SYNTHETIC_CAPACITY",resource="CPU",payload={"replacement":True})
            successor.add(replacement);successor.commit()
            assert claim(successor,identity,replacement)
            new_owner=replacement.lease_owner
            assert job_queue.run_claimed(successor,replacement,new_owner,execution_claim=job_queue.claim_identity(replacement)).status=="SUCCEEDED"
            expected.append(deepcopy(replacement.diagnostics))
        return {"synthetic":"old-execution"}
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_CAPACITY",handler)
    with Session(engine) as db,registry.claiming_as(identity):
        row=queued(db)
        assert claim(db,identity,row)
        old_owner=row.lease_owner
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db,row,old_owner,execution_claim=job_queue.claim_identity(row))
        db.refresh(row)
        assert row.result_ref=={"synthetic":"replacement"}
        assert row.diagnostics==expected[0],"A stale run must not append timing to a reused terminal row"
        assert old_owner not in caplog.text
        assert "execution_token" not in job_queue.serialize(row) and "lease_owner" not in job_queue.serialize(row)


def test_whitespace_resource_summary_matches_conservative_sql_occupancy(store):
    engine,identity=store
    with Session(engine) as db:
        row=queued(db)
        assert claim(db,identity,row)
        db.execute(update(WorkerCapacityReservation).values(resource="CPU\t"));db.commit()
        assert db.execute(select(capacity.occupancy("CPU"))).scalar_one()>=1
        assert db.execute(select(capacity.occupancy("GPU"))).scalar_one()==1
        assert capacity.held_summary(db)["resources"]==["CPU","GPU"]


@pytest.mark.parametrize("retry",[False,True])
def test_supervised_process_next_carries_owner_and_retains_hold(store,monkeypatch,retry):
    engine,identity=store
    seen=[]
    def handler(db,job,context):
        assert context.worker_id==job.lease_owner and context.execution_token==job.execution_token
        context.progress(50)
        seen.append((job.lease_owner,job.execution_token))
        if retry:raise job_queue.RetryableJobError("SYNTHETIC_RETRY")
        return {"synthetic":"completed"}
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_CAPACITY",handler)
    with Session(engine) as db,registry.claiming_as(identity):
        row=queued(db)
        result=job_queue.process_next(db,identity.instance_id,kinds=["SYNTHETIC_CAPACITY"])
        assert result.id==row.id and result.status==("QUEUED" if retry else "SUCCEEDED")
        assert seen and seen[0][0].startswith(identity.instance_id+":")
        assert seen[0][1]==row.execution_token and row.lease_owner is None
        assert row.diagnostics["attempts"][0]["status"]==row.status
        assert db.query(WorkerCapacityReservation).one().execution_owner==seen[0][0]
        assert db.execute(select(capacity.occupancy("CPU"))).scalar_one()==1
        assert capacity.held_summary(db)["awaiting_shutdown_clearance"]==1


def test_execution_token_fences_progress_finish_and_heartbeat_after_alias_id_attempt_reuse(store):
    engine,_=store
    with Session(engine,expire_on_commit=False) as old:
        row=queued(old)
        assert job_queue._claim(old,"reused-alias",job_id=row.id)
        identifier,attempt,token=row.id,row.attempts,row.execution_token
        context=job_queue.JobContext(old,row,"reused-alias",60,execution_claim=job_queue.claim_identity(row))
        with Session(engine) as other:
            other.execute(delete(QueuedJob).where(QueuedJob.id==identifier));other.commit()
            replacement=QueuedJob(id=identifier,kind="SYNTHETIC_CAPACITY",resource="CPU",payload={})
            other.add(replacement);other.commit()
            assert job_queue._claim(other,"reused-alias",job_id=identifier)
            assert replacement.attempts==attempt and replacement.execution_token!=token
            expiry=replacement.lease_expires_at
        with pytest.raises(job_queue.JobLeaseLost):context.progress(99)
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue._finish(old,row,"reused-alias",attempt_number=attempt,execution_token=token,
                              reference=context.claim.reference,status="FAILED")
        keeper=job_queue._LeaseKeeper(engine,identifier,"reused-alias",1,attempt,token)
        keeper.start()
        try:
            keeper.join(timeout=3)
            assert not keeper.is_alive() and keeper.renewals==0
        finally:keeper.stop()
        old.refresh(row)
        assert row.status=="RUNNING" and row.progress==0 and row.lease_expires_at==expiry
        # Positive sensitivity: the successor's exact token can renew.
        successor=job_queue._LeaseKeeper(engine,identifier,"reused-alias",1,attempt,row.execution_token)
        successor.start()
        try:
            assert not successor.stopped.wait(.5)
        finally:successor.stop()
        assert successor.renewals>=1


def test_execution_token_migration_adds_nullable_column_without_rewriting_history(store):
    from app.migrations import MIGRATIONS,run_migrations
    from sqlalchemy import text
    engine,_=store
    with Session(engine) as db:
        row=queued(db)
        identifier=row.id
    with engine.begin() as connection:
        before=connection.execute(text("SELECT id,status,payload,attempts,lease_owner FROM queued_jobs")).one()
        connection.execute(text("ALTER TABLE queued_jobs DROP COLUMN execution_token"))
        connection.execute(text("CREATE TABLE schema_migrations (version VARCHAR(64) PRIMARY KEY,applied_at VARCHAR(40) NOT NULL)"))
        for version,_ in MIGRATIONS:
            if version!="2026_11_18_003_job_execution_token":
                connection.execute(text("INSERT INTO schema_migrations VALUES (:version,'synthetic')"),{"version":version})
    assert run_migrations(engine)==["2026_11_18_003_job_execution_token"]
    assert run_migrations(engine)==[]
    with engine.connect() as connection:
        assert connection.execute(text("SELECT id,status,payload,attempts,lease_owner FROM queued_jobs")).one()==before
        assert connection.execute(text("SELECT execution_token FROM queued_jobs WHERE id=:id"),{"id":identifier}).scalar_one() is None
