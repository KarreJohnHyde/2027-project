"""Stable job identity across claims, deferrals, cancellation and handler commits."""
from dataclasses import FrozenInstanceError

import pytest
from sqlalchemy import delete,event,inspect,text
from sqlalchemy.orm import Session

from app.models.entities import QueuedJob
from app.services import job_queue
from tests.test_claim_handoff import handoff_store,queued
from tests.test_postgres_queue_concurrency import pg_queue
from tests.test_queue_concurrency import queue_engine


def replacement(engine,identifier,*,status="QUEUED"):
    with Session(engine) as db:
        db.execute(delete(QueuedJob).where(QueuedJob.id==identifier));db.commit()
        row=QueuedJob(id=identifier,kind="SYNTHETIC_HANDOFF",resource="CPU",status=status,payload={"marker":"replacement"})
        db.add(row);db.flush()
        reference=job_queue.job_reference(row)
        db.commit()
        return reference


def test_selected_claim_requires_the_authorized_job_identity(handoff_store):
    engine=handoff_store
    with Session(engine) as db:
        row=queued(db);reference=job_queue.job_reference(row)
        new_reference=replacement(engine,reference.job_id)
        assert new_reference.nonce!=reference.nonce
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.claim_execution(db,"synthetic-owner",job_id=reference.job_id,expected_job=reference)
        current=db.get(QueuedJob,reference.job_id,populate_existing=True)
        assert current.status=="QUEUED" and current.attempts==0 and current.job_identity==new_reference.nonce
        with pytest.raises(job_queue.JobLeaseLost,match="JOB_REFERENCE_REQUIRED"):
            job_queue.claim_execution(db,"synthetic-owner",job_id=reference.job_id)
        assert not hasattr(job_queue,"claim"),"Execution must use the public identity-paired API"


def test_denied_admission_and_direct_refresh_never_adopt_a_reused_id(handoff_store,monkeypatch):
    engine=handoff_store
    with Session(engine) as db:
        row=queued(db);reference=job_queue.job_reference(row)
        fired=[]
        def denied():
            if not fired:fired.append(replacement(engine,reference.job_id,status="SUCCEEDED"))
            return {"allowed":False,"enabled":True}
        monkeypatch.setattr(job_queue.memory_admission,"check",denied)
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.claim_execution(db,"synthetic-owner",job_id=reference.job_id,expected_job=reference)
        with pytest.raises(job_queue.JobLeaseLost):job_queue.refresh_job(db,reference)
        current=db.get(QueuedJob,reference.job_id,populate_existing=True)
        assert current.job_identity==fired[0].nonce and current.status=="SUCCEEDED" and not current.cancel_requested


def test_cancel_fences_the_authorized_logical_job_not_just_its_numeric_id(handoff_store):
    engine=handoff_store
    with Session(engine) as db:
        row=queued(db);reference=job_queue.job_reference(row)
        new_reference=replacement(engine,reference.job_id)
        with pytest.raises(job_queue.JobLeaseLost):job_queue.cancel(db,row,reference=reference)
        current=db.get(QueuedJob,reference.job_id,populate_existing=True)
        assert current.job_identity==new_reference.nonce and current.status=="QUEUED" and not current.cancel_requested


def test_enqueue_post_commit_lookup_cannot_return_another_logical_job(handoff_store,monkeypatch):
    engine=handoff_store
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_HANDOFF",lambda *_:{})
    state={"armed":False,"fired":False}
    with Session(engine) as db:
        def arm(connection,cursor,statement,parameters,context,executemany):
            if not state["fired"] and statement.startswith("INSERT INTO queued_jobs"):state["armed"]=True
        def after_commit(session):
            if not state["armed"] or state["fired"]:return
            state["fired"]=True
            own=next(row for row in session.identity_map.values() if isinstance(row,QueuedJob))
            state["new"]=replacement(engine,inspect(own).identity[0])
        event.listen(engine,"after_cursor_execute",arm)
        event.listen(db,"after_commit",after_commit)
        try:
            with pytest.raises(job_queue.JobLeaseLost):job_queue.enqueue(db,"SYNTHETIC_HANDOFF",payload={},requested_by=None)
        finally:
            event.remove(db,"after_commit",after_commit);event.remove(engine,"after_cursor_execute",arm)
        assert state["fired"] and db.query(QueuedJob).one().job_identity==state["new"].nonce


