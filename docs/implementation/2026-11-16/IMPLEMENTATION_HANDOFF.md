# MedTwin implementation handoff — 16 November 2026

The first reliability package is implemented locally. The entire multi-stage programme is **not complete**. The supplied briefs require green hosted CI and independent review before downstream implementation/training. Those gates remain pending. This packet records the executable local repair and the remaining work; it does not substitute a plan for a completed experiment.

## Repository and scope

Examined `feature/medtwin-2-integration` at `df8e8054b2fdac2687df85d5fe1acffe8d1993df`, plus the existing uncommitted changes listed in `EXECUTION_REPORT.json`. Preserved all of those changes. Node 24.22.1; project Python 3.12.10; Windows/PowerShell; browser verification uses installed Microsoft Edge. Linux-hosted Chromium has not run this patch.

The user requested implementation of all four briefs. That authorizes the local repair; their explicit phase gates still apply. No commit, push, remote workflow, large acquisition, real-data training, deployment or release was performed. No persistent database was opened for testing or modified. Tests use disposable SQLite/SQLCipher databases and synthetic accounts/uploads through the existing harness. Existing database, encryption, entry, guest, worker and authorization implementations are preserved.

## CI defect and repair

Verified GitHub's latest run is [43723468411](https://github.com/KarreJohnHyde/2027-project/actions/runs/43723468411), at public SHA `388cdedde33b24da01e9b2a2285a4023b8e69ebe`: browser regression failed; frontend, backend, dependency audit and Docker jobs passed. No newer hosted repair was present when checked.

The manifests are tracked, but the 173 referenced model binaries are not. A clean checkout therefore cannot reproduce the workstation's anatomy library. A missing model can receive Vite's HTML SPA fallback with status 200. The existing local fix probed HEAD and rejected `text/html`, but accepted arbitrary other bytes, cached availability indefinitely and offered no retry.

Changes:

- `src/anatomy/assetProbe.ts`: GET byte-range preflight with a ten-second timeout, accepted MIME types, status checks, glTF 2 header/version/length and initial JSON-chunk checks. Reject HTML, JSON, LFS pointers, malformed headers, inconsistent lengths and exposed invalid content ranges. Read only the header prefix and cancel the stream if the host ignores Range. Concurrent probes coalesce; settled answers are discarded so later navigation/retry sees current deployment state.
- `src/anatomy/data.ts`: delegate publication checks to the bounded binary probe.
- `src/anatomy/AnatomyViewport.tsx`: show checking/unavailable states, retry failed publication checks and reset failed loader caches/boundaries. Preserve existing attribution and registration statements.
- `vite.config.ts`: the existing check-preview asset middleware now serves single byte ranges and closes streams on client disconnect, avoiding full-file preflight transfers and open streams.
- `src/anatomy/assetProbe.test.ts`: hostile-response, recovery, request coalescing and bounded-stream tests.
- `tools/browser-qa/fixtures/synthetic-glb.mjs` and `.test.mjs`: deterministic original CC0 triangle, parsed by the actual Three.js GLTFLoader; no patient, organ or external resources.
- `tools/browser-qa/e2e/anatomy-assets.spec.mjs`: valid-model rendering and hierarchy selection, navigation, HTML fallback, missing files, incorrect MIME, invalid bytes, LFS pointers, network failures, same-URL retry, both missing tiers and actual preview-server range handling. The synthetic manifest and GLB are intercepted only in these tests and never published as reference anatomy.
- `tools/browser-qa/e2e/workflow.spec.mjs`: preserve the existing uncommitted worker changes; update its missing-model assertion to require the preflight unavailable state and remove its old exception for an uncaught GLB error. The test now requires zero uncaught errors in both asset modes.
- `package.json` and `.github/workflows/ci.yml`: run binary/fixture tests in the existing frontend job; keep all existing CI jobs and browser tests.

This preflight establishes publication/header eligibility only. The actual GLTFLoader still validates the rest of the file, and its existing error boundary handles deeper parsing failures. This does not establish mesh quality, anatomical correctness, registration, model accuracy or clinical validity. CORS model hosts must allow range GETs and send `model/gltf-binary` or `application/octet-stream`; the site still supports hosts that ignore Range.

## Verification and evidence

