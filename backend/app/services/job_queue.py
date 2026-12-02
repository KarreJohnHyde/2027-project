"""Durable job queue backed by the application database.

Why database-backed: the stack has no Redis or broker, and job state must survive
API and worker restarts. Claims are atomic compare-and-set updates, so several
worker processes can share one queue. A running job holds a lease that the worker
extends with heartbeats; if the worker dies, the lease expires and the job is
reclaimed (or failed after max_attempts) for legacy/inline claims and registered
direct claims that have not crossed their handler entry checkpoint. Other
registered claims retain capacity pending shutdown recovery. CPU and GPU claims
respect separate quotas.

Execution modes (MEDTWIN_JOB_EXECUTION):
    inline  the API enqueues and immediately runs the job through the same claim
            path (default; keeps request/response behaviour for tests and CLI use)
    worker  the API only enqueues; `python -m app.worker` processes jobs

While a handler runs, a lease keeper thread renews the lease from its own short
connection, so a long computation is never mistaken for a dead worker and run twice.
At most one queued or running job exists per (kind, file, payload): a partial unique
index on active_key enforces it even for concurrent requests.

Execution uses the immutable identity paired by claim_execution, explicitly
passed to run_claimed. The claim UUID remains on terminal rows; ORM refresh or
numeric-ID/worker-alias reuse cannot supply authority for a different attempt.
Ownership loss raises JobLeaseLost instead of returning a successor's fields.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import socket
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from dataclasses import dataclass
from typing import Any, Callable, Optional

from sqlalchemy import and_, case, func, inspect, or_, select, text, update
from sqlalchemy.engine import Engine
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session

from app.database import is_unique_violation, release_connection
from app.models.entities import QueuedJob, User, WorkerInstance
from app.request_context import get_request_id
from app.services import performance, memory_admission, worker_registry, worker_capacity

logger = logging.getLogger(__name__)
TERMINAL = {"SUCCEEDED", "FAILED", "CANCELLED"}
ACTIVE = ("QUEUED", "RUNNING")
_FAILURE_REF_STATUSES = frozenset({"ABSTAIN", "ERROR"})


def attach_failure_result_ref(exc: BaseException, *, inference_run_id: int, run_status: str) -> BaseException:
    """Attach a bounded integer InferenceRun pointer and fixed status to a handler exception.

    Failed jobs keep last_error redacted; only numeric run linkage and fixed status are persisted."""
    if isinstance(inference_run_id, bool) or not isinstance(inference_run_id, int) or inference_run_id <= 0:
        raise ValueError("inference_run_id must be a positive integer.")
    if run_status not in _FAILURE_REF_STATUSES:
        raise ValueError(f"Unsupported failure run_status {run_status!r}.")
    setattr(exc, "_medtwin_failure_result_ref", {"inference_run_id": inference_run_id, "run_status": run_status})
    return exc


def _failure_result_ref(exc: BaseException) -> Optional[dict]:
    ref = getattr(exc, "_medtwin_failure_result_ref", None)
    if not isinstance(ref, dict):
        return None
    run_id = ref.get("inference_run_id")
    run_status = ref.get("run_status")
    if isinstance(run_id, bool) or not isinstance(run_id, int) or run_id <= 0:
        return None
    if run_status not in _FAILURE_REF_STATUSES:
        return None
    return {"inference_run_id": run_id, "run_status": run_status}
DEFAULT_LEASE_SECONDS = int(os.getenv("MEDTWIN_JOB_LEASE_SECONDS", "120"))
def _configured_gpu_slots() -> int:
    try:
        slots = int(os.getenv("MEDTWIN_GPU_SLOTS", "1"))
        if not 0 <= slots <= 1024: raise ValueError
        return slots  # zero is an explicit scheduler pause, not training approval
    except ValueError:
        logger.error("Invalid MEDTWIN_GPU_SLOTS; GPU job claims are disabled")
        return 0


GPU_SLOTS = _configured_gpu_slots()


def _configured_cpu_slots() -> int:
    try:
        slots = int(os.getenv("MEDTWIN_CPU_SLOTS", "1"))
        if not 0 <= slots <= 1024: raise ValueError
        return slots
    except ValueError:
        logger.error("Invalid MEDTWIN_CPU_SLOTS; CPU job claims are disabled")
        return 0


CPU_SLOTS = _configured_cpu_slots()
# Fixed cross-process key; separate from the schema-migration advisory lock.
_CLAIM_LOCK_NAMESPACE = 1297371727
_CLAIM_LOCK_RESOURCE = 1

Handler = Callable[[Session, "HandlerJobSnapshot", "JobContext"], dict]
HANDLERS: dict[str, Handler] = {}


def handler(kind: str) -> Callable[[Handler], Handler]:
    def register(function: Handler) -> Handler:
        HANDLERS[kind] = function
        return function
    return register


def execution_mode() -> str:
    mode = os.getenv("MEDTWIN_JOB_EXECUTION", "inline").strip().lower()
    return mode if mode in {"inline", "worker"} else "inline"


def now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


class JobCancelled(Exception):
    """Raised inside a handler when cancellation was requested."""


class JobAdmissionBusy(Exception):
    """A bounded PostgreSQL coordination wait expired without claiming work."""


class RetryableJobError(Exception):
    """A transient failure; the job is re-queued if attempts remain."""


class JobLeaseLost(Exception):
    """The job's lease now belongs to another worker (or the job is no longer running here); stop without recording."""


class JobInputInvalid(Exception):
    """Stored inputs cannot be frozen safely; contains no payload content."""


