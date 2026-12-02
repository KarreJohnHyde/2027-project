# Load and failure evidence plan

The acceptance target is reliable behavior at a measured, published operating envelope. Unit/browser pass counts do not establish that envelope. Tests must use disposable storage and synthetic or approved public sources, retain current correctness assertions/deadlines, and record the exact source manifest and command exit status.

## Baselines and contention

Run the complete Python and browser suites separately first. Then measure supported workloads at **1, 4, 8, 16 and 32 concurrent users**. Keep the normal local application and user records outside the test stack. Record the machine, versions, actual worker count, native threads, database/pool settings, queue slots and batch sizes.

| Workload | Required observations |
| --- | --- |
| Sign-in, case list and source navigation | Actual success/failure counts; p50/p95/p99 latency; authorization/case isolation; cold start. |
| Report upload, extraction, review and export | Completed persisted output and original hash parity; source links, dates, negation, intervals and units; restart/reload; cancellation and duplicate submission. |
| Approved CPU image/volume inference | Queue wait and end-to-end latency; output/source/geometry identity; applicability refusals; no failure relabelled as a medical negative. |
| Queue contention | Independent connections/processes claim distinct rows under one global slot; active capacity invariant; CPU progress when GPU capacity is full; no attempts consumed while deferred. GPU-labelled queue tests execute no GPU handler. |
| Large source and viewer activity | Input-size/refusal behavior, RAM, source preservation, GLB/4D rendering and reconnect; browser console and visual assertions. |
| DB and resource pressure | Peak connections/hold time/timeouts, RAM/VRAM peaks, queue wait, native thread counts, health responsiveness and recoverability. |

`scripts/db_pool_stress.py` is an existing disposable-stack probe, not a complete all-workflow load claim. Use explicit bounded parameters; do not start its default CPU burner count casually on the workstation. The three-crash GPU-training hold remains active. Telemetry cannot lift it.

## Fault controls

Inject interrupted workers and expired leases, heartbeat/claim races, cancellation during compute, duplicate submissions, bounded archive/decompression failures, unavailable optional ML, exhausted connection capacity, browser reconnect and restart. Verify a single canonical result, bounded retries, no stale-worker overwrite, no lost original records, and explicit failure/refusal states. Record unsuccessful attempts alongside successful ones.

The M0 queue probe used two independent SQLite sessions, a controlled pre-update barrier and synthetic GPU-labelled rows. It claimed two jobs under a one-slot limit; zero handlers/GPU computations ran. Preserve that failure receipt and require the same invariant to pass after the repair.

PostgreSQL must be tested with an explicitly disposable local database; a mocked SQL compiler or skipped smoke test is insufficient. Single-statement capacity checks rely on SQLite write serialization. PostgreSQL requires transaction coordination and a fresh READ COMMITTED statement snapshot. References: [SQLite isolation](https://www.sqlite.org/isolation.html), [PostgreSQL transaction isolation](https://www.postgresql.org/docs/current/transaction-iso.html), [transaction advisory locks](https://www.postgresql.org/docs/current/functions-admin.html#FUNCTIONS-ADVISORY-LOCKS).

## Acceptance and reporting

Publish all latency distributions, failures, timeouts, refusals, resource peaks and the tested workload mix. No unsupported concurrency claim follows from a read-only request loop. No deadline relaxation, hidden retry or test exclusion can turn a failure into a pass. Hardware instability, CUDA errors or memory exhaustion stop the experiment without automatic training retries. Independent Claude review must state whether it actually reproduced a run or only inspected code.
