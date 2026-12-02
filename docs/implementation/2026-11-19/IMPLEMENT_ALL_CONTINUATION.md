# MedTwin implementation continuation — 19 November 2026

Follow-up candidate: [registered worker recovery before handler entry](REGISTERED_WORKER_ENTRY_RECOVERY.md). This report records the preceding accepted snapshot and local restoration.

This execution continues both supplied conversation/master-prompt attachments. The full master programme remains active; this record does not replace any earlier requirement or evidence package.

Baseline: `D:\project`, branch `feature/medtwin-2-integration`, HEAD `df8e8054b2fdac2687df85d5fe1acffe8d1993df`, with substantial pre-existing uncommitted work. Changes remain local. The final test receipt pins the complete working-source fingerprint because HEAD alone cannot identify this candidate.

## Current architecture

```mermaid
flowchart LR
  UI[React / Vite / Three.js] --> API[FastAPI /api/v1]
  API --> ACCESS[Session and case authorization]
  ACCESS --> DB[(Existing database)]
  ACCESS --> Q[Durable queue]
  Q --> DIRECT[Canonical DIRECT worker]
  DIRECT --> GATES[Input / source / checkpoint / rights gates]
  GATES --> PROCESS[Local OCR / NLP / imaging / ECG adapters]
  PROCESS --> DB
  DB --> REVIEW[Evidence / human review / history / export]
  REVIEW --> UI
  UI --> VIEW[Generic atlas and native scan geometry]
  CANDIDATE[Prepared supervised text executor] -. candidate only .-> PREP[Owned read-only preparation]
  PREP --> BYTES[Verified bytes / fresh post-stream authority check]
```

The candidate text executor is separately tested; the canonical worker is not silently switched to it. Database settings, original storage and user records remain under the existing architecture. There is no new gateway, cloud inference service or device-acquisition path.

## Implemented changes

| Scope | Source | Behavior and verification |
| --- | --- | --- |
| Source-read pool lifetime | `backend/app/services/read_only_preparation.py`, `job_handlers.py`, `job_queue.py`, `execution_binding.py`, `backend/app/supervised_executor.py` | The prepared supervised text handler uses its own database-enforced read-only metadata session. It freezes source metadata and releases that connection before storage reads. It never ends the caller's transaction. An independent post-stream authority check remains. Tests cover pending/ORM/Core/driver writes, construction failure, pool-mode restoration, stalled readers, and actual-child pool checkout at stream entry. |
| Generation heartbeat | `backend/app/services/worker_registry.py`, `backend/tests/test_execution_binding.py` | Presence accepts an explicit execution policy. Actual-child fixtures maintain SUPERVISED presence rather than expiring during their allowed runtime. Canonical worker behavior remains DIRECT pending the existing activation gates. |
| Error privacy | `backend/app/services/job_queue.py`, `analysis_runner.py` | Generic handler, retry, exhausted-retry and completion failures save fixed codes. Adapter logs omit exception text and tracebacks. Fictional secret/path sentinels verify the error boundaries, including deliberate removal of the inner source guard. |
| Forecast abstention | `backend/app/services/research_baselines.py`, `case_workflow.py`, `backend/app/routers/forecast.py`, `src/components/ResearchBaselinePanel.tsx` | Historical backtests and observed deltas remain available. No new future values or dates are produced. History projects old unvalidated predictions as withheld without rewriting stored records. Backend/API/browser tests require abstention with sufficient reviewed history. |
| Experimental learned fusion | `backend/app/services/fusion_layer.py` | Tensor softmax operates on the modality axis and retains attention gradients for individual and batched embeddings. Synthetic gradient/batch parity tests verify mathematics only. Case prediction remains gated by paired-data validation. |
| Rights declarations | `backend/app/services/model_usage_policy.py` | Explicit null/empty/malformed bindings refuse execution. Undeclared legacy research behavior is identified as `LEGACY_RESEARCH_RIGHTS_NOT_BOUND`; no approvals or model bindings are invented. |

Additional regression sources: `backend/tests/test_read_only_preparation.py`, `test_job_error_privacy.py`, `test_forecast_abstention.py`, `test_fusion_gradients.py`, `test_model_usage_policy.py`, `test_worker_registry.py`, `test_heterogeneous_evidence.py`, `test_supervised_source_streaming.py`, `test_executor_interleavings.py`, `test_memory_admission.py`, `test_queue_concurrency.py`, `test_series_job_worker.py`, and `tools/browser-qa/e2e/workflow.spec.mjs`.

The alias-hold controls in `scripts/tests/test_classifier_isolated_development.py`, `test_detector_isolated_development.py` and `test_isolated_segmentation.py` now supply temporary held protocols instead of consulting the workstation's genuine CPU approval. The actual authorization function, alias checks, refusal before output/model construction and GPU hold remain intact. The unchanged genuine CPU-approval tests also passed.

## Python verification

The full command `python -m pytest backend/tests scripts/tests -q --tb=short -p no:cacheprovider` completed with **2,687 passed, 10 failed, zero errors/skips**, plus ten passing subtests, in 2,037.91 seconds. Its source remained unchanged. All ten failures are retained: seven asserted the old exception-text format, and three synthetic hold tests inherited the owner's real CPU approval. No production code changed after this full run.

