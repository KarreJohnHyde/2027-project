"""Fenced process-generation availability for the existing durable queue.

Database-server time owns freshness. Heartbeats show presence, not task progress,
model quality, process containment, external-runtime exit or physical capacity.
There is deliberately no TTL-based reservation release or restart operation.
"""
from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import timedelta
import hashlib
import json
import logging
import re
import secrets
import threading
import time
import uuid

from sqlalchemy import and_, exists, func, or_, select, update
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.models.entities import QueuedJob, WorkerInstance

logger = logging.getLogger(__name__)
HEARTBEAT_SECONDS = 5
FRESH_SECONDS = 30
CANONICAL_KINDS = (
    "UPLOAD_ANALYSIS", "RESEARCH_SERIES_INFERENCE", "CT_ORGAN_SEGMENTATION",
    "VIDEO_FRAME_ANALYSIS", "RESEARCH_MODEL_INFERENCE", "MULTIMODEL_INFERENCE",
    "RESEARCH_SHADOW_PREDICTION",
)
LIVE_STATES = ("IDLE", "BUSY")
_KIND = re.compile(r"[A-Z][A-Z0-9_]{0,47}\Z")


class WorkerGenerationBusy(Exception):
    """Bounded metadata-row lock wait expired without claiming or computing."""


def _kinds(value) -> tuple[str, ...]:
    if not isinstance(value, (tuple, list)) or not 1 <= len(value) <= 128:
        raise ValueError("WORKER_REGISTERED_KINDS_REQUIRED")
    if any(not isinstance(kind, str) or not _KIND.fullmatch(kind) for kind in value):
        raise ValueError("WORKER_REGISTERED_KINDS_REQUIRED")
    return tuple(sorted(set(value)))


