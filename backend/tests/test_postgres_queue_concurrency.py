"""Synthetic queue invariants on an explicitly disposable PostgreSQL database."""
from concurrent.futures import ThreadPoolExecutor
import os
import secrets
import threading

import pytest
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from app.database import Base
from app.models.entities import QueuedJob
from app.services import job_queue
from sqlalchemy.engine import make_url

URL = os.getenv("MEDTWIN_TEST_POSTGRES_URL", "").strip()
pytestmark = pytest.mark.skipif(not URL, reason="MEDTWIN_TEST_POSTGRES_URL is not set")


@pytest.fixture
def pg_queue():
    if not URL:
        pytest.skip("MEDTWIN_TEST_POSTGRES_URL is not set")
    if make_url(URL).host not in {"127.0.0.1", "localhost", "::1"} and os.getenv("MEDTWIN_TEST_POSTGRES_DISPOSABLE") != "1":
        pytest.fail("Non-loopback PostgreSQL requires explicit disposable-database attestation")
    schema = "synthetic_queue_"+secrets.token_hex(6)
    admin = create_engine(URL)
    with admin.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {schema}"))
    engine = create_engine(URL, connect_args={"options": f"-csearch_path={schema}"})
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        engine.dispose()
        with admin.begin() as connection:
            connection.execute(text(f"DROP SCHEMA {schema} CASCADE"))
        admin.dispose()


@pytest.mark.parametrize("slots", [1, 2])
def test_real_postgres_serializes_capacity_and_releases_locks(pg_queue, monkeypatch, slots):
    monkeypatch.setattr(job_queue, "GPU_SLOTS", slots)
    with Session(pg_queue) as db:
        db.add_all([QueuedJob(kind="SYNTHETIC_NO_GPU", resource="GPU", payload={}) for _ in range(4)])
        db.commit()
        identifiers = [row.id for row in db.query(QueuedJob)]
    barrier = threading.Barrier(4, timeout=10)
    seen = set(); mutex = threading.Lock()
    def align_locks(connection, cursor, statement, parameters, context, executemany):
        if "pg_advisory_xact_lock(" in statement:
            identity = threading.get_ident()
            with mutex:
                first = identity not in seen; seen.add(identity)
            if first: barrier.wait()
        if statement.startswith("UPDATE queued_jobs SET") and "started_at=" in statement:
            statement = statement.replace(" RETURNING ", " AND (SELECT true FROM pg_sleep(0.25)) RETURNING ")
        return statement, parameters
    event.listen(pg_queue, "before_cursor_execute", align_locks, retval=True)
    def claim_one(identifier):
        # Reserve the physical connection for this assertion, so another worker
        # cannot check it out and legitimately acquire a new lock under its PID.
        with pg_queue.connect() as connection, Session(bind=connection) as db:
            backend_pid = db.execute(text("SELECT pg_backend_pid()")).scalar_one()
            row = job_queue._claim(db, f"synthetic-{identifier}", job_id=identifier)
            assert not db.in_transaction()
            with pg_queue.connect() as observer:
                held = observer.execute(text("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND pid=:owner_pid"),
                                        {"owner_pid":backend_pid}).scalar_one()
                assert held == 0
            return row.id if row else None
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            claimed = list(pool.map(claim_one, identifiers))
    finally:
        event.remove(pg_queue, "before_cursor_execute", align_locks)
    with Session(pg_queue) as db:
        assert db.query(QueuedJob).filter_by(status="RUNNING").count() == slots
        assert sum(identifier is not None for identifier in claimed) == slots
        # pg_locks is cluster-visible. Identical keys in a DIFFERENT database
        # are independent locks, so do not attribute another run's locks to us.
        active_locks = db.execute(text("SELECT count(*) FROM pg_locks WHERE locktype='advisory' AND classid=:namespace AND objid=:resource "
                                      "AND database=(SELECT oid FROM pg_database WHERE datname=current_database())"),
                                 {"namespace":job_queue._CLAIM_LOCK_NAMESPACE,"resource":job_queue._CLAIM_LOCK_RESOURCE}).scalar_one()
        assert active_locks == 0


def test_real_postgres_rejects_repeatable_snapshot_before_claim(pg_queue):
    with pg_queue.connect().execution_options(isolation_level="REPEATABLE READ") as connection, Session(bind=connection) as db:
        with pytest.raises(RuntimeError, match="JOB_QUEUE_REQUIRES_READ_COMMITTED"):
            job_queue._claim(db, "synthetic-rejected")
        assert not db.in_transaction()


@pytest.mark.parametrize("broken_lock", ["none", "shared"])
def test_real_postgres_negative_controls_expose_mvcc_overbooking(pg_queue, monkeypatch, broken_lock):
    """Sensitivity control: a count UPDATE alone/shared lock must actually fail."""
    monkeypatch.setattr(job_queue, "GPU_SLOTS", 1)
    def unsafe_lock(db):
        if broken_lock == "shared":
            db.execute(text("SELECT pg_advisory_xact_lock_shared(:namespace,:resource)"),
                       {"namespace":job_queue._CLAIM_LOCK_NAMESPACE,"resource":job_queue._CLAIM_LOCK_RESOURCE})
    monkeypatch.setattr(job_queue, "_lock_claim_transaction", unsafe_lock)
    with Session(pg_queue) as db:
        db.add_all([QueuedJob(kind="SYNTHETIC_NO_GPU", resource="GPU", payload={}) for _ in range(4)])
        db.commit(); identifiers = [row.id for row in db.query(QueuedJob)]
    barrier = threading.Barrier(4, timeout=10)
    def overlap_statement_snapshots(connection, cursor, statement, parameters, context, executemany):
        if statement.startswith("UPDATE queued_jobs SET") and "started_at=" in statement:
            barrier.wait()
            # Statement snapshot is established before this server-side pause.
            # All four statements therefore retain the same empty occupancy.
            statement = statement.replace(" RETURNING ", " AND (SELECT true FROM pg_sleep(0.25)) RETURNING ")
        return statement, parameters
    event.listen(pg_queue, "before_cursor_execute", overlap_statement_snapshots, retval=True)
    def claim_one(identifier):
        with Session(pg_queue) as db:
            job_queue._claim(db, f"synthetic-{identifier}", job_id=identifier)
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(claim_one, identifiers))
    finally:
        event.remove(pg_queue, "before_cursor_execute", overlap_statement_snapshots)
    with Session(pg_queue) as db:
        assert db.query(QueuedJob).filter_by(status="RUNNING").count() > 1, "Control must expose the unsafe design"
