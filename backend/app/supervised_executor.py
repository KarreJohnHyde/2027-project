"""Contained child entry point. Authority arrives over inherited private stdin.

No command-line token, user-selected code, startup migration, schema creation,
queue claim, model training, GPU or external-runtime execution is performed.
"""
from __future__ import annotations
import json,os,sys,uuid


SOURCE_REFUSAL_CODES=frozenset({
    "EXECUTOR_SOURCE_PREPARATION_NOT_READ_ONLY",
    "EXECUTOR_SOURCE_BINDING_CHANGED","EXECUTOR_INPUT_OR_GENERATION_BINDING_CHANGED",
    "EXECUTION_BOUNDARY_NOT_IMPLEMENTED_FOR_INPUT","EXECUTOR_SOURCE_BYTES_CHANGED",
    "EXECUTOR_TEXT_SOURCE_LIMIT_EXCEEDED","EXECUTOR_SOURCE_READ_FAILED",
    "EXECUTOR_SOURCE_DECRYPTION_FAILED","EXECUTOR_SOURCE_MEMORY_EXHAUSTED",
    "EXECUTION_BINDING_JOB_REVOKED","EXECUTOR_INPUT_BINDING_CHANGED",
    "EXECUTOR_RESERVATION_OR_GENERATION_REVOKED","EXECUTOR_REQUESTER_NOT_AUTHORIZED",
})


def _record_source_refusal(engine,authority,error):
    """Best-effort fenced metadata, with an exact fixed-code allowlist only."""
    from sqlalchemy.orm import Session
    from app.services import job_queue
    from app.services.execution_binding import ExecutionBindingError
    code=error.args[0] if isinstance(error,ExecutionBindingError) and len(error.args)==1 and type(error.args[0]) is str else None
    if code not in SOURCE_REFUSAL_CODES:code="EXECUTOR_SOURCE_VERIFICATION_FAILED"
    try:
        with Session(engine) as db:
            job=job_queue._own_result(db,authority)
            if job.status=="RUNNING":
                job_queue._finish(db,job,authority.lease_owner,attempt_number=authority.attempt_number,
                    execution_token=authority.execution_token,reference=authority.reference,status="FAILED",last_error=code)
    except Exception:
        # A database outage/revoked attempt must not leak the original error or
        # authorize a retry. The parent still records the fixed child exit.
        pass


def main():
    phase="HANDOFF"
    try:
        line=sys.stdin.buffer.readline(4097)
        if len(line)>4096 or not line.endswith(b"\n"):raise ValueError("INVALID_EXECUTOR_HANDOFF")
        value=json.loads(line)
        sys.stdin.close()
        if set(value)!={"binding_id","child_token"} or str(uuid.UUID(value["binding_id"]))!=value["binding_id"]:
            raise ValueError("INVALID_EXECUTOR_HANDOFF")
        token=value["child_token"]
        if not isinstance(token,str) or len(token)!=64 or any(c not in "0123456789abcdef" for c in token):raise ValueError("INVALID_EXECUTOR_HANDOFF")
        phase="ENVIRONMENT"
        if (os.environ.get("CUDA_VISIBLE_DEVICES")!="-1" or any(os.environ.get(name,"").strip().lower()!="off"
                for name in ("MEDTWIN_SCISPACY","MEDTWIN_CLINICAL_NLP","MEDTWIN_RADGRAPH"))):
            raise ValueError("EXECUTOR_EXTERNAL_BOUNDARY_NOT_AVAILABLE")
        from app.services.native_runtime import configure_native_threads
        configure_native_threads()
        from app.services import object_store
        if object_store.configured():raise ValueError("EXECUTOR_REMOTE_STORAGE_BOUNDARY_NOT_AVAILABLE")
        from sqlalchemy.orm import Session
        from app.services.execution_binding import SupervisorStore
        from app.services import job_queue
        from app.database import engine
        store=SupervisorStore(engine.url)
        try:
            phase="BOOTSTRAP"
            authority,input_sha=store.load_child(value["binding_id"],token)
            # Only after exact root/capability/input checks may handlers import.
            phase="HANDLER_IMPORT"
            from app.services import job_handlers  # noqa:F401
            def verify_inputs(db,snapshot):
                nonlocal phase
                phase="SNAPSHOT_CAPTURE"
                store.validate_snapshot(db,snapshot,value["binding_id"],input_sha)
                phase="HANDLER"
            def verify_source(db,snapshot,record):
                nonlocal phase
                phase="SOURCE_USE"
                result=store.capture_source(db,snapshot,record,value["binding_id"],input_sha)
                phase="HANDLER"
                return result
            # Handler writes retain the application's normal DB wait policy;
            # only supervisor/boot metadata uses the short bounded engine.
            with Session(engine) as db:
                job=job_queue._own_result(db,authority)
                phase="SNAPSHOT_CAPTURE"
                job_queue.run_claimed(db,job,authority.lease_owner,execution_claim=authority,
                    input_validator=verify_inputs,source_validator=verify_source)
        finally:store.close()
        return 0
    except Exception as error:
        if phase=="SOURCE_USE":_record_source_refusal(engine,authority,error)
        # Libraries may include inputs or credentials in exception strings.
        # Parent records a fixed failed-child outcome without replaying compute.
        print("SUPERVISED_EXECUTOR_REFUSED_OR_FAILED:"+phase,file=sys.stderr)
        return {"HANDOFF":81,"ENVIRONMENT":82,"BOOTSTRAP":83,"HANDLER_IMPORT":84,
                "SNAPSHOT_CAPTURE":87,"SOURCE_USE":88,"HANDLER":89}.get(phase,89)


if __name__=="__main__":raise SystemExit(main())
