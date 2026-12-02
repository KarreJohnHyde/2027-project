"""Real suspended-root persistence and canonical CPU execution, disposable data."""
from dataclasses import asdict,replace
import hashlib,os,time

import pytest
from sqlalchemy import event,select,text,update,delete
from sqlalchemy.exc import DBAPIError,OperationalError
from sqlalchemy.orm import Session

from app import config
from app.database import Base,build_engine
from app.models.entities import Case,User,UploadedFile,ModalityType,QueuedJob,WorkerCapacityReservation,WorkerInstance,InferenceRun,MedicalMeasurement
from app.models.worker_execution import WorkerExecutionBinding,WorkerNativeExitObservation
from app.services import job_queue,worker_registry,worker_capacity
from app.services.execution_binding import SupervisorStore,ExecutionBindingError,snapshot_fingerprint,checked_inputs,verify_native_observation
from app.services import task_supervisor
from app.services.task_supervisor import NativeTaskLimits,run_supervised_text
from tests.test_postgres_queue_concurrency import pg_queue

WINDOWS=pytest.mark.skipif(os.name!="nt",reason="Actual Windows supervisor integration")
MIB=1024**2


class PrivateTestEnvironment(dict):
    def __repr__(self):return "<private synthetic executor environment>"


@pytest.fixture(params=["sqlite","sqlcipher","postgresql"])
def supervised_store(request,tmp_path,monkeypatch):
    if request.param=="postgresql":
        engine=request.getfixturevalue("pg_queue")
        with engine.connect() as connection:schema=connection.execute(text("SHOW search_path")).scalar_one()
        assert schema.startswith("synthetic_queue_") and schema.replace("_","").isalnum()
        url=engine.url.update_query_dict({"options":"-csearch_path="+schema})
    else:
        mode="sqlcipher" if request.param=="sqlcipher" else "off"
        engine=build_engine(f"sqlite:///{(tmp_path/'supervised.db').as_posix()}",mode,"x'"+"31"*32+"'" if mode=="sqlcipher" else None)
        Base.metadata.create_all(engine)
        url=engine.url
    monkeypatch.setattr(job_queue,"CPU_SLOTS",1)
    monkeypatch.setattr(job_queue,"GPU_SLOTS",0)
    # Dispatch-time memory admission is not what these source-use controls test (test_memory_admission.py covers it).
    # Left live, a busy host made claim_execution return None in setup: 25 setup errors on 2026-11-19 (claude-v2 run),
    # all of which passed on unchanged source once memory was available. Fix it so setup is deterministic.
    monkeypatch.setattr(job_queue.memory_admission,"check",lambda:{"allowed":True,"enabled":False,"reason_code":"TEST_FIXED"})
    # A real supervised task can outlast the 30-second freshness window.
    # Maintain its generation as the canonical worker does; expiry/revocation
    # controls below still change the persisted authority and must refuse.
    presence=worker_registry.Presence(engine,["UPLOAD_ANALYSIS"],execution_policy="SUPERVISED")
    generation=presence.identity
    presence.start()
    with Session(engine) as db:
        user=User(username="supervised-control",email="supervised@test.invalid",hashed_password="unused",is_active=True)
        db.add(user);db.flush()
        case=Case(pseudonymous_id="SYNTHETIC-SUPERVISOR",created_by_id=user.id)
        db.add(case);db.flush()
        # Stored-object reads are confined to UPLOAD_DIR (upload_store.require_managed_object), so the fictional
        # upload is a managed object: here, in this process and in the supervised child alike.
        managed=tmp_path/"uploads";managed.mkdir()
        monkeypatch.setattr(config,"UPLOAD_DIR",managed)
        source=managed/"fictional.txt";content=b"SYNTHETIC ONLY\nCreatinine: 1.2 mg/dL (0.6 - 1.3)\n"
        source.write_bytes(content)
        upload=UploadedFile(case_id=case.id,filename=source.name,stored_filename=source.name,file_path=str(source),
            file_hash=hashlib.sha256(content).hexdigest(),file_size_bytes=len(content),mime_type="text/plain",modality=ModalityType.REPORT,is_associated=True)
        db.add(upload);db.commit();db.refresh(upload)
        row,_=job_queue.enqueue(db,"UPLOAD_ANALYSIS",payload={"file_id":upload.id},requested_by=user,case_id=case.id,file_id=upload.id)
        reference=job_queue.job_reference(row)
        with worker_registry.claiming_as(generation):
            claimed=job_queue.claim_execution(db,generation.instance_id,job_id=reference.job_id,expected_job=reference)
        assert claimed is not None
    store=SupervisorStore(url)
    environment=PrivateTestEnvironment({**os.environ,"CUDA_VISIBLE_DEVICES":"-1","MEDTWIN_SCISPACY":"off","MEDTWIN_CLINICAL_NLP":"off","MEDTWIN_RADGRAPH":"off",
        "ENVIRONMENT":"test","MEDTWIN_STORAGE_ENCRYPTION":"off","MEDTWIN_OBJECT_STORE":"off","UPLOAD_DIR":str(managed)})
    try:yield engine,store,generation,claimed,environment
    finally:
        presence.close()
        store.close()
        if request.param!="postgresql":engine.dispose()


