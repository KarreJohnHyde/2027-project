# Protected-history tabular development

Nine tabular development experiments completed using the existing, source-verified UCI cohorts. Across 106,186 source rows, 28,063 rows were protected from new fitting through saved historical test membership and source-person/predictor links. The run evaluated 87 candidate configurations and preserved every registered model and original test result. None established the requested above-98% accuracy and precision with appropriate independent evidence, so no candidate was promoted.

## Implemented workflow and reliability repairs

The [new development pipeline](../../../ml_training/tabular_development.py) checks the live recorded research-use gate before loading each cohort. It verifies the archive against its existing download receipt, the source dataset version against the registered checkpoint, and the checkpoint SHA-256. It does not register datasets, rewrite model cards or publish weights.

For each cohort, it reconstructs both historical split protocols: original publisher/person keys, and the later grouping of identical feature-plus-label records. All 21 discovered saved test-prediction files matched one of these protocols by exact group order and source-label integrity. The labels were checked only to identify the recorded source rows; no test predictions were computed and no test score selected a model or threshold. This protects identifiable local history; it cannot establish that no other test exposure occurred outside the available records.

New technical components join source-person keys with identical predictor vectors **without consulting the outcome**. Differing outcomes on identical available predictors remain recorded; they are not automatically label errors or proof of one patient. Whole components touching any recorded historical test are protected. Training components touching retained validation are excluded. The current validation view is retained after historical-test protection; rows are not reassigned to find a higher score.

The [tabular CLI](../../../ml_training/tabular.py) now requires a fresh development output directory and explicit development/exploratory flags. Its old fixed-path `train_cohort` publication entry refuses execution before writing a registry or checkpoint. The earlier source implementation is retained privately as `tabular-before-protected-development.py`; source loaders and historical split helpers remain available for audit reproduction.

