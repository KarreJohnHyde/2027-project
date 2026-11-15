# Remediation of the 2026-11-15 report audit

Scope: the five failures and four warnings of the 29-job report audit run on 2026-11-15, repaired and re-verified the same
day. Research software engineering evidence only; nothing here is clinical validation. Code changes are in commit
`010e73bf` (local, not pushed). Run records, logs, screenshots and the generated PDFs are in the Git-ignored, non-synced
folder `artifacts/report-runs/2026-11-15/remediation/`; the original morning run is preserved unchanged next to it.

## Result

| Check | Result |
| --- | --- |
| 29 report jobs after remediation | PASSED 21, PASSED_WITH_WARNINGS 4, FAILED 2, BLOCKED 2, SKIPPED 0, NOT_RUN 0 |
| `scripts/verify.ps1` on commit `010e73bf61` (clean tree) | all steps passed; pytest 1299 passed, 6 skipped, 10 warnings in 335.97s (0:05:35) |
| Playwright suite in Microsoft Edge on the same commit | 30 passed, 0 failed, 0 skipped, 0 flaky |
| PostgreSQL (disposable `postgres:16-alpine`) | 2 passed: migration widens an existing VARCHAR(64) column keeping rows; two API instances share one database |
| Report PDF (Reports page printed by the browser print engine) | 1 PDF, 3 pages, 1 passed validation |
| Screenshots (local only) | 68 captured, 0 withheld by the privacy scan |

The six skipped tests are opt-in environment tests: WSL scispaCy, WSL medSpaCy/MedCAT (`MEDTWIN_TEST_WSL=1`), RadGraph-XL
(`MEDTWIN_TEST_RADGRAPH=1`), two PostgreSQL tests (`MEDTWIN_TEST_POSTGRES_URL`; both passed today against a disposable
database) and EchoNet (no registered model).

## The five original failures

| # | Job | Root cause | Fix | Status now |
| --- | --- | --- | --- | --- |
| 25 | `verify.ps1` | pytest started in `backend/`; the repository root was not on `sys.path`, so two test modules could not import `ml_training` and collection stopped. The results writer also dropped a leading "N failed" from the pytest summary and let a failed run overwrite the last successful `EXECUTED_TEST_RESULTS.md`. | Harness resolves the root from its own location and runs `python -m pytest backend/tests scripts/tests` there; `pytest.ini` adds the root to `pythonpath` so any start directory works; full logs, pytest counts, start errors and a fatal-error record; record always written; exit 1 on any failure; failed runs write next to their record. | PASSED |
| 16 | `verify_multimodal_stack.py` | `importlib.metadata.version()` on packages removed since 2026-11-07 (`ecdsa`, `python-jose`, `rsa`) raised `PackageNotFoundError`. The crash hid a real failure. | All 182 historical entries reconciled (UNCHANGED/VERSION_CHANGED/REMOVED) against current declarations with transitive closure, required-by and affected capabilities; additions listed; strict failure for missing or out-of-spec required packages; each capability isolated; CPU by default; dated output, never over the 2026-11-07 record. | FAILED (genuine): BiomedCLIP text encoder |
| 13 | Universal package | Hashed today's tree against 2026-11-13 hashes; hard-coded registry hash; delegated to the completion verifier, so the universal package itself was never checked; wrote into the package directory. | Version-aware historical verification (`scripts/evidence_packages.py`); verifies its own package; writes to `artifacts/evidence-verifications/`. | BLOCKED: reproduction unavailable |
| 14 | Completion package | As 13. | As 13. | FAILED: package file modified after recording |
| 15 | Review package | As 13 (hard-coded registry hash). | As 13. | BLOCKED: reproduction unavailable |

BiomedCLIP: `open-clip-torch` 3.2.0's Hugging Face tokenizer calls `batch_encode_plus`, which `transformers` 5.22.2
(declared in `backend/requirements-third-party.txt`, installed for RadGraph on 2026-11-09) no longer has. No application
code imports BiomedCLIP; only this verifier and the resource-acquisition script do. Fixing it needs a package-version
decision, which was out of scope: pin a transformers-5-compatible OpenCLIP release in an isolated environment, or record
the capability as unavailable. The other six capability checks pass with their original assertions.