def test_handler_inputs_cannot_refresh_to_a_successor_or_mutate_the_snapshot(handoff_store,monkeypatch):
    engine=handoff_store
    seen=[]
    def handler(db,job,context):
        assert isinstance(job,job_queue.HandlerJobSnapshot)
        replacement(engine,job.id)
        db.commit()
        seen.append(job.payload["marker"])
        value=job.payload;value["nested"]["value"]=99
        assert job.payload["nested"]["value"]==1
        with pytest.raises(FrozenInstanceError):job.file_id=42
        return {"synthetic":True}
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_HANDOFF",handler)
    with Session(engine) as db:
        row=QueuedJob(kind="SYNTHETIC_HANDOFF",resource="CPU",payload={"marker":"original","nested":{"value":1}})
        db.add(row);db.flush()
        reference=job_queue.job_reference(row)
        db.commit()
        claimed=job_queue.claim_execution(db,"synthetic-owner",job_id=reference.job_id,expected_job=reference)
        with pytest.raises(job_queue.JobLeaseLost):
            job_queue.run_claimed(db,claimed.job,"synthetic-owner",execution_claim=claimed.identity)
        assert seen==["original"]
        current=db.get(QueuedJob,reference.job_id,populate_existing=True)
        assert current.payload=={"marker":"replacement"} and current.status=="QUEUED" and current.result_ref is None


def test_identity_migration_preserves_all_original_columns_and_is_idempotent(handoff_store):
    from app.migrations import MIGRATIONS,run_migrations
    engine=handoff_store
    with Session(engine) as db:
        queued(db);queued(db)
    columns=[item["name"] for item in inspect(engine).get_columns("queued_jobs") if item["name"]!="job_identity"]
    statement=text("SELECT "+",".join('"'+name+'"' for name in columns)+" FROM queued_jobs ORDER BY id")
    with engine.begin() as connection:
        before=connection.execute(statement).all()
        connection.execute(text("DROP INDEX uq_queued_jobs_identity"))
        connection.execute(text("ALTER TABLE queued_jobs DROP COLUMN job_identity"))
        connection.execute(text("CREATE TABLE schema_migrations (version VARCHAR(64) PRIMARY KEY,applied_at VARCHAR(40) NOT NULL)"))
        for version,_ in MIGRATIONS:
            if version!="2026_11_18_004_job_identity":
                connection.execute(text("INSERT INTO schema_migrations VALUES (:version,'synthetic')"),{"version":version})
    assert run_migrations(engine)==["2026_11_18_004_job_identity"] and run_migrations(engine)==[]
    with engine.connect() as connection:
        assert connection.execute(statement).all()==before
        identities=connection.execute(text("SELECT job_identity FROM queued_jobs")).scalars().all()
        assert len(set(identities))==2 and all(len(value)==36 for value in identities)


@pytest.mark.parametrize("weaken_fence",[False,True])
def test_real_inline_deferral_blocks_foreign_result_with_read_fence_sensitivity(client,test_users,db_session,monkeypatch,weaken_fence):
    from tests.conftest import get_auth_headers
    from tests.test_job_queue import _report_upload
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION","inline")
    owner=get_auth_headers(test_users["clinician_a"])
    other=get_auth_headers(test_users["clinician_b"])
    case_a,file_a=_report_upload(client,owner,"SYNTHETIC-REFERENCE-A")
    case_b,file_b=_report_upload(client,other,"SYNTHETIC-REFERENCE-B")
    prior=client.post(f"/api/v1/uploads/{file_b}/analysis-jobs",headers=other)
    assert prior.status_code==201,prior.text
    private_run=prior.json()["id"]
    fired=[]
    def denied():
        if not fired:
            fired.append(True)
            identifier=db_session.query(QueuedJob.id).filter_by(case_id=case_a,status="QUEUED").scalar()
            connection=db_session.connection()
            connection.execute(delete(QueuedJob.__table__).where(QueuedJob.id==identifier))
            connection.execute(QueuedJob.__table__.insert().values(id=identifier,kind="UPLOAD_ANALYSIS",resource="CPU",
                status="SUCCEEDED",case_id=case_b,file_id=file_b,requested_by_id=test_users["clinician_b"].id,
                payload={"file_id":file_b},result_ref={"inference_run_id":private_run}))
            db_session.commit()
        return {"allowed":False,"enabled":True}
    monkeypatch.setattr(job_queue.memory_admission,"check",denied)
    if weaken_fence:
        monkeypatch.setattr(job_queue,"refresh_job",lambda db,reference:db.query(QueuedJob).filter_by(id=reference.job_id).populate_existing().one())
    response=client.post(f"/api/v1/uploads/{file_a}/analysis-jobs",headers=owner)
    assert fired
    if weaken_fence:
        assert response.status_code==201 and response.json()["id"]==private_run,"Counterfactual must actually expose the unfenced pattern"
    else:
        assert response.status_code==409 and response.json()["error_code"]=="JOB_EXECUTION_REVOKED"
        assert "inference_run_id" not in response.text


