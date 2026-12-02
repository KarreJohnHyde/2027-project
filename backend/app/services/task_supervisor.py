"""Prepared per-attempt native CPU supervisor; existing runners stay unchanged.

This is not an activation switch or an external-runtime clearance mechanism.
Explicit budgets are required. Durable holds remain even after native exit.
"""
from __future__ import annotations
from dataclasses import dataclass,asdict
import os,site,subprocess,time,sys
from pathlib import Path

import psutil
from sqlalchemy import select
from sqlalchemy.orm import Session
from sqlalchemy.exc import SQLAlchemyError

from app.models.entities import WorkerInstance
from app.services import job_queue,worker_registry
from app.services.execution_binding import SupervisorPermit,ExecutionBindingError
from app.services.windows_job import WindowsJob


@dataclass(frozen=True)
class NativeTaskLimits:
    memory_bytes:int
    max_processes:int
    runtime_seconds:float

    def __post_init__(self):
        if type(self.memory_bytes) is not int or not 32*1024**2<=self.memory_bytes<=1024**4:raise ValueError("TASK_MEMORY_BUDGET_REQUIRED")
        if type(self.max_processes) is not int or not 1<=self.max_processes<=1024:raise ValueError("TASK_PROCESS_BUDGET_REQUIRED")
        if type(self.runtime_seconds) not in (int,float) or not 1<=self.runtime_seconds<=900:raise ValueError("TASK_RUNTIME_BUDGET_REQUIRED")


def child_environment(store,environment):
    if not isinstance(environment,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in environment.items()):
        raise ValueError("TASK_EXPLICIT_ENVIRONMENT_REQUIRED")
    values={key.upper():value for key,value in environment.items()}
    if (values.get("CUDA_VISIBLE_DEVICES")!="-1" or any(values.get(name,"").strip().lower()!="off"
            for name in ("MEDTWIN_SCISPACY","MEDTWIN_CLINICAL_NLP","MEDTWIN_RADGRAPH"))):
        raise ExecutionBindingError("TASK_EXTERNAL_BOUNDARY_NOT_IMPLEMENTED")
    if values.get("MEDTWIN_OBJECT_STORE","auto").strip().lower()!="off" and any(values.get(name,"").strip()
            for name in ("BLOB_READ_WRITE_TOKEN","BLOB_STORE_ID")):
        raise ExecutionBindingError("TASK_REMOTE_STORAGE_BOUNDARY_NOT_IMPLEMENTED")
    values.pop("PYTHONHOME",None)
    # Use the actual interpreter image (not the venv redirector's different
    # child PID), with this interpreter's matching environment packages.
    values["PYTHONPATH"]=os.pathsep.join([str(Path(__file__).resolve().parents[2]),*site.getsitepackages()])
    values.update(DATABASE_URL=store.url.render_as_string(hide_password=False),MEDTWIN_DB_ENCRYPTION="off",
        MEDTWIN_DB_KEY_FILE="",MEDTWIN_DB_KEY="",DEV_SEED_ENABLED="false",MEDTWIN_NATIVE_THREADS="1")
    if store.url.get_backend_name()=="sqlite":
        # SQLite URL rendering has no auth section and silently omits password.
        # Keep SQLCipher's key in its supported private environment channel.
        values["DATABASE_URL"]="sqlite:///"+store.url.database
        if store.url.drivername=="sqlite+pysqlcipher":
            key=store.url.password
            if not isinstance(key,str) or not key or store.url.query:
                raise ExecutionBindingError("TASK_SQLCIPHER_CONFIGURATION_UNSUPPORTED")
            values["MEDTWIN_DB_ENCRYPTION"]="sqlcipher"
            raw=key[2:-1] if key.startswith("x'") and key.endswith("'") else ""
            values["MEDTWIN_DB_KEY"]=raw if len(raw)==64 and all(c in "0123456789abcdefABCDEF" for c in raw) else key
    return values


def _monitor_state(store,claim,generation):
    with Session(store.engine) as db:
        job=job_queue._own_result(db,claim)
        alive=db.execute(select(WorkerInstance.id).where(worker_registry._owned(generation),
            worker_registry._fresh(store.engine),WorkerInstance.state=="BUSY")).scalar_one_or_none()
        if job.status=="RUNNING" and job.lease_owner!=claim.lease_owner:raise job_queue.JobLeaseLost("SUPERVISED_EXECUTION_REVOKED")
        return job.cancel_requested,alive is not None