Dependency drift since 2026-11-07 (12 of 182; none is a missing required dependency):

| Package | 2026-11-07 | Now | Disposition |
| --- | --- | --- | --- |
| ecdsa | 0.19.2 | removed | HISTORICAL_DRIFT_OPTIONAL_ABSENT |
| filelock | 3.32.3 | 4.2.9 | HISTORICAL_DRIFT_TRANSITIVE_REQUIREMENT_PRESENT |
| huggingface_hub | 0.36.2 | 2.4.0 | HISTORICAL_DRIFT_CURRENT_DECLARATION_SATISFIED |
| pillow | 12.3.0 | 13.0.0 | HISTORICAL_DRIFT_CURRENT_DECLARATION_SATISFIED |
| pyasn1 | 0.6.4 | 0.6.5 | HISTORICAL_DRIFT_NOT_REQUIRED |
| pypdf | 5.5.0 | 7.0.0 | HISTORICAL_DRIFT_CURRENT_DECLARATION_SATISFIED |
| python-jose | 3.5.0 | removed | HISTORICAL_DRIFT_OPTIONAL_ABSENT |
| radgraph | 0.1.18 | 0.1.18+medtwin.tf5.2 | HISTORICAL_DRIFT_NOT_REQUIRED |
| rsa | 4.9.1 | removed | HISTORICAL_DRIFT_OPTIONAL_ABSENT |
| setuptools | 78.1.0 | 84.2.1 | HISTORICAL_DRIFT_TRANSITIVE_REQUIREMENT_PRESENT |
| tokenizers | 0.22.2 | 0.23.3 | HISTORICAL_DRIFT_CURRENT_DECLARATION_SATISFIED |
| transformers | 4.57.6 | 5.22.2 | HISTORICAL_DRIFT_CURRENT_DECLARATION_SATISFIED |

## Historical and current evidence packages

The 2026-11-13 packages recorded hashes of an uncommitted working tree on top of commit `2a6d8e4a`. They are now checked
against Git history from that commit forward (LF and CRLF forms), and today's differences are reported separately as
expected change, not as failure.

| Package | Semantic checks | Historical status | Detail |
| --- | --- | --- | --- |
| universal-2026-11-13 | 103/103 | HISTORICAL_REPRODUCTION_UNAVAILABLE | 26 recorded source files were never committed in that state; 45 package files intact |
| completion-2026-11-13 | 112/112 | HISTORICAL_EVIDENCE_MODIFIED | `release/source-snapshot.json` was rewritten at 17:01 on 2026-11-13, after the 16:19 recording; 11 sources not reproducible |
| review-2026-11-13 | 34/34 | HISTORICAL_REPRODUCTION_UNAVAILABLE | 3 recorded source files never committed; preserved registry reproduced at `d144212c` |

No historical hash or threshold was changed. Two records this morning's run overwrote inside historical directories
were restored from its backups. One could not be: the completion package's own `package-verification.json` was
overwritten at 16:55:33 by the universal verifier, which delegated to the completion verifier, before the run backed
that path up. It was not in the package's hashed file list, so the package contents are unaffected; the loss is
recorded in `artifacts/completion-2026-11-13/package-verification.ORIGINAL_LOST_2026-11-15.txt` and is not
reconstructed.

A current package, `artifacts/evidence-2026-11-15/`, is built after this document is committed (full SHA, dirty
state, SHA-256 of every tracked file, registry and checkpoint states, model and dataset readiness, test records,
newly executed evidence kept apart from historical evaluation reports, open blockers) and verified with
`python scripts/evidence_packages.py verify-current --package artifacts/evidence-2026-11-15`.

## The four warnings