def test_batch_revocation_preserves_completed_results_and_audit(client,test_users,db_session,monkeypatch):
    from app.models.entities import AuditEvent
    from tests.conftest import get_auth_headers
    from tests.test_job_queue import _report_upload
    headers=get_auth_headers(test_users["clinician_a"])
    case_id,file_id=_report_upload(client,headers,"SYNTHETIC-REFERENCE-BATCH")
    extra=client.post(f"/api/v1/cases/{case_id}/uploads",headers=headers,
        files={"file":("second.txt",b"Synthetic only. Creatinine 1.2 mg/dL.","text/plain")},data={"deidentified":"true"})
    assert extra.status_code==201
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION","inline")
    original=job_queue.run_claimed
    seen=[]
    def revoke_second(*args,**kwargs):
        seen.append(True)
        if len(seen)==2:raise job_queue.JobLeaseLost("PRIVATE_BATCH_SENTINEL")
        return original(*args,**kwargs)
    monkeypatch.setattr(job_queue,"run_claimed",revoke_second)
    response=client.post(f"/api/v1/cases/{case_id}/workflow/process-reports",headers=headers,json={"max_reports":10})
    assert response.status_code==200,response.text
    statuses=[item["status"] for item in response.json()["results"]]
    assert statuses==["SUCCEEDED","REVOKED"] and len(seen)==2
    audit=db_session.query(AuditEvent).filter_by(action="CASE_WORKFLOW_REPORT_PROCESSING",resource_id=str(case_id)).one()
    assert [item["status"] for item in audit.details["uploads"]]==statuses
    assert "SENTINEL" not in response.text


@pytest.mark.parametrize("weaken_handoff",[False,True])
def test_deferred_guest_retains_original_references_with_adoption_sensitivity(handoff_store,monkeypatch,weaken_handoff):
    import asyncio
    from app.services import guest_demo
    engine=handoff_store
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION","inline")
    calls=[]
    monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_HANDOFF",lambda db,job,context:calls.append(job.job_identity) or {})
    # The unrelated demo uploads need not execute for this identity control.
    monkeypatch.setitem(job_queue.HANDLERS,"UPLOAD_ANALYSIS",lambda *_:{"synthetic_only":True})
    with Session(engine) as db:
        _,_,_,references=asyncio.run(guest_demo.create_guest_demo(db,defer_analysis=True))
        assert len(references)==3 and all(isinstance(item,job_queue.JobReference) for item in references)
        original=references[0]
    new=replacement(engine,original.job_id)
    if weaken_handoff:
        run=guest_demo._run
        # Reproduce the original bug: a deferred integer is resolved into a new
        # identity immediately before execution, discarding the pinned nonce.
        def adopt(db,reference):
            return run(db,job_queue.job_reference(db.get(QueuedJob,reference.job_id)))
        monkeypatch.setattr(guest_demo,"_run",adopt)
    guest_demo.run_demo_analyses(engine,references)
    with Session(engine) as db:
        row=db.get(QueuedJob,original.job_id)
        assert row.job_identity==new.nonce
        if weaken_handoff:
            assert calls==[new.nonce] and row.status=="SUCCEEDED" and row.attempts==1
        else:
            assert not calls and row.status=="QUEUED" and row.attempts==0