Current command results, counts, skips, file hashes and artifact paths are recorded in `EXECUTION_REPORT.json`. The full backend/script run passed 1,323 tests with six skips in 528.43 seconds. A targeted rerun recorded the six skip reasons: optional WSL medSpaCy/MedCAT, WSL scispaCy, RadGraph-XL, two PostgreSQL tests without a disposable server URL, and an unregistered/unavailable EchoNet model. Existing TorchXRayVision source-change/deprecation warnings remain; they are not validation evidence.

The final focused browser run passed 10/10, including actual source-linked report analysis, measurement review UI, JSON download and browser PDF rendering. Its generated screenshots, PDF and JSON are in `.cache/medtwin-2026-11-16-focused-final/results/`; they use the synthetic report fixture. The final full suite passed **39/39, zero failures and zero skips**, in 7.0 minutes with optional anatomy assets unavailable. It includes the corrected report/film workflow, reviewed longitudinal backtests and stored worker CT results. Full log: `.cache/medtwin-2026-11-16-full-final.log`; structured results: `.cache/medtwin-2026-11-16-full-final-results.json`.

`scripts/verify.ps1` was run with its frontend typecheck/lint/build and tree privacy steps, separately from the already executed full pytest run. All four steps passed; its machine record is under `artifacts/medtwin-execution-2026-11-16/verify/`. Existing frontend lint warnings remain. Root npm lock audit found zero vulnerabilities. Docker's Linux daemon is unavailable, so a new container build/recovery drill is blocked. Historical hosted Docker success is not a result for this tree.

An initial browser attempt used an earlier build while the build check failed on a test type annotation; it was interrupted. A second attempt was interrupted to correct a new test's locator from button to the control's actual radio role. These are not counted as passing final runs. The annotation and locator were corrected, then the focused run passed. No original regression test was skipped or weakened.

The first full unavailable-assets run exposed a stale workflow assertion expecting a renderer error instead of the preflight unavailable state. The displayed report association remained present. The assertion was updated to the actual controlled state, and its exception allowing an uncaught GLB error was removed. This failed run is retained separately; see the machine report for the final rerun.

## Inventory and downstream work

The current inventory command confirmed 173/173 model files present locally, all matching manifest SHA-256, with no invalid GLB containers. Total size: 883,736,952 bytes. None is tracked. Rights declarations classify 26 files as attribution, 140 as attribution plus ShareAlike, five as non-commercial only and two as restricted/no redistribution. These are recorded declarations, not a fresh legal opinion. One unreferenced local GLB remains untouched. The current metadata inventory is included alongside this report as `ANATOMY_ASSET_INVENTORY.csv` and `.json`; it contains no source CTs or patient records.

