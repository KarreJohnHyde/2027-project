"""MedTwin background worker: processes the durable job queue.

    python -m app.worker            run until stopped (Ctrl+C / SIGTERM)
    python -m app.worker --drain    process currently eligible jobs, then exit
    python -m app.worker --once     process at most one job, then exit

Run from the backend directory with the same environment as the API
(DATABASE_URL, UPLOAD_DIR, storage-encryption keys). Several workers may share
one queue; database claims are limited by MEDTWIN_CPU_SLOTS and MEDTWIN_GPU_SLOTS. Physical zombie
process shutdown requires separate process supervision.
"""

from __future__ import annotations

import argparse
import logging
import signal
import sys
import time

logger = logging.getLogger("medtwin.worker")


def main(argv: list[str] | None = None) -> int:
    stopping = False

    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True
        logger.info("stop requested; finishing the current job")

    # Installed before the model stack is imported and migrations run (several seconds): a
    # container stopped during start-up must still exit cleanly, and as PID 1 the process
    # would otherwise ignore SIGTERM until then.
    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--once", action="store_true")
    mode.add_argument("--drain", action="store_true")
    parser.add_argument("--poll-seconds", type=float, default=1.0)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--kinds", help="Comma-separated job kinds to accept (default: all).")
    selection.add_argument("--workload", choices=["all", "documents", "inference"], default="all",
                           help="Separate document/input processing from model jobs; use one inference consumer per GPU.")
    parser.add_argument("--worker-id", default=None)
    args = parser.parse_args(argv)
    kinds = None
    if args.kinds is not None:
        kinds = [kind.strip() for kind in args.kinds.split(",")]
        if not kinds or any(not kind for kind in kinds):
            parser.error("--kinds requires nonempty comma-separated registered job names")
    if not 0.05 <= args.poll_seconds <= 30:
        parser.error("--poll-seconds must be between 0.05 and 30 seconds")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    from app.services.native_runtime import configure_native_threads
    native_budget = configure_native_threads()
    if args.workload == "documents":
        import os
        os.environ["CUDA_VISIBLE_DEVICES"] = "-1"

    from app.database import Base, SessionLocal, engine
    from app.migrations import require_approved_migrations, run_migrations
    from app.services import job_handlers  # noqa: F401 - registers handlers
    from app.services import job_queue, torch_runtime, upload_store, worker_registry
    from sqlalchemy.exc import SQLAlchemyError
    if kinds is not None and set(kinds)-set(job_queue.HANDLERS):
        parser.error("--kinds contains an unregistered job name")
    if args.workload == "documents": kinds = ["UPLOAD_ANALYSIS"]
    elif args.workload == "inference": kinds = sorted(set(job_queue.HANDLERS)-{"UPLOAD_ANALYSIS"})
    elif kinds is None: kinds = sorted(job_queue.HANDLERS)

    worker_id = args.worker_id or job_queue.default_worker_id()
    require_approved_migrations(engine)  # before create_all, so a refused start changes nothing
    Base.metadata.create_all(bind=engine)
    run_migrations(engine)
    removed = upload_store.startup_cleanup()
    logger.info("worker %s started (kinds=%s, stale plaintext entries removed=%d, inference threads=%s)", worker_id, kinds,
                removed, torch_runtime.describe()["intra_op_threads"])
    logger.info("BLAS/OpenMP startup defaults: %s", native_budget)

    try:
        presence = worker_registry.Presence(engine, kinds)
    except SQLAlchemyError as exc:
        logger.error("worker registration unavailable (%s)", type(exc).__name__)
        return 2
    exit_code = 2
    try:
        presence.start()
        with worker_registry.claiming_as(presence.identity):
            exit_code = _consume(args, worker_id, kinds, presence, lambda: stopping)
        return exit_code
    finally:
        presence.close(faulted=exit_code != 0)


def _consume(args, worker_id, kinds, presence, stopping) -> int:
    from app.database import SessionLocal
    from app.services import job_queue
    from sqlalchemy.exc import SQLAlchemyError

    processed = 0
    database_failures = 0
    while not stopping():
        try:
            if presence.lost.is_set():
                logger.error("worker generation lost availability; refusing further claims")
                return 2
            with SessionLocal() as db:
                revoked = False
                try:
                    job = job_queue.process_next(db, worker_id, kinds)
                except job_queue.JobLeaseLost:
                    # The handler and lease keeper have stopped. Do not reload
                    # or log a potentially reused row, nor replay that work.
                    revoked = True
                    job = None
                    logger.info("execution ownership revoked; no completion written")
                # Resolve ORM fields while the session is still open and inside
                # the database-fault boundary. Never log raw handler/SQL errors.
                job_snapshot = None if job is None else (job.id, job.kind, job.status, bool(job.last_error))
            if (job_snapshot is not None or revoked) and not presence.state("IDLE"):
                logger.error("worker generation lost availability; refusing further claims")
                return 2
        except SQLAlchemyError as exc:
            database_failures += 1
            # Avoid SQL/parameters/credentials in logs. A Session context rolls
            # back before the next bounded attempt; no medical output is inferred.
            logger.error("queue database operation failed (%s), consecutive failures=%s", type(exc).__name__, database_failures)
            if args.once or args.drain or database_failures >= 5:
                return 2
            time.sleep(min(30, 2 ** database_failures))
            continue
        database_failures = 0
        if revoked:
            processed += 1
            if args.once:
                break
            continue
        if job_snapshot is not None:
            processed += 1
            logger.info("job %s %s -> %s (error_recorded=%s)", *job_snapshot)
            if args.once:
                break
            continue
        if args.once or args.drain:
            break
        time.sleep(args.poll_seconds)
    logger.info("worker %s exiting after %d job(s)", worker_id, processed)
    return 0


if __name__ == "__main__":
    sys.exit(main())