class JobExecutionRefused(RuntimeError):
    """Bound input or execution scope was revoked; do not run or replay work."""


@dataclass(frozen=True, repr=False)
class JobReference:
    job_id: int
    nonce: str


@dataclass(frozen=True, repr=False)
class ExecutionClaim:
    """Process-local immutable handoff from the committed claim statement.

    This is ownership metadata, not user authorization or physical-exit proof.
    Child executors must obtain it from a separately verified persisted binding.
    """
    job_id: int
    attempt_number: int
    execution_token: str
    lease_owner: str
    max_attempts: int
    reference: JobReference


@dataclass(frozen=True, repr=False)
class ClaimedExecution:
    job: QueuedJob
    identity: ExecutionClaim


def claim_identity(job: QueuedJob) -> ExecutionClaim:
    # Reading an expired ORM attribute can adopt a successor's token. This
    # non-mapped value survives refresh/expiry without any database read.
    value = vars(job).get("_medtwin_execution_claim")
    if not isinstance(value, ExecutionClaim):
        raise JobLeaseLost("CLAIM_HANDOFF_REQUIRED")
    return value


def _job_id(job: QueuedJob) -> int:
    identity: Optional[tuple[Any, ...]] = inspect(job).identity
    if not identity: raise JobLeaseLost("PERSISTED_JOB_IDENTITY_REQUIRED")
    return identity[0]


def job_reference(job: QueuedJob) -> JobReference:
    """Capture at the authorized load/enqueue, before committing or refreshing.

    Never reload an expired ORM attribute just to infer an expected identity.
    """
    nonce = vars(job).get("job_identity")
    if not isinstance(nonce,str) or not nonce:
        raise JobLeaseLost("JOB_REFERENCE_REQUIRED")
    return JobReference(_job_id(job),nonce)


def refresh_job(db: Session, reference: JobReference) -> QueuedJob:
    result = db.query(QueuedJob).filter(QueuedJob.id == reference.job_id,
        QueuedJob.job_identity == reference.nonce).populate_existing().one_or_none()
    if result is None:
        release_connection(db)
        raise JobLeaseLost("JOB_REFERENCE_REVOKED")
    return result


@dataclass(frozen=True, repr=False)
class HandlerJobSnapshot:
    """Verified immutable inputs; payload reads return an independent JSON copy."""
    id: int
    job_identity: str
    kind: str
    resource: str
    case_id: Optional[int]
    file_id: Optional[int]
    requested_by_id: Optional[int]
    attempts: int
    max_attempts: int
    lease_owner: str
    execution_token: str
    worker_instance_id: Optional[str]
    _payload_json: str

    @property
    def payload(self):
        return json.loads(self._payload_json)

    @classmethod
    def capture(cls,job):
        try:
            payload_json = json.dumps(job.payload,ensure_ascii=False,allow_nan=False)
        except (TypeError,ValueError,RecursionError):
            raise JobInputInvalid("JOB_INPUT_INVALID") from None
        return cls(job.id,job.job_identity,job.kind,job.resource,job.case_id,job.file_id,job.requested_by_id,
                   job.attempts,job.max_attempts,job.lease_owner,job.execution_token,job.worker_instance_id,
                   payload_json)


def _own_result(db: Session, authority: ExecutionClaim) -> QueuedJob:
    result = db.query(QueuedJob).filter(QueuedJob.id == authority.job_id,
        QueuedJob.job_identity == authority.reference.nonce,
        QueuedJob.attempts == authority.attempt_number,
        QueuedJob.execution_token == authority.execution_token).populate_existing().one_or_none()
    if result is None:
        release_connection(db)
        raise JobLeaseLost("JOB_EXECUTION_REVOKED")
    return result


class JobContext:
    """Passed to handlers: progress reporting, lease renewal and cancellation checks.

    Each call is a checkpoint: it raises JobCancelled once cancellation was requested and JobLeaseLost if this worker
    no longer holds the job. The commit keeps loaded objects, so a handler that loaded its inputs before computing does
    not reopen a connection to read them again; between checkpoints the handler holds no database connection."""

    def __init__(self, db: Session, job: QueuedJob, worker_id: str, lease_seconds: int,
                 *, execution_claim: ExecutionClaim, input_validator=None, source_validator=None):
        self.db, self.job, self.worker_id, self.lease_seconds = db, job, worker_id, lease_seconds
        self.claim = execution_claim
        if (not isinstance(self.claim,ExecutionClaim) or self.claim.job_id != _job_id(job) or self.claim.lease_owner != worker_id
                or not isinstance(self.claim.reference,JobReference) or self.claim.reference.job_id != self.claim.job_id):
            raise JobLeaseLost("CLAIM_HANDOFF_MISMATCH")
        self.job_id = self.claim.job_id
        self.attempt_number = self.claim.attempt_number
        self.execution_token = self.claim.execution_token
        self.max_attempts = self.claim.max_attempts
        self.inputs = None
        if input_validator is not None and not callable(input_validator):raise ValueError("JOB_INPUT_VALIDATOR_REQUIRED")
        self.input_validator=input_validator
        if source_validator is not None and not callable(source_validator):raise ValueError("JOB_SOURCE_VALIDATOR_REQUIRED")
        self.source_validator=source_validator

    def source(self,record,*,preparation=None):
        if self.source_validator is None:return record,None
        if self.inputs is None:raise JobExecutionRefused("JOB_INPUT_SNAPSHOT_REQUIRED")
        result=self.source_validator(preparation if preparation is not None else self.db,self.inputs,record)
        if not isinstance(result,tuple) or len(result)!=2 or type(result[1]) is not bytes:
            raise JobExecutionRefused("JOB_SOURCE_VALIDATOR_RESULT_INVALID")
        return result

    def progress(self, percent: int, message: Optional[str] = None) -> None:
        self.job = _own_result(self.db,self.claim)
        if self.job.status != "RUNNING" or self.job.lease_owner != self.worker_id:
            release_connection(self.db)
            raise JobLeaseLost("JOB_EXECUTION_REVOKED")
        if self.job.cancel_requested:
            release_connection(self.db)
            raise JobCancelled()
        entering = self.inputs is None
        if entering:
            inputs=HandlerJobSnapshot.capture(self.job)
            if self.input_validator is not None and self.input_validator(self.db,inputs) is not None:
                raise ValueError("JOB_INPUT_VALIDATOR_RESULT_INVALID")
        checkpoint = update(QueuedJob).where(
            QueuedJob.id == self.job_id, QueuedJob.job_identity == self.claim.reference.nonce,
            QueuedJob.lease_owner == self.worker_id, QueuedJob.execution_token == self.execution_token,
            QueuedJob.attempts == self.attempt_number, QueuedJob.status == "RUNNING",
        ).values(progress=max(0, min(100, percent)), message=(message or self.job.message or "")[:256],
                 lease_expires_at=now() + timedelta(seconds=self.lease_seconds))
        if entering:
            # This committed write and the expiry UPDATE arbitrate entry. If
            # recovery wins, this attempt cannot enter even after a long pause.
            checkpoint = checkpoint.where(QueuedJob.handler_entry_pending.is_not(False)).values(
                handler_entry_pending=False,
            )
        updated = self.db.execute(checkpoint)
        release_connection(self.db)
        if updated.rowcount != 1:
            raise JobLeaseLost(f"Job {self.job_id} is no longer owned by this execution.")
        if entering:
            self.inputs = inputs