def held(db):
    assert db.query(WorkerCapacityReservation).count()==1
    assert db.execute(select(worker_capacity.occupancy("CPU"))).scalar_one()==1


def mark_execution_before_failure(monkeypatch,marker,weaken):
    """Detect actual first-instruction execution, independent of bootstrap checks."""
    native_spawn=task_supervisor.WindowsJob.spawn
    writes=[]
    real_write=os.write
    def observed_write(descriptor,data):
        if b'"child_token"' in data:writes.append(True)
        return real_write(descriptor,data)
    monkeypatch.setattr(task_supervisor.os,"write",observed_write)
    def marked(native,command,**kwargs):
        callback=kwargs["before_resume"]
        def before(identity):
            if weaken:
                # Counterfactual deliberately removes suspend-until-commit.
                assert native.api.ResumeThread(native.process.info.hThread)==1
                deadline=time.monotonic()+3
                while not marker.exists() and time.monotonic()<deadline:time.sleep(.02)
                assert marker.exists(),"Counterfactual must actually execute before the failed commit"
            return callback(identity)
        kwargs["before_resume"]=before
        code="from pathlib import Path;import time;Path("+repr(str(marker))+").touch();time.sleep(30)"
        return native_spawn(native,[command[0],"-c",code],**kwargs)
    monkeypatch.setattr(task_supervisor.WindowsJob,"spawn",marked)
    return writes


