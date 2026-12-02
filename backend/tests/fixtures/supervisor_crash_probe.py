"""Synthetic-only parent-death control, never a production executor."""
import json,os,subprocess,sys


def main():
    if os.environ.get("ENVIRONMENT")!="test":raise RuntimeError("SYNTHETIC_TEST_ONLY")
    from sqlalchemy.orm import Session
    import psutil
    from app.database import engine
    from app.models.entities import QueuedJob,Case
    from app.services import job_queue,worker_registry
    from app.services.execution_binding import SupervisorStore,SupervisorPermit
    from app.services.windows_job import WindowsJob
    store=SupervisorStore(engine.url)
    with Session(store.engine) as db:
        job=db.get(QueuedJob,int(os.environ["MEDTWIN_QA_JOB_ID"]))
        if db.get(Case,job.case_id).pseudonymous_id!="SYNTHETIC-SUPERVISOR":raise RuntimeError("SYNTHETIC_CASE_REQUIRED")
        identity=worker_registry.Identity(job.worker_instance_id,("UPLOAD_ANALYSIS",),os.environ["MEDTWIN_QA_GENERATION_TOKEN"],"SUPERVISED")
        claim=job_queue.ExecutionClaim(job.id,job.attempts,job.execution_token,job.lease_owner,job.max_attempts,job_queue.job_reference(job))
    permit=SupervisorPermit.create()
    native=WindowsJob(256*1024**2,8)
    def bind(_root):store.bind_suspended(claim,identity,permit,native,{"memory_bytes":256*1024**2,"max_processes":8,"runtime_seconds":30})
    root=native.spawn([psutil.Process().exe(),"-c","import time;time.sleep(30)"],env=dict(os.environ),
        stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,before_resume=bind)
    print(json.dumps({"binding_id":permit.binding_id,"root_pid":root.pid,"root_created_filetime":root.identity().created_filetime}),flush=True)
    # Lose native handles and signing key abruptly. No cleanup callback, exit
    # certificate or capacity release may be invented by the surviving worker.
    os._exit(91)


if __name__=="__main__":main()
