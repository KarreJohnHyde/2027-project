"""Real-child import and source-use race controls, with deliberate weakening."""
from pathlib import Path
import os
import pytest
from sqlalchemy.orm import Session
from app.models.entities import InferenceRun,MedicalMeasurement
from app.services import task_supervisor
from app.services.task_supervisor import NativeTaskLimits,run_supervised_text
from tests.test_execution_binding import supervised_store,pg_queue,held,WINDOWS


def stage_child(monkeypatch,tmp_path,environment,*,stage,mutation,weaken_capture=False,weaken_source=False,after_freeze=False):
    """A test-only module overlay at the actual handler-import boundary.

    Production environment construction keeps canonical package paths; tests
    explicitly patch that construction to stage the shim. No product test hook,
    source edit or runtime mutation flag is added to the application.
    """
    backend=Path(__file__).resolve().parents[1]
    overlay=tmp_path/'overlay'
    (overlay/'app/services').mkdir(parents=True)
    (overlay/'app/__init__.py').write_text('__path__='+repr([str(overlay/'app'),str(backend/'app')]),encoding='utf-8')
    (overlay/'app/services/__init__.py').write_text('__path__='+repr([str(overlay/'app/services'),str(backend/'app/services')]),encoding='utf-8')
    marker=tmp_path/'interleaving-executed'
    # Another stored object in the same managed upload root (supervised_store's tmp_path/'uploads'): a path outside
    # the root is refused by upload_store before any guard, so only a managed object keeps the counterfactual real.
    other=tmp_path/'uploads'/'different.txt'
    other.write_bytes(b'SYNTHETIC ONLY\nCreatinine: 5.5 mg/dL (0.6 - 1.3)\n')
    preamble='''from pathlib import Path
from datetime import datetime
from sqlalchemy import update
from sqlalchemy.orm import Session
from app.database import engine
from app.models.entities import QueuedJob,UploadedFile,WorkerInstance
from app.services.execution_binding import SupervisorStore
from app.services import job_queue
def mutate():
    with Session(engine) as db:
        job=db.get(QueuedJob,JOB_ID)
        upload=db.get(UploadedFile,job.file_id)
        if MUTATION=='payload':job.payload={'changed':True}
        elif MUTATION=='token':db.execute(update(WorkerInstance).where(WorkerInstance.id==job.worker_instance_id).values(token_sha256='0'*64))
        elif MUTATION=='kinds':db.execute(update(WorkerInstance).where(WorkerInstance.id==job.worker_instance_id).values(supported_kinds=[]))
        elif MUTATION=='state':db.execute(update(WorkerInstance).where(WorkerInstance.id==job.worker_instance_id).values(state='STOPPED'))
        elif MUTATION=='file_hash':upload.file_hash='0'*64
        elif MUTATION=='file_path':upload.file_path=OTHER
        elif MUTATION=='withdrawn':upload.withdrawn_at=datetime.utcnow()
        elif MUTATION=='associated':upload.is_associated=False
        elif MUTATION=='bytes':Path(upload.file_path).write_bytes(Path(OTHER).read_bytes())
        else:raise AssertionError('UNKNOWN_SYNTHETIC_MUTATION')
        db.commit()
    Path(MARKER).touch()
'''
    source=('JOB_ID='+str(environment['MEDTWIN_QA_JOB_ID'])+'\nMUTATION='+repr(mutation)+'\nOTHER='+repr(str(other))
            +'\nMARKER='+repr(str(marker))+'\n'+preamble)
    if stage=='import':source+='\nmutate()\n'
    if weaken_capture:source+='\nSupervisorStore.validate_snapshot=lambda *args:None\n'
    source+='\nexec(compile(Path('+repr(str(backend/'app/services/job_handlers.py'))+').read_text(encoding="utf-8"),'+repr(str(backend/'app/services/job_handlers.py'))+',"exec"),globals())\n'
    if stage=='handler':
        source+='''
_original=job_queue.HANDLERS['UPLOAD_ANALYSIS']
def interleaved(db,job,context):
    mutate()
    return _original(db,job,context)
job_queue.HANDLERS['UPLOAD_ANALYSIS']=interleaved
'''
    if weaken_source:
        source+='''
job_queue.JobContext.source=lambda self,record,**kwargs:(record,None)
from app.services import derived_text,nlp_processor
derived_text.prepared=lambda path,file_hash:nlp_processor.prepare_report_document(path)
'''
    if after_freeze:
        source+='''
_execute=execute_upload_analysis
def changed_after_freeze(db,record,actor,**kwargs):
    mutate()
    return _execute(db,record,actor,**kwargs)
execute_upload_analysis=changed_after_freeze
'''
    if stage=='retry':
        source+='''
def retry_once(db,job,context):raise job_queue.RetryableJobError('SYNTHETIC_RETRY_SIGNAL')
job_queue.HANDLERS['UPLOAD_ANALYSIS']=retry_once
'''
    (overlay/'app/services/job_handlers.py').write_text(source,encoding='utf-8')
    build=task_supervisor.child_environment
    def injected(*args,**kwargs):
        result=build(*args,**kwargs)
        result['PYTHONPATH']=str(overlay)+os.pathsep+result['PYTHONPATH']
        return result
    monkeypatch.setattr(task_supervisor,'child_environment',injected)
    # Isolate the child's guard from the parent's redundant generation monitor.
    # Cancellation/runtime/native termination remain the actual implementation.
    monkeypatch.setattr(task_supervisor,'_monitor_state',lambda *_:(False,True))
    return marker