| Warning | Disposition |
| --- | --- |
| Universal catalogue: 4 empty fields | Resolved. Presentation defect in the report runner, which counted empty result lists (no missing systems, no systems without conditions, no invalid links) and the optional `system` filter (null = all systems) as missing fields. The catalogue checks pass. Now PASSED. |
| Registered dataset audit: empty cross-manifest overlap | Retained. Bounded audit: 144 sampled files hashed within the 512 MiB budget; 7 of 25 manifests had no file hashed, so the empty list covers the sampled files only. |
| Glioma MRI parity | Retained. 73/73 test cases accepted by the input gate; 0/73 voxel-identical, 1,057 differing voxels (about 0.013% of foreground). Bounded, not exact, parity; recorded metrics unchanged. |
| Kidney CT parity (offline) | Retained. 32/32 accepted; 0/32 identical, 1,904 differing voxels (about 0.014%). The model is FAILED and evaluated offline only. |

The remediation rule counts only null or empty-string values as blank, needs a documented reason for each null, and
keeps genuine limitations as warnings with their reason. Stroke MRI parity is now also PASSED_WITH_WARNINGS (31/37
identical, 8 differing voxels, 1 case refused by the input gate).

## 29-job results matrix (remediation run)

| # | Job | Status | Execution | Exit | Notes |
| --- | --- | --- | --- | --- | --- |
| 1 | Validation status (registry gates) | PASSED | executed | 0 |  |
| 2 | Capability coverage export | PASSED | executed | 0 |  |
| 3 | Model readiness (remediation) | PASSED | executed | 0 |  |
| 4 | Requirements status (remediation) | PASSED | executed | 0 |  |
| 5 | Tabular model audit | PASSED | executed | 0 |  |
| 6 | Dataset integrity (remediation) | PASSED | executed | 0 |  |
| 7 | Workspace file inventory | PASSED | executed | 0 |  |
| 8 | Universal catalogue audit | PASSED | executed | 0 |  |
| 9 | Project readiness audit | PASSED | executed | 0 |  |
| 10 | Heterogeneous evidence audit (registry only) | PASSED | executed | 0 |  |
| 11 | Registered dataset audit | PASSED_WITH_WARNINGS | executed | 0 | cross-manifest SHA-256 overlap evaluated on 144 sampled files; 7 of 25 manifests had no file hashed |
| 12 | Dataset path inventory | PASSED | executed | 0 |  |
| 13 | Universal evidence package check | BLOCKED | executed | 2 | historical package status HISTORICAL_REPRODUCTION_UNAVAILABLE (103/103 semantic checks passed): 26 recorded source file(s) were never committed: the uncommitted working-tree content of 26 file(s) as it was at 2026-11-13T09:24:48.4 |
| 14 | Completion package check | FAILED | executed | 1 | historical package status HISTORICAL_EVIDENCE_MODIFIED (112/112 semantic checks passed): package file(s) modified after recording: ['artifacts/completion-2026-11-13/release/source-snapshot.json']; 57 recorded files differ from tod |
| 15 | Review package check | BLOCKED | executed | 2 | historical package status HISTORICAL_REPRODUCTION_UNAVAILABLE (34/34 semantic checks passed): 3 recorded source file(s) were never committed: the uncommitted working-tree content of 3 file(s) as it was at 2026-11-13T08:14:50.16401 |
| 16 | Multimodal research stack check | FAILED | executed | 1 | capability check failed: biomedclip_encoders: AttributeError: BertTokenizer has no attribute batch_encode_plus; historical drift vs 2026-11-07: {'UNCHANGED': 170, 'VERSION_CHANGED': 9, 'REMOVED': 3, 'ADDED_SINCE': 111} |
| 17 | Spatial registration benchmark (synthetic) | PASSED | executed | 0 |  |
| 18 | Report OCR smoke (synthetic printed report) | PASSED | executed | 0 |  |
| 19 | Report rendering and evidence tests (node) | PASSED | executed | 0 |  |
| 20 | RSNA head-CT serving parity (300 test slices) | PASSED | executed | 0 |  |
| 21 | DICOM series vs NIfTI parity (cardiac MRI) | PASSED | executed | 0 |  |
| 22 | Upload inference parity (ECG, volume, images) | PASSED | re-validated (earlier 2026-11-15 run) | 0 |  |
| 23 | Chest X-ray attention localisation (NIH boxes) | PASSED | executed | 0 |  |
| 24 | CQ500 head-CT external evaluation, first 10 scans (reproduction run) | PASSED | executed | 0 |  |
| 25 | Verification suite and executed test results report | PASSED | executed | 0 |  |
| 26 | Backend test suite, run as CI runs it (repository root) | PASSED | executed | 0 |  |
| 27 | Volumetric serving parity: stroke MRI | PASSED_WITH_WARNINGS | executed | 0 | 31/37 test cases voxel-identical; 8 voxels differ in total (8.974042581832051e-05 of foreground) |
| 28 | Volumetric serving parity: glioma MRI | PASSED_WITH_WARNINGS | re-validated (earlier 2026-11-15 run) | 0 | 0/73 test cases voxel-identical; 1057 voxels differ in total (0.00013326642694679933 of foreground) |
| 29 | Volumetric serving parity: kidney tumour CT | PASSED_WITH_WARNINGS | re-validated (earlier 2026-11-15 run) | 0 | 0/32 test cases voxel-identical; 1904 voxels differ in total (0.00013530128483635011 of foreground) |

