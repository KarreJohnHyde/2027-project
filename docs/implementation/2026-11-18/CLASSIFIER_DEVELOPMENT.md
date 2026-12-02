# Frozen-encoder classifier development, 18 November 2026

GastroVision improved on the existing development validation cohort. The Kvasir head refit did not improve classification performance. Both original registered checkpoints and their original measurements are preserved. Neither candidate is registered, promoted or clinically validated. The requested above-98% accuracy and precision goal remains unmet.

The [subsequent final-block experiment and expanded integrity review](FINAL_BLOCK_AND_CLASSIFIER_INTEGRITY.md) adds three completed Kvasir epochs, checks every file in all seven prepared classifier manifests and records a newly confirmed MURA train/test content overlap.

The [47-model qualification matrix](../2026-11-17/RESEARCH_QUALIFICATION_MATRIX.md) remains the project-wide inventory of paths, rights, annotations, performance evidence and missing prerequisites. This report adds actual experiments for two entries; it does not replace their original held-out reports with development results.

## What was implemented

The [CPU development pipeline](../../../ml_training/refit_classification_head.py) loads an identity-checked registered checkpoint, verifies its ontology and preprocessing, checks recorded research training authorization, freezes the encoder and extracts features from every training and validation image. It fits eight logistic heads: four regularization values with and without inverse-frequency class weighting. Feature standardization is fitted on training features only. Validation macro F1 selects the head; validation labels also fit its temperature. Existing test images and labels do not enter fitting, selection, calibration or prediction reporting.

The resulting Torch checkpoint contains the original encoder and a portable replacement head with standardization absorbed into its coefficients. Reopening each candidate and inferring 16 real validation images produced zero label disagreements against the feature-based computation. Maximum logit errors were 0.000002862 for GastroVision and 0.000003815 for Kvasir, below the declared 0.0001 tolerance. This is a serialization check on those images, not independent performance validation.

The dataset audit now supports selecting explicit prepared manifests for complete byte checks. The multiclass evaluator accepts a declared ontology, so absent classes retain zero support and undefined precision instead of disappearing from a report. Pipeline macro F1 includes all declared classes and assigns zero to undefined class F1. No model promotion behavior was added.

## Actual measurements

| Model and development cohort | Original validation accuracy | Candidate validation accuracy | Original macro F1 | Candidate macro F1 | Decision |
| --- | ---: | ---: | ---: | ---: | --- |
| GastroVision, 27 classes; 5,587 train / 1,188 validation | 73.15% | 77.61% | 0.5535 | 0.6063 | Preserve candidate for further research; promotion blocked |
| Kvasir v2, 8 classes; 5,599 train / 1,199 validation | 94.41% | 94.08% | 0.9440 | 0.9407 | Retain original model; retain failed comparison as evidence |

Both selected heads used balanced weighting and C=0.01. GastroVision completed in 188.80 seconds and Kvasir in 223.11 seconds on CPU, with two Torch threads and bounded logistic fitting threads. No pretrained download was needed. The hardware detected by environment inventory is separate from the explicitly recorded CPU execution device.

| Candidate diagnostic | GastroVision | Kvasir v2 |
| --- | ---: | ---: |
| Accuracy, conditional 95% interval | 75.38–80.20% | 92.65–95.41% |
| Macro F1, conditional 95% interval | 0.5468–0.6365 | 0.9278–0.9527 |
| Paired accuracy change | +4.46 percentage points | −0.33 percentage points |
| Paired change, conditional 95% interval | +2.78 to +6.07 points | −0.92 to +0.25 points |
| Balanced accuracy | 63.95% | 94.08% |
| Macro precision | Undefined: one class received no predictions | 94.18% |
| Multiclass Brier score | 0.3219 | 0.0889 |
| Expected calibration error, 15 bins | 0.0312 | 0.0125 |

These intervals use 200 resamples of the manifest's near-duplicate groups. They condition on the fitted candidates and reuse the cohort used to select and calibrate them. They do not account for the full selection process or establish generalization, independent superiority, patient-level independence or clinical accuracy. Class-specific precision, recall/sensitivity, F1, specificity and one-vs-rest AUROC, confusion matrices and adjusted precision target intervals are saved in each development JSON. Dice is not applicable to these image-level classification experiments.

GastroVision's Erythema (2 validation examples), Esophageal varices (1) and Ulcer (1) still have zero recall. Varices received no predicted positives, so its precision and the strict macro precision remain undefined. These rare-class failures prevent treating the aggregate improvement as broad task success. Kvasir's paired interval includes zero; its lower point estimate does not establish statistically significant harm, and provides no reason to replace the original checkpoint.