| Workstream | Existing source/evidence | Remaining work and gate |
| --- | --- | --- |
| Full-stack persistence, identity and jobs | `backend/app/main.py`, `migrations.py`, `services/auth.py`, `services/job_queue.py`, `backend/tests/conftest.py`; current regression suite | Preserve pre-existing worker/migration edits; independent review and disposable PostgreSQL/container verification remain. |
| Reference anatomy/Blender | `public/anatomy/manifest.json`, `atlas-index.json`, `src/anatomy/`, `tools/asset-pipeline/`; current hash/container inventory | Approved binary hosting and source/label/geometry review. Do not relicense or regenerate the library to make CI pass. |
| Dataset/CSV engineering | `dataset_registry/tasks.json` has 80 records; `ml_training/volumetric_manifest.py` has patient grouping, geometry checks and explicit authorization | Pin the publisher's exact TotalSegmentator CT Dataset v2.0.1, rights and authoritative identities. A source repository is not the dataset. A dedicated training adapter is absent. |
| Preprocessing | `ml_training/volumetric_manifest.py`, `volumetric.py`, `backend/app/services/universal_spatial_io.py` | Exact dataset/task-specific preprocessing and native-grid restoration must be checked for the proposed baseline. |
| Imaging models | `backend/app/services/ct_organ_research.py`, `model_registry/models.json`; existing image/volume tests | Existing third-party TotalSegmentator inference is distinct from a newly trained baseline. No new training/evaluation or checkpoint promotion. Registry: 40 READY_UNVALIDATED, four WEIGHTS_MISSING, one UNSUPPORTED, one FAILED. |
| Mask-to-3D | `backend/app/services/volume_inference.py` already builds marching-cubes surfaces from stored masks in spacing-scaled voxel coordinates; `universal_geometry.py`, `universal_spatial_io.py` provide source contracts | The existing surface path explicitly applies no orientation affine. Finish the proposed native-world labelled GLB derivative path with immutable masks and measured phantom tests. Spacing-scaled surfaces/reference assets do not establish validated native-world geometry or atlas registration. |
| OCR/NLP/labs | `src/pages/DocumentIntelligencePage.tsx`, `backend/app/routers/reviews.py`, existing OCR/extraction/review tests; current synthetic report export | Independent annotated real-report evaluation is still required. Never report software fixture coverage as clinical extraction accuracy. |
| ECG/EEG | Existing signal inference, EDF readers, ECG training and model tests | Preserve digital signal/input gates. No independently validated new EEG disease model is established by this repair. |
| Multimodal fusion | `backend/app/services/fusion_service.py`, `fusion_layer.py`, `backend/tests/test_evidence_and_fusion.py` | Current fusion refuses unvalidated pairings. Establish eligible same-patient/time-window held-out data before claiming a new benefit. No pairings manufactured. |
| Longitudinal/forecasting | `backend/app/services/research_baselines.py`, `forecasting_service.py`, existing temporal tests | Persistence/linear research backtests already exist. Clinical forecast validation and prospective interval calibration remain separate unmet requirements. |
| Clinician active learning/Model Arena | `backend/app/routers/reviews.py`, `src/pages/ModelArenaPage.tsx`, `backend/app/routers/universal_arena.py`; correction and arena tests | Versioned corrections/comparisons exist; new annotation-quality experiments, reviewed training export and retraining need their own evidence. |
| Licensing/release/security | `model_usage_policy.py`, `commercial_review.json`, `dataset_registry/release_context.json`, `docs/security/PHI_RELEASE_BLOCKER.md`, `services/recovery_bundle.py`; current rights/access/recovery tests | Repository-owned LICENSE/NOTICE still unresolved; sanitized publication, hosted CI, rights, independent review and off-host recovery required. |

The top-level local `LICENSE` is an ignored Apache-2.0 file from an imported TotalSegmentator source extraction, as `.gitignore` explicitly documents. It is not proof that MedTwin's code is licensed. It was not replaced or promoted. Existing rights gates remain unchanged. The local history privacy blocker remains open; a clean tree scan does not clear history or binary assets. Do not push this repository's history.

At inspection, D: had about 30.7 GB free. The proposed ~23.6 GB compressed dataset also needs extraction, preprocessing and run storage; current free space does not establish adequate budget. No dataset was downloaded and no new real-data experiment was started.

## Reproduction for independent review

From `D:\project`:

```powershell
npm run test:anatomy-assets
npm run check
.\.venv\Scripts\python.exe -m pytest backend/tests scripts/tests -q -rs
.\.venv\Scripts\python.exe scripts/anatomy_asset_inventory.py --out .cache/anatomy-review
```

After the build finishes, use the isolated browser stack (never the persistent user stack):

```powershell
$env:MEDTWIN_E2E_PYTHON = 'D:\project\.venv\Scripts\python.exe'
$env:MEDTWIN_E2E_CHANNEL = 'msedge'
# Use a new, previously unused state directory for each run.
$env:MEDTWIN_E2E_STATE = Join-Path $env:TEMP ('medtwin-review-' + [guid]::NewGuid())
Set-Location tools/browser-qa
npx playwright test e2e/anatomy-assets.spec.mjs e2e/report-export.spec.mjs
# For a separate full clean-assets run, select another unused state directory, then:
$env:MEDTWIN_E2E_NO_ANATOMY_ASSETS = '1'
$env:MEDTWIN_E2E_NO_DERIVED_ASSETS = '1'
npx playwright test
```

On Linux CI the existing workflow installs Python 3.12, Node 22 and Chromium. Do not set the workstation Edge channel or Windows interpreter path there. No second managed development server is needed; the browser harness starts its own disposable stack on dedicated ports.

Review the diff and machine report, retain the pre-existing uncommitted work, and inspect the synthetic JSON/PDF outputs. The next acceptance action is independent review followed by an authorized sanitized snapshot publication and green hosted CI on that exact SHA. Until that happens, Gate 1 and real-data training remain blocked. Later phases are not marked complete. Release decision: **RELEASE_BLOCKED_CI**, with additional privacy, ownership, validation and recovery blockers.
