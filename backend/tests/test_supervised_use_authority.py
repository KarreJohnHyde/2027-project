"""Committed revocation during a real child read, using synthetic reports only."""
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.entities import (
    Case, CaseMembership, InferenceRun, MedicalMeasurement, QueuedJob, User, UserRole, WorkerCapacityReservation,
)
from app.models.worker_execution import WorkerNativeExitObservation
from app.services import job_queue, worker_capacity
from app.services.task_supervisor import NativeTaskLimits, run_supervised_text
from tests.test_execution_binding import supervised_store, pg_queue, held, WINDOWS, PrivateTestEnvironment
from tests.test_supervised_source_streaming import child_overlay, encrypted_source


MUTATIONS = (
    "inactive", "owner_revoked", "membership_removed", "membership_viewer", "guest_cross_case",
    "kind", "resource", "payload", "file_id", "case_id", "requester", "identity", "token", "attempt",
    "max_attempts", "lease_owner", "job_worker", "status", "cancel", "lease_expired",
    "hold_state", "hold_owner", "hold_job", "hold_original_job", "hold_attempt", "hold_resource",
    "generation_token", "generation_policy", "generation_stopped_at", "generation_kinds",
    "generation_digest", "generation_expired", "generation_future",
)


@WINDOWS
@pytest.mark.parametrize("mutation", MUTATIONS)
@pytest.mark.parametrize("weaken", [False, True])
def test_committed_authority_change_is_refused_before_source_use(supervised_store, tmp_path, monkeypatch, mutation, weaken):
    engine, store, generation, claimed, environment = supervised_store
    # Scope is explicit in the child's configuration, independently of parent
    # test fixtures. The normal shared-workspace policy is not changed.
    environment = PrivateTestEnvironment({**environment, "MEDTWIN_SHARED_WORKSPACE": "false"})
    with Session(engine) as db:
        job = job_queue._own_result(db, claimed.identity)
        other = User(username="authority-other", email="other@test.invalid", hashed_password="unused", is_active=True)
        db.add(other); db.flush()
        other_id = other.id
        if mutation.startswith("membership_"):
            db.get(Case, job.case_id).created_by_id = other_id
            db.add(CaseMembership(case_id=job.case_id, user_id=job.requested_by_id, role="EDITOR"))
        db.commit()
    environment, _, _ = encrypted_source(engine, claimed, environment)
    changed, consumed = tmp_path / "revocation-committed", tmp_path / "source-returned-to-handler"
    body = "JOB_ID=" + str(claimed.identity.job_id) + "\nOTHER_ID=" + str(other_id) + "\n"
    body += "MUTATION=" + repr(mutation) + "\nWEAKEN=" + repr(weaken) + "\n"
    body += "CHANGED=Path(" + repr(str(changed)) + ")\nCONSUMED=Path(" + repr(str(consumed)) + ")\n"
    body += '''
from datetime import datetime,timedelta
from sqlalchemy import event
from sqlalchemy.orm import Session
from app.database import engine
from app.models.entities import Case,CaseMembership,QueuedJob,User,WorkerCapacityReservation,WorkerInstance
from app.services import upload_store
from app.services.execution_binding import SupervisorStore
_capture=SupervisorStore.capture_source
if engine.dialect.name=='postgresql':
    @event.listens_for(engine,'begin')
    def repeatable_read(connection):connection.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
def observed_capture(self,db,*args,**kwargs):
    if engine.dialect.name=='sqlite':
        connection=db.connection()
        if not getattr(connection.connection.driver_connection,'in_transaction',False):connection.exec_driver_sql('BEGIN')
    try:value=_capture(self,db,*args,**kwargs)
    finally:db.rollback()  # Release only the explicitly pinned synthetic reader.
    CONSUMED.touch()  # Actual handoff of verified bytes to the canonical handler.
    return value
SupervisorStore.capture_source=observed_capture
_stream=upload_store.stream
def changing_stream(path,**kwargs):
    iterator=iter(_stream(path,**kwargs))
    yield next(iterator)
    with Session(engine) as writer:
        job=writer.get(QueuedJob,JOB_ID)
        actor=writer.get(User,job.requested_by_id)
        case=writer.get(Case,job.case_id)
        hold=writer.query(WorkerCapacityReservation).filter_by(job_id=JOB_ID).one()
        generation=writer.get(WorkerInstance,job.worker_instance_id)
        if MUTATION=='inactive':actor.is_active=False
        elif MUTATION=='owner_revoked':case.created_by_id=OTHER_ID
        elif MUTATION.startswith('membership_'):
            member=writer.query(CaseMembership).filter_by(case_id=case.id,user_id=actor.id).one()
            if MUTATION=='membership_removed':writer.delete(member)
            else:member.role='VIEWER'
        elif MUTATION=='guest_cross_case':actor.is_guest=True;case.created_by_id=OTHER_ID
        elif MUTATION=='kind':job.kind='RESEARCH_MODEL_INFERENCE'
        elif MUTATION=='resource':job.resource='GPU'
        elif MUTATION=='payload':job.payload={'changed':True}
        elif MUTATION=='file_id':job.file_id=None
        elif MUTATION=='case_id':job.case_id=None
        elif MUTATION=='requester':job.requested_by_id=None
        elif MUTATION=='identity':job.job_identity='11111111-1111-4111-8111-111111111111'
        elif MUTATION=='token':job.execution_token='22222222-2222-4222-8222-222222222222'
        elif MUTATION=='attempt':job.attempts+=1
        elif MUTATION=='max_attempts':job.max_attempts+=1
        elif MUTATION=='lease_owner':job.lease_owner='synthetic-successor'
        elif MUTATION=='job_worker':job.worker_instance_id=None
        elif MUTATION=='status':job.status='FAILED'
        elif MUTATION=='cancel':job.cancel_requested=True
        elif MUTATION=='lease_expired':job.lease_expires_at=datetime.utcnow()-timedelta(seconds=60)
        elif MUTATION=='hold_state':hold.state='CLEARED'
        elif MUTATION=='hold_owner':hold.execution_owner='synthetic-successor'
        elif MUTATION=='hold_job':hold.job_id=None
        elif MUTATION=='hold_original_job':hold.original_job_id+=1000
        elif MUTATION=='hold_attempt':hold.attempt_number+=1
        elif MUTATION=='hold_resource':hold.resource='GPU'
        elif MUTATION=='generation_token':generation.token_sha256='0'*64
        elif MUTATION=='generation_policy':generation.execution_policy='DIRECT'
        elif MUTATION=='generation_stopped_at':generation.stopped_at=datetime.utcnow()
        elif MUTATION=='generation_kinds':generation.supported_kinds=['MULTIMODEL_INFERENCE']
        elif MUTATION=='generation_digest':generation.kinds_sha256='0'*64
        elif MUTATION=='generation_expired':generation.heartbeat_at=datetime.utcnow()-timedelta(seconds=60)
        elif MUTATION=='generation_future':generation.heartbeat_at=datetime.utcnow()+timedelta(seconds=60)
        else:raise AssertionError('UNKNOWN_SYNTHETIC_AUTHORITY_MUTATION')
        writer.commit()
    CHANGED.touch()
    if WEAKEN:SupervisorStore.validate_snapshot=lambda *args:None
    yield from iterator
upload_store.stream=changing_stream
'''
    child_overlay(monkeypatch, tmp_path, body)
    try:
        result = run_supervised_text(store, claimed, generation, NativeTaskLimits(3*1024**3, 8, 45), environment=environment)
    except job_queue.JobLeaseLost:
        # Parent refusal to adopt a changed claim is correct; the native exit
        # evidence still proves which child boundary ran.
        assert mutation in {"identity", "token", "attempt"}
    assert changed.exists(), "The independent revocation must actually commit"
    assert consumed.exists() is weaken, "Weakening only the final guard must expose stale source handoff"
    with Session(engine) as db:
        observation = db.query(WorkerNativeExitObservation).one()
        if not weaken:
            assert observation.root_exit_code == 88
            assert db.query(InferenceRun).count() == db.query(MedicalMeasurement).count() == 0
        assert db.query(WorkerCapacityReservation).count() == 1
        cpu = db.scalar(select(worker_capacity.occupancy("CPU")))
        gpu = db.scalar(select(worker_capacity.occupancy("GPU")))
        if mutation in {"attempt", "lease_owner"}:
            # A changed live claim is unmatched work and counts in addition to
            # its retained physical hold. Requiring exactly one hid this rule.
            assert (cpu, gpu) == (2, 0)
        elif mutation == "hold_resource":
            # This documents current quota accounting after corrupt metadata;
            # it is NOT proof that the original physical resource is cleared.
            assert (cpu, gpu) == (0, 1)
        else:
            assert (cpu, gpu) == (1, 0)