class _LeaseKeeper(threading.Thread):
    """Renews the running lease every third of its duration on a short independent connection."""

    def __init__(self, engine: Engine, job_id: int, worker_id: str, lease_seconds: int, attempt_number: int,
                 execution_token: Optional[str] = None):
        super().__init__(name=f"job-lease-{job_id}", daemon=True)
        self.engine, self.job_id, self.worker_id, self.lease_seconds = engine, job_id, worker_id, lease_seconds
        self.attempt_number = attempt_number
        self.execution_token = execution_token
        self.interval = max(0.2, lease_seconds / 3)
        self.stopped = threading.Event()
        self.renewals = 0

    def run(self) -> None:
        table = QueuedJob.__table__
        while not self.stopped.wait(self.interval):
            try:
                with self.engine.begin() as connection:
                    renewed = connection.execute(
                        update(table).where(table.c.id == self.job_id, table.c.lease_owner == self.worker_id,
                                            table.c.execution_token == self.execution_token,
                                            table.c.attempts == self.attempt_number, table.c.status == "RUNNING")
                        .values(lease_expires_at=now() + timedelta(seconds=self.lease_seconds)))
                if renewed.rowcount != 1:
                    return  # finished, cancelled or reclaimed: nothing left to renew
                self.renewals += 1
            except Exception as exc:  # noqa: BLE001 - a missed renewal is retried; the lease still has two thirds left
                logger.warning("Lease renewal for job %s failed (%s); retrying", self.job_id, type(exc).__name__)

    def stop(self) -> None:
        self.stopped.set()
        self.join(timeout=self.interval + 5)


def active_key(kind: str, file_id: Optional[int], payload: dict) -> Optional[str]:
    """Identity of an active job for duplicate prevention: kind, file and a digest of the canonical payload."""
    if file_id is None:
        return None
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), default=str)
    return f"{kind}:{file_id}:{hashlib.sha256(canonical.encode()).hexdigest()[:40]}"


def _active_job(db: Session, key: str) -> Optional[QueuedJob]:
    return db.query(QueuedJob).filter(QueuedJob.active_key == key, QueuedJob.status.in_(ACTIVE)).order_by(QueuedJob.id).first()


def serialize(job: QueuedJob) -> dict:
    return {
        "id": job.id, "kind": job.kind, "status": job.status, "resource": job.resource, "case_id": job.case_id,
        "file_id": job.file_id, "attempts": job.attempts, "max_attempts": job.max_attempts, "progress": job.progress,
        "message": job.message, "last_error": job.last_error, "result_ref": job.result_ref, "cancel_requested": job.cancel_requested,
        "created_at": job.created_at.isoformat() if job.created_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "execution_mode": execution_mode(),
        "diagnostics": job.diagnostics,
    }


