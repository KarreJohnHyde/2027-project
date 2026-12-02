"""Actual encrypted child reads and source changes inside a pinned read snapshot."""
from pathlib import Path
import base64,hashlib,os

import pytest
from sqlalchemy.orm import Session
from app.models.entities import InferenceRun,MedicalMeasurement,UploadedFile
from app.services import task_supervisor,job_queue
from app.services.task_supervisor import NativeTaskLimits,run_supervised_text
from app.services.storage_crypto import KeyRing,key_id_for,encrypt_file,MAGIC,HEADER
from tests.test_execution_binding import supervised_store,pg_queue,held,WINDOWS,PrivateTestEnvironment


def encrypted_source(engine,claimed,environment,*,fault=None):
    """Only the fixture's fictional upload and a fixed synthetic test key."""
    key=b'\x42'*32
    ring=KeyRing({key_id_for(key):key},key_id_for(key))
    with Session(engine) as db:
        job=job_queue._own_result(db,claimed.identity)
        path=Path(db.get(UploadedFile,job.file_id).file_path)
    plain=path.read_bytes()
    encrypt_file(path,path,ring,chunk_size=16)
    assert path.read_bytes().startswith(MAGIC) and path.read_bytes()!=plain
    environment=PrivateTestEnvironment({**environment,'MEDTWIN_STORAGE_ENCRYPTION':'required',
        'MEDTWIN_STORAGE_KEY_FILE':'','MEDTWIN_STORAGE_KEYS':base64.b64encode(key).decode(),
        # The fixture's upload is a managed object in UPLOAD_DIR; reads outside it are refused before any byte.
        'UPLOAD_DIR':str(path.parent),'DEV_SEED_ENABLED':'false'})
    if fault=='wrong_key':environment['MEDTWIN_STORAGE_KEYS']=base64.b64encode(b'\x19'*32).decode()
    elif fault=='tag':
        raw=path.read_bytes();path.write_bytes(raw[:-1]+bytes([raw[-1]^1]))
    elif fault=='truncated':path.write_bytes(path.read_bytes()[:-5])
    elif fault=='missing':path.unlink()
    elif fault=='header_size':
        raw=path.read_bytes();values=list(HEADER.unpack(raw[:HEADER.size]));values[-1]=2**64-1
        path.write_bytes(HEADER.pack(*values)+raw[HEADER.size:])
    elif fault=='trailing':path.write_bytes(path.read_bytes()+b'fictional trailing data')
    elif fault in {'unexpected','memory'}:pass
    elif fault is not None:raise AssertionError('UNKNOWN_SYNTHETIC_STORAGE_FAULT')
    return environment,path,plain


def child_overlay(monkeypatch,tmp_path,body):
    """Test-only package overlay; no runtime product hook or source mutation."""
    backend=Path(__file__).resolve().parents[1]
    overlay=tmp_path/'stream-overlay'
    (overlay/'app/services').mkdir(parents=True)
    (overlay/'app/__init__.py').write_text('__path__='+repr([str(overlay/'app'),str(backend/'app')]),encoding='utf-8')
    (overlay/'app/services/__init__.py').write_text('__path__='+repr([str(overlay/'app/services'),str(backend/'app/services')]),encoding='utf-8')
    source='from pathlib import Path\n'
    source+='exec(compile(Path('+repr(str(backend/'app/services/job_handlers.py'))+').read_text(encoding="utf-8"),'+repr(str(backend/'app/services/job_handlers.py'))+',"exec"),globals())\n'
    source+=body
    (overlay/'app/services/job_handlers.py').write_text(source,encoding='utf-8')
    build=task_supervisor.child_environment
    def injected(*args,**kwargs):
        environment=build(*args,**kwargs)
        environment['PYTHONPATH']=str(overlay)+os.pathsep+environment['PYTHONPATH']
        return environment
    monkeypatch.setattr(task_supervisor,'child_environment',injected)
    # Isolate the child's checks from the parent's redundant generation monitor.
    monkeypatch.setattr(task_supervisor,'_monitor_state',lambda *_:(False,True))


def stored_strings(value):
    if isinstance(value,str):yield value
    elif isinstance(value,dict):
        for key,item in value.items():
            yield from stored_strings(key)
            yield from stored_strings(item)
    elif isinstance(value,(list,tuple)):
        for item in value:yield from stored_strings(item)