Seven revised test modules, plus the unchanged training-authorization module, then passed **168 checks and ten subtests** in a complete module rerun. This includes an additional test proving flushed caller writes remain uncommitted and rollbackable. The case sets are reconciled without double counting: **2,530 unchanged-module cases + 168 fresh-module cases = 2,698 distinct passing cases, zero errors/skips**. Current collection matches that exact set. Shared helper/fixture ASTs and every application-source byte are unchanged across the runs.

This is `COMPLETE_FILE_COVERAGE_AT_IDENTICAL_APPLICATION_SOURCE`, **not a single all-green command**. Whole-suite ordering/interaction effects were not reverified by replacing complete module results. Full M1 and clinical acceptance remain open. The separate reviewer accepted this narrowly stated evidence method and the final test diffs.

- Python coverage snapshot: `38ffba78084e6b8f449bf681856933c4ca2a98ee4c48aad4879896b8aa4216c1`. Later browser synchronization and benchmark-only revisions are bound below; application and Python test sources did not change.
- Receipts: `artifacts/implementation-2026-11-19/full-v2/receipt.json`, `aligned-regressions/receipt.json`, and `final-verification.json`; each retains commands, HEAD, snapshots and exit status. The final receipt binds logs/JUnit by SHA-256.
- Frontend: `npm run check` passed with existing lint warnings; `npm run test:runtime` passed 14 tests and `npm run test:anatomy-assets` passed three. These are software checks, not clinical performance measurements.

## Audit and recovery evidence

Evidence root: `artifacts/implementation-2026-11-19/` (ignored local artifacts).

- `current-capabilities/capability_matrix.json` and `MODEL_CARD_INDEX.md`: current registry/checkpoint hashes and per-model source/report references. 47 registered models; 37 declared checkpoint hashes match. Historical evaluation figures are labelled historical; no fresh scientific accuracy is inferred.
- `restore-rehearsal.json`: protected SQLCipher backup and independent restore agree. All 822 original rows in 33 tables remain after applying the five pending migrations to a private clone. Migration rerun is idempotent; integrity is `ok`, with zero foreign-key violations. The original database was opened read-only and was not migrated by this rehearsal. Upload paths are never opened by a cloned application server.
- `storage-audit.json`: 128,829 files across eight named roots; bounded archive hashing; four exact duplicate candidates totalling 46,633 bytes. 182 metadata/hash errors make this a scoped inventory, not a whole-drive census. The exact paths and file-by-file approval manifest stay under an owner/SYSTEM-only private directory. All approvals are NO; zero deletion, movement or reclaimed bytes.
- `anatomy-assets/ANATOMY_ASSET_INVENTORY.json`: all 173 referenced local files are present, hash-matched and valid GLBs (883,736,952 bytes). Five noncommercial-only and two restricted files retain their restrictions. No asset was uploaded.
- `normal-durability/proof.json`: ten independent normal-lifecycle checks passed: duplicate prevention, queued cancellation, idempotent explicit retry, eventual saved inference, source-linked review/export, normal restart, encrypted full-state backup, staged restore, matching restored export, and new work after restore. This used disposable synthetic state.
- `recovery-demo/proof.json`: the separate actual-crash demonstration **failed** after its 300-second completion budget. The registered worker's expired RUNNING claim remained retained. This is an open shutdown-recovery gate, not evidence that crashed work recovered or that capacity may be released. The failed log and synthetic state are preserved.
- Test logs, JUnit files and exact-source receipts retain failed/interrupted/intermediate runs separately. Counts from overlapping runs must not be summed.

Read-only static review by a separate Codex agent accepted these repairs for scoped software review after the constructor failure cleanup was fixed. This was an actual separate review, not an independent runtime test, clinical review, or full M1 approval. Earlier Claude reviews remain separately scoped historical evidence.

## Requirements that remain gated

- Full canonical supervised execution across all supported profiles; managed-root/identity-preserving opens; trusted reservation origin; supervisor key custody; boot/restore epochs; owned external/WSL lifetime and clearance before capacity release. The prepared native text path is not represented as completion of these contracts.
- A single all-green complete Python command remains unverified after test alignment. Four-way browser checks and the bounded synthetic account ramp passed below; these do not establish every M1 workload or failure envelope.
- Exact-purpose rights bindings and independent held-out/clinical evaluation. The current blanket rights inventory is not a new grant, and specific owner-approved local CPU research is not commercial/redistribution permission.
- Genuine MedCAT model pack, eligible longitudinal cohort, independent atlas-registration evidence, paired fusion data, and scientific acceptance of weak/failed model replacements. Existing CPU training queues must not be restarted or duplicated; GPU training remains on hold.
- Full-instance/off-host disaster recovery, publication, deployment and asset-host pilot remain open. Ordinary local DIRECT development was restored below. No remote publication was performed.

## Browser and workload acceptance

All four complete browser invocations passed at identical application and browser-test bytes. Each checks eventual saved analysis, review and export; native head CT is an actual asynchronous upload/analysis flow, not a queued-response-only assertion.

