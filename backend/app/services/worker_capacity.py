"""Durable holds for supervised attempts; no unverified release operation.

The parent supervisor and shutdown-clearance protocol are not activated yet.
Ordinary direct workers retain their existing contract during preparation.
HELD reservations survive every job outcome, expiry, cancellation and deletion.
"""
from __future__ import annotations

from sqlalchemy import exists, func, or_, select

from app.models.entities import QueuedJob, WorkerCapacityReservation
from app.services import worker_registry


def has_hold(job_id_column):
    hold = WorkerCapacityReservation.__table__.alias("attempt_hold_for_job")
    return exists(select(hold.c.id).where(hold.c.job_id == job_id_column))


def occupancy(resource: str):
    """Count each held attempt once, plus unmatched RUNNING work.

    Mutated resource/attempt/generation metadata cannot hide either the original
    reservation or newly reported work. Unknown resources consume both quotas.
    """
    holds = WorkerCapacityReservation.__table__.alias("physical_capacity_holds")
    running = QueuedJob.__table__.alias("running_resource_jobs")
    matching = WorkerCapacityReservation.__table__.alias("matching_capacity_hold")
    normalized_hold = func.upper(func.trim(holds.c.resource))
    normalized_running = func.upper(func.trim(running.c.resource))
    other = "GPU" if resource == "CPU" else "CPU"
    # There is no verified-clearance ledger yet. Every row remains a hold;
    # changing its diagnostic state label to CLEARED cannot free capacity.
    held_count = select(func.count()).select_from(holds).where(
        or_(normalized_hold.is_(None), normalized_hold != other)
    ).scalar_subquery()
    matched = exists(select(matching.c.id).where(
        matching.c.job_id == running.c.id,
        matching.c.attempt_number == running.c.attempts,
        matching.c.worker_instance_id == running.c.worker_instance_id,
        matching.c.execution_owner == running.c.lease_owner,
        func.upper(func.trim(matching.c.resource)) == normalized_running,
    )).correlate(running)
    running_count = select(func.count()).select_from(running).where(
        running.c.status == "RUNNING", ~matched,
        or_(normalized_running.is_(None), normalized_running != other)
    ).scalar_subquery()
    return held_count + running_count


def reserve_claim(db, job_id: int, attempt_number: int, resource: str, execution_owner: str):
    """Caller owns queue/generation locks; insertion commits with the claim."""
    identity = worker_registry.current()
    if identity is None or identity.execution_policy != "SUPERVISED":
        return
    row = WorkerCapacityReservation(worker_instance_id=identity.instance_id, job_id=job_id,
        original_job_id=job_id, attempt_number=attempt_number, resource=resource, execution_owner=execution_owner,
        state="HELD", acquired_at=worker_registry._clock(db.get_bind()))
    db.add(row)
    db.flush()  # failure rolls back the claim/attempt as well; never execute unreserved work


def held_summary(db):
    rows = db.execute(select(WorkerCapacityReservation.resource, func.count()).group_by(WorkerCapacityReservation.resource)).all()
    pending = db.execute(select(func.count()).select_from(WorkerCapacityReservation).outerjoin(
        QueuedJob, QueuedJob.id == WorkerCapacityReservation.job_id
    ).where(or_(
        QueuedJob.id.is_(None), QueuedJob.status != "RUNNING",
        QueuedJob.attempts != WorkerCapacityReservation.attempt_number,
        QueuedJob.worker_instance_id.is_(None), QueuedJob.worker_instance_id != WorkerCapacityReservation.worker_instance_id,
        QueuedJob.lease_owner != WorkerCapacityReservation.execution_owner,
        QueuedJob.lease_owner.is_(None), QueuedJob.lease_expires_at.is_(None),
        QueuedJob.lease_expires_at < worker_registry._clock(db.get_bind()),
        func.upper(func.trim(QueuedJob.resource)) != func.upper(func.trim(WorkerCapacityReservation.resource)),
        WorkerCapacityReservation.state.is_(None), WorkerCapacityReservation.state != "HELD",
    ))).scalar_one()
    return {"held_attempts": sum(count for _, count in rows), "awaiting_shutdown_clearance": pending,
            "resources": sorted({item for resource, _ in rows for item in (
                [resource.strip(" ").upper()] if isinstance(resource, str) and resource.strip(" ").upper() in {"CPU", "GPU"}
                else ["CPU", "GPU"])}),
            "scope": "DURABLE_PHYSICAL_HOLDS_NOT_JOB_OUTCOMES", "automatic_release": False}