@WINDOWS
def test_real_text_child_checks_committed_binding_and_preserves_capacity(supervised_store,monkeypatch):
    engine,store,generation,claimed,environment=supervised_store
    bound=[]
    bind=store.bind_suspended;observe=store.observe_native_exit
    def checked_bind(claim,generation,permit,native,limits):
        bind(claim,generation,permit,native,limits)
        with Session(engine) as db:
            assert db.query(WorkerExecutionBinding).count()==1 and db.query(InferenceRun).count()==0
        assert permit.child_token not in repr(permit)
        with pytest.raises(ExecutionBindingError,match="NATIVE_EXIT_NOT_CONFIRMED"):observe(permit,native)
        with pytest.raises(ExecutionBindingError,match="EXECUTOR_BINDING_INVALID"):store.load_child(permit.binding_id,permit.child_token)
        bound.append(True)
    def checked_observe(permit,native):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        with pytest.raises(ExecutionBindingError,match="NATIVE_EXIT_BINDING_MISMATCH"):
            observe(replace(permit,signer=Ed25519PrivateKey.generate()),native)
        return observe(permit,native)
    monkeypatch.setattr(store,"bind_suspended",checked_bind)
    monkeypatch.setattr(store,"observe_native_exit",checked_observe)
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    assert bound==[True]
    assert result["root_exit_code"]==0 and result["native_quiescent"] and not result["capacity_released"]
    assert result["job_status"]=="SUCCEEDED" and result["execution_outcome"]=="TERMINAL"
    assert not result["external_runtime_clearance"]
    with Session(engine) as db:
        row=job_queue._own_result(db,claimed.identity)
        assert row.status=="SUCCEEDED" and row.attempts==1
        assert db.query(InferenceRun).count()==1
        assert db.query(MedicalMeasurement).filter_by(name="creatinine").one().value==1.2
        binding=db.query(WorkerExecutionBinding).one();observation=db.query(WorkerNativeExitObservation).one()
        assert binding.job_identity==claimed.identity.reference.nonce and binding.reservation_id==db.query(WorkerCapacityReservation.id).scalar()
        assert binding.root_pid!=binding.supervisor_pid and binding.root_created_filetime>0
        assert verify_native_observation(binding,observation)
        from types import SimpleNamespace
        changed=SimpleNamespace(**{name:getattr(observation,name) for name in ("id","binding_id","binding_digest","root_exit_code","total_processes","active_processes","signature","observed_at")})
        changed.root_exit_code=99
        assert not verify_native_observation(binding,changed)
        held(db)
        identifiers=binding.id,observation.id
    # Ordinary raw SQL, not just the ORM, must not rewrite or erase evidence.
    for model,identifier in zip((WorkerExecutionBinding,WorkerNativeExitObservation),identifiers):
        for statement in (update(model).where(model.id==identifier).values(id=identifier),delete(model).where(model.id==identifier)):
            with pytest.raises(DBAPIError,match="WORKER_EXECUTION_RECORD_IMMUTABLE"):
                with engine.begin() as connection:connection.execute(statement)
        statement=(f"INSERT OR REPLACE INTO {model.__tablename__} SELECT * FROM {model.__tablename__} WHERE id=:id"
            if engine.dialect.name=="sqlite" else f"TRUNCATE TABLE {model.__tablename__} CASCADE")
        with pytest.raises(DBAPIError,match="WORKER_EXECUTION_RECORD_IMMUTABLE"):
            with engine.begin() as connection:connection.execute(text(statement),{"id":identifier})


@WINDOWS
@pytest.mark.parametrize("fault",["bad_capability","changed_input","stopped_generation","changed_token","changed_kinds","hold_changed"])
def test_child_refuses_changed_authority_without_inference(supervised_store,monkeypatch,fault):
    engine,store,generation,claimed,environment=supervised_store
    if fault=="bad_capability":
        original=task_supervisor.SupervisorPermit.handoff
        def wrong(permit):return original(replace(permit,child_token="0"*64))
        monkeypatch.setattr(task_supervisor.SupervisorPermit,"handoff",wrong)
    else:
        bind=store.bind_suspended
        def changed(*args,**kwargs):
            bind(*args,**kwargs)
            if fault=="changed_input":
                with Session(engine) as db:
                    db.execute(update(QueuedJob).where(QueuedJob.id==claimed.identity.job_id).values(payload={"changed":True}));db.commit()
            elif fault=="stopped_generation":worker_registry.stop(engine,generation)
            else:
                with Session(engine) as db:
                    if fault=="changed_token":db.execute(update(WorkerInstance).where(WorkerInstance.id==generation.instance_id).values(token_sha256="0"*64))
                    elif fault=="changed_kinds":db.execute(update(WorkerInstance).where(WorkerInstance.id==generation.instance_id).values(supported_kinds=[]))
                    else:db.execute(update(WorkerCapacityReservation).values(state="CLEARED"))
                    db.commit()
        monkeypatch.setattr(store,"bind_suspended",changed)
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    assert result["native_quiescent"] and not result["capacity_released"]
    with Session(engine) as db:
        assert db.query(InferenceRun).count()==0
        assert db.query(WorkerExecutionBinding).count()==db.query(WorkerNativeExitObservation).count()==1
        assert job_queue._own_result(db,claimed.identity).status=="FAILED"
        held(db)


