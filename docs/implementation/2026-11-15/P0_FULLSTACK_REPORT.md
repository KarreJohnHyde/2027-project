# Phase P0, full-stack stability (2026-11-15)

Local work only; nothing pushed. GitHub `main` is `388cded` (CI: browser regression failed, all other jobs passed).

## 1. Browser CI failure on `main`

- **Cause.** The GitHub job log needs authentication, so the failure was reproduced locally instead. CI builds the
  frontend without the anatomy models (`public/anatomy/*.glb` is not in Git). The anatomy studio started loads that
  returned 404; its error boundary showed a message, but the renderer also reported each failure as an uncaught page
  error ("Could not load /anatomy/derived/heart-interior-dundee/preview.glb ... 404"), and the new report-export test
  requires zero page errors. Reproduced with `MEDTWIN_E2E_NO_ANATOMY_ASSETS=1`.
- **Repair (in the app, not the test).** Model files are probed before any loader starts; unpublished layers show an
  explicit "not published in this deployment" state and never fail inside the renderer (see `ANATOMY_ASSET_DEPLOYMENT.md`).
  The earlier test-side error filter (`96ec36d6`) was removed: the test now requires the explicit state and zero page
  errors with and without models.

## 2. Verification on the working tree (`96ec36d6` plus these changes)

| Check | Result |
| --- | --- |
| `scripts/verify.ps1` (backend and script pytest from the repository root, typecheck, lint, build, privacy scan) | all passed; pytest 1308 passed, 6 skipped |
| Playwright in Edge, anatomy models published | 30 passed, 0 failed, 0 skipped, 0 flaky |
| Playwright in Edge, models absent (CI condition) | 29 passed, 1 failed (see 3); the failing spec passed 5/5 on re-run under the same load |
| `report-export.spec.mjs` in both modes | passed, zero page errors |
| `npm audit` (root, tools/browser-qa) | 0 vulnerabilities |

The six skipped tests are the opt-in WSL NLP (2), RadGraph, PostgreSQL (2) and EchoNet tests.

## 3. Open: intermittent database connection-pool exhaustion

During the models-absent run, while GastroVision trained on the same CPU, `POST /api/v1/auth/login` returned 500:
`sqlalchemy.exc.TimeoutError: QueuePool limit of size 20 overflow 20 reached`. It followed the "every page renders"
test, which opens every route quickly; each request holds a database session for its duration, and slowed requests
piled up past 40. Not reproduced on re-run (5/5). Not fixed: it needs latency profiling of the endpoints that test hits
and releasing sessions before long non-database work. Raising the pool size would only hide it.

## 4. Evidence-package gate

`scripts/evidence_packages.py build-current` now refuses to finalize a package unless Git reports no modified, staged
or untracked (non-ignored) files: "Evidence package cannot be finalized because the source revision is not committed".
`--development-snapshot` builds a package labelled `NON_RELEASE_DEVELOPMENT_SNAPSHOT`, which verifies only as
`DEVELOPMENT_SNAPSHOT_CONSISTENT_NOT_RELEASE`. Tests: 14 passed (clean tree, modified, staged, untracked, ignored
outputs, development snapshot, source changed after packaging, missing and modified evidence, write-once, historical
directory guard). Historical packages are unchanged.

## 5. Dependencies

- Dependabot's low alert reproduced by querying OSV for all 255 pinned Python packages: `tornado==6.6`
  (GHSA-5cjw-f85j-cv6r, open redirect), pinned only in `backend/requirements-multimodal-lock.txt`, used only by Jupyter
  components of the optional research stack. Smallest fix: `tornado==6.6.1` (pin and environment, `--no-deps`).
- BiomedCLIP stays explicitly unavailable under transformers 5 (owner decision); the RadGraph environment is unchanged.

## 6. Model readiness (measured, not taken from model cards)

