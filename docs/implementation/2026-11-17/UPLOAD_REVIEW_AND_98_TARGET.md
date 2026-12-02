# Supplied directives, model evidence and performance development

Review dates 17–18 November 2026. The requested accuracy and precision target remains open for model-specific scientific evaluation.

## Reviewed sources

All 19 named uploads were readable. SHA-256 deduplication found ten distinct documents. The PDF contains 39 pages. The complete source inventory, document headings, duplicate groups, requirement references and model evidence are in [the review manifest](../../../artifacts/upload-review-2026-11-17/inventory-final/review.json).

The uploaded playbooks contain historical status claims, proposed interfaces and instructions addressed to earlier agent sessions. This review treats them as reference material. The current user request authorizes implementation in the existing React and FastAPI application. The canonical application, existing working-tree changes and stored research artifacts were preserved.

All 24 rows in the existing Universal requirements table have their named implementation, test and evidence paths present. Their recorded states comprise 15 verified, seven partial and two blocked requirements. Path presence establishes inventory coverage. Current execution receipts supply the software test results. Independent scientific acceptance remains open for several requirements.

## Implemented performance assessment

The Validation Center now assesses the requested strictly-above-98% objective for binary and multiclass prediction files.

- Binary assessment measures accuracy and positive predictive value.
- Multiclass assessment measures overall accuracy and each class's precision. Macro precision is also reported. An undefined class precision remains explicit.
- Exact binomial intervals retain uncertainty for perfect independent-row samples. Bonferroni adjustment accounts for the number of assessed proportions, targeting 95% joint confidence.
- Grouped predictions use patient or group resampling. Group identities, group support and degenerate cluster intervals have explicit insufficient-evidence states. Cluster-bootstrap coverage is approximate.
- Excluded incomplete rows prevent a complete-input target result. Numerators, denominators, sampling assumptions and excluded-row counts appear alongside the estimates.
- Nonfinite thresholds are rejected. Classification precision now has its own bootstrap interval.
- Saved evaluations reopen with their assessment. Earlier saved results invite re-evaluation. Existing result fields remain available to callers.

The assessment concerns supplied prediction artifacts under their recorded sampling assumptions. Dataset identity, checkpoint identity, frozen thresholds, reference independence and reporting eligibility require their own evidence. The implementation retains a separate evaluation-context verdict.