@WINDOWS
@pytest.mark.parametrize("weaken",[False,True])
def test_failed_binding_commit_never_resumes_canonical_child(supervised_store,monkeypatch,tmp_path,weaken):
    engine,store,generation,claimed,environment=supervised_store
    marker=tmp_path/"executed-before-commit"
    writes=mark_execution_before_failure(monkeypatch,marker,weaken)
    owned=[]
    native_class=task_supervisor.WindowsJob
    def capture(*args,**kwargs):
        native=native_class(*args,**kwargs);owned.append(native);return native
    monkeypatch.setattr(task_supervisor,"WindowsJob",capture)
    def fail(connection,cursor,statement,parameters,context,executemany):
        if statement.startswith("INSERT INTO worker_execution_bindings"):
            raise OperationalError("SYNTHETIC_BINDING_WRITE_UNAVAILABLE",None,None)
    event.listen(store.engine,"before_cursor_execute",fail)
    try:
        with pytest.raises(OperationalError):
            run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    finally:event.remove(store.engine,"before_cursor_execute",fail)
    assert len(owned)==1 and owned[0].shutdown_confirmed and owned[0].process.poll() is not None
    assert marker.exists() is weaken and not writes
    with Session(engine) as db:
        assert db.query(WorkerExecutionBinding).count()==db.query(InferenceRun).count()==0
        assert job_queue._own_result(db,claimed.identity).status=="RUNNING"
        held(db)


@WINDOWS
@pytest.mark.parametrize("weaken",[False,True])
def test_real_metadata_lock_wait_is_bounded_before_resume(supervised_store,monkeypatch,tmp_path,weaken):
    engine,store,generation,claimed,environment=supervised_store
    marker=tmp_path/"executed-before-lock-cleared"
    writes=mark_execution_before_failure(monkeypatch,marker,weaken)
    blocker=engine.connect()
    try:
        if engine.dialect.name=="sqlite":blocker.exec_driver_sql("BEGIN IMMEDIATE")
        else:blocker.execute(text("SELECT id FROM worker_instances WHERE id=:id FOR UPDATE"),{"id":generation.instance_id})
        started=time.monotonic()
        with pytest.raises(DBAPIError):
            run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
        assert time.monotonic()-started<6
    finally:blocker.rollback();blocker.close()
    assert marker.exists() is weaken and not writes
    with Session(engine) as db:
        assert db.query(WorkerExecutionBinding).count()==db.query(InferenceRun).count()==0
        held(db)


@pytest.mark.parametrize("weaken",[False,True])
def test_input_validator_at_snapshot_capture_has_real_sensitivity(supervised_store,monkeypatch,weaken):
    engine,store,generation,claimed,_=supervised_store
    calls=[]
    monkeypatch.setitem(job_queue.HANDLERS,"UPLOAD_ANALYSIS",lambda *_:calls.append(True) or {})
    with Session(engine) as db:
        _,expected=checked_inputs(db,claimed.identity)
        db.execute(update(QueuedJob).where(QueuedJob.id==claimed.identity.job_id).values(payload={"changed":True}));db.commit()
        def validate(db,snapshot):
            if snapshot_fingerprint(db,snapshot)!=expected:raise ExecutionBindingError("EXECUTOR_INPUT_BINDING_CHANGED")
        if weaken:
            assert job_queue.run_claimed(db,claimed.job,claimed.identity.lease_owner,execution_claim=claimed.identity).status=="SUCCEEDED"
            assert calls==[True]
        else:
            with pytest.raises(ExecutionBindingError):job_queue.run_claimed(db,claimed.job,claimed.identity.lease_owner,
                execution_claim=claimed.identity,input_validator=validate)
            assert not calls
        held(db)


@pytest.mark.parametrize("memory,processes,seconds",[(True,8,30),(0,8,30),(64*MIB,True,30),(64*MIB,8,float("nan")),(64*MIB,8,0)])
def test_invalid_limits_refuse(memory,processes,seconds):
    with pytest.raises(ValueError):NativeTaskLimits(memory,processes,seconds)