Upload, glioma and kidney parity were not re-executed: no change touches them, so their earlier 2026-11-15 outputs were
re-validated. Kidney parity had first failed this morning because the run omitted `--offline-evaluation-only` (a
configuration error in that run, corrected the same day).

## Report generation, PDFs and screenshots

- `tools/browser-qa/e2e/report-export.spec.mjs` (new) uploads a synthetic laboratory report on the isolated QA stack,
  checks source-linked values, printed intervals, negation and uncertainty in Document Verification, exports the case
  report as JSON and prints the Reports page to PDF with the browser print engine (what "Print / save PDF" does).
- Visual review of the first PDF found a clipped Source documents table (an unbreakable SHA-256 widened it past the
  page) and a measurement row split across pages. Fixed for print only: hashes may break, the shared table wrapper does
  not hide overflow in print, and table rows avoid page breaks. Re-validated: 3 pages, values, units and the
  research-only notice present, no blank or clipped page.
- The four supplied patient PDF documents were not processed: they contain identifying details and processing them
  requires the owner's explicit authorization, which was not given; no redacted derivatives exist. Not uploaded,
  copied, screenshotted or used for training.
- Screenshots, the gallery and manifests are in `artifacts/report-runs/2026-11-15/remediation/` (not synced). The
  earlier OneDrive copy holds only registry, public-dataset and synthetic outputs; nothing new was written there.

## Training queues (inspected, not restarted)

CPU queues 3, 4 and 5 stopped on 2026-11-14 between 16:02 and 17:44 without an error record (the HC18 log ends with a
console interrupt marker). Hippocampus reached epoch 17 with `resume.pt` (validation macro Dice 0.839 at epoch 15) and
can resume; HC18 reached epoch 6 with no checkpoint; GastroVision logged only its start. Free disk C: 40.7 GB, D: 28.9
GB; free RAM 5.7 of 23.4 GB, so any restart should keep DataLoader workers at 0. The GPU stays on hold.

## Remaining blockers

- BiomedCLIP text encoding under transformers 5 (package decision needed).
- Historical packages cannot be fully reproduced (never-committed working-tree state); one historical verification
  record lost on 2026-11-15.
- Supplied patient documents: explicit owner authorization and redacted derivatives needed before any processing.
- HC18 measurement evaluation: no trained model; queue restarts await the owner's decision.
- Live QA-stack scripts (`universal_verify_integration.py`, `universal_verify_workflows.py`, `verify_phase1_gate.py`,
  `completion_live_audit.py`, `completion_research_audit.py`) were not run today.
- Scientific blockers in `docs/universal/remediation/REQUIREMENTS.csv` are unchanged.

## Privacy and publication

`privacy_scan.py --tree`: no findings (in `verify.ps1` on the commit). The project patterns over all 192 remediation
text deliverables: no findings. Nothing was pushed or published. GitHub `main` is `9c85724`; the local history stays
private. A history-free publication candidate is prepared separately and needs the owner's authorization.

## Evidence (SHA-256)

