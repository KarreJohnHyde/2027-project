"""Real commit/refresh handoff races, using disposable database rows only."""
import pytest
from sqlalchemy import delete,event
from sqlalchemy.orm import Session

from app.database import Base,build_engine
from app.models.entities import QueuedJob
from app.services import job_queue
from tests.test_postgres_queue_concurrency import pg_queue


@pytest.fixture(params=["sqlite","sqlcipher","postgresql"])
def handoff_store(request,tmp_path,monkeypatch):
    monkeypatch.setattr(job_queue,"CPU_SLOTS",1)
    monkeypatch.setattr(job_queue,"GPU_SLOTS",1)
    # These tests exercise the claim handoff, not dispatch-time memory admission (covered by test_memory_admission.py).
    # Left live, a busy host (<1 GiB free, or >1 s between the memory snapshot and the claim) makes _claim return None
    # and the handoff assertions fail for an unrelated reason; observed 2026-11-19 under the P0 CPU-load matrix.
    monkeypatch.setattr(job_queue.memory_admission,"check",lambda:{"allowed":True,"enabled":False,"reason_code":"TEST_FIXED"})
    if request.param=="postgresql":
        yield request.getfixturevalue("pg_queue")
        return
    mode="sqlcipher" if request.param=="sqlcipher" else "off"
    engine=build_engine(f"sqlite:///{(tmp_path/'synthetic-handoff.db').as_posix()}",mode,
                        "x'"+"47"*32+"'" if mode=="sqlcipher" else None)
    Base.metadata.create_all(engine)
    try:yield engine
    finally:engine.dispose()


def queued(db,identifier=None):
    row=QueuedJob(kind="SYNTHETIC_HANDOFF",resource="CPU",payload={})
    if identifier is not None:row.id=identifier
    db.add(row);db.flush()
    reference=job_queue.job_reference(row)
    db.commit()
    return job_queue.refresh_job(db,reference)


def replace_and_claim(engine,identifier):
    with Session(engine) as successor:
        successor.execute(delete(QueuedJob).where(QueuedJob.id==identifier));successor.commit()
        row=queued(successor,identifier)
        claimed=job_queue._claim(successor,"reused-alias",job_id=row.id)
        assert claimed is not None
        return {"id":row.id,"token":row.execution_token,"attempt":row.attempts}


@pytest.mark.parametrize("replace",[False,True])
def test_claim_does_not_return_deleted_or_replaced_execution_after_its_commit(handoff_store,replace):
    engine=handoff_store
    state={"armed":False,"fired":False}
    with Session(engine) as original:
        row=queued(original);identifier=row.id
        reference=job_queue.job_reference(row)
        def arm(connection,cursor,statement,parameters,context,executemany):
            if not state["fired"] and statement.startswith("UPDATE queued_jobs SET") and "started_at=" in statement:
                state["armed"]=True
        def intervene(session):
            if not state["armed"] or state["fired"]:return
            state["fired"]=True
            if replace:state["replacement"]=replace_and_claim(engine,identifier)
            else:
                with Session(engine) as other:
                    other.execute(delete(QueuedJob).where(QueuedJob.id==identifier));other.commit()
        event.listen(engine,"after_cursor_execute",arm)
        event.listen(original,"after_commit",intervene)
        try:
            with pytest.raises(job_queue.JobLeaseLost):
                job_queue.claim_execution(original,"reused-alias",job_id=identifier,expected_job=reference)
        finally:
            event.remove(original,"after_commit",intervene)
            event.remove(engine,"after_cursor_execute",arm)
        assert state["fired"],"Post-commit refresh must not adopt a successor"
        with Session(engine) as check:
            current=check.get(QueuedJob,identifier)
            if replace:
                assert current.status=="RUNNING" and current.execution_token==state["replacement"]["token"]
                assert current.attempts==1 and current.result_ref is None
            else:assert current is None