def test_existing_nlp_environment_is_not_silently_disabled(supervised_store):
    _,store,_,_,environment=supervised_store
    changed={**environment,"MEDTWIN_SCISPACY":"auto"}
    with pytest.raises(ExecutionBindingError,match="EXTERNAL_BOUNDARY_NOT_IMPLEMENTED"):
        task_supervisor.child_environment(store,changed)
    assert changed["MEDTWIN_SCISPACY"]=="auto"


def test_remote_storage_profile_is_refused_without_changing_existing_configuration(supervised_store):
    _,store,_,_,environment=supervised_store
    changed={**environment,"MEDTWIN_OBJECT_STORE":"auto","BLOB_STORE_ID":"synthetic-not-a-real-store"}
    with pytest.raises(ExecutionBindingError,match="REMOTE_STORAGE_BOUNDARY_NOT_IMPLEMENTED"):
        task_supervisor.child_environment(store,changed)
    assert changed["MEDTWIN_OBJECT_STORE"]=="auto"


def test_additive_binding_migration_preserves_every_prior_table_value(supervised_store):
    from app.migrations import MIGRATIONS,run_migrations
    from sqlalchemy import inspect
    engine,store,_,_,_=supervised_store
    excluded={"worker_execution_bindings","worker_native_exit_observations","schema_migrations"}
    tables=[table for table in Base.metadata.sorted_tables if table.name not in excluded]
    def values():
        with engine.connect() as connection:
            return {table.name:connection.execute(table.select().order_by(*table.primary_key)).all() for table in tables}
    with engine.begin() as connection:
        WorkerNativeExitObservation.__table__.drop(connection)
        WorkerExecutionBinding.__table__.drop(connection)
        connection.execute(text("CREATE TABLE schema_migrations (version VARCHAR(64) PRIMARY KEY,applied_at VARCHAR(40) NOT NULL)"))
        for version,_ in MIGRATIONS:
            if version!="2026_11_18_005_execution_bindings":
                connection.execute(text("INSERT INTO schema_migrations VALUES (:version,'synthetic')"),{"version":version})
    before=values()
    assert run_migrations(engine)==["2026_11_18_005_execution_bindings"] and run_migrations(engine)==[]
    assert values()==before
    assert {"worker_execution_bindings","worker_native_exit_observations"}.issubset(inspect(engine).get_table_names())


@WINDOWS
@pytest.mark.parametrize("stop",["runtime","cancel"])
def test_actual_stalled_child_is_stopped_once_without_releasing_hold(supervised_store,tmp_path,monkeypatch,stop):
    import threading
    engine,store,generation,claimed,environment=supervised_store
    marker=tmp_path/"synthetic-child-started"
    native_spawn=task_supervisor.WindowsJob.spawn
    def stalled(native,command,**kwargs):
        # Fault injection changes only this owned test child. The real creation,
        # suspended binding, limits, monitor and termination paths all run.
        code="from pathlib import Path;import time;Path("+repr(str(marker))+").touch();time.sleep(30)"
        return native_spawn(native,[command[0],"-c",code],**kwargs)
    monkeypatch.setattr(task_supervisor.WindowsJob,"spawn",stalled)
    failures=[]
    def cancel_after_start():
        try:
            deadline=time.monotonic()+5
            while not marker.exists():
                if time.monotonic()>deadline:raise AssertionError("SYNTHETIC_CHILD_DID_NOT_START")
                time.sleep(.02)
            with Session(engine) as db:
                job=job_queue._own_result(db,claimed.identity)
                job_queue.cancel(db,job,reference=claimed.identity.reference)
        except Exception as error:failures.append(type(error).__name__)
    thread=threading.Thread(target=cancel_after_start) if stop=="cancel" else None
    if thread:thread.start()
    try:
        result=run_supervised_text(store,claimed,generation,NativeTaskLimits(256*MIB,8,1 if stop=="runtime" else 15),environment=environment)
    finally:
        if thread:thread.join(6)
    assert not failures and (thread is None or not thread.is_alive())
    assert marker.exists() and result["native_quiescent"] and not result["capacity_released"]
    assert result["stop_reason"]==("RUNTIME_LIMIT" if stop=="runtime" else "CANCELLATION_REQUESTED")
    with Session(engine) as db:
        assert db.query(InferenceRun).count()==0 and db.query(WorkerExecutionBinding).count()==db.query(WorkerNativeExitObservation).count()==1
        row=job_queue._own_result(db,claimed.identity)
        assert row.attempts==1 and row.status==("FAILED" if stop=="runtime" else "CANCELLED")
        held(db)


