# Next M1 repair: CPU and memory admission

Historical work order from 2026-11-17. CPU quotas, dispatch-time memory admission and recoverable inline resume are now implemented; see [the 2026-11-18 repair and verification record](../2026-11-18/CPU_MEMORY_ADMISSION.md). Full combined checks and local activation are in progress. The observations below describe the pre-repair source, not current behavior. The mixed-workload envelope, hard memory limits and physical worker supervision remain open.

## Current source finding

`job_queue._gpu_capacity_predicate()` admits every recognized CPU row without a CPU quota. Its fail-closed normalization, SQLite atomic update and PostgreSQL exclusive transaction lock protect GPU claim capacity; they do not bound CPU jobs or process memory. `/system/readiness` deliberately reports `cpu_jobs: NOT_BOUNDED_BY_QUEUE`. Startup BLAS/OpenMP defaults and per-calling-thread Torch limits do not bound all native libraries or large allocations.

The corrected 1/4/8/16/32-client measurements exercised reads on a single synthetic account/case. They cannot choose a safe OCR/inference concurrency limit, predict peak model/input memory or prove independent-user throughput. Do not relabel those measurements as mixed-workload acceptance.

## Proposed narrow implementation and controls

1. Add explicit CPU admission alongside GPU admission under the same database coordination. Configuration must distinguish a deliberate zero-slot pause from invalid values, and invalid configuration must refuse rather than imply unlimited work. Preserve queued rows and attempts when capacity is unavailable.
2. Keep resource spellings normalized and legacy malformed values conservative. Test real independent SQLite/PostgreSQL sessions and processes at one/two slots, concurrent cancellation/reaping, and CPU/GPU head-of-line blocking in both directions. Include a broken/no-lock sensitivity control.
3. Publish the actual configured admission scope in readiness. A job-count limit is not a RAM reservation or process-level memory ceiling. Model/input-specific estimates need measured evidence; do not invent them from checkpoint file size.
4. Measure approved CPU document and image/volume controls separately before mixing loads. Bound duration, input size and host available-memory floor; stop the owned test processes on instability or exhaustion. Do not execute GPU training or silently repeat failed experiments.
5. Design worker-process supervision separately from database lease ownership. A lease fence prevents stale result commits but cannot terminate a stuck native process or release its physical GPU allocation. Do not reclaim physical capacity solely because a lease expired.

## Acceptance remains open

Scoped unit/race checks and independent review must precede a final combined-source suite and the bounded mixed-workload envelope. Rights/quality gates, original checkpoints, records, synthetic test isolation and the three-crash GPU-training hold remain unchanged.
