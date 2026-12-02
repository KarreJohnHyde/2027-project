"""Recoverable inline deferral; worker mode already returns queued 202."""
from fastapi.responses import JSONResponse
from datetime import datetime
import math
from app.services import job_queue


def admission_deferred(job):
    due = job.not_before
    instant = datetime.now(tz=due.tzinfo) if due is not None and due.tzinfo else job_queue.now()
    wait = max(0, math.ceil((due - instant).total_seconds())) if due is not None else 0
    return JSONResponse(status_code=409, headers={"Retry-After": str(max(1, wait))}, content={
        "detail": "Processing is waiting for its scheduled retry. Resume this job after the wait." if wait else
            "Processing is waiting for available capacity. Resume this job from Processing when capacity is available.",
        "error_code": "JOB_RETRY_BACKOFF" if wait else "RESOURCE_ADMISSION_DEFERRED", "queued_job": job_queue.serialize(job)})