@WINDOWS
def test_abrupt_parent_death_leaves_binding_and_quarantine_without_fake_exit_proof(supervised_store):
    from datetime import timedelta
    from pathlib import Path
    import json,subprocess,psutil
    engine,store,generation,claimed,environment=supervised_store
    env=task_supervisor.child_environment(store,environment)
    env.update(MEDTWIN_QA_JOB_ID=str(claimed.identity.job_id),MEDTWIN_QA_GENERATION_TOKEN=generation.token)
    helper=Path(__file__).parent/'fixtures/supervisor_crash_probe.py'
    result=subprocess.run([psutil.Process().exe(),str(helper)],env=env,capture_output=True,timeout=15)
    assert result.returncode==91,"Synthetic parent must reach the deliberate abrupt exit"
    observed=json.loads(result.stdout)
    deadline=time.monotonic()+5
    while psutil.pid_exists(observed["root_pid"]) and time.monotonic()<deadline:time.sleep(.02)
    assert not psutil.pid_exists(observed["root_pid"]),"Owned root was not observed gone; this is not a clearance certificate"
    with Session(engine) as db:
        binding=db.query(WorkerExecutionBinding).one()
        assert binding.id==observed["binding_id"] and binding.root_created_filetime==observed["root_created_filetime"]
        assert db.query(WorkerNativeExitObservation).count()==db.query(InferenceRun).count()==0
        db.execute(update(QueuedJob).where(QueuedJob.id==claimed.identity.job_id).values(lease_expires_at=job_queue.now()-timedelta(seconds=10)))
        db.add(QueuedJob(kind="UPLOAD_ANALYSIS",resource="CPU",payload={},status="QUEUED"));db.commit()
        assert job_queue.reap_expired(db)==0
        assert job_queue.claim_execution(db,"synthetic-successor") is None
        assert job_queue._own_result(db,claimed.identity).status=="RUNNING"
        held(db)


@WINDOWS
@pytest.mark.parametrize("failures",[2,3])
def test_monitor_metadata_faults_retry_only_metadata_and_stop_after_bound(supervised_store,monkeypatch,failures):
    engine,store,generation,claimed,environment=supervised_store
    spawn=task_supervisor.WindowsJob.spawn
    def finite_child(native,command,**kwargs):
        return spawn(native,[command[0],"-c","import time;time.sleep(3)"],**kwargs)
    monkeypatch.setattr(task_supervisor.WindowsJob,"spawn",finite_child)
    monitor=task_supervisor._monitor_state
    reads=[]
    def transient(*args):
        reads.append(True)
        if len(reads)<=failures:raise OperationalError("SYNTHETIC_MONITOR_METADATA_FAULT",None,None)
        return monitor(*args)
    monkeypatch.setattr(task_supervisor,"_monitor_state",transient)
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(256*MIB,8,15),environment=environment)
    assert len(reads)>=failures and not result["capacity_released"]
    with Session(engine) as db:
        assert db.query(WorkerExecutionBinding).count()==db.query(WorkerNativeExitObservation).count()==1
        assert db.query(InferenceRun).count()==0
        assert job_queue._own_result(db,claimed.identity).attempts==1
        if failures==2:
            assert result["root_exit_code"]==0 and result["job_status"]=="RUNNING"
            assert result["execution_outcome"]=="INCOMPLETE_REQUIRES_RECOVERY"
        else:
            assert result["stop_reason"]=="METADATA_UNAVAILABLE" and result["job_status"]=="FAILED"
        held(db)