@WINDOWS
@pytest.mark.parametrize("grant", ["editor", "shared", "admin", "guest_owner"])
def test_current_authorized_grants_preserve_real_text_workflow(supervised_store, grant, monkeypatch):
    engine, store, generation, claimed, environment = supervised_store
    from app import config
    # Supervisor and child are one deployment and must use the same policy.
    monkeypatch.setattr(config, "SHARED_WORKSPACE", grant == "shared")
    environment = PrivateTestEnvironment({**environment, "MEDTWIN_SHARED_WORKSPACE": "true" if grant == "shared" else "false"})
    with Session(engine) as db:
        job = job_queue._own_result(db, claimed.identity)
        actor = db.get(User, job.requested_by_id)
        if grant == "guest_owner":
            actor.is_guest = True
        else:
            other = User(username="grant-owner", email="grant@test.invalid", hashed_password="unused", is_active=True)
            db.add(other); db.flush()
            db.get(Case, job.case_id).created_by_id = other.id
            if grant == "editor":db.add(CaseMembership(case_id=job.case_id, user_id=actor.id, role="EDITOR"))
            elif grant == "admin":actor.role = UserRole.ADMIN
        db.commit()
    environment, _, _ = encrypted_source(engine, claimed, environment)
    result = run_supervised_text(store, claimed, generation, NativeTaskLimits(3*1024**3, 8, 45), environment=environment)
    assert result["root_exit_code"] == 0 and result["job_status"] == "SUCCEEDED"
    with Session(engine) as db:
        assert db.query(MedicalMeasurement).filter_by(name="creatinine").one().value == 1.2
        held(db)