## Data integrity and scientific gaps

All 16,000 files in the two prepared manifests were read and SHA-256 hashed: 4,330,488,269 bytes. There were no missing files, deferred reads, byte-read failures or exact cross-split byte duplicates. Recorded manifest group and path overlap across splits were also zero. Historical source SHA-256 values were absent in these manifests, so these are current content baselines, not proof that image bytes match the original training date. The generic audit schema still labels its byte section as a sample; checked counts equal every row in these two selected manifests. It does not certify the project's other datasets.

The source roots are `D:\project\Gastrovision` and `D:\project\kvasir-dataset-v2`; exact absolute image paths, splits and group identifiers are in the prepared manifests. Each dataset has two cross-split identical-dHash appearance candidates, which require source review: a dHash collision alone proves neither duplicate content nor patient identity. Patient identifiers are unavailable, and the recorded grouping does not establish patient-level separation. No new semantic annotation adjudication or patient identities were invented.

The canonical registry records GastroVision under CC BY 4.0 and Kvasir under research/educational terms, with recorded noncommercial research authorization. The pipeline checked those local records and operational gates before execution; it did not obtain new permission or expand their scope. Dataset, annotation and derived-weight rights review for promotion remains as recorded in the matrix. Independent, appropriately annotated external cohorts remain missing and must be reserved for final evaluation without label-driven model or threshold selection.

Both source checkpoints, both manifests and the model registry matched their recorded digests after execution. Candidate directories are separate. The audit read test image bytes only for integrity; the development pipeline opened zero test images. No new test performance was measured.

## Reproduction and evidence

Run from `D:\project` in the existing Python environment, with a fresh output directory. Supply the complete matched audit to bind the run to its source manifest:

```powershell
.venv\Scripts\python.exe -m ml_training.refit_classification_head --model-id gi_gastrovision_27class_classifier --output artifacts/development-2026-11-18/gastrovision-reproduction --content-audit artifacts/development-2026-11-18/gi-full-byte-integrity.json --batch-size 16 --threads 2 --bootstrap 200
.venv\Scripts\python.exe -m ml_training.refit_classification_head --model-id gi_kvasir_v2_classifier --output artifacts/development-2026-11-18/kvasir-reproduction --content-audit artifacts/development-2026-11-18/gi-full-byte-integrity.json --batch-size 16 --threads 2 --bootstrap 200
```

The [GastroVision report](../../../artifacts/development-2026-11-18/gastrovision-head-refit-v1/development.json), [Kvasir report](../../../artifacts/development-2026-11-18/kvasir-head-refit-v1/development.json), protocols, selection tables, validation prediction CSVs and candidate checkpoints are retained in their experiment directories. [Paired GastroVision diagnostics](../../../artifacts/development-2026-11-18/gastrovision-head-refit-v1/paired-development-analysis.json) and [paired Kvasir diagnostics](../../../artifacts/development-2026-11-18/kvasir-head-refit-v1/paired-development-analysis.json) retain the unsuccessful result as well as the successful one. The [complete byte audit](../../../artifacts/development-2026-11-18/gi-full-byte-integrity.json) records every checked file's content hash. The [execution inventory](../../../artifacts/development-2026-11-18/execution.json) binds artifacts and source checks.

The [focused regression results](../../../artifacts/development-2026-11-18/development-regression-junit.xml) contain 70 passes, zero failures, errors or skips. They cover evaluator identity contracts, held-out reporting, classification readiness, training-only statistics, complete content-audit requirements, preservation of absent classes, actual tiny-image portable checkpoint reconstruction and refusal to open test image paths. The earlier full application and browser checks remain historical baseline evidence; this continuation changed Python training/evaluation code and documentation.

## Next development phase

First resolve patient/acquisition provenance and the four appearance candidates, then obtain independent rare-class annotation review with disagreements recorded. Add training-only error taxonomies for esophagitis versus normal z-line and underrepresented GastroVision classes. Any new sampling, augmentation or loss comparison must use existing authorized training data and a separate development-selection protocol; external labels remain reserved.

A useful next implementation is an annotation-priority queue that ranks training images by disagreement between the preserved encoder and candidate, combined with rare-class coverage. Reviewers would see source identifiers and original labels, and record corrections as a separate versioned annotation layer. A subsequent acquisition-level comparison could test a clinician-reviewed class hierarchy, image-quality covariates and uncertainty-based abstention, reporting coverage and per-class error rates rather than raising accuracy by silently excluding difficult cases. Each proposal remains an experiment until measured; none carries an assumed 98% score.
