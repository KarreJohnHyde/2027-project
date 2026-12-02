"""Guest demonstration accounts: a temporary sign-in with one synthetic sample case.

The sample documents are fictional and say so on their first line. They go through the ordinary
upload and analysis path, so a guest sees what the pipeline extracts from them, never prepared
results. Guest accounts are kept like every other account (nothing is deleted); only their
sign-in is temporary (GUEST_SESSION_HOURS).
"""

from __future__ import annotations

import io
import secrets
from pathlib import Path

from fastapi import UploadFile
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers

from app.config import UPLOAD_DIR
from app.models.entities import Case, UploadedFile, User, UserRole, VerificationStatus
from app.services import browser_sessions, job_queue
from app.services.audit_service import log_audit_event
from app.services.auth import get_password_hash
from app.services.file_storage import save_uploaded_file

GUEST_SESSION_HOURS = 24
GUEST_PREFIX = "guest-"
DEMO_DIR = Path(__file__).resolve().parents[1] / "data" / "demo"
# Upload order is the order a reader would meet them: first laboratory panel, the CT, the follow-up panel.
DEMO_DOCUMENTS = ("demo_lab_report_march.txt", "demo_ct_abdomen_report.txt", "demo_lab_report_june.txt")


def _run(db: Session, reference: job_queue.JobReference) -> str:
    """Run one queued demo analysis here when jobs execute inline (a worker picks it up otherwise)."""
    job = job_queue.refresh_job(db, reference)
    if job_queue.execution_mode() != "worker" and job.status == "QUEUED":
        claimed = job_queue.claim_execution(db, f"guest-demo:{job_queue.default_worker_id()}",job_id=reference.job_id,expected_job=reference)
        if claimed is not None:
            job = job_queue.run_claimed(db,claimed.job,claimed.identity.lease_owner,execution_claim=claimed.identity)
        else:
            job=job_queue.refresh_job(db,reference)
    return job.status


def run_demo_analyses(bind, references: list[job_queue.JobReference]) -> None:
    """Analyse the demo documents after the sign-in has been answered, on a session of its own (the request's session
    is closed by then). Each document is one ordinary upload-analysis job; a failure is recorded on that job."""
    db = Session(bind=bind)
    try:
        for reference in references:
            try:
                _run(db, reference)
            except job_queue.JobLeaseLost:
                # A deleted/reassigned synthetic job is not another result and
                # must never be replayed by this background batch.
                db.rollback()
    finally:
        db.close()


async def create_guest_demo(db: Session, defer_analysis: bool = False,
                            entry_claim: browser_sessions.EntryClaim | None = None,
                            ) -> tuple[User, Case, dict[str, str], list[job_queue.JobReference]]:
    """A new guest account and its synthetic case with the three fictional documents, each queued for the ordinary
    upload analysis. With defer_analysis the analyses are left queued for run_demo_analyses (or a worker), so the
    demo opens at once instead of waiting for every document to be read. An entry_claim (the request's Idempotency-Key)
    is bound to the guest in the same commit as the account and case, so a failure never leaves an unclaimed demo."""
    suffix = secrets.token_hex(5)
    user = User(
        username=f"{GUEST_PREFIX}{suffix}", email=f"{GUEST_PREFIX}{suffix}@guest.invalid",
        # Nobody learns this password: a guest signs in once, through the token issued here.
        hashed_password=get_password_hash(secrets.token_urlsafe(32)), full_name="Guest (demo)",
        role=UserRole.PUBLIC, verification_status=VerificationStatus.UNVERIFIED, is_active=True, is_guest=True,
    )
    db.add(user)
    db.flush()
    case = Case(pseudonymous_id=f"DEMO-SYNTHETIC-{suffix.upper()}", patient_ref=None, created_by_id=user.id,
                description="Synthetic demonstration case: fictional documents, not a real patient.")
    db.add(case)
    if entry_claim is not None:
        browser_sessions.bind_entry_key(db, entry_claim, user)
    db.commit()
    db.refresh(user)
    db.refresh(case)
    log_audit_event(db=db, action="GUEST_DEMO_STARTED", resource_type="USER", resource_id=str(user.id), user=user,
                    details={"case_id": case.id, "documents": list(DEMO_DOCUMENTS)})

    analyses: dict[str, str] = {}
    references: list[job_queue.JobReference] = []
    for name in DEMO_DOCUMENTS:
        upload = UploadFile(file=io.BytesIO((DEMO_DIR / name).read_bytes()), filename=name,
                            headers=Headers({"content-type": "text/plain"}))
        original, stored, digest, size, modality = await save_uploaded_file(upload)
        record = UploadedFile(case_id=case.id, filename=original, stored_filename=stored, file_path=str(UPLOAD_DIR / stored),
                              file_hash=digest, file_size_bytes=size, mime_type="text/plain", modality=modality, is_associated=True,
                              association_notes="Synthetic demonstration document (fictional).")
        db.add(record)
        db.commit()
        db.refresh(record)
        job, _ = job_queue.enqueue(db, "UPLOAD_ANALYSIS", payload={"file_id": record.id}, requested_by=user,
                                   case_id=record.case_id, file_id=record.id)
        reference = job_queue.job_reference(job)
        references.append(reference)
        if defer_analysis:
            analyses[name] = job.status
        else:
            # The analysis blocks (OCR-free here, but rules, WSL tools and the database); off the event loop, other
            # requests keep being served. The session is used by one thread at a time.
            try:
                analyses[name] = await run_in_threadpool(_run, db, reference)
            except job_queue.JobLeaseLost:
                db.rollback()
                analyses[name] = "REVOKED"
    return user, case, analyses, references