| Configuration | Passed | Duration | Native head CT | Added CPU loops |
| --- | ---: | ---: | ---: | ---: |
| Anatomy available | 65/65 | 6.5 min | 21.602 s | 0 |
| Anatomy withheld | 65/65 | 5.9 min | 16.999 s | 0 |
| Anatomy withheld, contention | 65/65 | 8.2 min | 30.531 s | 12 |
| Anatomy available, contention | 65/65 | 7.1 min | 19.073 s | 12 |

`browser-accepted.json` independently validates all 260 case results, zero flaky/skipped cases, zero HTTP 500s, pool timeouts or tracebacks. Each axis has 65 expected anonymous `GET /api/v1/auth/session` HTTP 401 probes; `closure.json` verifies these are the only 401 routes. Normal means no added benchmark load: existing owner-approved CPU training continued, with approximately 81% mean host CPU use. Loaded means twelve additional owned loops; 42 and 36 resource samples respectively observed all twelve, with zero mismatches. Every loop remained alive and accumulated CPU time through test completion. Mean host CPU use was 88.3% and 87.4%.

The first browser attempt retained a 64/65 failure caused by an assertion preceding the existing registry-ready wait. The final test waits for registry readiness before asserting the filter, using the same timeout and assertions. A subsequent load attempt exposed Windows argument quoting that caused the original busy loops to exit. That invalid attempt is excluded and preserved. `scripts/p0_browser_matrix.ps1` now quotes the loop correctly, verifies PID plus creation time and CPU progress, rejects missing/stale samples or failed test statistics, and kills only owned process handles. Historical matrices produced by the old generator do not independently establish twelve added busy loops; their historical metrics are retained without upgrading that claim.

The accepted axes are two complete normal runs plus two complete corrected load runs, rather than one unbroken outer matrix invocation. Evidence remains separately in `p0-browser-matrix-v2` and `p0-browser-matrix-v3-loaded`; original failed/interrupted runs remain available.

`pressure-receipt.json` records successful CPU-only preflight and the complete synthetic account ramp of **1, 4, 8, 16 and 32 accounts**. At 32 accounts, all 64 jobs completed. The ramp had 610 memory samples, peak process-tree RSS 1,746,370,560 bytes, minimum host available memory 3,899,002,880 bytes, no guard trigger and verified cleanup. Upload backpressure obeyed Retry-After with at most three deferrals; accepted compute was never replayed. Source/model hashes stayed unchanged and no training endpoint was called. Scope was synthetic text analysis/review/export plus an existing public image classifier and authorization refusal. OCR, native 3D, browser-memory bounds and clinical accuracy were not established by this ramp.

## Local restoration and final source lineage

`development-restoration.json` records the canonical local development stack restored at **http://127.0.0.1:8443**, API port 8000, with health/readiness and frontend HTTP 200 verified. Before startup, all original data matched the protected encrypted backup and no original queued/running jobs existed. Previous stack state/logs were privately preserved. After startup, all **822 original rows and their original columns across 33 tables** remained; clinical tables and workspace settings matched exactly. Integrity was `ok`, with zero foreign-key violations. Startup disabled seeding and hid the GPU; the canonical worker remains DIRECT. This restores ordinary local development, not the prepared supervised candidate or off-host recovery.

The evidence lineage is explicit:

- `final-verification.json`: Python coverage snapshot `38ffba78084e6b8f449bf681856933c4ca2a98ee4c48aad4879896b8aa4216c1`.
- `current-verification.json`: browser wait-order-only revision `6d0a639d97b109a900de682e787be2726d7151ee6f649b7f291f1fa6412e5f19`.
- `active-verification.json`: corrected benchmark load generation/evidence snapshot `e442936596ff7d514fa32cee9922988ea7229171b7ded7be00ce60a9e66cf401`, used for loaded browser axes, account ramp and restoration.
- `closure.json`: final snapshot `e37c6683a314972854dd4b2125f66535e31aa43b617f26a9e9f2ecd09abd91b2`. Its sole additional source delta stops the sampler before deliberate burner shutdown, preventing a cleanup sample from falsely rejecting an otherwise valid run. The accepted loaded runs had zero sample mismatches. A smoke executed the actual canonical finally AST with twelve CPU loops: three valid samples, zero surviving owned processes and zero parser errors. No complete browser/Python rerun is claimed for this teardown-only revision. Application, Python tests and browser tests are byte-identical to their verified predecessors.

The separate reviewer independently recomputed the final one-file delta and accepted the teardown correction. Final source-tree privacy scanning inspected 1,648 files with zero unallowlisted findings; existing reviewed synthetic fixtures remained allowlisted. `git diff --check` passed with existing line-ending notices. `closure.json` hashes the acceptance, restoration, privacy, smoke and both successful/failed recovery records.

The complete master programme remains **ACTIVE**. Registered-worker crash recovery failed, and all-profile supervised execution, scientific/rights acceptance and off-host disaster recovery remain open. Existing training queues, original records, checkpoint history and restricted anatomy assets were preserved. No GPU training, data deletion, remote publication or clinical promotion was performed.