def _digest(kinds) -> str:
    return hashlib.sha256(json.dumps(list(kinds), separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Identity:
    instance_id: str
    kinds: tuple[str, ...]
    token: str = field(repr=False)
    execution_policy: str = "DIRECT"

    @property
    def token_sha256(self):
        return hashlib.sha256(self.token.encode()).hexdigest()


_current: ContextVar[Identity | None] = ContextVar("worker_instance", default=None)


@contextmanager
def claiming_as(identity: Identity):
    token = _current.set(identity)
    try:
        yield
    finally:
        _current.reset(token)


def current() -> Identity | None:
    return _current.get()


def _clock(bind):
    # PostgreSQL CURRENT_TIMESTAMP is frozen at transaction start. Freshness
    # must advance while a claim waits for coordination/row locks.
    if bind.dialect.name == "postgresql":
        return func.timezone("UTC", func.clock_timestamp())
    return func.current_timestamp()


def _fresh(bind):
    if bind.dialect.name == "sqlite":
        cutoff = func.datetime("now", f"-{FRESH_SECONDS} seconds")
    elif bind.dialect.name == "postgresql":
        cutoff = _clock(bind) - timedelta(seconds=FRESH_SECONDS)
    else:
        raise RuntimeError("WORKER_REGISTRY_DATABASE_UNSUPPORTED")
    return and_(WorkerInstance.heartbeat_at >= cutoff,
                WorkerInstance.heartbeat_at <= _clock(bind))


def _owned(identity):
    return and_(WorkerInstance.id == identity.instance_id,
                WorkerInstance.token_sha256 == identity.token_sha256,
                WorkerInstance.kinds_sha256 == _digest(identity.kinds),
                WorkerInstance.execution_policy == identity.execution_policy)


def register(engine, kinds, *, execution_policy="DIRECT") -> Identity:
    if execution_policy not in {"DIRECT", "SUPERVISED"}:
        raise ValueError("WORKER_EXECUTION_POLICY_INVALID")
    kinds = _kinds(kinds)
    identity = Identity(str(uuid.uuid4()), kinds, secrets.token_hex(32), execution_policy)
    with Session(engine) as db:
        db.add(WorkerInstance(id=identity.instance_id, token_sha256=identity.token_sha256,
                             kinds_sha256=_digest(kinds), supported_kinds=list(kinds), state="IDLE",
                             execution_policy=execution_policy,
                             started_at=_clock(engine), heartbeat_at=_clock(engine)))
        db.commit()
    return identity


def pulse(engine, identity: Identity, state: str | None = None) -> bool:
    if state is not None and state not in LIVE_STATES:
        raise ValueError("WORKER_LIVE_STATE_REQUIRED")
    values = {"heartbeat_at": _clock(engine)}
    if state is not None:
        values["state"] = state
    with Session(engine) as db:
        changed = db.execute(update(WorkerInstance).where(
            _owned(identity), WorkerInstance.state.in_(LIVE_STATES), _fresh(engine)
        ).values(**values))
        db.commit()
        return changed.rowcount == 1


def stop(engine, identity: Identity, faulted: bool = False) -> bool:
    # A stale generation may retire itself but can never revive itself.
    with Session(engine) as db:
        changed = db.execute(update(WorkerInstance).where(
            _owned(identity), WorkerInstance.state.in_(LIVE_STATES)
        ).values(state="FAULTED" if faulted else "STOPPED", stopped_at=_clock(engine)))
        db.commit()
        return changed.rowcount == 1


def claim_predicate(db: Session, kind_column):
    identity = current()
    if identity is None:
        return True  # existing inline/legacy entrypoints retain their contract
    return and_(kind_column.in_(identity.kinds), exists(select(WorkerInstance.id).where(
        _owned(identity), WorkerInstance.state.in_(LIVE_STATES), _fresh(db.get_bind())
    )))


def lock_claim_generation(db: Session) -> bool:
    """Serialize a PostgreSQL claim with retirement of this same generation.

    SQLite's final UPDATE evaluates the predicate under its writer lock. On
    PostgreSQL an EXISTS read alone would not lock the instance against stop().
    Caller holds queue coordination first and commits without doing compute.
    """
    identity = current()
    if identity is None or db.get_bind().dialect.name != "postgresql":
        return True
    try:
        return db.execute(select(WorkerInstance.id).where(
            _owned(identity), WorkerInstance.state.in_(LIVE_STATES), _fresh(db.get_bind())
        ).with_for_update()).scalar_one_or_none() is not None
    except SQLAlchemyError as exc:
        if getattr(getattr(exc, "orig", None), "sqlstate", None) == "55P03":
            db.rollback()
            raise WorkerGenerationBusy() from None
        raise


def mark_claimed(db: Session) -> bool:
    """Inside the successful queue-claim transaction; idle polls never write."""
    identity = current()
    if identity is None:
        return True
    changed = db.execute(update(WorkerInstance).where(
        _owned(identity), WorkerInstance.state.in_(LIVE_STATES)
    ).values(state="BUSY", heartbeat_at=_clock(db.get_bind())))
    return changed.rowcount == 1


def availability(db: Session, *, mode: str, cpu_slots: int, gpu_slots: int) -> dict:
    from app.services import worker_capacity
    base = {"scope": "WORKER_PRESENCE_NOT_TASK_PROGRESS_OR_MODEL_VALIDATION",
            "freshness_seconds": FRESH_SECONDS,
            "paused_resources": [name for name, count in (("CPU", cpu_slots), ("GPU", gpu_slots)) if count == 0]}
    # A legacy consumer writing after migration can omit the new column. Never
    # silently strand those rows or mint identities during a readiness request.
    invalid_identity = db.execute(select(QueuedJob.id).where(or_(
        QueuedJob.job_identity.is_(None), QueuedJob.job_identity == ""
    )).limit(1)).first() is not None
    base["unverified_job_identity_present"] = invalid_identity
    retained = db.execute(select(QueuedJob.resource, func.count()).where(
        QueuedJob.status == "RUNNING", QueuedJob.worker_instance_id.is_not(None),
        or_(QueuedJob.lease_owner.is_(None), QueuedJob.lease_expires_at.is_(None),
            QueuedJob.lease_expires_at < _clock(db.get_bind()))
    ).group_by(QueuedJob.resource)).all()
    base["retained_expired_claims"] = sum(count for _, count in retained)
    base["capacity_reservations"] = worker_capacity.held_summary(db)
    base["recovery_required_resources"] = sorted({
        item for resource, _ in retained
        for item in ([resource.strip().upper()] if isinstance(resource, str) and resource.strip().upper() in {"CPU", "GPU"}
                     else ["CPU", "GPU"])
    })
    recovery_required = invalid_identity or base["retained_expired_claims"] > 0 or base["capacity_reservations"]["awaiting_shutdown_clearance"] > 0
    if base["capacity_reservations"]["awaiting_shutdown_clearance"]:
        base["recovery_required_resources"] = sorted(set(base["recovery_required_resources"]).union(base["capacity_reservations"]["resources"]))
    if mode == "inline":
        return {**base, "ready": not recovery_required, "optional": True,
                "status": "RECOVERY_REQUIRED" if recovery_required else "INLINE_WORKER_NOT_REQUIRED"}
    rows = db.execute(select(WorkerInstance.supported_kinds, WorkerInstance.kinds_sha256).where(
        WorkerInstance.state.in_(LIVE_STATES), _fresh(db.get_bind())
    ).limit(1025)).all()
    if len(rows) > 1024:
        return {**base, "ready": False, "status": "WORKER_REGISTRY_SCAN_BOUND_EXCEEDED"}
    covered, valid_count = set(), 0
    for kinds, digest in rows:
        try:
            kinds = _kinds(kinds)
        except ValueError:
            continue
        if _digest(kinds) != digest:
            continue
        covered.update(kinds)
        valid_count += bool(set(kinds).intersection(CANONICAL_KINDS))
    missing = sorted(set(CANONICAL_KINDS) - covered)
    paused = cpu_slots == 0 and gpu_slots == 0
    status = ("RECOVERY_REQUIRED" if recovery_required else "CAPACITY_PAUSED" if paused else "WORKER_UNAVAILABLE_OR_INCOMPATIBLE" if missing
              else "READY_PARTIAL_CAPACITY_PAUSE" if base["paused_resources"] else "READY")
    return {**base, "ready": not missing and not paused and not recovery_required, "status": status,
            "fresh_compatible_instances": valid_count, "missing_kinds": missing}


class Presence:
    """One generation, short independent heartbeat transactions, no auto revival."""

    def __init__(self, engine, kinds, *, execution_policy="DIRECT"):
        self.engine = engine
        self.identity = register(engine, kinds, execution_policy=execution_policy)
        self.lost = threading.Event()
        self.stopping = threading.Event()
        self.thread = threading.Thread(target=self._heartbeat, name="worker-presence", daemon=True)

    def start(self):
        self.thread.start()

    def _heartbeat(self):
        first_error_at = None
        while not self.stopping.wait(HEARTBEAT_SECONDS):
            try:
                if pulse(self.engine, self.identity):
                    first_error_at = None
                    continue
            except Exception as exc:
                logger.error("worker presence unavailable (%s)", type(exc).__name__)
                if first_error_at is None:
                    first_error_at = time.monotonic()
                if time.monotonic()-first_error_at < FRESH_SECONDS:
                    continue  # bounded metadata retries; SQL freshness still prevents revival/claims
            self.lost.set()
            return

    def state(self, value):
        if self.lost.is_set() or not pulse(self.engine, self.identity, value):
            self.lost.set()
            return False
        return True

    def close(self, faulted=False):
        self.stopping.set()
        if self.thread.is_alive():
            self.thread.join(timeout=1)
        try:
            stop(self.engine, self.identity, faulted=faulted or self.lost.is_set())
        except Exception as exc:
            logger.error("worker retirement unavailable (%s)", type(exc).__name__)
