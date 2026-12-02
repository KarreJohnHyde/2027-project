# RSNA threshold isolation and source-metadata review

The RSNA operating-point entry point no longer rewrites a registered checkpoint, report, model card or registry. It now requires explicit development mode and a fresh experiment output, and can create an unpromoted threshold-only candidate after its live source/right gates pass. The original network weights, thresholds, historical test results and CQ500 external report remain preserved.

The [actual current preparation](../../../artifacts/development-2026-11-18/rsna-threshold-gate-v2/execution.json) was refused with `CANONICAL_RSNA_DATASET_TASK_BINDING_REQUIRED`, before model construction or candidate-directory creation. No real RSNA threshold experiment or new medical score was produced. The above-98% project goal remains unmet.

## Corrected threshold algorithm

The [repaired implementation](../../../ml_training/rsna_ich_operating_points.py) evaluates F1 only after a complete group of equal probabilities enters the predicted-positive set. The previous cumulative-prefix search could select an unattainable intermediate score inside a tie group. A synthetic control with labels `[1,0,0,1]` and scores `[0.9,0.9,0.9,0.1]` demonstrates the difference: cutoff 0.9 actually attains F1 0.4, while cutoff 0.1 attains F1 2/3. The old prefix calculation could choose 0.9 based on the intermediate 2/3 value. This demonstrates the mathematical defect; its effect on real RSNA tuning has not been measured.

The new solver is invariant to ordering within ties, chooses the highest threshold when attainable F1 values are equal, and preserves full floating-point thresholds through saving and replay. Undefined precision remains `null`. A validation label missing either class retains its original threshold with an explicit deferred status. Validation estimates/intervals are labelled conditional because those same rows select the thresholds; neither calibration nor independent clinical qualification is inferred from F1 selection.

## Actual full manifest findings

The [read-only full metadata review](../../../artifacts/development-2026-11-18/rsna-threshold-preflight-v1/full-manifest-review.json) inspected all **753,015 rows** in the existing local manifest. It found **752,763 unique source entries**, 18,937 recorded patient keys, no patient key crossing splits, no study key crossing patient/split identity, no nonbinary label rows and no recorded `any=0` with a named subtype positive. These are metadata checks, not physical-patient or clinical-label adjudication. The complete source-row digest matches the frozen checkpoint's recorded dataset version.

| Split | Original rows | Extra identical rows | Proposed development-view rows |
| --- | ---: | ---: | ---: |
| Training | 604,258 | 189 | 604,069 |
| Validation | 73,946 | 63 | 73,883 |
| Test | 74,811 | 0 | 74,811 |

Four source entries occur 64 times each. Their repeated records have identical patient/study/split identities and label vectors; none cross splits. The 252 extra rows are in training/validation. Repetition affects observation weighting and requires an explicit cohort policy; it is not evidence of 252 additional independent observations. Original model-training history and measurements have not been rewritten to claim a unique-entry cohort.

The separate [structural proposal](../../../artifacts/development-2026-11-18/rsna-duplicate-curation-proposal-v1/proposal.json) retains the first identical training/validation record per source entry and every original test row. It records the excluded row indices, source/view versions and matching original/proposed test-row digests. Its selection rule uses source-record identity, never model scores. The original manifest is unchanged, labels are unchanged, and the proposal is not installed in the canonical registry. It does not create independent annotations or approve model promotion.

An explicit `--deduplicate-development-rows` option can derive the same calibration view from the unchanged original manifest after rights gates pass. Conflicting reference records still cause refusal. The checkpoint keeps its original training-data version, while the candidate records the separate development-view version and exact validation-prediction hash. This avoids relabelling the original model's training history as deduplicated.

The review decoded no source images and computed no model predictions. Full image/archive integrity and semantic annotation review remain separate requirements. The prior CQ500 study remains historical external evidence; its labels were not used to select a new threshold and it is not treated as a new independent final cohort.

## Rights and candidate preservation

The existing report's legacy owner-confirmed dataset-licence note is preserved. There is no matching canonical RSNA dataset/task binding with the source manifest and model dataset version in `dataset_registry/tasks.json`. The code requires that binding, an eligible task, live recorded research-use authorization and a matching canonical archive hash before tuning. No licence, dataset ID, path, source hash or approval record is invented to open the gate.

The [existing weights-rights record](../../../artifacts/development-2026-11-18/rsna-threshold-preflight-v1/existing-weight-rights.json) matches the registered checkpoint hash and remains `REVIEW_REQUIRED`; research/training/modification and licence fields remain unset. Applicable rights, independent source-appropriate annotations and fresh final evaluation still require resolution before promotion. This phase adds no approval or reviewer identity.

When eligible, the pipeline uses frozen EfficientNet-B0 weights without a pretrained download, predicts all selected validation rows, and saves full-precision thresholds into a new checkpoint. It reopens that checkpoint and verifies every network-weight tensor remains identical to the original. All eight review-candidate artifact roles are emitted in the fresh directory. The original model registry and reports are never updated, and original test-prediction files are not read by the tuning path. No CQ500 labels enter the code path.

## Verification and reproduction

Thirty-eight targeted Python tests passed with zero failures, errors or skips. They cover the tie-group counterexample, permutation invariance, 100 comparisons against exhaustive attainable cutoffs, threshold precision, deferred labels, patient/cohort identity, frozen-source version mismatch, canonical-gate refusal, unchanged originals, an unopened test-prediction sentinel, offline construction, candidate roles, and the explicit development-view policy preserving all test rows. The broader targeted run includes the isolated 2D output and classification-objective controls. Software tests are not medical performance evidence.

The current command, using a fresh directory, is expected to stop at the missing canonical binding:

```powershell
.venv\Scripts\python.exe -m ml_training.rsna_ich_operating_points --development-only --prepare-only --deduplicate-development-rows --output artifacts/development-2026-11-18/rsna-threshold-preparation-reproduction
```

After the recorded research prerequisites are satisfied, removing `--prepare-only` permits a development threshold study. The duplicate option is explicit; its default is to refuse repeated source entries. The command cannot promote a model or overwrite the original registered checkpoint. The archived pre-repair source remains available privately for forensic reproduction of historical behavior.

The [updated bounded write-site census](../../../artifacts/development-2026-11-18/training-output-write-sites-after-rsna.json) now identifies sites in 11 other source files, including nine direct registration callers. This is not a whole-program safety proof; remaining legacy output migrations are still required. The [sealed inventory](../../../artifacts/development-2026-11-18/rsna-threshold-inventory.json), [regression](../../../artifacts/development-2026-11-18/rsna-threshold-curation-regression.xml), and updated [47-model JSON](../../../artifacts/development-2026-11-18/qualification-matrix-rsna-current.json) / [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-rsna-current.csv) retain earlier measurements alongside the exact new data/rights gaps.