| File | SHA-256 |
| --- | --- |
| `artifacts/report-runs/2026-11-15/remediation/run/summary.json` | `b2320aa307c1586d06d987472dcb2778036ed282b55bb94c433b18b2ff8ea2bb` |
| `artifacts/report-runs/2026-11-15/remediation/REPORT_EXECUTION_MATRIX.csv` | `513468453ce828d0cdcbcd3098a572fd1e20a01035f6677a20f6dec8ca9b2e21` |
| `artifacts/report-runs/2026-11-15/remediation/PDF_VALIDATION_RESULTS.json` | `e965b148399fb8bc8ee3d52821c96bb19e18aa2a7e9d9d59526e8d8d8991a4fd` |
| `artifacts/report-runs/2026-11-15/remediation/SCREENSHOT_MANIFEST.json` | `9205256dd9164b1802bfaa04b7d0280c209e1b78af9f2e70365f0fda6142e8a3` |
| `artifacts/report-runs/2026-11-15/remediation/REPORT_AUDIT_SUMMARY.pdf` | `6feb2bd54a4711dfd26213d9eb5dfa7eeb3a6f97ca256d3184f4df4ecb34261d` |
| `artifacts/report-runs/2026-11-15/remediation/final/verify/20261115T135725Z.json` | `866aaadfaa34b67bc239dbb6e66e1b82be170ecd75abdc8c911228ff37c53ec4` |
| `artifacts/report-runs/2026-11-15/remediation/final/playwright-results.json` | `f2ee1d98d1cc65a6ab66bdbe61600929ae3534d45a04f5e9ea214af2c6bb90b5` |
| `artifacts/report-runs/2026-11-15/remediation/final/playwright-reports/case-report-print.pdf` | `44ee8f9e50a9c384f096442cf9ebb48736976bb1c48a111714a459d3df7e84b7` |
| `artifacts/report-runs/2026-11-15/remediation/run/outputs/multimodal-stack.json` | `bec46c5058e9d73001483dd538f7da706ec4e4292183b81d482f7bc6c9a822a2` |
| `artifacts/report-runs/2026-11-15/remediation/postgres-smoke.txt` | `93194107fd75b79cf324e43b6a2ddadb6ef99673a6bf752a6d95a2beb1bf7bb8` |
| `artifacts/report-runs/2026-11-15/remediation/PRIVACY_SCAN_DELIVERABLES.json` | `2e6703df1e131d2c7840e712a945784e64cd8232c41efa6bbdfd37afab7f73c6` |

Full records: `artifacts/report-runs/2026-11-15/remediation/run/records/*.json` (exact commands, start/end times,
exit codes, source revision, output hashes), `REPORT_EXECUTION_MATRIX.csv`, `SCREENSHOT_MANIFEST.json`,
`REPORT_SCREENSHOT_GALLERY.html`, `REPORT_AUDIT_SUMMARY.pdf`.

## Addendum: owner decisions, 2026-11-15 (evening)

- **Publication:** the verified snapshot of `e376db5e` was published to GitHub `main` as `388cded` (fast-forward on
  `9c85724`; tree `56a31382`; tree and history privacy scans clean). Later local commits are not published.
- **BiomedCLIP:** declared unavailable under transformers 5 (`KNOWN_UNAVAILABLE` in `scripts/verify_multimodal_stack.py`).
  The check still runs; only the exact `batch_encode_plus` failure with transformers >= 5 and open-clip-torch 3.2.0 is
  recorded as UNAVAILABLE; any other failure still fails. Multimodal job: PASSED_WITH_WARNINGS. The 29 jobs are now
  PASSED 21, PASSED_WITH_WARNINGS 5, FAILED 1 (completion package: file modified after recording), BLOCKED 2.
- **Training:** the stopped CPU queues were restarted as one detached sequential job
  (`artifacts/training/resumable/cpu_restart_2026-11-15.cmd`): hippocampus resumed from epoch 17, then HC18 from
  scratch, then the GastroVision development experiment; CPU only, DataLoader workers 0. Model registration after
  training follows the queues' existing evaluation gates.
- **Supplied patient documents:** local processing of redacted copies authorized; redacted copies are prepared outside
  the repository and reviewed by the owner before any analysis.