@WINDOWS
@pytest.mark.parametrize('mutation',['payload','token','kinds','state'])
@pytest.mark.parametrize('weaken',[False,True])
def test_actual_import_window_refusal_is_capture_specific(supervised_store,tmp_path,monkeypatch,mutation,weaken):
    engine,store,generation,claimed,environment=supervised_store
    environment={**environment,'MEDTWIN_QA_JOB_ID':str(claimed.identity.job_id)}
    marker=stage_child(monkeypatch,tmp_path,environment,stage='import',mutation=mutation,weaken_capture=weaken)
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    assert marker.exists()
    assert result['root_exit_code']==(88 if weaken else 87),'Capture guard must refuse first; counterfactual reaches the later source guard'
    with Session(engine) as db:
        assert db.query(InferenceRun).count()==0
        held(db)


@WINDOWS
@pytest.mark.parametrize('stage',['import','handler'])
@pytest.mark.parametrize('mutation',['file_hash','file_path','withdrawn','associated','bytes'])
def test_actual_source_mutations_are_not_adopted(supervised_store,tmp_path,monkeypatch,stage,mutation):
    engine,store,generation,claimed,environment=supervised_store
    environment={**environment,'MEDTWIN_QA_JOB_ID':str(claimed.identity.job_id)}
    marker=stage_child(monkeypatch,tmp_path,environment,stage=stage,mutation=mutation)
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    expected=87 if stage=='import' and mutation!='bytes' else 88
    assert marker.exists() and result['root_exit_code']==expected
    with Session(engine) as db:
        assert db.query(InferenceRun).count()==db.query(MedicalMeasurement).count()==0
        held(db)


@WINDOWS
@pytest.mark.parametrize('weaken',[False,True])
def test_source_use_guard_counterfactual_exposes_wrong_file_read(supervised_store,tmp_path,monkeypatch,weaken):
    engine,store,generation,claimed,environment=supervised_store
    environment={**environment,'MEDTWIN_QA_JOB_ID':str(claimed.identity.job_id)}
    marker=stage_child(monkeypatch,tmp_path,environment,stage='handler',mutation='file_path',weaken_source=weaken)
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    assert marker.exists() and result['root_exit_code']==(0 if weaken else 88)
    with Session(engine) as db:
        if weaken:assert db.query(MedicalMeasurement).filter_by(name='creatinine').one().value==5.5
        else:assert db.query(InferenceRun).count()==0
        held(db)


@WINDOWS
def test_verified_bytes_are_not_reopened_after_source_capture(supervised_store,tmp_path,monkeypatch):
    engine,store,generation,claimed,environment=supervised_store
    environment={**environment,'MEDTWIN_QA_JOB_ID':str(claimed.identity.job_id)}
    marker=stage_child(monkeypatch,tmp_path,environment,stage='after_freeze',mutation='bytes',after_freeze=True)
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    assert marker.exists() and result['root_exit_code']==0
    with Session(engine) as db:
        assert db.query(MedicalMeasurement).filter_by(name='creatinine').one().value==1.2
        held(db)


@WINDOWS
def test_retry_signal_is_reported_as_incomplete_and_never_reexecuted(supervised_store,tmp_path,monkeypatch):
    from app.services import job_queue
    engine,store,generation,claimed,environment=supervised_store
    environment={**environment,'MEDTWIN_QA_JOB_ID':str(claimed.identity.job_id)}
    stage_child(monkeypatch,tmp_path,environment,stage='retry',mutation='payload')
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    assert result['root_exit_code']==0 and result['job_status']=='QUEUED'
    assert result['execution_outcome']=='INCOMPLETE_REQUIRES_RECOVERY'
    with Session(engine) as db:
        assert db.query(InferenceRun).count()==0
        assert job_queue._own_result(db,claimed.identity).attempts==1
        assert job_queue.claim_execution(db,'synthetic-no-replay',job_id=claimed.identity.job_id,
            expected_job=claimed.identity.reference) is None
        held(db)
