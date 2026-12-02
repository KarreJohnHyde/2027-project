# MedTwin whole-body research implementation

26 November 2026 · Local working tree based on `0a3108237b93fecb5e47e67ebccaaffd498fabb0`.

During verification, concurrent work recorded the completed kidney trial at `e2c0668825` and the first deterministic-resume fix at `1f92b61d27`. The results below incorporate those records and a subsequent mixed-schema regression check.

## Available in the workspace

| Entry point | What it does | Evidence boundary |
| --- | --- | --- |
| Research → Organ coverage | Searches structures by system, name, research task, modality and registry identifier. Exports the full catalogue, including unmapped records. | Curated tasks have individual model links. Gallbladder segmentation has a registered target. Gallstone detection has an open model gap. |
| Organ coverage → Selected case evidence | Retrieves reviewed or pending source-cited report mentions and eligible native scan outputs from the selected case. Links back to the source upload. | Report citations retain assertion and offsets. Image citations require a matching recorded output and checkpoint. A mention supplies no mask or patient-specific geometry. |
| Organ coverage → Dataset Registry | Opens the matched dataset and task audit with its available labels, preparation version, split counts and licence status. Unmapped dataset entries also link to their audit. | A record without a defined task stays visible as an unprepared dataset. |
| Organ coverage → Anatomy Studio | Opens a packaged standalone model or atlas structure after checking its local geometry. Reference navigation opens with the patient overlay disabled. | The browser test loaded the complete local kidney mesh and exposed its outer surface for selection. Reference geometry alone provides no patient-specific registration. |
| Validation Center → Strict targets | Displays the frozen protocol, applicable metric rows, support, intervals, blockers, historical measurements and a downloadable model ledger. | Published historical scores stay separate from prospective requirements and independent assessments. |
| Multimodal Intelligence and chest radiograph results | Aligns compatible native model outputs with report statements from the same examination. Both sources remain visible for review. Reading comparisons preserves stored records. | The current mappings cover specified chest findings, Kvasir image classes and upper-limb fracture detections. Unrecognised outputs have no comparison. |
| Organ coverage → Prognosis Studio | Opens the registered prognosis system for the organ. The studio scopes scans to that organ, excludes withdrawn evidence and checks longitudinal source identities. | Opening the studio makes no evaluation request. A candidate outcome requires an independently validated cohort, endpoint and horizon before patient forecasting. |
| Dataset Registry → Candidate intake queue | Adds publisher references for abdominal segmentation, prostate MRI and prostate biopsy pathology. | Acquisition, rights review and usage permissions are separate steps. |

## Local inventory

| Measure | Observed |
| --- | ---: |
| Registered models and adapters | 47 |
| Canonical checkpoint files matched by full SHA-256 | 37 of 37 |
| Dataset entries in the task audit | 83 |
| Curated structure profiles across 25 systems | 146 |
| Profiles with at least one registered output target | 56 |
| Curated research tasks with a registered output link | 91 of 137 |
| TotalSegmentator CT classes linked to an organ profile | 117 of 117 |
| Profiles with an audited dataset task | 33 |
| Profiles with a linked reference term or asset | 78 |
| Atlas terms mapped to a profile | 91 of 4,484 |
| Proposed metric/class requirements across 42 registry entries | 1,732 |
| Registered frozen strict protocols | 0 |
| Models meeting all strict independent targets | 0 |

The new CT mappings cover 23 previously unlinked classes across eight existing profiles, including costal cartilages, pelvic bones, the left atrial appendage and named vessels. Side-specific classes retain their side. The portal and splenic vein share a single native model class.

The remaining five registry entries have no supported metric family for their declared task. The historical ledger contributes 156 measurements. For example, CKD AUROC of 0.9973544973544973 and specificity of 0.9523809523809523 describe the recorded cohort. The reviewed version 2 gate requires mandatory metrics and validated units, separates eligible inputs from unsupported inputs, and reconciles counts against the frozen eligibility definition. Coverage must exceed 0.98 across eligible inputs. Incorrect refusal and unsupported-input acceptance must each be below 0.02 on their respective denominators. [Strict target protocol](../validation/INDEPENDENT_EVALUATION_PROTOCOL.md)