| Model | Registry | Checkpoint | Applicability reference | Held-out result | State |
| --- | --- | --- | --- | --- | --- |
| `mri_hippocampus_segresnet` | present, READY_UNVALIDATED | present, hash verified | not built for volumes (not used by volume models) | serving parity 39/39 cases voxel-identical | research only |
| `ultrasound_fetal_head_segmenter` (HC18) | present, READY_UNVALIDATED | present, hash verified | built 2026-11-15 (test refusal 0.0; other families refused 100%) | test Dice 0.976; head circumference on 155 held-out images: MAE 2.46 mm, bias -0.10 mm, 79.4% within 3 mm, 0 fit failures | research only |
| `echonet_ef_r2plus1d` | **absent** (never in a committed registry) | files from 2026-11-06 runs present | not applicable | evaluation report records no checkpoint SHA-256 | not runnable; model card corrected |

HC18 needed its applicability reference, which the original queue never built; the measurement evaluator was refused
(`OOD_REFERENCE_MISSING`) until it existed. No placeholder checkpoints were created and no model was activated.

## 7. The five live QA-stack checks (isolated `dev.ps1 -Mode qa` stack, fresh database)

| Check | Result |
| --- | --- |
| Native workflows (`universal_verify_workflows.py`) | PASSED: cardiac MRI (3 surfaces, 3-D viewer available) and brain diffusion (3-D view refused until a frame is chosen) |
| Universal integration (`universal_verify_integration.py`) | PASSED: 18/18 checks |
| Completion research audit | PASSED |
| Phase 1 gate (`verify_phase1_gate.py`) | PASSED, reload verified |
| Completion live audit | FAILED at "Noncommercial source is refused": the assertion encodes the 2026-11-13 commercial profile; the owner switched to non-commercial research on 2026-11-14. Left unchanged for an owner decision. |

The scripts had named database IDs of the 2026-11-13 review stack and one used a pre-worker API shape; they now find or
create their own fictional and public inputs, wait for queued analysis jobs, and write to dated folders
(`artifacts/live-checks-<date>/`), never into 2026-11-13 evidence.

## 8. P0 gate

| Gate item | Status |
| --- | --- |
| CI failure root cause repaired locally | done |
| Complete browser suite | 30/30 with models; 29/30 without (intermittent pool exhaustion, section 3) |
| Backend and frontend checks | done |
| Committed-source evidence gate | done |
| Anatomy deployment | resolver and explicit states done; upload awaits owner approval |
| Dependabot advisory | resolved locally (tornado 6.6.1) |
| Five live QA checks | recorded: 4 passed, 1 failed (policy) |
| HC18 and EchoNet readiness | recorded |

Phase P1 imaging work (mesh export from saved masks, MPR, measurements) was not started this cycle. The app already
builds 3-D surfaces from real segmentations (native-workflow check above); P1 should extend that pipeline. P1 UI work
done so far: screen-only controls hidden from printed reports; the three React lint warnings in
`ResearchModelPanel.tsx` resolved. Not done: sticky-header capture handling, dense tables.

## Reproduce (PowerShell, from D:\project)

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\verify.ps1 -OutDir artifacts\verify-p0
npm run build:check
cd tools\browser-qa
$env:MEDTWIN_E2E_PYTHON = "D:\project\.venv\Scripts\python.exe"; $env:MEDTWIN_E2E_CHANNEL = "msedge"
$env:MEDTWIN_E2E_NO_ANATOMY_ASSETS = "1"; npx playwright test   # CI condition
$env:MEDTWIN_E2E_NO_ANATOMY_ASSETS = "0"; npx playwright test   # models published
cd ..\..
.venv\Scripts\python.exe scripts\anatomy_asset_inventory.py --out docs\implementation\2026-11-15
.venv\Scripts\python.exe -m pytest scripts\tests\test_evidence_packages.py -q
powershell -NoProfile -ExecutionPolicy Bypass -File scripts\dev.ps1 -Mode qa -StateDir $env:TEMP\medtwin-qa-live -Fresh
# then: artifacts\report-runs\2026-11-15\remediation\tools\run_live_checks.ps1 -State $env:TEMP\medtwin-qa-live\stack.json
```