def stream_instrumentation(marker,fault=None,weaken=False):
    return 'STORAGE_FAULT='+repr(fault)+'\nWEAKEN_STORAGE='+repr(weaken)+'\n'+'''
import os
from app.services import upload_store
STREAM_MARKER=Path('''+repr(str(marker))+''')
_stream=upload_store.stream
def counted_stream(path,**kwargs):
    from app.database import engine
    assert engine.pool.checkedout()==0, 'Storage reads must not retain a handler pool connection'
    count=int(STREAM_MARKER.read_text()) if STREAM_MARKER.exists() else 0
    STREAM_MARKER.write_text(str(count+1))
    assert kwargs=={'max_plaintext_bytes':25*1024**2}
    sensitive='FICTIONAL_STORAGE_SECRET:'+str(path)+os.environ.get('MEDTWIN_STORAGE_KEYS','')
    if STORAGE_FAULT in {'unexpected','memory'}:STREAM_MARKER.with_suffix('.fault').write_text(STORAGE_FAULT)
    if STORAGE_FAULT=='unexpected':raise RuntimeError(sensitive)
    if STORAGE_FAULT=='memory':raise MemoryError(sensitive)
    yield from _stream(path,**kwargs)
upload_store.stream=counted_stream
def no_plaintext_materialize(*args,**kwargs):raise AssertionError('VERIFIED_TEXT_MUST_NOT_MATERIALIZE_OR_REOPEN')
upload_store.materialize=no_plaintext_materialize
if WEAKEN_STORAGE:
    import ast
    from app.services import execution_binding
    module=ast.parse(Path(execution_binding.__file__).read_text(encoding='utf-8'))
    owner=next(node for node in module.body if isinstance(node,ast.ClassDef) and node.name=='SupervisorStore')
    method=next(node for node in owner.body if isinstance(node,ast.FunctionDef) and node.name=='capture_source')
    generic=[handler for node in ast.walk(method) if isinstance(node,ast.Try) for handler in node.handlers
        if isinstance(handler.type,ast.Name) and handler.type.id=='Exception']
    assert len(generic)==1
    generic[0].body=[ast.Raise()]  # weaken only the generic streaming-error mapping
    namespace={}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[method],type_ignores=[])),'synthetic-weakened-stream-guard','exec'),execution_binding.__dict__,namespace)
    execution_binding.SupervisorStore.capture_source=namespace['capture_source']
'''


@WINDOWS
def test_encrypted_report_uses_authenticated_bytes_once_in_actual_child(supervised_store,tmp_path,monkeypatch):
    engine,store,generation,claimed,environment=supervised_store
    environment,path,plain=encrypted_source(engine,claimed,environment)
    marker=tmp_path/'stream-count'
    child_overlay(monkeypatch,tmp_path,stream_instrumentation(marker))
    before=path.read_bytes()
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    assert result['root_exit_code']==0 and result['job_status']=='SUCCEEDED'
    assert marker.read_text()=='1' and path.read_bytes()==before
    # No decrypted copy or work file is left in the upload root: only the stored object itself.
    assert [entry for entry in path.parent.rglob('*') if entry!=path]==[]
    with Session(engine) as db:
        assert db.query(InferenceRun).count()==1
        assert db.query(MedicalMeasurement).filter_by(name='creatinine').one().value==1.2
        held(db)


@WINDOWS
@pytest.mark.parametrize('fault,weaken',[(name,False) for name in ['wrong_key','tag','truncated','missing','header_size','trailing','unexpected','memory']]+[('unexpected',True)])
def test_encrypted_source_fault_is_fixed_refusal_without_analysis_or_retry(supervised_store,tmp_path,monkeypatch,fault,weaken):
    engine,store,generation,claimed,environment=supervised_store
    environment,path,plain=encrypted_source(engine,claimed,environment,fault=fault)
    marker=tmp_path/'stream-count'
    child_overlay(monkeypatch,tmp_path,stream_instrumentation(marker,fault,weaken))
    spawn=task_supervisor.WindowsJob.spawn
    stderr=tmp_path/'owned-child-stderr.log'
    with stderr.open('wb') as sink:
        def capture(native,command,**kwargs):
            kwargs['stderr']=sink
            return spawn(native,command,**kwargs)
        monkeypatch.setattr(task_supervisor.WindowsJob,'spawn',capture)
        result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    assert marker.read_text()=='1'
    if fault in {'unexpected','memory'}:assert marker.with_suffix('.fault').read_text()==fault
    assert result['root_exit_code']==(0 if weaken else 88) and result['job_status']=='FAILED'
    with Session(engine) as db:
        assert db.query(InferenceRun).count()==db.query(MedicalMeasurement).count()==0
        row=job_queue._own_result(db,claimed.identity)
        assert row.attempts==1
        expected=('EXECUTOR_TEXT_SOURCE_LIMIT_EXCEEDED' if fault=='header_size' else
            'EXECUTOR_SOURCE_MEMORY_EXHAUSTED' if fault=='memory' else
            'EXECUTOR_SOURCE_READ_FAILED' if fault in {'missing','unexpected'} else 'EXECUTOR_SOURCE_DECRYPTION_FAILED')
        persisted='\n'.join(stored_strings({'last_error':row.last_error,'diagnostics':row.diagnostics}))
        observed=persisted+stderr.read_text(encoding='utf-8',errors='replace')
        if weaken:
            # Deliberately removing the source guard still reaches the outer
            # handler failure boundary, which independently sanitizes errors.
            assert row.last_error=='JOB_HANDLER_FAILED'
        else:
            assert row.last_error==expected
        assert 'FICTIONAL_STORAGE_SECRET' not in observed and str(path) not in observed
        assert environment['MEDTWIN_STORAGE_KEYS'] not in observed
        held(db)