The payload audit found at least one declared probe at 40 dataset locations and historical removal evidence for 43. File presence leaves label quality, split independence and eligibility open. Seven additional records cover dataset and annotation rights for PAD-UFES-20, RSNA ICH and MIT-BIH, plus the EchoNet checkpoint. All 551 rights records remain under review. [Rights inventory](../../rights_registry/resources.json)

The complete organ matrix includes per-task model associations, dataset-version matches, reference geometry, available forecast metadata and all unmapped registry and atlas identifiers. The strict ledger includes every registered model, including those with no frozen protocol. [Organ and forecast matrix](../../artifacts/audits/v10-whole-body-coverage-final.json) · [Strict metric ledger](../../artifacts/audits/v10-strict-targets-reviewed-2026-11-26.json) · [Asset inventory](../../artifacts/audits/v10-asset-inventory-post-kidney-2026-11-26.json) · [Meta-AI workstream evidence](../research/META_AI_VALIDATION.json)

## Training and verification boundaries

The authorised kidney r2 run resumed from epoch 34, finished epoch 50, and its launcher recorded exit 0. The test-start marker and final checkpoint both identify the validation-selected epoch 45 and SHA-256 `bd67539d40566e5cb62e4d9c77b201200ddbc24f33b72aff179582bb3cb94a52`. The candidate met its original research gate and remains unpromoted. [Registered test and confidence intervals](../validation/results/KITS19_CPU_R2_REGISTERED_TEST_2026-11-26.md)

All 32 tested patients also appeared in the predecessor's test results. Mean Dice was 0.9231 for kidney, 0.5738 for renal tumour and 0.7485 across the two classes. In all four patients whose reference tumour volume was at most 4 mL, the prediction had zero overlap with the reference tumour. For the other 28 patients, mean tumour Dice was 0.6557. The supplement verifies integer voxel overlap against saved Dice and IoU and reports patient-level summaries without copying source identifiers. No inference was repeated. [Cohort overlap and size-stratified results](../../artifacts/audits/v10-kidney-r2-outcome.json)

The post-completion admission check returned `ADMIT` with 7.5 GiB available against the 6 GiB floor and no active trainer. The isolated PostgreSQL endpoint at `127.0.0.1:55439` refused the runner's connection, and its stopped Docker engine could not confirm the configured container identity. The full runner also requires a clean committed revision. The working tree contains local research changes. Forty-one isolated runner and evidence-package checks passed. Full acceptance and independent scientific evaluation remain open. [Existing experiment protocols](../validation/protocols/) ? [Training and external evaluation plan](../research/TRAINING_AND_EXTERNAL_VALIDATION_PLAN.md)

The spatial registration benchmark tested three synthetic transforms. Mean target registration errors were 0.00534, 0.00696 and 0.01090 mm. The largest error across all three was 0.01648 mm, rounded upward to five decimal places. These measurements apply to the phantom coordinates only. [Benchmark output](../../artifacts/benchmarks/v10-spatial-registration-2026-11-26.json)

The native MRI regression uploaded a 31 × 40 × 24 synthetic volume and ran the registered hippocampus SegResNet checkpoint. Its anterior segment contained 257 voxels in this run. The resulting organ citation carried the source hash, checkpoint hash and finding ID. Withdrawing the upload removed the citation. The phantom has no anatomical reference labels for accuracy evaluation. [Native MRI regression](../../backend/tests/test_native_organ_scan_citation.py)

## Verified software behavior