def enqueue(db: Session, kind: str, *, payload: dict, requested_by: Optional[User], case_id: Optional[int] = None,
            file_id: Optional[int] = None, resource: str = "CPU", idempotency_key: Optional[str] = None,
            max_attempts: int = 3, reuse_active: bool = True) -> tuple[QueuedJob, bool]:
    """Returns (job, created). An existing job is returned for a repeated idempotency key,
    or (with reuse_active) while an identical job for the same file is still queued or running.
    A finished, failed or cancelled job does not block a new request."""
    if not isinstance(resource, str) or resource.strip().upper() not in {"CPU", "GPU"}:
        raise ValueError("JOB_RESOURCE_UNSUPPORTED: expected CPU or GPU")
    resource = resource.strip().upper()
    if kind not in HANDLERS:
        raise ValueError(f"No handler registered for job kind {kind!r}.")
    requester_id = requested_by.id if requested_by else None
    def existing_result(row, *, explicit_key=False):
        if (row.kind != kind or row.case_id != case_id or row.file_id != file_id or row.payload != payload
                or str(row.resource).strip().upper() != resource
                or (explicit_key and row.requested_by_id != requester_id)):
            raise JobLeaseLost("JOB_REQUEST_BINDING_CHANGED")
        return row, False
    if idempotency_key:
        existing = db.query(QueuedJob).filter(QueuedJob.idempotency_key == idempotency_key).first()
        if existing:
            return existing_result(existing,explicit_key=True)
    key = active_key(kind, file_id, payload) if reuse_active else None
    if key:
        active = _active_job(db, key)
        if active:
            return existing_result(active)
    job = QueuedJob(job_identity=str(uuid.uuid4()),kind=kind, status="QUEUED", resource=resource, case_id=case_id, file_id=file_id, payload=payload,
                    idempotency_key=idempotency_key, active_key=key, requested_by_id=requester_id,
                    max_attempts=max_attempts)
    job.diagnostics = {"schema_version": "medtwin.job-diagnostics.v1", "request_id": get_request_id(), "attempts": []}
    db.add(job)
    try:
        db.flush()
        reference = job_reference(job)
        db.commit()
    except IntegrityError as exc:  # a concurrent request inserted the same idempotency key or the same active job
        db.rollback()
        idempotency_match = (
            is_unique_violation(
                exc,
                constraint_names={"queued_jobs_idempotency_key_key", "ix_queued_jobs_idempotency_key"},
                sqlite_columns=("queued_jobs.idempotency_key",),
            )
            if idempotency_key
            else False
        )
        active_match = (
            is_unique_violation(
                exc,
                constraint_names={"uq_queued_jobs_active_key"},
                sqlite_columns=("queued_jobs.active_key",),
            )
            if key
            else False
        )
        if idempotency_match is False and active_match is False:
            raise
        existing = (
            db.query(QueuedJob).filter(QueuedJob.idempotency_key == idempotency_key).first()
            if idempotency_key and idempotency_match is not False
            else None
        )
        explicit_match = existing is not None
        if existing is None and key and active_match is not False:
            existing = _active_job(db, key)
        if existing is None:
            raise
        return existing_result(existing, explicit_key=explicit_match)
    return refresh_job(db,reference), True


def reap_expired(db: Session) -> int:
    """Recover expired legacy claims and fenced, unentered direct claims."""
    _lock_claim_transaction(db)
    timestamp = now()
    exhausted = QueuedJob.attempts >= QueuedJob.max_attempts
    invalid_lease = or_(QueuedJob.lease_expires_at.is_(None), QueuedJob.lease_owner.is_(None))
    terminal = or_(QueuedJob.cancel_requested.is_(True), exhausted, invalid_lease)
    owner = func.coalesce(QueuedJob.lease_owner, "unknown")
    unentered_direct = and_(
        QueuedJob.handler_entry_pending.is_(True), ~invalid_lease, QueuedJob.lease_owner != "",
        QueuedJob.execution_token.is_not(None), QueuedJob.execution_token != "",
        QueuedJob.job_identity.is_not(None), QueuedJob.job_identity != "",
        select(WorkerInstance.id).where(
            WorkerInstance.id == QueuedJob.worker_instance_id,
            WorkerInstance.execution_policy == "DIRECT",
        ).exists(),
    )
    # Evaluate expiry, cancellation and attempts in the write itself. A prior ORM
    # read allowed a heartbeat or completed job to be overwritten by a reaper.
    expired = db.execute(update(QueuedJob).where(
        QueuedJob.status == "RUNNING", or_(QueuedJob.lease_expires_at < timestamp, invalid_lease),
        or_(QueuedJob.worker_instance_id.is_(None), unentered_direct),
        ~worker_capacity.has_hold(QueuedJob.id),
    ).values(
        status=case((QueuedJob.cancel_requested.is_(True), "CANCELLED"), (or_(exhausted, invalid_lease), "FAILED"), else_="QUEUED"),
        finished_at=case((terminal, timestamp), else_=QueuedJob.finished_at),
        message=case((unentered_direct & QueuedJob.cancel_requested.is_(True), "Cancelled before handler entry."),
                     (QueuedJob.cancel_requested.is_(True), "Cancelled; worker " + owner + " stopped before reaching a checkpoint."),
                     (unentered_direct, "Worker lease expired before handler entry."),
                     (or_(exhausted, invalid_lease), QueuedJob.message), else_="Re-queued after worker " + owner + " stopped responding."),
        last_error=case((invalid_lease, "LEASE_METADATA_INVALID: running job has no complete lease; execution quarantined."),
                       (unentered_direct & exhausted & QueuedJob.cancel_requested.is_(False), "JOB_ENTRY_ATTEMPTS_EXHAUSTED"),
                       (QueuedJob.cancel_requested.is_(False) & exhausted,
                         "LEASE_EXPIRED: worker " + owner + " stopped responding; attempts exhausted."), else_=QueuedJob.last_error),
        lease_owner=None, lease_expires_at=None, handler_entry_pending=None,
    ))
    db.commit()
    return expired.rowcount + _recover_lost_direct(db)


WORKER_LOST_CODE = "WORKER_LOST_DURING_EXECUTION"
# A process now holding the worker's PID that started this long after the worker registered is a different process.
LOST_WORKER_BIRTH_TOLERANCE_SECONDS = 2.0