@pytest.mark.parametrize("handoff",["commit_expiry","explicit_refresh"])
def test_run_claimed_cannot_adopt_refreshed_successor_before_context_capture(handoff_store,monkeypatch,handoff):
    engine=handoff_store
    calls=[]
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_HANDOFF",lambda *_:calls.append(True) or {"stale":True})
    with Session(engine) as old:
        row=queued(old)
        claimed=job_queue._claim(old,"reused-alias",job_id=row.id)
        authority=job_queue.claim_identity(claimed)
        identifier,token=claimed.id,claimed.execution_token
        replacement=replace_and_claim(engine,identifier)
        assert replacement["token"]!=token
        if handoff=="commit_expiry":old.commit()
        else:old.refresh(claimed)
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(old,claimed,"reused-alias",execution_claim=authority)
        assert not calls,"Ownership must come from the claim, never a refreshed ORM row"
        with Session(engine) as check:
            current=check.get(QueuedJob,identifier)
            assert current.status=="RUNNING" and current.execution_token==replacement["token"]
            assert current.progress==0 and current.result_ref is None and current.diagnostics is None


@pytest.mark.parametrize("handoff",["commit_expiry","explicit_refresh","explicit_identity"])
def test_valid_claim_handoff_stays_usable_without_adopting_orm_authority(handoff_store,monkeypatch,handoff):
    from dataclasses import FrozenInstanceError
    engine=handoff_store
    calls=[]
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_HANDOFF",lambda *_:calls.append(True) or {"synthetic":True})
    with Session(engine) as db:
        row=queued(db)
        claimed=job_queue._claim(db,"reused-alias",job_id=row.id)
        authority=job_queue.claim_identity(claimed)
        assert authority.execution_token not in repr(authority)
        with pytest.raises(FrozenInstanceError):authority.execution_token="replacement"
        options={"execution_claim":authority}
        if handoff=="commit_expiry":db.commit()
        elif handoff=="explicit_refresh":db.refresh(claimed)
        else:
            db.expunge_all()
            claimed=db.get(QueuedJob,authority.job_id)
            options["execution_claim"]=authority
        finished=job_queue.run_claimed(db,claimed,"reused-alias",**options)
        assert calls==[True] and finished.status=="SUCCEEDED" and finished.result_ref=={"synthetic":True}


def test_unverified_reloaded_row_cannot_become_execution_authority(handoff_store,monkeypatch):
    engine=handoff_store
    calls=[]
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_HANDOFF",lambda *_:calls.append(True) or {})
    with Session(engine) as db:
        row=queued(db)
        claimed=job_queue._claim(db,"reused-alias",job_id=row.id)
        identifier=claimed.id
        db.expunge_all()
        reloaded=db.get(QueuedJob,identifier)
        with pytest.raises(job_queue.JobLeaseLost,match="CLAIM_HANDOFF_REQUIRED"):job_queue.claim_identity(reloaded)
        with pytest.raises(job_queue.JobLeaseLost,match="CLAIM_HANDOFF_MISMATCH"):
            job_queue.run_claimed(db,reloaded,"reused-alias",execution_claim=None)
        assert not calls and reloaded.status=="RUNNING" and reloaded.result_ref is None


@pytest.mark.parametrize("outcome",["success","failure","retry","progress"])
def test_deleted_job_has_typed_ownership_loss_and_keeps_independent_hold(handoff_store,monkeypatch,outcome):
    from sqlalchemy import select
    from app.models.entities import WorkerCapacityReservation
    from app.services import worker_capacity,worker_registry
    engine=handoff_store
    identity=worker_registry.register(engine,["SYNTHETIC_HANDOFF"],execution_policy="SUPERVISED")
    calls=[]
    def handler(db,job,context):
        calls.append(True)
        with Session(engine) as other:
            other.execute(delete(QueuedJob).where(QueuedJob.id==context.job_id));other.commit()
        if outcome=="failure":raise ValueError("SYNTHETIC_DELETED_FAILURE")
        if outcome=="retry":raise job_queue.RetryableJobError("SYNTHETIC_DELETED_RETRY")
        if outcome=="progress":context.progress(90)
        return {"synthetic":True}
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_HANDOFF",handler)
    with Session(engine) as db,worker_registry.claiming_as(identity):
        row=queued(db)
        claimed=job_queue._claim(db,identity.instance_id,job_id=row.id)
        owner=claimed.lease_owner
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db,claimed,owner,execution_claim=job_queue.claim_identity(claimed))
        assert calls==[True]
        assert db.query(QueuedJob).count()==0
        assert db.query(WorkerCapacityReservation).one().job_id is None
        assert db.execute(select(worker_capacity.occupancy("CPU"))).scalar_one()==1


