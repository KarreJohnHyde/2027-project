# MedTwin engineering playbook implementation

Current engineering ownership is defined by the owner's [2026-11-17 sole-Codex instruction](../2026-11-17/OWNERSHIP_AND_REVIEW.md). Earlier Claude-specific assignments are historical; implementation and the separate critical-review/testing passes are now Codex responsibilities. No publication or Git mutation approval is implied.

The owner's instruction to implement the supplied master playbook authorizes local code, tests and documentation. The playbook's original read-only starting prompt is historical document content. It does not undo that instruction. Source ownership, data entitlement, clinical validation and public deployment still require actual evidence; engineering code cannot create them.

`work-orders.json` maps all 23 orders, MT-000 through MT-200, to existing source, specific acceptance tests, relevant APIs and unresolved external gates. Each named test establishes a software path only. It does not verify an entire organ, model family, modality or scientific milestone. The catalogue preserves the existing architecture and is not a replacement model/dataset registry.

## Record and verify current software evidence

Use the existing environment. Every output directory/file must be new. The runner only accepts explicit test files in the existing backend/script/browser test trees. It executes no commands from an evidence document. Backend fixtures and browser configuration use disposable application state; persistent user databases and uploads are not targets.

```powershell
.\.venv\Scripts\python.exe scripts/playbook_evidence.py record --target backend/tests/test_temporal_baselines.py --target scripts/tests/test_playbook_evidence.py --output .cache/NEW-playbook-tests
npm run check
$env:MEDTWIN_E2E_CHANNEL = 'msedge'
.\.venv\Scripts\python.exe scripts/playbook_evidence.py record --runner browser --target tools/browser-qa/e2e/research-expansion.spec.mjs --output .cache/NEW-playbook-browser
.\.venv\Scripts\python.exe scripts/playbook_evidence.py verify --record .cache/NEW-playbook-tests/record.json --record .cache/NEW-playbook-browser/record.json --output artifacts/NEW-playbook-matrix.json
```

Omit the Edge channel on CI, where Chromium is installed. Build the frontend before recording browser tests. Exit 2 from `verify` means the overall program remains incomplete; a passing local suite does not clear its external gates. Records contain a source-tree snapshot, actual process exit, timing, log/JUnit hashes and a before/after source check. Counts come from individual JUnit cases rather than suite totals. Failed, errored or skipped runs cannot verify a task. Changed source or evidence invalidates prior records. A successful test's complete identifier must match the catalogue requirement.

The snapshot covers nonignored code/configuration/test files reported by Git, the three existing registries, anatomy metadata, release procedures and the work-order catalogue. It excludes private binaries and outputs. It is a local audit binding, not a cryptographic attestation by an independent reviewer. Records are operator-controlled and require independent review. Historical test logs remain historical and are not rebound to new source.

## Chronological baseline protocol

`dataset_registry/temporal-benchmark.schema.json` is generated from the service's strict Pydantic protocol. `docs/fixtures/temporal-benchmark-v1.json` contains six fictional observations in arbitrary fixture units; its source/split identities are synthetic controls, not a real cohort. Its commit field identifies the base checkout, while the execution snapshot binds the dirty implementation.

```powershell
.\.venv\Scripts\python.exe -m ml_training.temporal --protocol docs/fixtures/temporal-benchmark-v1.json --output artifacts/NEW-temporal-control.json
```

The same protocol runs through authenticated `POST /api/v1/evaluation/temporal-baselines` and Validation Center. Uploads require de-identification attestation. Real declared research additionally requires the existing dataset registry's authorization. Results persist through the existing evaluation store and access policy; raw uploaded protocols are not stored. Validation errors do not echo supplied private values. The output remains exploratory pending independent source, grouping and temporal-seal review. No database migration, model registration or live forecast activation occurs.

Subjects have one predeclared train/validation/test assignment. Development data must predate the evaluation start. Observations require timezone-aware, strictly increasing collection timestamps, one exact metric/unit, exact uncensored finite numbers and source hashes. Shared source identities across subjects are refused. Predictions use only history available at each origin. Unknown/failed quality, insufficient history, excessive gaps or absent future outcomes produce explicit exclusions.

The persistence baseline copies the last available value. The linear baseline fits only that origin's past values against elapsed days and predicts at the declared horizon. Outcome matching uses the predeclared tolerance, selecting the nearest actual later collection time with an earlier-time tie break. Every comparison records its actual horizon, input/outcome source hashes and both predictions. MAE averages each patient's mean absolute error; RMSE is the square root of the mean patient mean-squared error. Bootstrap samples entire patients and requires at least 20 independent patients. There are no individual prediction intervals or treatment/causal claims. Live forecast eligibility remains false.

The protocol is bounded to 10 MiB at API/CLI entry, 100,000 observations and 20,000 evaluated/excluded origins. CPU work uses the existing threadpool. This bounds an individual job; production capacity and concurrent research workload limits still need operational measurement.

## Archive integrity corrections

The existing importer now refuses case/separator/dot-normalized collisions, file/directory conflicts and its reserved import-marker filename before extraction. Unsafe archives are not decompressed to classify JSON/licence metadata. CRC is only a duplicate-candidate filter; verified presence also requires SHA-256 comparison with archive bytes. Existing imports are checked against original file bytes, including same-length tampering, rather than trusting their marker and file count. Linked markers/destinations are refused. New extraction uses a unique staging directory and preserves interrupted staging work. Alternate hash-named imports support safe repeat verification. An audit-only or failed earlier archive cannot make a later duplicate appear present.

These changes do not acquire, extract or inspect any real local medical archive during implementation. Existing invalid-Windows-name skip behavior stays explicitly reported for compatibility. Archive extraction is an operator action and does not grant dataset rights.

## Bounded operational checks

The existing `scripts/db_pool_stress.py` uses its own temporary encrypted database and synthetic records. Duration, worker count, CPU burners, login frequency and port are now bounded. Output must be new. Any HTTP 5xx, transport error, failed/missing login probe, missing pool instrumentation or pool timeout produces a failed result and nonzero exit; expected input/access refusals remain visible in status counts. It records actual latency and pool aggregates, not a production capacity estimate. A current-code smoke profile is not a before/after optimization comparison or an off-host recovery drill.

```powershell
.\.venv\Scripts\python.exe scripts/db_pool_stress.py --duration 8 --workers 4 --cpu-burners 0 --login-interval 2 --port 8039 --out artifacts/NEW-synthetic-load.json
```

## Remaining acceptance gates

The matrix keeps independent review, current hosted CI, source ownership/licensing, real-data acquisition/grouping, held-out scientific validation, qualified anatomy review, representative load measurement, approved off-host recovery and deployment as separate unresolved requirements. Existing rights restrictions and the local Git-history privacy blocker remain active. No named gate can be cleared by editing a display label or supplying a synthetic score. No Claude review, release, push, persistent migration, real-data training or off-host restore is represented as performed by this implementation.