def _owner_process_gone(owner: Optional[str], registered_at: Optional[datetime]) -> bool:
    """True only when the canonical ``host:pid`` worker on this host has provably exited.

    A live process created before (or within the tolerance of) the worker's registration counts as the worker. An
    inaccessible process, another host or a custom worker id cannot be verified and keeps the claim.
    """
    host, separator, pid_text = (owner or "").rpartition(":")
    if not separator or not pid_text.isdigit() or host != socket.gethostname() or registered_at is None:
        return False
    import psutil
    registered = (registered_at if registered_at.tzinfo else registered_at.replace(tzinfo=timezone.utc)).timestamp()
    try:
        created = psutil.Process(int(pid_text)).create_time()
    except psutil.NoSuchProcess:  # includes zombies: exited and unable to run
        return True
    except (psutil.AccessDenied, OSError, ValueError, OverflowError):
        return False
    return created > registered + LOST_WORKER_BIRTH_TOLERANCE_SECONDS


def _recover_lost_direct(db: Session) -> int:
    """End entered (or entry-unknown) DIRECT claims whose worker process provably exited.

    Never re-queued: the job becomes FAILED (or CANCELLED when requested) with WORKER_LOST_CODE, so a retry is an
    explicit new attempt and cannot duplicate a committed result. Held/supervised work keeps its gate. No lock is held
    while processes are inspected; each write is conditional on the exact lease that was checked.
    See docs/implementation/2026-11-19/DIRECT_WORKER_LOSS_RECOVERY.md.
    """
    timestamp = now()
    candidates = db.execute(
        select(QueuedJob.id, QueuedJob.lease_owner, QueuedJob.attempts, QueuedJob.execution_token,
               QueuedJob.lease_expires_at, WorkerInstance.started_at)
        .join(WorkerInstance, WorkerInstance.id == QueuedJob.worker_instance_id)
        .where(QueuedJob.status == "RUNNING", QueuedJob.lease_expires_at < timestamp, QueuedJob.lease_owner.is_not(None),
               QueuedJob.execution_token.is_not(None), QueuedJob.handler_entry_pending.is_not(True),
               WorkerInstance.execution_policy == "DIRECT",
               or_(WorkerInstance.state.not_in(worker_registry.LIVE_STATES), ~worker_registry._fresh(db.get_bind())),
               ~worker_capacity.has_hold(QueuedJob.id))
        .order_by(QueuedJob.id).limit(20)
    ).all()
    db.commit()  # end the read before inspecting processes
    recovered = 0
    for row in candidates:
        if not _owner_process_gone(row.lease_owner, row.started_at):
            continue
        _lock_claim_transaction(db)
        stamp = now()
        cancelled = QueuedJob.cancel_requested.is_(True)
        changed = db.execute(update(QueuedJob).where(
            QueuedJob.id == row.id, QueuedJob.status == "RUNNING", QueuedJob.lease_owner == row.lease_owner,
            QueuedJob.attempts == row.attempts, QueuedJob.execution_token == row.execution_token,
            QueuedJob.lease_expires_at == row.lease_expires_at, QueuedJob.lease_expires_at < stamp,
            QueuedJob.handler_entry_pending.is_not(True), ~worker_capacity.has_hold(QueuedJob.id),
        ).values(
            status=case((cancelled, "CANCELLED"), else_="FAILED"), finished_at=stamp,
            message=case((cancelled, "Cancelled; the worker stopped while the job was running."),
                         else_="The worker stopped while this job was running. It was not re-run automatically; retry to run it again."),
            last_error=case((cancelled, QueuedJob.last_error), else_=WORKER_LOST_CODE),
            lease_owner=None, lease_expires_at=None, handler_entry_pending=None,
        ))
        db.commit()
        recovered += changed.rowcount
    return recovered


def _lock_claim_transaction(db: Session) -> None:
    """Serialize PostgreSQL claims, using a separate statement before capacity reads.

    SQLite serializes write statements; its capacity predicate below is inside
    the UPDATE. PostgreSQL MVCC needs an exclusive lock on one common key. A
    repeatable snapshot would remain stale after waiting, so fail closed there.
    """
    if db.get_bind().dialect.name == "postgresql":
        if db.connection().get_isolation_level() != "READ COMMITTED":
            db.rollback()
            raise RuntimeError("JOB_QUEUE_REQUIRES_READ_COMMITTED")
        db.execute(text("SET LOCAL lock_timeout = '5s'"))
        try:
            db.execute(text("SELECT pg_advisory_xact_lock(:namespace, :resource)"),
                       {"namespace": _CLAIM_LOCK_NAMESPACE, "resource": _CLAIM_LOCK_RESOURCE})
        except SQLAlchemyError as exc:
            if getattr(getattr(exc, "orig", None), "sqlstate", None) == "55P03":
                db.rollback()
                raise JobAdmissionBusy() from None
            raise


def _capacity_predicate():
    candidate_resource = func.upper(func.trim(QueuedJob.resource))
    gpu_count = worker_capacity.occupancy("GPU")
    cpu_count = worker_capacity.occupancy("CPU")
    # Legacy/direct rows are not necessarily normalized by enqueue. Only known
    # resource spellings determine the quota. Unknown queued resources refuse;
    # unknown running work conservatively occupies both quotas until resolved.
    return and_(~worker_capacity.has_hold(QueuedJob.id),
                or_(and_(candidate_resource == "CPU", cpu_count < CPU_SLOTS),
                    and_(candidate_resource == "GPU", gpu_count < GPU_SLOTS)))


