# Recovering jobs of a DIRECT worker that died during execution

Owner: Claude Code (Codex's tasks reassigned 19 November 2026). Ledger item 4.

## Problem

`artifacts/implementation-2026-11-19/recovery-demo/proof.json` failed. A registered DIRECT worker was killed while job 3 was RUNNING. A replacement worker started, but job 3 stayed RUNNING for the whole 300-second budget.

`job_queue.reap_expired` recovers only two kinds of expired claim:

- legacy claims (no worker instance);
- DIRECT claims that had not yet entered their handler.

Any claim from a registered worker that had entered its handler (or whose entry state is unknown) is kept. A stale heartbeat or an expired lease does not prove the worker has stopped: a suspended or hung process can resume and write a duplicate result.

## Rule

An expired RUNNING claim is recovered only when every condition below holds. Each is checked inside the reaper's existing claim-coordination transaction, and the write is conditional on the exact lease that was checked.

1. The job is RUNNING and its lease has expired.
2. Its worker instance exists, is DIRECT, and its heartbeat is not fresh (older than `FRESH_SECONDS`).
3. The job has no capacity reservation. Supervised and held work keep Codex's gate; no capacity is released here.
4. The lease owner is the canonical `hostname:pid`, and the host is this machine.
5. The worker process is proven gone. Either no process has that PID, or the process now holding the PID was created more than 2 seconds after the worker instance registered (so it is a reused PID). A live process created before registration counts as the worker and blocks recovery. A process whose details are inaccessible also blocks recovery.

The recovered job becomes **FAILED**, or **CANCELLED** if cancellation was requested. It is never automatically re-queued:

- `last_error`: `WORKER_LOST_DURING_EXECUTION`;
- message: the worker stopped while the job was running; retry to run it again.

This meets the condition that a retry cannot duplicate or overwrite a committed result. Any partial result from the lost attempt stays as history. The owner's explicit retry creates a new attempt through the existing idempotent retry path, which adds history and overwrites nothing.

## Not covered

- Workers on another host, or with a custom `--worker-id`: no recovery (unverifiable).
- Orphaned child processes such as external OCR: these cannot write job results. They are not killed here.
- Supervised execution, capacity release, trusted reservation origin and WSL lifetime: unchanged and still gated.

## Results (19 November 2026)

- `backend/app/services/job_queue.py`: `_owner_process_gone` and `_recover_lost_direct` were added; `reap_expired` calls the latter.
- `backend/tests/test_direct_worker_loss_recovery.py`: 10 tests × SQLite, SQLCipher and the owned PostgreSQL container, **30/30 passed**.
- Mutation checks (SQLite): with recovery disabled, 4 tests fail (every positive case); with the process check forced to "gone", 3 tests fail (live original, other host, custom id).
- Queue and worker suites (20 files): 341 passed, 12 failed on a loaded host. The same 14 parametrised cases then passed in all three conditions: as-is, recovery disabled, and memory admission fixed. They are load-sensitive tests (live memory admission and race-sensitivity controls), not caused by this change.
- `scripts/recovery_demonstration.py` was updated to this contract. Workers now start with the canonical `host:pid` identity used by `dev.ps1`, browser QA and docker-compose (the demonstration previously passed custom ids that cannot be verified). Run `artifacts/implementation-2026-11-19/recovery-demo-claude-v2/proof.json`: **VERIFIED**, 11/11 checks.
  - The crashed job ended FAILED with `WORKER_LOST_DURING_EXECUTION` 30.8 s after the kill (the heartbeat freshness window), attempts = 1.
  - One explicit retry completed, and the upload has exactly one analysis run.
  - Cancel/retry idempotency, 87/87 source-linked measurements, restart, encrypted backup/restore and new work after restore still pass.
- The first rerun with the old custom worker ids (`recovery-demo-claude-v1`) failed exactly as the original did. It is kept as evidence that unverifiable identities are not recovered.

## Verification plan

- Unit tests on SQLite, SQLCipher and the owned synthetic PostgreSQL container: a dead PID recovers; a live original process does not; a fresh heartbeat does not; another host does not; a reused PID recovers; cancellation gives CANCELLED; a held job does not recover; and a lease renewed between check and write is not overwritten.
- Re-run `scripts/recovery_demonstration.py` on disposable state; job 3 must reach a terminal state.
- Related queue/worker suites; then a coordinated restart of the local worker to load the code. No schema change.