| Scope | Result |
| --- | --- |
| Combined Python verification | 625 passed with zero skips or failures. The suite covered API contracts, case evidence, model serving, OCR, multimodal comparison, forecasting, strict validation, independent review probes, registry audits and deterministic training resume. It reported ten upstream Torch checkpoint and deprecation warnings. [Combined Python results](../../artifacts/verify/v10-final-reviewed-python.xml) |
| Final organ API and native MRI citation checks | 23 passed with zero skips. The xUnit-compatible run recorded the exact checkpoint, synthetic input and nonempty segmentation output. [Organ source results](../../artifacts/verify/v10-verified-organ-sources.xml) |
| Strict-gate software review | 92 gate tests and 10 review probes passed. The historical probes are preserved. The eligible-input example ran with the reviewer's published version 2 fixture migration. Reviewer identity, sample-size justification and receipt custody require independent study controls. [Review findings](../reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md) · [Post-fix results](../../artifacts/verify/v10-strict-reviewed.xml) |
| Legacy volumetric training resume | A fresh CPU regression reproduced a divergence after interrupting a migrated schema-1 run a second time. The follow-up fix persists the active sampling seed and next patch index. All 11 synthetic controls passed, including checks on patch order, losses, validation results, and best and final weights. These results apply to the tested configurations. The historical kidney trajectory remains unverified. [Before](../../artifacts/audits/v10-volumetric-resume-followup-before-20261126T131111345Z.xml) · [After](../../artifacts/audits/v10-volumetric-resume-followup-20261126T131204356Z.xml) |
| Candidate outcome and improvement ledgers | All 12 V9 ledger checks and 3 kidney outcome audit checks passed. The V9 ledger now reports the completed kidney candidate and the difference between its original gate and its strict target. [V9 ledger](../research/V9_MODEL_IMPROVEMENT_LEDGER.md) · [Outcome audit tests](../../artifacts/verify/v10-kidney-outcome-audit.xml) |
| Registry and geometry checks | 27 passed with zero skips. [Registry and geometry results](../../artifacts/verify/v10-registry-geometry.xml) |
| Meta-AI | 118 focused software checks passed. The report traces 14 workstreams to local code, tests and recorded evidence, including two historical estimates verified against their source files. Some checks overlap the integrated suite. [Meta-AI verification commands and results](../research/META_AI_VALIDATION.json) |
| Frontend | 19 runtime checks and 3 anatomy asset checks passed. Type checking and the production build passed. Lint reported five existing warnings. [Frontend check output](../../artifacts/verify/v10-completion-frontend.log) |
| Browser workflows | 15 passed in Edge against an isolated API and worker. They covered catalogue search and exports, mobile layout, report citations, packaged kidney geometry, prognosis links, landmark review and session handling. The dataset workflow verified mapped, unprepared and unknown task records while a model registry request was still pending. [Organ browser tests](../../tools/browser-qa/e2e/organ-targets.spec.mjs) · [Run result](../../artifacts/verify/v10-final-reviewed-browser/results/.last-run.json) |

The saved organ matrix and strict metric ledger matched fresh exports from the local registries. Patient-level accuracy and prognosis remain open evaluation questions.

| Saved export | SHA-256 |
| --- | --- |
| Organ coverage, catalogue version 2026.11.26.2 | `14261292e21b5f43ad7f59af9e508e70cdcd41df22043e475b5af69c17d34a4e` |
| Strict target ledger | `ca99bdf86be295c079846e28385057ef49eea7a3cae2a0e20c920625a6a807dc` |
| Reconciled local asset inventory | `c188b3b8d216667378a7f1b124702b5069e669a4a46594ae4c8ce5e7423732d4` |

## Reproduction

Run these from the repository root with the installed environment. Supply new destination filenames for the two read-only registry exports.

```powershell
.\.venv\Scripts\python.exe scripts/export_capability_coverage.py --organ-profiles artifacts/audits/organ-coverage-new.json
.\.venv\Scripts\python.exe scripts/export_strict_targets.py --output artifacts/audits/strict-targets-new.json
.\.venv\Scripts\python.exe scripts/export_strict_targets.py --schema protocol
.\.venv\Scripts\python.exe scripts/verify_meta_ai_traceability.py
.\.venv\Scripts\python.exe scripts/benchmark_spatial_registration.py --output artifacts/benchmarks/spatial-registration-new.json
.\.venv\Scripts\python.exe scripts/audit_kidney_r2_outcome.py --output artifacts/audits/kidney-r2-outcome-new.json
npm.cmd run check
npm.cmd run test:anatomy-assets
npm.cmd run test:runtime
```

<details>
<summary>Reproduce the combined Python verification suite</summary>