Model selection uses three-fold stratified group cross-validation within training only. Each fold fits its own imputation, scaling and categorical vocabulary. The fixed grid compares logistic regression, histogram gradient boosting, extra trees and RBF SVM. RBF fitting is bounded to at most 5,000 training rows; dense preprocessing has an explicit memory estimate/limit. Estimator-internal random validation and SVM probability fitting are disabled. SVM decision scores are calibrated using the same grouped training-only out-of-fold protocol, rather than its built-in probability path, which uses internal cross-validation. [Official SVC documentation](https://scikit-learn.org/stable/modules/generated/sklearn.svm.SVC.html).

The candidate with highest training out-of-fold macro F1 is selected, with balanced accuracy and AUROC as tie breakers. Platt calibration then fits that candidate's training out-of-fold scores, and a predeclared threshold grid selects training out-of-fold macro F1. Those selection/calibration scores are not unbiased final estimates. Retained validation outcomes do not select parameters, calibration or thresholds.

The [scoring adapter](../../../backend/app/services/tabular_inference.py) now supports declared binary decision scores as well as the existing probability/logit path. Original checkpoints retain their previous default behavior. Every actual candidate was reopened from its saved joblib file and reproduced all validation probabilities exactly. This enables research artifact scoring; it does not register or clinically activate a candidate.

## Completed experiment and protected cohorts

The [native execution receipt](../../../artifacts/development-2026-11-18/tabular-protected-execution-v1.json) records exit code zero, 173.17 seconds, two CPU threads and unchanged source during the run. No source model or dataset registry changed. All nine cohorts passed the existing recorded research-use gates; no new source permission or approval was invented.

| Cohort | Training rows | Retained development validation | Protected historical-test components, rows |
| --- | ---: | ---: | ---: |
| Breast cancer | 406 | 82 | 81 |
| Cervical biopsy | 528 | 97 | 233 |
| Chronic kidney disease | 285 | 58 | 57 |
| Diabetes readmission | 60,898 | 12,076 | 26,364 |
| Heart disease | 562 | 108 | 249 |
| Hepatitis mortality | 111 | 22 | 22 |
| Hypothyroidism | 1,893 | 382 | 877 |
| Liver patient | 356 | 72 | 155 |
| Parkinsons voice | 145 | 25 | 25 |

The saved test files identify 28,017 distinct source-row indices. Conservative person/predictor closure protects another 46 linked rows, producing 28,063 protected rows. A further 17 training rows linked to validation are excluded separately. The [partition manifests and protocols](../../../artifacts/development-2026-11-18/tabular-protected-development-v1) retain original row/group identifiers, component hashes, original partitions and their new development/protection state. The source files and original test cohorts are unchanged.

## Actual retained-validation measurements

The original baseline and candidate are scored on the same retained rows. Their training histories differ: the baseline used older training protocols and validation-fitted calibration/thresholds, while candidates protect all identified historical test exposure and use training-only selection. These are descriptive development comparisons, not independent superiority tests or replacement test results.

| Cohort | Original baseline accuracy | Candidate accuracy | Candidate positive precision | Candidate positive recall | Candidate macro F1 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Breast cancer | 100.00% | 97.56% | 100.00% | 93.55% | 0.9737 |
| Cervical biopsy | 77.32% | 88.66% | 0.00% | 0.00% | 0.4699 |
| Chronic kidney disease | 100.00% | 100.00% | 100.00% | 100.00% | 1.0000 |
| Diabetes readmission | 65.73% | 76.79% | 18.79% | 30.99% | 0.5486 |
| Heart disease | 87.04% | 85.19% | 83.87% | 89.66% | 0.8500 |
| Hepatitis mortality | 90.91% | 77.27% | 40.00% | 50.00% | 0.6508 |
| Hypothyroidism | 99.74% | 99.21% | 89.47% | 94.44% | 0.9574 |
| Liver patient | 61.11% | 62.50% | 74.47% | 70.00% | 0.5736 |
| Parkinsons voice | 80.00% | 84.00% | 82.61% | 100.00% | 0.7024 |

The cervical candidate detected none of the positive validation cases despite higher overall accuracy. Diabetes accuracy rose while positive recall fell from 59.52% to 30.99%. These cannot be presented as broad clinical improvements. CKD's perfect point score is only 58 development-validation rows; its confidence objective reports insufficient evidence. Hypothyroidism exceeds 98% accuracy but fails the requested precision target, and its existing model notes the near-definitional relationship between source labels and thyroid-test predictors. No independent diagnostic discovery is established.

The experiment [summary](../../../artifacts/development-2026-11-18/tabular-protected-development-v1/summary.json) and per-cohort reports retain sensitivity/recall, specificity, precision, F1, macro F1, AUROC, AUPRC, Brier score, calibration and uncertainty. Accuracy and precision target assessment is below target in eight cohorts and insufficient evidence in CKD. No cohort passes the requested joint objective with independent qualification.

## Uncertainty, provenance and unresolved work

Confidence intervals use source-person/predictor components. Too few components, too little class support and degenerate cluster intervals remain explicit; perfect scores do not receive zero-width certification. A post-run consistency correction also withholds the hepatitis macro-F1 interval when the report's small-class status already withholds other intervals. [The corrected confidence declaration](../../../artifacts/development-2026-11-18/tabular-hepatitis-confidence-reconciled.json) preserves all point scores, predictions and weights, while the original experiment report and exact source version remain retained. The [final regression](../../../artifacts/development-2026-11-18/tabular-development-final-regression.xml) passed 19 tests with zero failures, errors or skips.

Five exact predictor sets have differing recorded outcomes: three in diabetes, one in cervical biopsy and one in hypothyroidism. This can reflect insufficient predictors, stochastic outcomes, source conventions or annotation issues; it does not justify automatic relabeling. Source-person identifiers and copy grouping do not establish independent physical patient identity or applicability to a clinical population.

All validation rows in the retained view contribute to scores. Input applicability envelopes were not used to discard difficult records. These are forced full-view development diagnostics, not measured clinical deployment coverage. Previously exploratory source models retain their existing restrictions. Independent source-appropriate annotations, external cohorts, clinical utility criteria and applicable rights remain necessary for promotion.

Useful next phases are to predeclare clinically justified sensitivity/false-positive trade-offs, evaluate calibration-aware selection within nested grouped training folds, and acquire independently annotated external cohorts without reusing their labels for optimization. Improving accuracy by losing positive-case detection does not satisfy the requested accuracy/precision objective. The original registered models remain in place pending the required evidence.

## Reproduction and current qualification matrix

From `D:\project`, use a fresh output directory:

```powershell
.venv\Scripts\python.exe -m ml_training.tabular --development-only --exploratory --all --output artifacts/development-2026-11-18/tabular-protected-reproduction --threads 2 --bootstrap 200
```

For nonexecuting preparation, add `--prepare-only`. A single cohort can use `--cohort breast-cancer` instead of `--all`. Recorded test memberships that cannot be reconstructed cause refusal, and insufficient development class coverage or the declared memory limit leaves a cohort untrained. No automatic registry promotion occurs.

The [current 47-model JSON matrix](../../../artifacts/development-2026-11-18/qualification-matrix-tabular-current.json) and [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-tabular-current.csv) add these nine experiments while preserving original measurements and earlier image/PAD findings. The [execution inventory](../../../artifacts/development-2026-11-18/tabular-development-inventory.json) binds sources, historical artifacts, partition checks, candidates, actual test outcomes and verification environment. Software tests and development scores do not replace independent clinical validation.