def run_supervised_text(store,claimed,generation,limits:NativeTaskLimits,*,environment):
    """Run one already-claimed job exactly once; no automatic retry or release.

    The prepared text profile requires existing optional NLP explicitly off in
    this supplied environment. It does not disable or replace the normal NLP
    runner. Other workloads await their full external-runtime implementation.
    """
    if not isinstance(claimed,job_queue.ClaimedExecution):raise ValueError("PAIRED_EXECUTION_CLAIM_REQUIRED")
    if not isinstance(limits,NativeTaskLimits):raise ValueError("EXPLICIT_TASK_LIMITS_REQUIRED")
    env=child_environment(store,environment)
    permit=SupervisorPermit.create()
    read_fd,write_fd=os.pipe()
    # A fixed sub-PIPE_BUF capability message contains no patient/source data.
    handoff=permit.handoff()
    assert len(handoff)<512
    binding_written=False
    observation=None;reason="ROOT_EXITED";code=None
    with WindowsJob(limits.memory_bytes,limits.max_processes) as native:
        try:
            def before_resume(_identity):
                nonlocal binding_written
                store.bind_suspended(claimed.identity,generation,permit,native,asdict(limits))
                binding_written=True
                if os.write(write_fd,handoff)!=len(handoff):raise ExecutionBindingError("EXECUTOR_HANDOFF_INCOMPLETE")
            root=native.spawn([psutil.Process().exe(),"-m","app.supervised_executor"],env=env,stdin=read_fd,
                stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,before_resume=before_resume)
            os.close(read_fd);read_fd=None
            os.close(write_fd);write_fd=None
            deadline=time.monotonic()+limits.runtime_seconds
            metadata_failures=0
            while root.poll() is None:
                if time.monotonic()>=deadline:reason="RUNTIME_LIMIT";break
                try:cancelled,alive=_monitor_state(store,claimed.identity,generation)
                except SQLAlchemyError:
                    metadata_failures+=1
                    if metadata_failures>=3:reason="METADATA_UNAVAILABLE";break
                    time.sleep(.5);continue  # retry metadata only, never computation
                metadata_failures=0
                if not alive:reason="GENERATION_REVOKED";break
                if cancelled:reason="CANCELLATION_REQUESTED";break
                time.sleep(.5)
            if root.poll() is None or not native.wait_quiescent(1):
                if not native.terminate(timeout=5):raise ExecutionBindingError("NATIVE_EXIT_UNCONFIRMED")
            code=root.poll()
            observation=store.observe_native_exit(permit,native)
            if reason!="ROOT_EXITED" or code!=0:
                # No computed work is retried. A concurrent terminal/revoked row
                # is left alone; the immutable native observation is retained.
                with Session(store.engine) as db:
                    try:
                        job=job_queue._own_result(db,claimed.identity)
                        if job.status=="RUNNING":
                            job_queue._finish(db,job,claimed.identity.lease_owner,attempt_number=claimed.identity.attempt_number,
                                execution_token=claimed.identity.execution_token,reference=claimed.identity.reference,
                                status="FAILED",last_error="SUPERVISED_EXECUTOR_"+(f"EXIT_{code}" if reason=="ROOT_EXITED" else reason))
                    except job_queue.JobLeaseLost:db.rollback()
            with Session(store.engine) as db:
                try:job_status=job_queue._own_result(db,claimed.identity).status
                except job_queue.JobLeaseLost:job_status="REVOKED"
            return {"binding_id":permit.binding_id,"root_exit_code":code,"native_exit_observation_id":observation,"job_status":job_status,
                "execution_outcome":"TERMINAL" if job_status in job_queue.TERMINAL else "INCOMPLETE_REQUIRES_RECOVERY",
                "stop_reason":reason,"native_quiescent":True,"capacity_released":False,"external_runtime_clearance":False}
        finally:
            for descriptor in (read_fd,write_fd):
                if descriptor is not None:os.close(descriptor)
            # Also attempt evidence after a post-binding error, without masking
            # the original fault or treating an unavailable DB as release proof.
            if binding_written and observation is None:
                original=sys.exception()
                try:
                    if not native.terminate(timeout=5):raise ExecutionBindingError("NATIVE_EXIT_UNCONFIRMED")
                    store.observe_native_exit(permit,native)
                except Exception as cleanup:
                    if original is None:raise
                    original.add_note("Native observation cleanup unavailable: "+type(cleanup).__name__)
