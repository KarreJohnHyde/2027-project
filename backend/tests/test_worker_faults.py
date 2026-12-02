"""Worker selection and bounded infrastructure-fault behavior, synthetic only."""
import os
from pathlib import Path
import subprocess
import sys
import threading

import pytest


@pytest.mark.parametrize("selection", ["", " ", ",", "UPLOAD_ANALYSIS,"])
def test_empty_worker_selection_fails_before_any_queue_execution(selection):
    result = subprocess.run([sys.executable,"-m","app.worker","--once","--kinds",selection],
                            cwd=Path(__file__).resolve().parents[1],env={**os.environ,"CUDA_VISIBLE_DEVICES":"-1"},
                            capture_output=True,text=True,timeout=30)
    assert result.returncode == 2
    assert "requires nonempty comma-separated registered job names" in result.stderr
    assert "started" not in result.stderr


@pytest.mark.parametrize("once,expected_sleeps", [(True,[]),(False,[2,4,8,16])])
def test_database_failure_has_bounded_backoff_and_nonzero_exit(monkeypatch, once, expected_sleeps):
    from sqlalchemy.exc import OperationalError
    from app import database, migrations, worker
    from app.services import job_queue, upload_store
    monkeypatch.setattr(worker.signal,"signal",lambda *args: None)
    monkeypatch.setattr(database.Base.metadata,"create_all",lambda **kwargs: None)
    monkeypatch.setattr(migrations,"run_migrations",lambda engine: [])
    monkeypatch.setattr(upload_store,"startup_cleanup",lambda: 0)
    sleeps = []; monkeypatch.setattr(worker.time,"sleep",sleeps.append)
    calls=[]
    def fail(*args,**kwargs):
        calls.append(1)
        raise OperationalError("synthetic",{},RuntimeError("synthetic database unavailable"))
    monkeypatch.setattr(job_queue,"process_next",fail)
    assert worker.main(["--once"] if once else []) == 2
    assert sleeps == expected_sleeps and len(calls) == len(sleeps)+1


def test_optional_timing_failure_does_not_crash_worker_or_log_parameters(tmp_path, monkeypatch, caplog):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session, sessionmaker
    from app import database, migrations, worker
    from app.models.entities import QueuedJob
    from app.services import job_queue, upload_store
    engine=database.build_engine(f"sqlite:///{(tmp_path/'synthetic-timing.db').as_posix()}")
    database.Base.metadata.create_all(engine)
    monkeypatch.setattr(database,"engine",engine)
    monkeypatch.setattr(database,"SessionLocal",sessionmaker(bind=engine,expire_on_commit=False))
    monkeypatch.setattr(worker.signal,"signal",lambda *args:None)
    monkeypatch.setattr(migrations,"run_migrations",lambda engine:[])
    monkeypatch.setattr(upload_store,"startup_cleanup",lambda:0)
    calls=[]
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_TIMING_FAULT",lambda db,job,context:calls.append(job.id) or {})
    with Session(engine) as db: job_queue.enqueue(db,"SYNTHETIC_TIMING_FAULT",payload={},requested_by=None)
    injected=False
    def fail_timing(connection,cursor,statement,parameters,context,executemany):
        nonlocal injected
        if not injected and statement.startswith("UPDATE queued_jobs SET diagnostics="):
            injected=True
            raise OperationalError("PRIVATE_SQL_SENTINEL",{"payload":"PRIVATE_PARAM_SENTINEL"},RuntimeError("synthetic"))
    event.listen(engine,"before_cursor_execute",fail_timing)
    try:
        assert worker.main(["--once","--kinds","SYNTHETIC_TIMING_FAULT"]) == 0
        assert injected and len(calls)==1
        with Session(engine) as db: assert db.query(QueuedJob).one().status == "SUCCEEDED"
        assert "SENTINEL" not in caplog.text
    finally:
        event.remove(engine,"before_cursor_execute",fail_timing)
        engine.dispose()


