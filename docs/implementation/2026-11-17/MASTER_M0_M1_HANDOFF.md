# Master directive M0/M1 handoff — in progress

Objective: the complete [17 November master directive](../../directives/MASTER_DIRECTIVE_2026-11-17.md), not only this repair batch. The goal remains ACTIVE; M1 and the overall programme are incomplete.

## Findings and changes

- Located the exact 49,427-byte directive in the owner's Downloads directory; preserved source SHA-256 `39f0b5521bb4541c2c359015454958b838d439096416f006be00cc3106d0bcec`. The `/mnt/data` path supplied in the reply was not a Windows file location. The earlier attachment contained only its summary.
- Preserved HEAD `df8e8054b2fdac2687df85d5fe1acffe8d1993df`, the feature branch and all earlier dirty changes. No commit, push, deployment, production migration, model training or checkpoint promotion.
- Created the runtime/evidence contracts, capability matrix, 47 individual model passports, dataset rights matrix for 33 existing dataset declarations, scientific protocols, load/failure plan and release/privacy blockers. These are evidence/requirements records, not rights or clinical approvals.
- Reproduced two independent workers claiming two GPU-labelled queue rows under one configured slot. Zero GPU handlers ran in the probe.
- `job_queue.py`: atomic write-time capacity; exclusive PostgreSQL transaction coordination with READ COMMITTED guard; atomic lease reaping; same-worker attempt fencing; cancellation race handling; CPU visibility beyond blocked GPU candidates; JSON result validation; fenced completion-fault recording; short claim connections; invalid lease quarantine and normalized resource spelling. `GPU_SLOTS=0` is an explicit pause; invalid configuration fails closed.
- `worker.py`: empty/unknown selector rejection, registered kinds, bounded database-error backoff/nonzero exit, startup BLAS/OpenMP defaults. This does not supervise physically zombie kernels or provide CPU/memory admission.
- `native_runtime.py`, `main.py`, `routers/system.py`: establish startup BLAS/OpenMP defaults before numeric imports; defer optional Torch telemetry import; report queue CPU limits as unbounded. Keep the per-calling-thread Torch inference budget. Other native libraries' pools remain separate work.
- Retired the canonical device-acquisition routes and UI. The legacy bridge now returns `HARDWARE_ACQUISITION_UNSUPPORTED` before reading samples/credentials or opening transport. Source backups were made before retirement. Recorded digital ECG/EEG upload and source-backed software playback remain supported; stored records were not removed.
- Expanded source fingerprints to include runtime model-evaluation reports under `docs/validation/models/`. No raw clinical rows or predictions are copied into the new audit.

## Executed evidence

| Run | Result | Attribution |
| --- | --- | --- |
| Pre-edit Python baseline | 1,559 passed, 5 skipped, 11 warnings; exit 0; 403.29 s | One fresh run. Optional integrations were not enabled; not a zero-skip gate. |
| Pre-edit browser baseline | 64 passing JUnit cases, zero skips, 4.4 min; wrapper exit 1, native exit unrecorded | Do not call this a clean process pass. All 740 original source fingerprints unchanged across baseline runs. |
| First M1 all-integrations run | **1,587 passed, zero skipped, 11 warnings; exit 0; source unchanged** | `artifacts/master-directive-2026-11-17/m1-all-integrations/record.json`. Real disposable PostgreSQL, local WSL NLP and RadGraph enabled; CUDA hidden. Precedes follow-up review fixes. |
| Follow-up queue/native/runtime checks | **71 passed; exit 0; source unchanged** | `m1-followup-targeted/record.json`; real SQLite/PostgreSQL race and negative controls, multiprocess claims, actual heartbeat fencing and bounded worker errors. Precedes acquisition retirement. |
| Acquisition retirement / digital recording checks | **15 passed; exit 0** | Direct pytest check of retirement, recorded telemetry, EDF and bridge refusal. Not added to other totals. |
| Third-review regression batch | **101 passed; exit 0; source unchanged** | `m1-review3-targeted/record.json`; includes real PostgreSQL/SQLite cases, malformed legacy resource controls, stale entry, timing failure recovery and SQL error sanitization. Includes earlier targeted tests; do not add counts. |
| Frontend | Typecheck, lint and check build exit 0; source unchanged | `m1-frontend/record.json`; no clinical inference claim. |
| Complete browser after retirement | **64 passed; exit 0; source unchanged** | `m1-browser-final/record.json`; resolves the PowerShell wrapper ambiguity. Precedes last queue-only review fixes; repeat against the final combined source. |
| Combined M1 Python with fresh disposable PostgreSQL | **1,629 passed, zero failures/errors/skips, 11 warnings; exit 0; source unchanged; 567.44 s** | `m1-full-fresh-database/record.json`. Precedes the later one-line heartbeat privacy fix and M7 registration changes. Earlier run with a reused populated DB had one smoke-fixture failure; preserved, not concealed. |
| Heartbeat logging privacy follow-up | **8 passed; exit 0; source unchanged** | `m1-heartbeat-privacy/record.json`; DB exception class only, no SQL parameters/traceback. |
| Combined source after M7 | **1,654 Python/script and 64 browser checks passed in separate complete runs; zero failures/errors/skips, exit 0, source unchanged** | `m7-full-combined-final/record.json` and `m7-browser-combined/record.json`; includes the heartbeat fix and registration repair. Counts overlap all earlier checks. |
| Corrected read-capacity profiles | **1/4/8/16/32 clients; all harness exits 0; no server/transport failures or pool timeouts** | `m1-read-capacity-v2/record.json`; source unchanged. Read-only, one-account smoke, not a mixed-workflow/SLA envelope. See `docs/performance/READ_CAPACITY_2026-11-17.md`. |

