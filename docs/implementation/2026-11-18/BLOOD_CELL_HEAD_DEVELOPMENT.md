# Blood-cell classifier development

Two actual CPU head-refit experiments completed using the existing registered leukemia-cell and malaria-cell encoders. Sixteen configurations were fitted across 27,313 training images and compared on every one of the original 5,442 validation images. No test image was opened by either development experiment; the 6,257 original test rows, source checkpoints and registered results remain preserved. Both candidates remain below the requested joint accuracy/precision target and neither is promoted.

| Cell task | Training images | Validation images / recorded groups | Original-head validation accuracy | Candidate accuracy | Lowest class precision | Candidate macro F1 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Leukemia / normal precursor cells | 8,157 | 1,430 / 17 | 85.24% | 85.59% | 83.90% | 0.8301 |
| Malaria / uninfected cells | 19,156 | 4,012 / 30 | 95.46% | 95.54% | 93.54% | 0.9553 |

These are same-view development comparisons. They must not be substituted for the original test measurements or described as independent clinical improvements. Class precision includes every declared class; overall accuracy alone does not qualify either model.

## Method, identity and rights

The existing [head development implementation](../../../ml_training/refit_classification_head.py) freezes the registered encoder, fits the feature scaler on training only, and compares logistic heads with C = 0.01, 0.1, 1 or 10 and unweighted/balanced classes. Validation macro F1, then accuracy, selects the head; temperature scaling also uses validation. The selected validation scores and their bootstrap intervals are conditional on those choices.

The live recorded noncommercial research-use gates passed. The completed source byte audit covered all 11,454 CNMC and 27,558 malaria manifest images, with no exact cross-split byte copies. Earlier full pixel decoding found 83 CNMC exact RGB copy sets within splits, zero CNMC cross-split sets and zero CNMC conflicting-label sets; malaria had no exact RGB copy sets. This phase reuses those dated integrity observations rather than claiming new full image hashing or clinical annotation review. Existing repeated cells remain in the full-view diagnostics; they are not independent new patients. Model, archive, annotation and downstream-use rights remain subject to the existing separate qualification requirements.

Source manifests and checkpoint SHA-256 values were checked. The run used two CPU threads, no pretrained download and no new label or patient assignment. Every encoder state tensor outside the classification head was verified bit-identical between original and candidate. Reopened candidates reproduced the first 32 actual validation-image predictions with zero class disagreements and maximum logit error below 0.0001. All saved validation rows and probability vectors were checked separately; complete-image portable parity is limited to that 32-image sample per model.

## Group-level evidence

The [paired analysis](../../../artifacts/development-2026-11-18/blood-cell-head-development-v1) includes per-recorded-group class support, cell accuracy, class recall, corrected errors and newly introduced errors. It also reports accuracy with equal weight per recorded group. That quantity describes performance heterogeneity and is not a patient diagnosis or a replacement for full-cohort cell-level measurements. No quality, confidence or applicability filter removed difficult validation rows.

Leukemia validation has 1,430 cells but only 17 recorded subject clusters. The native head report's bootstrap ranges remain conditional exploratory outputs; its joint target assessment and the paired-difference analysis withhold confidence certification below 20 groups. Malaria validation has 30 recorded slide/patient keys. Its 1,000 paired cluster resamples remain post-selection diagnostics, not an independent superiority test. Recorded group keys do not newly establish physical-patient identity.

The leukemia candidate corrected 16 cell errors and introduced 11 new errors. Normal-cell recall remains 66.07%; Brier score increased from 0.22337 to 0.22683, so slightly higher classification accuracy does not imply better calibration. The malaria candidate corrected 16 errors and introduced 13. Its paired accuracy-difference interval is -0.233 to +0.386 percentage points and crosses zero. Accuracy with equal group weight decreased from 96.88% to 96.81%, despite the small cell-weighted increase. Neither establishes overall superiority.

The reports retain per-class precision, recall/sensitivity, specificity, F1 and AUROC, alongside accuracy, macro F1, balanced accuracy, Brier score, calibration and cluster uncertainty where supported. Positive classes are explicit named cell labels; cells do not become independently confirmed patient diagnoses. Dice is not a classification endpoint.

## Verification and next research phase

Five targeted software regressions passed, including train-only scaling, portable-head consistency, complete-content audit refusal, offline model construction, and a development run whose test-image path must never open. The paired-analysis implementation also passed hand-calculated uneven-group, absent-class and undeclared-label checks. Those checks verify software behavior, not biological accuracy.

Useful subsequent experiments are training-only, patient-grouped comparisons of cell-image normalization and representation adaptation, with a frozen validation protocol and no optimization on final external labels. Leukemia errors particularly require reviewing normal-cell recall and small-cluster support. Any stain or illumination normalization must be fitted without validation/test leakage and retain full-view performance and failure counts. A wider head search alone has not established the requested performance; independent source-appropriate annotation, applicability, rights and external evaluation remain promotion conditions.

From `D:\project`, reproduce each experiment into a fresh directory with:

```powershell
.venv\Scripts\python.exe -m ml_training.refit_classification_head --model-id hematology_cnmc_all_classifier --output artifacts/development-2026-11-18/cnmc-head-reproduction --threads 2 --batch-size 32 --bootstrap 200 --content-audit artifacts/development-2026-11-18/remaining-classifier-byte-integrity.json
.venv\Scripts\python.exe -m ml_training.refit_classification_head --model-id blood_smear_malaria_cell_classifier --output artifacts/development-2026-11-18/malaria-head-reproduction --threads 2 --batch-size 32 --bootstrap 200 --content-audit artifacts/development-2026-11-18/remaining-classifier-byte-integrity.json
```

The [native execution receipt](../../../artifacts/development-2026-11-18/blood-cell-head-development-v1/execution.json), [targeted regression](../../../artifacts/development-2026-11-18/blood-cell-head-development-v1/head-regression.xml), [sealed inventory](../../../artifacts/development-2026-11-18/blood-cell-head-development-v1/inventory.json), and updated [47-model JSON](../../../artifacts/development-2026-11-18/qualification-matrix-blood-current.json) / [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-blood-current.csv) preserve earlier findings and the remaining data, rights, annotation and performance gaps. No clinical activation or above-98% qualification is asserted.