def test_heartbeat_database_fault_never_logs_sql_parameters(tmp_path, caplog):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session
    from app import database
    from app.models.entities import QueuedJob
    from app.services import job_queue
    engine=database.build_engine(f"sqlite:///{(tmp_path/'synthetic-heartbeat.db').as_posix()}")
    database.Base.metadata.create_all(engine)
    with Session(engine) as db:
        row=QueuedJob(kind="SYNTHETIC_HEARTBEAT",payload={}); db.add(row); db.commit()
        claimed=job_queue._claim(db,"synthetic-worker",job_id=row.id)
        identifier,attempt,token=claimed.id,claimed.attempts,claimed.execution_token
    observed=threading.Event()
    def fail_renewal(*args,**kwargs):
        observed.set()
        raise OperationalError("PRIVATE_SQL_SENTINEL",{"payload":"PRIVATE_PARAM_SENTINEL"},RuntimeError("synthetic"))
    event.listen(engine,"before_cursor_execute",fail_renewal)
    keeper=job_queue._LeaseKeeper(engine,identifier,"synthetic-worker",1,attempt,token)
    try:
        keeper.start()
        assert observed.wait(3)
        keeper.stop()
        assert "OperationalError" in caplog.text
        assert "SENTINEL" not in caplog.text
    finally:
        if keeper.is_alive(): keeper.stop()
        event.remove(engine,"before_cursor_execute",fail_renewal)
        engine.dispose()


@pytest.mark.parametrize("mode",["--once","--drain"])
def test_worker_consumes_revocation_without_replaying_or_adopting_another_result(tmp_path,monkeypatch,caplog,mode):
    from sqlalchemy import delete
    from sqlalchemy.orm import Session,sessionmaker
    from app import database,migrations,worker
    from app.models.entities import QueuedJob,WorkerInstance
    from app.services import job_queue,upload_store
    engine=database.build_engine(f"sqlite:///{(tmp_path/'synthetic-revocation.db').as_posix()}")
    database.Base.metadata.create_all(engine)
    monkeypatch.setattr(database,"engine",engine)
    monkeypatch.setattr(database,"SessionLocal",sessionmaker(bind=engine))
    monkeypatch.setattr(worker.signal,"signal",lambda *_:None)
    monkeypatch.setattr(migrations,"run_migrations",lambda _:[])
    monkeypatch.setattr(upload_store,"startup_cleanup",lambda:0)
    calls=[]
    def handler(db,job,context):
        erase=job.payload["erase"]
        calls.append(erase)
        if erase:
            with Session(engine) as other:
                other.execute(delete(QueuedJob).where(QueuedJob.id==context.job_id));other.commit()
        return {"synthetic":True}
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_REVOKED",handler)
    with Session(engine) as db:
        for erase in (True,False):job_queue.enqueue(db,"SYNTHETIC_REVOKED",payload={"erase":erase},requested_by=None)
    try:
        assert worker.main([mode,"--kinds","SYNTHETIC_REVOKED"])==0
        assert calls==([True] if mode=="--once" else [True,False])
        with Session(engine) as db:
            survivor=db.query(QueuedJob).one()
            assert survivor.status==("QUEUED" if mode=="--once" else "SUCCEEDED")
            assert db.query(WorkerInstance).one().state=="STOPPED"
    finally:engine.dispose()


def test_optional_timing_read_failure_preserves_success_without_reexecuting(tmp_path,monkeypatch,caplog):
    from sqlalchemy import event
    from sqlalchemy.exc import OperationalError
    from sqlalchemy.orm import Session
    from app import database
    from app.services import job_queue
    from app.models.entities import QueuedJob
    engine=database.build_engine(f"sqlite:///{(tmp_path/'synthetic-timing-read.db').as_posix()}")
    database.Base.metadata.create_all(engine)
    calls=[];reads=[]
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_TIMING_READ",lambda *_:calls.append(True) or {"synthetic":True})
    def interrupt(connection,cursor,statement,parameters,context,executemany):
        if calls and statement.startswith("SELECT") and "queued_jobs.execution_token =" in statement and "queued_jobs.attempts =" in statement:
            reads.append(True)
            if len(reads)==2:
                raise OperationalError("PRIVATE_TIMING_SQL_SENTINEL",{"value":"PRIVATE_TIMING_VALUE_SENTINEL"},RuntimeError("synthetic"))
    event.listen(engine,"before_cursor_execute",interrupt)
    try:
        with Session(engine) as db:
            job_queue.enqueue(db,"SYNTHETIC_TIMING_READ",payload={},requested_by=None)
            result=job_queue.process_next(db,"synthetic-owner",["SYNTHETIC_TIMING_READ"])
            assert calls==[True] and len(reads)>=3 and result.status=="SUCCEEDED" and result.result_ref=={"synthetic":True}
            assert db.query(QueuedJob).count()==1 and "SENTINEL" not in caplog.text
    finally:
        event.remove(engine,"before_cursor_execute",interrupt);engine.dispose()