def _claim(db: Session, worker_id: str, *, job_id: Optional[int] = None, kinds: Optional[list[str]] = None,
          lease_seconds: int = DEFAULT_LEASE_SECONDS, expected_job: Optional[JobReference] = None) -> Optional[QueuedJob]:
    """Internal row-level primitive; executing callers use claim_execution.

    Selected row-only calls exist in scheduler fault tests. They are not an
    authorized execution interface and must not be used by application callers.
    """
    identity = worker_registry.current()
    if identity is not None and identity.execution_policy == "SUPERVISED" and worker_id != identity.instance_id:
        raise ValueError("SUPERVISED_WORKER_GENERATION_OWNER_REQUIRED")
    try:
        return _claim_eligible(db, worker_id, job_id=job_id, kinds=kinds, lease_seconds=lease_seconds,expected_job=expected_job)
    except (JobAdmissionBusy, worker_registry.WorkerGenerationBusy):
        db.rollback()
        return None


def claim_execution(db: Session, worker_id: str, *, job_id: Optional[int] = None,
                    kinds: Optional[list[str]] = None, lease_seconds: int = DEFAULT_LEASE_SECONDS,
                    expected_job: Optional[JobReference] = None) -> Optional[ClaimedExecution]:
    """Same canonical claim, paired with its immutable execution authority.

    The pair must cross caller commits/refreshes together. The ORM reference can
    be reused by its session; the captured identity cannot change with it.
    """
    if job_id is not None and not isinstance(expected_job,JobReference):raise JobLeaseLost("JOB_REFERENCE_REQUIRED")
    if expected_job is not None and job_id != expected_job.job_id:raise JobLeaseLost("JOB_REFERENCE_MISMATCH")
    job = _claim(db,worker_id,job_id=job_id,kinds=kinds,lease_seconds=lease_seconds,expected_job=expected_job)
    if job is not None and expected_job is not None and claim_identity(job).reference != expected_job:
        raise JobLeaseLost("JOB_REFERENCE_REVOKED")
    if job is None and expected_job is not None:
        refresh_job(db,expected_job)
        release_connection(db)
    return ClaimedExecution(job,claim_identity(job)) if job is not None else None


def _claim_eligible(db: Session, worker_id: str, *, job_id: Optional[int], kinds: Optional[list[str]],
                    lease_seconds: int, expected_job: Optional[JobReference]) -> Optional[QueuedJob]:
    reap_expired(db)
    if not memory_admission.check()["allowed"]:
        release_connection(db)
        return None
    _lock_claim_transaction(db)
    query = db.query(QueuedJob.id, QueuedJob.resource, QueuedJob.job_identity).filter(
        QueuedJob.status == "QUEUED", QueuedJob.cancel_requested.is_(False), _capacity_predicate(),
        QueuedJob.job_identity.is_not(None), QueuedJob.job_identity != "",
        worker_registry.claim_predicate(db, QueuedJob.kind),
        or_(QueuedJob.not_before.is_(None), QueuedJob.not_before <= now()))
    if job_id is not None:
        query = query.filter(QueuedJob.id == job_id)
    if expected_job is not None:
        query = query.filter(QueuedJob.job_identity == expected_job.nonce)
    if kinds is not None:
        query = query.filter(QueuedJob.kind.in_(kinds))
    candidates = query.order_by(QueuedJob.id).limit(20).all()
    # End preliminary reads/coordination before any filesystem memory probe.
    # The UPDATE rechecks capacity under fresh coordination on both backends.
    db.commit()
    for candidate_id, _resource, candidate_nonce in candidates:
        measured_at = time.monotonic()
        memory_state = memory_admission.check()
        if not memory_state["allowed"]:
            db.commit()  # no attempt/state change; release the coordination lock
            return None
        _lock_claim_transaction(db)
        if not worker_registry.lock_claim_generation(db):
            db.commit()
            return None
        if memory_state.get("enabled", True) and time.monotonic() - measured_at > memory_admission.MAX_SNAPSHOT_AGE_SECONDS:
            db.commit()
            return None  # do not use a stale snapshot after a coordination wait
        timestamp = now()
        identity = worker_registry.current()
        # Distinct for every supervised attempt, even if a deleted numeric job
        # ID and attempt number are later reused by this same generation.
        execution_owner = (f"{identity.instance_id}:{uuid.uuid4()}" if identity is not None
                           and identity.execution_policy == "SUPERVISED" else worker_id)
        claimed = db.execute(
            update(QueuedJob).where(QueuedJob.id == candidate_id, QueuedJob.status == "QUEUED",
                                    QueuedJob.job_identity == candidate_nonce,
                                    QueuedJob.cancel_requested.is_(False), _capacity_predicate(),
                                    worker_registry.claim_predicate(db, QueuedJob.kind),
                                    or_(QueuedJob.not_before.is_(None), QueuedJob.not_before <= timestamp))
            .values(status="RUNNING", lease_owner=execution_owner, lease_expires_at=timestamp + timedelta(seconds=lease_seconds),
                    execution_token=str(uuid.uuid4()),
                    handler_entry_pending=True if identity is not None and identity.execution_policy == "DIRECT" else None,
                    attempts=QueuedJob.attempts + 1, started_at=timestamp, progress=0,
                    worker_instance_id=worker_registry.current().instance_id if worker_registry.current() else None)
            .returning(QueuedJob.attempts, QueuedJob.resource, QueuedJob.execution_token, QueuedJob.max_attempts)
        )
        claimed_row = claimed.one_or_none()
        attempt_number = claimed_row[0] if claimed_row else None
        if attempt_number is not None and not worker_registry.mark_claimed(db):
            db.rollback()
            return None
        if attempt_number is not None:
            try:
                worker_capacity.reserve_claim(db, candidate_id, attempt_number, claimed_row[1], execution_owner)
            except BaseException:
                db.rollback()
                raise
        db.commit()
        if attempt_number is not None:
            result = db.get(QueuedJob, candidate_id, populate_existing=True)
            release_connection(db)
            if (result is not None and result.status == "RUNNING" and result.lease_owner == execution_owner
                    and result.attempts == attempt_number and result.execution_token == claimed_row[2] and result.job_identity == candidate_nonce):
                result._medtwin_execution_claim = ExecutionClaim(candidate_id,attempt_number,claimed_row[2],execution_owner,
                                                               claimed_row[3],JobReference(candidate_id,candidate_nonce))
                return result
            # This was our committed claim, not ordinary admission deferral.
            # Callers must not refresh a reused ID and serve another result.
            raise JobLeaseLost("JOB_EXECUTION_REVOKED")
    db.commit()  # release an idle connection and any PostgreSQL transaction lock
    return None


