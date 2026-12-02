"""Durable background jobs: status, listing and cancellation."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import QueuedJob, User, UploadedFile
from app.services import job_queue
from app.services.audit_service import log_audit_event
from app.services.auth import get_current_user, verify_case_access

router = APIRouter(tags=["Background Jobs"])


@router.post("/jobs/{job_id}/resume")
def resume_inline_job(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    """Explicitly resume a deferred inline job; never retry a terminal attempt."""
    from app.services import job_handlers  # noqa: F401 - restore canonical registrations
    from app.routers.job_responses import admission_deferred
    job = _job(job_id, db, current_user, "write")
    reference=job_queue.job_reference(job)
    if job.status != "QUEUED":
        return job_queue.serialize(job)
    if job_queue.execution_mode() != "inline":
        raise HTTPException(409, detail="This job is managed by the background worker.")
    if job.kind not in job_queue.HANDLERS:
        raise HTTPException(409, detail="JOB_HANDLER_UNAVAILABLE")
    _verify_active_sources(job, db, "RESUME_SOURCE_INACTIVE")
    claimed = job_queue.claim_execution(db, f"resume-inline:{job_queue.default_worker_id()}",job_id=reference.job_id,expected_job=reference)
    if claimed is None:
        job=job_queue.refresh_job(db,reference)
        return admission_deferred(job) if job.status == "QUEUED" else job_queue.serialize(job)
    job = job_queue.run_claimed(db,claimed.job,claimed.identity.lease_owner,execution_claim=claimed.identity)
    result=job_queue.serialize(job)
    log_audit_event(db=db, action="JOB_RESUMED", resource_type="JOB", resource_id=str(job.id), user=current_user,
                    details={"case_id": job.case_id, "status": job.status})
    return result


@router.get("/jobs/{job_id}/diagnostics")
def job_diagnostics(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    job = _job(job_id, db, current_user, "read")
    instant = job_queue.now()
    return {"schema_version": "medtwin.job-diagnostics.v1", "job_id": job.id, "status": job.status,
            "progress": job.progress, "attempts": job.attempts, "max_attempts": job.max_attempts,
            "stage": "waiting_for_worker" if job.status == "QUEUED" else "processing" if job.status == "RUNNING" else job.status.lower(),
            "queue_wait_ms": max(0, round(((job.started_at or instant)-job.created_at).total_seconds()*1000)),
            "elapsed_ms": max(0, round(((job.finished_at or instant)-job.started_at).total_seconds()*1000)) if job.started_at else None,
            "cancel_requested": job.cancel_requested, "retry_available": job.status in {"FAILED", "CANCELLED"},
            "timings": job.diagnostics, "error_code": "PROCESSING_FAILED" if job.status == "FAILED" else None,
            "source_upload_id": job.file_id, "case_id": job.case_id}


@router.post("/jobs/{job_id}/retry")
def retry_job(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    from app.services import job_handlers  # noqa: F401 - restore handler registrations after API restart
    original = _job(job_id, db, current_user, "write")
    original_reference=job_queue.job_reference(original)
    if original.status not in {"FAILED", "CANCELLED"}:
        raise HTTPException(409, detail="ONLY_FAILED_OR_CANCELLED_JOBS_CAN_RETRY")
    if original.kind not in job_queue.HANDLERS:
        raise HTTPException(409, detail="JOB_HANDLER_UNAVAILABLE")
    _verify_active_sources(original, db, "RETRY_SOURCE_INACTIVE")
    original=job_queue.refresh_job(db,original_reference)
    original_case_id=original.case_id
    # Repeated clicks return the same child even after it finishes. Retry that child for a further explicit attempt.
    child, created = job_queue.enqueue(db, original.kind, payload=dict(original.payload), requested_by=current_user,
                                      case_id=original.case_id, file_id=original.file_id, resource=original.resource,
                                      max_attempts=original.max_attempts,idempotency_key=f"manual-retry:{original_reference.nonce}")
    result=job_queue.serialize(child)
    if created:
        log_audit_event(db=db, action="JOB_RETRY_REQUESTED", resource_type="JOB", resource_id=str(child.id), user=current_user,
                        details={"case_id":original_case_id,"retry_of_job_id":original_reference.job_id})
    return {"retry_of_job_id":original_reference.job_id,"created":created,"job":result}


def _verify_active_sources(job: QueuedJob, db: Session, reason: str) -> None:
    source_ids = set(job.payload.get("upload_ids", []))
    if job.file_id is not None: source_ids.add(job.file_id)
    if job.payload.get("file_id") is not None: source_ids.add(job.payload["file_id"])
    for source_id in source_ids:
        source = db.get(UploadedFile, source_id)
        if source is None or source.case_id != job.case_id or not source.is_associated or source.withdrawn_at or source.superseded_by_file_id:
            raise HTTPException(409, detail=reason)


def _job(job_id: int, db: Session, user: User, access: str) -> QueuedJob:
    job = db.get(QueuedJob, job_id)
    if job is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Job not found.")
    reference=job_queue.job_reference(job)
    if job.case_id is not None:
        verify_case_access(job.case_id, user, db, access=access)
    elif job.requested_by_id != user.id and user.role.value != "admin":
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not permitted to access this job.")
    return job_queue.refresh_job(db,reference)


@router.get("/jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    return job_queue.serialize(_job(job_id, db, current_user, "read"))


@router.get("/cases/{case_id}/jobs")
def list_case_jobs(case_id: int, limit: int = Query(100, ge=1, le=500), db: Session = Depends(get_db),
                   current_user: User = Depends(get_current_user)):
    verify_case_access(case_id, current_user, db, access="read")
    jobs = db.query(QueuedJob).filter(QueuedJob.case_id == case_id).order_by(QueuedJob.id.desc()).limit(limit).all()
    return [job_queue.serialize(job) for job in jobs]


@router.post("/jobs/{job_id}/cancel")
def cancel_job(job_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    job = _job(job_id, db, current_user, "write")
    reference=job_queue.job_reference(job)
    if job.status in job_queue.TERMINAL:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Job already {job.status}.")
    job=job_queue.cancel(db,job,reference=reference)
    result=job_queue.serialize(job)
    log_audit_event(db=db, action="JOB_CANCEL_REQUESTED", resource_type="JOB", resource_id=str(job.id), user=current_user,
                    details={"case_id": job.case_id, "status": job.status})
    return result