@pytest.mark.parametrize("missing",[None,""])
def test_unknown_legacy_identity_degrades_readiness_and_is_never_claimed(handoff_store,missing):
    from app.services import worker_registry
    engine=handoff_store
    with Session(engine) as db:queued(db)
    with engine.begin() as connection:
        connection.execute(text("DROP INDEX uq_queued_jobs_identity"))
        connection.execute(text("ALTER TABLE queued_jobs DROP COLUMN job_identity"))
        connection.execute(text("ALTER TABLE queued_jobs ADD COLUMN job_identity VARCHAR(36)"))
        if missing is not None:connection.execute(text("UPDATE queued_jobs SET job_identity=:nonce"),{"nonce":missing})
    with Session(engine) as db:
        assert job_queue.claim_execution(db,"synthetic-owner") is None
        for mode in ("inline","worker"):
            result=worker_registry.availability(db,mode=mode,cpu_slots=1,gpu_slots=1)
            assert not result["ready"] and result["status"]=="RECOVERY_REQUIRED"
            assert result["unverified_job_identity_present"]
        row=db.query(QueuedJob).one()
        assert row.status=="QUEUED" and row.attempts==0 and row.job_identity==missing


def test_poison_payload_fails_before_handler_without_content_disclosure(queue_engine,monkeypatch):
    with Session(queue_engine) as db_session:
        calls=[]
        monkeypatch.setitem(job_queue.HANDLERS,"SYNTHETIC_HANDOFF",lambda *_:calls.append(True) or {})
        row=QueuedJob(kind="SYNTHETIC_HANDOFF",resource="CPU",payload={"PRIVATE_POISON_SENTINEL":float("nan")})
        db_session.add(row);db_session.flush()
        reference=job_queue.job_reference(row)
        db_session.commit()
        claimed=job_queue.claim_execution(db_session,"synthetic-owner",job_id=reference.job_id,expected_job=reference)
        assert claimed is not None
        result=job_queue.run_claimed(db_session,claimed.job,"synthetic-owner",execution_claim=claimed.identity)
        assert result.status=="FAILED" and result.last_error=="JOB_INPUT_INVALID" and not calls


def test_batch_infrastructure_interruption_audits_prior_completed_upload(handoff_store,managed_upload_dir,monkeypatch):
    import hashlib
    from app.models.entities import AuditEvent,Case,UploadedFile,User,ModalityType
    from app.routers import workflow
    engine=handoff_store
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION","inline")
    monkeypatch.setitem(job_queue.HANDLERS,"UPLOAD_ANALYSIS",lambda *_:{"synthetic_only":True})
    with Session(engine) as db:
        user=User(username="synthetic-audit",email="synthetic-audit@test.invalid",hashed_password="unused",is_active=True)
        db.add(user);db.flush()
        case=Case(pseudonymous_id="SYNTHETIC-INTERRUPTED-BATCH",created_by_id=user.id)
        db.add(case);db.flush()
        case_id=case.id
        for index in range(2):
            path=managed_upload_dir/f"synthetic-{index}.txt"
            content=f"Synthetic audit control {index}".encode();path.write_bytes(content)
            db.add(UploadedFile(case_id=case_id,filename=path.name,stored_filename=path.name,file_path=str(path),
                file_hash=hashlib.sha256(content).hexdigest(),file_size_bytes=len(content),mime_type="text/plain",
                modality=ModalityType.REPORT,is_associated=True))
        db.commit()
        enqueue=job_queue.enqueue
        calls=[]
        def interrupt(*args,**kwargs):
            calls.append(True)
            if len(calls)==2:raise RuntimeError("SYNTHETIC_INFRASTRUCTURE_INTERRUPTION")
            return enqueue(*args,**kwargs)
        monkeypatch.setattr(job_queue,"enqueue",interrupt)
        with pytest.raises(RuntimeError,match="SYNTHETIC_INFRASTRUCTURE_INTERRUPTION"):
            workflow.process_reports(case_id,workflow.ProcessReportsRequest(),db,user)
        audit=db.query(AuditEvent).filter_by(action="CASE_WORKFLOW_REPORT_PROCESSING",resource_id=str(case_id)).one()
        assert len(calls)==2 and len(audit.details["uploads"])==1 and audit.details["uploads"][0]["status"]=="SUCCEEDED"