def _finish(db: Session, job: QueuedJob, worker_id: str, *, attempt_number: int,
            execution_token: Optional[str], reference: JobReference, **values) -> None:
    # A cancellation committed before this terminal write wins the status race.
    # Existing derived outputs remain preserved for audit rather than deleted.
    desired_status = values["status"]
    token = execution_token
    identifier = _job_id(job)
    if reference.job_id != identifier:raise JobLeaseLost("JOB_REFERENCE_MISMATCH")
    values["status"] = case((QueuedJob.cancel_requested.is_(True), "CANCELLED"), else_=desired_status)
    values["message"] = case((QueuedJob.cancel_requested.is_(True), "Cancelled while running."),
                             else_=values.get("message", QueuedJob.message))
    finished = db.execute(update(QueuedJob).where(QueuedJob.id == identifier, QueuedJob.lease_owner == worker_id,
                                                QueuedJob.job_identity == reference.nonce,
                                                QueuedJob.execution_token == token,
                                                QueuedJob.attempts == attempt_number, QueuedJob.status == "RUNNING")
               .values(lease_owner=None, lease_expires_at=None, finished_at=now(), **values))
    db.commit()
    if finished.rowcount != 1:
        raise JobLeaseLost(f"Job {identifier} attempt {attempt_number} is no longer owned by this execution.")
    # A deletion/replacement after commit must not return another execution's
    # fields, even when the terminal CAS itself succeeded.
    authority = ExecutionClaim(identifier,attempt_number,token,worker_id,0,reference)
    _own_result(db,authority)


def run_claimed(db: Session, job: QueuedJob, worker_id: str, lease_seconds: int = DEFAULT_LEASE_SECONDS,
                *, execution_claim: ExecutionClaim, input_validator=None, source_validator=None) -> QueuedJob:
    """Runs a job this worker has claimed and records the outcome."""
    context = JobContext(db, job, worker_id, lease_seconds, execution_claim=execution_claim,
                         input_validator=input_validator,source_validator=source_validator)
    attempt_number = context.attempt_number
    # Entry faults precede handler execution. Let database faults propagate to
    # the worker's bounded infrastructure backoff instead of terminally failing
    # an untouched job or adopting a successor's attempt token.
    try:
        context.progress(0)
    except JobInputInvalid:
        db.rollback()
        _finish(db, job, worker_id, attempt_number=attempt_number, execution_token=context.execution_token,
                reference=context.claim.reference, status="FAILED", last_error="JOB_INPUT_INVALID")
        release_connection(db)
        return job
    except JobCancelled:
        _finish(db, job, worker_id, attempt_number=attempt_number, execution_token=context.execution_token,
                reference=context.claim.reference,
                status="CANCELLED", message="Cancelled before execution.")
        release_connection(db)
        return job
    bind = db.get_bind()
    # A session bound to a single connection (the test fixtures' outer transaction) cannot share it with a thread.
    keeper = _LeaseKeeper(bind, context.job_id, worker_id, lease_seconds, attempt_number, context.execution_token) if isinstance(bind, Engine) else None
    if keeper is not None:
        keeper.start()
    try:
        with performance.capture() as trace:
            started = time.perf_counter()
            with performance.span("handler"):
                try:
                    result = _run_handler(db, job, worker_id, context)
                except (JobLeaseLost,JobExecutionRefused):
                    logger.warning("Job %s: execution authority or input verification refused", context.job_id)
                    raise
                except Exception as exc:
                    # Completion/serialization errors occur outside a handler's
                    # try/except. Persist the real fault rather than crash-loop
                    # and later misreport LEASE_EXPIRED. If the DB is unavailable,
                    # the fenced write may still raise; the worker handles that.
                    db.rollback()
                    message = "JOB_COMPLETION_FAILED"
                    try:
                        _finish(db, job, worker_id, attempt_number=attempt_number, execution_token=context.execution_token,
                                reference=context.claim.reference,
                                status="FAILED", last_error=message)
                    except JobLeaseLost:
                        logger.warning("Job %s completion failure belongs to an older attempt", context.job_id)
                        raise
                    result = job
        # Fenced update: an expired/reassigned worker cannot overwrite its successor's diagnostics.
        try:
            result = _own_result(db,context.claim)
            existing = dict(result.diagnostics or {})
            attempts = list(existing.get("attempts", []))[-9:]
            attempts.append({"attempt": attempt_number, "status": result.status, "elapsed_ms": round((time.perf_counter()-started)*1000, 3), **trace})
            existing.update({"schema_version": "medtwin.job-diagnostics.v1", "attempts": attempts})
            db.execute(update(QueuedJob).where(QueuedJob.id == context.job_id, QueuedJob.attempts == attempt_number,
                                              QueuedJob.job_identity == context.claim.reference.nonce,
                                              QueuedJob.execution_token == context.execution_token,
                                              or_(QueuedJob.lease_owner == worker_id, QueuedJob.lease_owner.is_(None)))
                       .values(diagnostics=existing))
            db.commit()
            result = _own_result(db,context.claim)
        except SQLAlchemyError as exc:
            db.rollback()
            # Optional timing storage cannot turn an already persisted successful job into a failed computation.
            logger.warning("Job %s timing storage unavailable (%s)", context.job_id, type(exc).__name__)
            # rollback expires ORM fields. Reload before returning a detached
            # result; an ongoing DB outage propagates to worker backoff instead.
            result = _own_result(db,context.claim)
        release_connection(db)
        return result
    finally:
        if keeper is not None:
            keeper.stop()