@pytest.mark.parametrize('control',['revoked','cancelled','unexpected_code'])
def test_source_refusal_metadata_is_fenced_and_sanitized(supervised_store,tmp_path,control):
    from sqlalchemy import update
    from app.models.entities import QueuedJob
    from app.services.execution_binding import ExecutionBindingError
    from app.supervised_executor import _record_source_refusal
    engine,store,generation,claimed,environment=supervised_store
    revoked_token='eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee'
    with Session(engine) as db:
        if control=='revoked':
            db.execute(update(QueuedJob).where(QueuedJob.id==claimed.identity.job_id).values(execution_token=revoked_token))
        elif control=='cancelled':
            db.execute(update(QueuedJob).where(QueuedJob.id==claimed.identity.job_id).values(cancel_requested=True))
        db.commit()
    message='FICTIONAL_STORAGE_SECRET:'+str(tmp_path) if control=='unexpected_code' else 'EXECUTOR_SOURCE_READ_FAILED'
    _record_source_refusal(engine,claimed.identity,ExecutionBindingError(message))
    with Session(engine) as db:
        row=db.get(QueuedJob,claimed.identity.job_id)
        if control=='revoked':
            assert row.status=='RUNNING' and row.execution_token==revoked_token and row.last_error is None
        elif control=='cancelled':assert row.status=='CANCELLED'
        else:
            assert row.status=='FAILED' and row.last_error=='EXECUTOR_SOURCE_VERIFICATION_FAILED'
            assert 'FICTIONAL_STORAGE_SECRET' not in row.last_error and str(tmp_path) not in row.last_error
        assert db.query(InferenceRun).count()==db.query(MedicalMeasurement).count()==0
        held(db)


@WINDOWS
@pytest.mark.parametrize('encrypted',[False,True])
@pytest.mark.parametrize('mutation',['withdrawn','associated','file_hash','file_path','generation'])
@pytest.mark.parametrize('weaken',[False,True])
def test_committed_change_during_stream_is_checked_outside_old_snapshot(supervised_store,tmp_path,monkeypatch,encrypted,mutation,weaken):
    engine,store,generation,claimed,environment=supervised_store
    if encrypted:environment,_,_=encrypted_source(engine,claimed,environment)
    marker=tmp_path/'mutation-committed'
    pinned=tmp_path/'reader-snapshot-pinned'
    body='JOB_ID='+str(claimed.identity.job_id)+'\nMUTATION='+repr(mutation)+'\nWEAKEN='+repr(weaken)+'\n'
    body+='MARKER=Path('+repr(str(marker))+')\nPINNED=Path('+repr(str(pinned))+')\n'
    body+='''
from datetime import datetime
from sqlalchemy import event,update
from sqlalchemy.orm import Session
from app.database import engine
from app.models.entities import QueuedJob,UploadedFile,WorkerInstance
from app.services import upload_store
from app.services.execution_binding import SupervisorStore
if engine.dialect.name=='postgresql':
    @event.listens_for(engine,'begin')
    def repeatable_read(connection):connection.exec_driver_sql('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
_capture=SupervisorStore.capture_source
def pinned_capture(self,db,*args):
    if engine.dialect.name=='sqlite':
        connection=db.connection()
        if not getattr(connection.connection.driver_connection,'in_transaction',False):connection.exec_driver_sql('BEGIN')
    PINNED.touch()
    try:return _capture(self,db,*args)
    finally:db.rollback()  # release only this test's explicit read snapshot
SupervisorStore.capture_source=pinned_capture
_stream=upload_store.stream
def mutate_inside_stream(path,**kwargs):
    iterator=iter(_stream(path,**kwargs))
    yield next(iterator)
    with Session(engine) as writer:
        job=writer.get(QueuedJob,JOB_ID)
        upload=writer.get(UploadedFile,job.file_id)
        if MUTATION=='withdrawn':upload.withdrawn_at=datetime.utcnow()
        elif MUTATION=='associated':upload.is_associated=False
        elif MUTATION=='file_hash':upload.file_hash='0'*64
        elif MUTATION=='file_path':upload.file_path=upload.file_path+'.different.txt'
        elif MUTATION=='generation':writer.execute(update(WorkerInstance).where(WorkerInstance.id==job.worker_instance_id).values(state='STOPPED'))
        else:raise AssertionError('UNKNOWN_SYNTHETIC_STREAM_MUTATION')
        writer.commit()
    MARKER.touch()
    if WEAKEN:SupervisorStore.validate_snapshot=lambda *args:None
    yield from iterator
upload_store.stream=mutate_inside_stream
'''
    child_overlay(monkeypatch,tmp_path,body)
    result=run_supervised_text(store,claimed,generation,NativeTaskLimits(3*1024**3,8,45),environment=environment)
    assert pinned.exists() and marker.exists(),'Both the pinned reader and the independent committed mutation must occur'
    assert result['root_exit_code']==(0 if weaken else 88)
    with Session(engine) as db:
        if weaken:
            assert result['job_status']=='SUCCEEDED'
            assert db.query(MedicalMeasurement).filter_by(name='creatinine').one().value==1.2
        else:
            assert result['job_status']=='FAILED'
            assert db.query(InferenceRun).count()==db.query(MedicalMeasurement).count()==0
        held(db)