Run from the repository root. The backend test harness creates a disposable database and upload directory.

```powershell
$env:CUDA_VISIBLE_DEVICES = '-1'
$env:OMP_NUM_THREADS = '1'
$env:MKL_NUM_THREADS = '1'
$env:OPENBLAS_NUM_THREADS = '1'
$backendModules = @(
  'abstention_and_series_refusal_contracts', 'catalog_and_lab', 'clinical_nlp_evaluation',
  'correction_decisions', 'cxr_research', 'evidence_and_fusion', 'forecast_abstention',
  'full_pipeline_api', 'heterogeneous_evidence', 'image_2d_serving_contracts',
  'longitudinal_evidence_boundaries', 'measurements_and_longitudinal', 'medtwin2_capabilities',
  'metrics_experiment_evidence', 'native_organ_scan_citation', 'non_2d_serving_contracts', 'ocr', 'ocr_evaluation',
  'organ_case_evidence', 'organ_coverage', 'report_model_alignment', 'report_photo_extraction',
  'spatial_registration', 'strict_targets', 'universal_catalogue', 'universal_geometry',
  'universal_intelligence', 'universal_structures'
)
$modules = @($backendModules | ForEach-Object { "backend/tests/test_$_.py" })
$modules += 'scripts/tests/test_anatomy_manifest_and_rights.py',
            'scripts/tests/test_audit_v8_asset_inventory.py',
            'scripts/tests/test_build_model_evaluation_ledger.py',
            'scripts/tests/test_audit_kidney_r2_outcome.py',
            'scripts/tests/test_build_v9_improvement_ledger.py',
            'scripts/tests/test_volumetric_resume_reproducibility.py',
            'scripts/tests/test_volumetric_profile.py',
            'scripts/tests/test_volumetric_selection.py',
            'scripts/tests/test_run_verification_package.py',
            'docs/reviews/report_alignment_review_probes.py'
$reviewCopy = 'artifacts/verify/strict_gate_review_probes.py'
$migration = 'docs/implementation/patches/strict_gate_review_probes_R5_eligibility_schema.diff'
if (!(Test-Path -LiteralPath $reviewCopy)) {
  New-Item -ItemType Directory -Force artifacts/verify | Out-Null
  Copy-Item -LiteralPath docs/reviews/strict_gate_review_probes.py -Destination $reviewCopy
  git apply -p3 --directory=artifacts/verify $migration
  if ($LASTEXITCODE) { throw 'Could not apply the version 2 review fixture migration.' }
}
git apply --reverse --check -p3 --directory=artifacts/verify $migration
if ($LASTEXITCODE) { throw 'Review fixture differs from the published migration.' }
$modules += $reviewCopy
.\.venv\Scripts\python.exe -m pytest -q $modules
```

</details>

After the frontend build above, reproduce the browser workflows in a fresh isolated workspace.

```powershell
$env:MEDTWIN_E2E_PYTHON = (Resolve-Path .\.venv\Scripts\python.exe).Path
$env:MEDTWIN_E2E_CHANNEL = 'msedge'
$env:MEDTWIN_E2E_STATE = Join-Path $env:TEMP ('medtwin-organ-qa-' + [guid]::NewGuid())
$env:CUDA_VISIBLE_DEVICES = '-1'
Push-Location tools\browser-qa
try {
  .\node_modules\.bin\playwright.cmd test e2e/organ-targets.spec.mjs e2e/capability-coverage.spec.mjs e2e/landmark-manifests.spec.mjs e2e/identity-entry.spec.mjs
} finally { Pop-Location }
```

The independent-cohort protocol supports registering a prospective freeze before first outcome access. The CLI and protocol require a registered model, its exact checkpoint, the intended population and a specific split. The experiment protocols in this repository retain their own resource and training admission conditions.

## Priorities

1. Restore the owned disposable PostgreSQL acceptance target, verify its identity and run the complete package against a reviewed, committed revision.
2. Resolve research rights and freeze one organ-specific protocol against a fresh labelled cohort before examining outcomes.
3. Investigate small renal tumours on permitted development data. Preserve the completed test cohort when assessing any new candidate.