def _run_handler(db: Session, job: QueuedJob, worker_id: str, context: JobContext) -> QueuedJob:
    if context.inputs is None:  # progress(0) captures the snapshot before any handler runs; refuse rather than assume
        raise JobExecutionRefused("JOB_INPUT_SNAPSHOT_REQUIRED")
    inputs = context.inputs
    try:
        result_ref = HANDLERS[inputs.kind](db, inputs, context)
    except (JobLeaseLost,JobExecutionRefused):
        logger.warning("Job %s: execution lease lost; the current lease holder records the outcome", context.job_id)
        raise
    except JobCancelled:
        _finish(db, job, worker_id, attempt_number=context.attempt_number, execution_token=context.execution_token,
                reference=context.claim.reference,
                status="CANCELLED", message="Cancelled while running.")
    except RetryableJobError as exc:
        db.rollback()
        if context.attempt_number < context.max_attempts:
            timestamp = now()
            retried = db.execute(update(QueuedJob).where(QueuedJob.id == context.job_id, QueuedJob.status == "RUNNING",
                                                        QueuedJob.job_identity == context.claim.reference.nonce,
                                                        QueuedJob.lease_owner == worker_id,
                                                        QueuedJob.execution_token == context.execution_token,
                                                        QueuedJob.attempts == context.attempt_number).values(
                status=case((QueuedJob.cancel_requested.is_(True), "CANCELLED"), else_="QUEUED"),
                lease_owner=None, lease_expires_at=None, last_error="JOB_RETRY_REQUESTED",
                finished_at=case((QueuedJob.cancel_requested.is_(True), timestamp), else_=None),
                not_before=case((QueuedJob.cancel_requested.is_(True), None),
                                else_=timestamp + timedelta(seconds=min(300, 5 * 2 ** context.attempt_number)))))
            db.commit()
            if retried.rowcount != 1:
                raise JobLeaseLost(f"Job {context.job_id} retry is no longer owned by this execution.")
            _own_result(db,context.claim)
        else:
            _finish(db, job, worker_id, attempt_number=context.attempt_number, execution_token=context.execution_token,
                    reference=context.claim.reference,
                    status="FAILED", last_error="JOB_RETRIES_EXHAUSTED")
    except Exception as exc:  # noqa: BLE001 - every failure must be recorded on the job
        failure_ref = _failure_result_ref(exc)
        db.rollback()
        error = "JOB_HANDLER_FAILED"
        finish_values: dict[str, Any] = {"status": "FAILED", "last_error": error}
        if failure_ref is not None:
            finish_values["result_ref"] = failure_ref
        _finish(db, job, worker_id, attempt_number=context.attempt_number, execution_token=context.execution_token,
                reference=context.claim.reference, **finish_values)
    else:
        if not isinstance(result_ref, dict):
            raise ValueError("HANDLER_RESULT_INVALID: expected a JSON object")
        json.dumps(result_ref, allow_nan=False)
        message = "Completed."
        if inputs.kind == "MULTIMODEL_INFERENCE":
            message = {
                "ABSTAIN": "Execution finished; all selected models abstained. No predictions were produced.",
                "ERROR": "Execution finished with model errors. No predictions were produced.",
                "PARTIAL": "Execution finished; only some models produced outputs. Review each model result.",
                "COMPLETED": "Execution finished; all selected models produced outputs awaiting review.",
            }.get(result_ref.get("analysis_status"), message)
        _finish(db, job, worker_id, attempt_number=context.attempt_number, execution_token=context.execution_token,
                reference=context.claim.reference,
                status="SUCCEEDED", progress=100, result_ref=result_ref, message=message)
    return job


def process_next(db: Session, worker_id: str, kinds: Optional[list[str]] = None) -> Optional[QueuedJob]:
    claimed = claim_execution(db, worker_id, kinds=sorted(HANDLERS) if kinds is None else kinds)
    return run_claimed(db,claimed.job,claimed.identity.lease_owner,execution_claim=claimed.identity) if claimed else None


def cancel(db: Session, job: QueuedJob, *, reference: JobReference) -> QueuedJob:
    # Resolve the state in the UPDATE, not from an ORM object read before a
    # concurrent claim/completion. A terminal result is never overwritten.
    queued = QueuedJob.status == "QUEUED"
    if _job_id(job) != reference.job_id:raise JobLeaseLost("JOB_REFERENCE_MISMATCH")
    db.execute(update(QueuedJob).where(QueuedJob.id == reference.job_id, QueuedJob.job_identity == reference.nonce,
                                     QueuedJob.status.in_(ACTIVE)).values(
        status=case((queued, "CANCELLED"), else_=QueuedJob.status), cancel_requested=True,
        finished_at=case((queued, now()), else_=QueuedJob.finished_at),
        message=case((queued, "Cancelled before it started."), else_="Cancellation requested; the worker stops at its next checkpoint.")))
    db.commit()
    return refresh_job(db,reference)