def test_http_revocation_is_consumed_without_returning_replacement_or_exception_text(client,test_users,monkeypatch,caplog):
    from tests.conftest import get_auth_headers
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION","inline")
    headers=get_auth_headers(test_users["clinician_a"])
    case=client.post("/api/v1/cases",json={"pseudonymous_id":"SYNTHETIC-HANDOFF-HTTP"},headers=headers).json()
    upload=client.post(f"/api/v1/cases/{case['id']}/uploads",headers=headers,
        files={"file":("synthetic.txt",b"Synthetic handoff control. Creatinine 1.0 mg/dL.","text/plain")},
        data={"deidentified":"true"}).json()
    def revoked(*args,**kwargs):raise job_queue.JobLeaseLost("PRIVATE_REPLACEMENT_SENTINEL")
    monkeypatch.setattr(job_queue,"run_claimed",revoked)
    response=client.post(f"/api/v1/uploads/{upload['id']}/analysis-jobs",headers=headers)
    assert response.status_code==409 and response.json()["error_code"]=="JOB_EXECUTION_REVOKED"
    assert "SENTINEL" not in response.text and "SENTINEL" not in caplog.text


def test_same_session_identity_map_reuse_cannot_change_an_earlier_handoff(handoff_store,monkeypatch):
    engine=handoff_store
    calls=[]
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_HANDOFF",lambda *_:calls.append(True) or {})
    with Session(engine) as db:
        row=queued(db)
        original=job_queue.claim_execution(db,"reused-alias",job_id=row.id,expected_job=job_queue.job_reference(row))
        identifier=original.identity.job_id
        with Session(engine) as other:
            other.execute(delete(QueuedJob).where(QueuedJob.id==identifier));other.commit()
            queued(other,identifier)
        current=db.get(QueuedJob,identifier,populate_existing=True)
        successor=job_queue.claim_execution(db,"reused-alias",job_id=identifier,expected_job=job_queue.job_reference(current))
        assert successor.identity.execution_token!=original.identity.execution_token
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db,original.job,"reused-alias",execution_claim=original.identity)
        assert not calls and successor.job.status=="RUNNING"
        assert job_queue.run_claimed(db,successor.job,"reused-alias",execution_claim=successor.identity).status=="SUCCEEDED"
        assert calls==[True]


def test_canonical_handler_entries_require_explicit_immutable_handoffs():
    import ast
    from pathlib import Path
    import inspect
    root=Path(__file__).resolve().parents[1]/"app"
    for path in root.rglob("*.py"):
        for call in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if not isinstance(call,ast.Call):continue
            name=call.func.attr if isinstance(call.func,ast.Attribute) else call.func.id if isinstance(call.func,ast.Name) else ""
            if name in {"run_claimed","JobContext"}:
                assert any(item.arg=="execution_claim" for item in call.keywords),(path.name,call.lineno)
            if isinstance(call.func,ast.Attribute) and isinstance(call.func.value,ast.Name) and call.func.value.id=="job_queue":
                assert call.func.attr not in {"claim","_claim"},(path.name,call.lineno,"Use the paired canonical claim for execution")
                if call.func.attr=="claim_execution" and any(item.arg=="job_id" for item in call.keywords):
                    assert any(item.arg=="expected_job" for item in call.keywords),(path.name,call.lineno,"Pin the authorized logical job")
    assert inspect.signature(job_queue.run_claimed).parameters["execution_claim"].default is inspect.Parameter.empty
    assert inspect.signature(job_queue.JobContext).parameters["execution_claim"].default is inspect.Parameter.empty