Full commands, source snapshots, stdout/JUnit digests, exit codes and actual skips remain in the corresponding artifacts. Counts overlap and must never be added. New scientific measurements were not produced by these checks.

## Independent review

Claude Code 2.1.311 was actually invoked with tools/customizations disabled and selected public source/synthetic evidence only. The default model refused because usage credits were required. Sonnet (`claude-sonnet-5-5`) performed three static reviews, all **NEEDS_FIX**, identifying the claim/reaper/fencing faults, completion/selector faults and the further legacy-resource/timing/privacy edge cases. Fixes and additional regression controls followed each review.

The third static follow-up also returned **NEEDS_FIX**: legacy resource values, optional timing-storage expiry and SQL-error parameter leakage. Those fixes and their negative controls passed the 101-check batch. A later restricted, fixed-tool MCP review independently executed **55 queue and 7 worker checks**, zero skips, both exit 0 and pinned source unchanged. Claude returned **ACCEPT_FOR_SCOPED_SOFTWARE_REVIEW** for those paths only (`m1-claude-independent-runtime-restricted/receipt.json`). Its recommended remaining heartbeat log privacy follow-up was then repaired and covered by 8 worker checks. None of this is independent medical validation, all-workflow acceptance or overall milestone completion.

## Preservation and rollback

The M1 queue/native batch adds no schema migration; its tests use owned disposable databases/encrypted stores and synthetic or existing permitted public controls. The later M7 work adds an evaluation-history table and separately made an encrypted local development-DB backup and restore/migration rehearsal. After complete checks, the idle owned development stack was restarted and the migration applied. All 32 original tables and 821 rows were preserved before/after; row values and keys were not emitted or provided to external review. Original checkpoint bytes, accounts/uploads/history and published anatomy assets are preserved. Plaintext development SQLite and off-host recovery remain release limitations.

Do not use a whole-tree reset to roll back. Existing uncommitted user/earlier-agent changes predate this batch. Review only the listed source changes, compare exact snapshots and restore the acquisition entry-point backups only if explicitly reverting the directive's retirement decision. Reverting queue guards would restore reproduced defects and is not a safe operational fallback. No private credential or raw source sample belongs in a handoff.

## Required next work

1. Combined-source checks after M7 and its scoped independent review passed. See [M7 repair handoff](M7_REGISTRATION_REPAIR.md). Keep those exact hashes and preserved failures; do not turn software acceptance into clinical or overall milestone acceptance.
2. Measure 1/4/8/16/32-user supported workload profiles and p50/p95/p99, queue wait, cold start, RAM/VRAM and recovery. Read-only request smoke is insufficient for a complete envelope. Add measured CPU/memory admission and process-level watchdog/quarantine before claiming comprehensive resource safety.
3. Synthetic-to-L2 promotion and history replacement are repaired and active locally. Real independent registration data and M7 scientific acceptance are still missing.
4. Reconcile stale model-readiness explanations. The liver report has positive recorded Brier skill but explicitly reports test exposure; it remains unvalidated. Do not promote based on that exposed result.
5. Continue M2–M10 and the 25 innovations against the full requirements ledger. Exact rights, independent labels/holdouts, real spatial/paired/longitudinal cohorts, off-host recovery, independent review and release authorization remain external gates.

Persistent states: `BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW`, `PENDING_RIGHTS_REVIEW`, `MEDCAT_MODEL_PACK_UNAVAILABLE`, `LONGITUDINAL_DATASET_UNAVAILABLE`, `PREDICTIVE_ANATOMY_UNVALIDATED`. Proposed 4 GiB / 900 s is not GPU training authorization. No data/model/rights identity or approval has been invented.