The interval method was checked against the [SciPy exact-proportion documentation](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats._result_classes.BinomTestResult.proportion_ci.html). The grouped analysis follows recorded resampling assumptions and acknowledges [bootstrap limitations](https://docs.scipy.org/doc/scipy/reference/generated/scipy.stats.bootstrap.html).

## Current model inventory

The audit enumerates 47 entries, including models, processors, frameworks and proposed adapters. Thirty-seven primary checkpoint files match their registered hashes. Seven declared component checkpoint hashes also match.

A fresh loader audit constructed 22 upload-network checkpoints successfully. The runtime receipts identify CUDA as the loader device. Its remaining entries require their dedicated task workflows or have explicit missing/blocked states. The audit's nonzero exit records those remaining entries.

| Historical task | Recorded result | Development gap |
| --- | --- | --- |
| Kvasir v2 classification | Accuracy 92.60%, lowest recorded class precision 80.38% | Both requested measures fall below target |
| GastroVision classification | Accuracy 73.71%, lowest recorded class precision 0% | Rare-class support and controlled model improvement |
| CNMC blood-cell classification | Accuracy 80.72%, lowest recorded class precision 71.05% | External evaluation and class errors |
| MURA classification | Accuracy 82.17%, lowest recorded class precision 80.66% | Study and patient-specific error analysis |
| Malaria cell classification | Accuracy 96.54%, lowest recorded class precision 95.10% | Further controlled improvement and independent evaluation |
| MIT-BIH beat classification | Accuracy 93.04%, lowest defined class precision 26.44% | Severe rare-arrhythmia errors and undefined fusion-beat precision |
| Fetal plane classification | Accuracy 93.53%, lowest recorded class precision 75.37% | Class-specific errors and external evaluation |
| Stroke segmentation | Mean case Dice 75.21%, lesion sensitivity 54.58% | Small-lesion misses and false-positive components |
| Kidney tumour segmentation | Held-out tumour Dice 0 | Failed candidate remains blocked |

These are saved cohort measurements. The review manifest retains their source report hashes. Detection, segmentation, survival, regression and extraction use their task-specific metrics and reference standards.

Five tabular entries initially had checkpoint-to-report version disagreements. Their original checkpoints now have source-bound reproduction reports, cards and input envelopes. Source labels, frozen prediction order, dataset identity, development imputer statistics and live probabilities were checked. Maximum probability differences were between 3.46e-7 and 5.00e-7, consistent with the original six-decimal CSV files. The original checkpoint files and earlier reports were preserved. [The repair receipt](../../validation/models/reconciled-2026-11-17/repair-receipt.json) records the changed references and registry backup.

Original diabetes, heart-disease and thyroid splits retain duplicate-leakage limitations in the reconstructed reports. Model/report identity disagreements now produce typed refusals through research execution and comparison workflows. The TotalSegmentator reference report still lacks some current artifact identity fields.

## Dataset integrity and research qualification

The requested [47-entry research qualification matrix](RESEARCH_QUALIFICATION_MATRIX.md) and [CSV](RESEARCH_QUALIFICATION_MATRIX.csv) identify dataset bindings, absolute observed paths, patient/group declarations, annotation provenance, recorded licensing, current execution states, training gates, measured performance and remaining steps. The complete JSON also inventories 80 canonical dataset entries, earlier candidate-source paths and 27 observed data directories.

The fresh integrity audit inspected all 907,918 rows in 25 prepared manifests. A deterministic 512 MiB byte sample covered 144 files with zero mismatches. Two ARCADE manifests contain cross-split groups. Three recorded content hashes also cross splits in the full PTB-XL metadata. Sixteen entries were written to a separate quarantine manifest. Full-dataset byte verification and independent semantic annotation adjudication remain open.

Six weak-model experiment recipes were refreshed against the live dataset gates. Separate CPU replacement recipes for heart-failure survival and MIT-BIH remain blocked by their resource-rights review. The kidney replacement also retains its explicit rights/hardware hold. Skin development requires canonical dataset binding and a development-only trainer path.

## Executed CPU development experiment

A frozen Kvasir v2 comparison used the existing research-authorized dataset and cached pretrained ResNet-18 weights. Both candidates used the same seed, 256 training images, 128 validation images, three epochs and two CPU threads. The compared loss functions were ordinary cross-entropy and inverse-training-frequency weighted cross-entropy.

| Candidate | Validation accuracy | Validation macro F1 |
| --- | --- | --- |
| Ordinary cross-entropy | 73.44% | 0.7313 |
| Inverse-frequency weighting | 67.19% | 0.6611 |

The experiment used development and validation examples only. Its [protocol and receipt](../../../artifacts/upload-review-2026-11-17/kvasir-ablation-final/receipt.json) preserve the measurements and candidate checkpoint hashes. [Validation diagnostics](../../../artifacts/upload-review-2026-11-17/kvasir-ablation-final/validation-diagnostics.json) add per-class sensitivity, specificity, precision, recall, F1 and AUROC, calibration and conditional bootstrap intervals. Those estimates reuse the development-selection/calibration subset. Existing registry entries were preserved, and candidate promotion remains blocked pending the applicable evidence.

The first two attempts exposed a CPU startup defect in a CUDA-enabled PyTorch build. CUDA availability could report true with zero visible devices, and environment recording attempted cuDNN initialization. Device selection now also requires a visible device, and CPU receipts avoid cuDNN initialization. Both cases have regression coverage. Intermediate failed attempts are retained.

## Development phases

| Phase | Delivery | Acceptance evidence |
| --- | --- | --- |
| Implemented | Supplied-source and model review command | All named sources read, duplicate identities retained, per-entry source evidence and gaps exported |
| Implemented | Accuracy and precision assessment | Numerical, API persistence and browser checks with explicit uncertainty and coverage |
| Implemented | Tabular evidence reconciliation | Five preserved checkpoint reproductions, corrected references and original-development input envelopes |
| Implemented | CPU startup and bounded development comparison | Visible-device checks, CPU environment regressions and two completed research candidates |
| Data-dependent | Weak-model experiments | Eligible datasets, frozen train/validation protocol, candidate checkpoints, reserved final evaluation and actual gains |
| Reference-dependent | Clinical extraction, spatial registration, broad fusion and forecasts | Independent report labels, expert landmarks, paired cohorts and chronological outcome datasets |

## Additional implementation ideas

| Proposal | Concrete next implementation | Acceptance condition |
| --- | --- | --- |
| Evaluation sample planner | Calculate positive-class and patient-group sample requirements for the selected metric family and target before opening a reserved test cohort | Display the confidence method, class denominators and assumptions with a frozen protocol |
| Rare-class acquisition queue | Rank adjudication batches using class support deficits, missed-lesion size and documented error categories | Independent annotations increase the deficient classes' reference support while evaluation examples remain reserved |
| Coverage-constrained model comparison | Compare error and precision at the same accepted-input coverage, retaining every refusal in the denominator | Save matched cohort identities, accepted/refused counts and uncertainty for both models |
| Artifact-change impact preview | Show which reports, input envelopes, calibration objects and comparisons become stale when a checkpoint or dataset changes | A changed artifact invalidates every dependent claim and preserves the previous evidence revision |
| External-site shadow evaluation | Run a frozen eligible model on a prospectively defined external cohort with blinded references | Measure site-specific errors, calibration, applicability refusals and clinician adjudication without using the cohort for model selection |

## Reproduction

```powershell
.venv\Scripts\python.exe scripts/audit_uploaded_directives.py --source-dir C:/Users/johnn/Downloads --output artifacts/NEW-upload-review
.venv\Scripts\python.exe -m pytest backend/tests/test_classification_target.py scripts/tests/test_upload_review.py -q
npm run check
```

The complete required-integration verifier and browser suite use isolated test storage. Their current results, source fingerprints and remaining dependencies belong to the execution receipt for this review.

## Final verification

- Required Python integrations passed 1,691 tests with zero failures, errors or skips in 547.46 seconds. This includes disposable PostgreSQL, WSL NLP and RadGraph execution.
- All 65 browser tests passed with zero skips, unexpected results or retries. Python and browser receipts share the same unchanged source snapshot.
- Type checking, lint and the check build passed. Twenty-four existing React lint warnings and eleven Python dependency warnings remain.
- Nine JavaScript runtime tests and three anatomy asset tests passed.
- Two CPU development candidates completed and received validation-only diagnostic evaluation. Their registry-mutation checks passed.
- Original registered checkpoint identities and the dataset registry were verified against the preserved pre-repair state.

The [execution receipt](UPLOAD_REVIEW_EXECUTION.json) binds the final results, reports and logs. Earlier failed or source-changing attempts remain in the artifact directory. The disposable PostgreSQL service was removed after verification.

For rollback of the five evidence-link repairs, review the stored `registry-before.json` and restore only the affected bundle references against the current registry revision. Preserve the original weights, later user changes and evidence history.
