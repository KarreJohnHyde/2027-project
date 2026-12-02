# Bounded independent-user CPU workflow measurements

These are local software workload controls, not clinical accuracy, a longitudinal cohort, sustained capacity, a production UI retry rollout or full M1 acceptance. The canonical source snapshot is `6b9b43ad6bf130e35cb09208372cac42d7b8ab7e71c8f271f7db6c11b62cd0cd` (1,001 files).

## Workload and isolation

A fresh SQLCipher database and encrypted upload store lived in an owned temporary directory. Actual `pysqlcipher`, `PRAGMA cipher_version` and a non-plaintext database header were verified. Distinct provisioned synthetic accounts created distinct private cases. Each workflow uploaded a synthetic text report, completed document extraction, reviewed a finding, uploaded the same existing public fetal-plane control, completed frozen-model CPU classification, exported an annotation snapshot, checked both original downloads byte for byte and checked authorization refusals. Final case upload lists contained exactly two expected rows. No labels were evaluated, no training endpoints were called, and no real patient/account store was used.

The same pool of up to 32 synthetic accounts was reused across profiles with new cases; this is not 61 independent patients. One worker, one CPU claim slot, one logical GPU claim slot and one native thread were configured. The worker observed CUDA unavailable and inferred CPU selection from the canonical loader's device branch. GPU utilization was not measured. The first invocation per workload used a fresh worker; later profiles reused its warm model. OS file caches may already have been warm.

An owned-process monitor sampled every 250 ms, required 1,536 MiB host headroom before spawning, stopped below 768 MiB or above a soft 4 GiB process-tree RSS ceiling, and failed closed on monitoring errors/stale samples. These are soft observation/stop bounds, not hard allocation limits or OOM prevention. Process identities and listener ownership were checked. Temporary state was removed only after owned compute shutdown was verified.

## Preserved strict-burst finding

The first strict ramp passed 1/4/8/16-account profiles and stopped at 32 accounts on upload HTTP 429. Earlier profiles had accepted 58 uploads in the same rolling minute; two more succeeded before the default **60 uploads/minute per IP** limit refused requests. The first recorded failure was `upload_HTTP_429`, with zero completed jobs in that profile before the harness stopped its owned processes. No RAM guard triggered. Source, helpers, model bytes and cleanup all verified.

This is an upload-policy observation, not a CPU/memory capacity failure or a 32-user pass. The limiter was neither disabled nor raised. The failed record and exact historical helper bytes remain in `artifacts/master-directive-2026-11-18/mixed-independent-user-ramp/` and `mixed-harness-strict-source-archive/`.

## Separate paced result

After diagnosis, a reviewed opt-in benchmark client honored numeric `Retry-After` values of 1–60 seconds, at most three deferrals per upload, within each 300-second profile deadline. Only unaccepted upload requests could be repeated. Accepted jobs and failed compute were never retried; completed jobs required exactly one attempt. The new mode passed a fresh single-user preflight before this separate ramp. Every 429 and delay remained in the evidence, and successful/refused request latencies use separate HTTP-status buckets.

| Concurrent accounts | Completed document/image jobs | Workflow median, seconds | Upload 429 responses | API maximum checked-out connections | API pool timeouts |
| --- | --- | --- | --- | --- | --- |
| 1 | 2 | 3.766 | 0 | 1 | 0 |
| 4 | 8 | 2.906 | 0 | 4 | 0 |
| 8 | 16 | 4.828 | 0 | 8 | 0 |
| 16 | 32 | 8.109 | 0 | 16 | 0 |
| 32 | 64 | 75.203 | 34 | 29 | 0 |

All five paced profiles completed. There were no server 5xx responses or database-pool timeouts. Expected unauthorized/cross-case refusals were checked separately. The 32-account median includes upload backpressure waits; it must not be reported as pure inference latency. The production UI's automatic handling of upload 429 responses was not changed or established by this client.

Sampled peak API/worker/launcher process-tree RSS was **1,651.5 MiB**; sampled minimum host-available memory was **5,156.1 MiB**. No guard triggered. CPU counters are retained by process identity in the receipt; they are cumulative counters, not a host-utilization trace or energy measurement. API pool metrics exclude the worker's separate pool. All helpers, canonical source, checkpoint and applicability-reference hashes remained unchanged; all owned processes and temporary state were cleaned up.

## Verification and limits

Request percentiles were independently recomputed from retained per-operation/per-status inputs using rational nearest-rank indices. Sample counts, refusal counts, two jobs per workflow, source hashes, encryption, cold/warm tags, queue/execution timestamp bounds and cleanup were checked. p95/p99 carry sparse-sample flags; small batches cannot establish stable SLO tails. Workflow medians above are harness-reported: raw per-user end-to-end durations were not retained, so those quantiles were not independently recalculated. Queue/execution values and raw request timings are retained.

The harness received actual Claude static review after blocking isolation/monitoring/proxy/evidence defects were repaired. Claude did not execute the workload or its 18 local fault-injection checks. Main application checks separately passed 1,989 Python/script checks, 65 browser cases and one inline Resume case; these totals overlap other suites and are not added.

Evidence: `mixed-paced-single-user/`, `mixed-paced-independent-user-ramp/`, `mixed-metrics-verification.json`, `mixed-guard-final-v5/` and `admission-claude-mixed_harness_v5/` under `artifacts/master-directive-2026-11-18/`.

OCR, native volumes/3D, concurrent browser memory, CPU contention, model-specific peak budgets, physical process supervision, multi-host behavior and sustained operating envelopes remain open. No clinical activation, rights approval, model promotion, training authorization or full M1/master completion follows.
