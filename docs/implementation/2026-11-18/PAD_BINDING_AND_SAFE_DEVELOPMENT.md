# PAD canonical binding and safe paired development

PAD-UFES-20 now has a verified canonical research record. The old fixed-path publishing trainer has been replaced by an isolated development workflow, and both image-only and image/clinical arms completed actual CPU experiments. The trials did not produce a meaningful improvement: the original registered models and their original measurements remain unchanged. The 98% accuracy/precision goal remains unmet.

## Source identity and recorded research use

The [publisher page](https://data.mendeley.com/datasets/zr7vgbcyr2/1) identifies version 1 under CC BY 4.0 and reports 2,298 images, 1,373 patients and 1,641 lesions. The existing local distribution is the previously downloaded Kaggle mirror. Its 3,599,534,454-byte archive again matched the recorded SHA-256 and CRC32C; its `metadata.csv` exactly matched the extracted metadata bytes. No new dataset was downloaded and no publisher-signed cryptographic equivalence was inferred.

The [registration receipt](../../../artifacts/development-2026-11-18/pad-registration/receipt.json) records checks of every image hash and every source-to-prepared join: image name/path, patient key, lesion key, diagnosis, split and clinical features. All 2,298 joined correctly. Source images are under `C:\MedTwin_Datasets\PAD_UFES20\extracted`; paired source records are in `D:\project\_derived\datasets\multimodal\pad-ufes-20\samples.jsonl`, and image rows are in `D:\project\_derived\datasets\pad-clinical-image\samples.csv`.

The metadata has 1,641 distinct lesion-ID values but 1,891 patient/lesion combinations. Exactly 250 lesion IDs occur under two patient keys. This is recorded as an unresolved source-reference relationship, not proof that the keys denote the same person. No patient keys were silently merged from lesion-ID reuse. Source-provided patient and exact-copy grouping are documented; physical identity remains independently unverified.

The new canonical entry in [tasks.json](../../../dataset_registry/tasks.json) uses dataset ID `pad-ufes-20` and task ID `pad-ufes-20-clinical-classification`. The other 80 dataset records are unchanged. Research authorization records the existing owner instruction from 14 November and the verified source licence. It creates no new owner, consent, clinical, commercial or derived-weight approval. Separate derived-weight rights records remain `REVIEW_REQUIRED`.

The task is explicitly `EXPLORATORY_TRAINING_ONLY`, with `validation_ready=false`. Source-label questions remain open, and melanoma has only 38 training, 9 validation and 5 test examples. Dataset research eligibility is separate from model promotion and clinical qualification. The [source-verification record](../../validation/datasets/PAD_UFES20_SOURCE_VERIFICATION_2026-11-18.json) and [current matrix](../2026-11-17/RESEARCH_QUALIFICATION_MATRIX.md) preserve these distinctions.

## Reliability repair and implemented workflow

The earlier `ml_training.skin_fusion` entry point could overwrite fixed checkpoint, report, cache and registry paths. Its publishing implementation is removed. The [entry point](../../../ml_training/skin_fusion.py) now delegates to [the safe development module](../../../ml_training/skin_development.py), requiring `--development-only`, `--exploratory` and a fresh `--output` directory. There is no publishing or registry-writing path in that workflow. The feature extractor receives an explicit experiment cache directory.

Before model construction, the workflow checks the live canonical research gate, task/version eligibility, paired checkpoint hashes, classes, normalization and matching frozen encoders. It checks the recorded copy-group map by hash. Only the 1,637 training and 357 validation records enter image extraction, metadata fitting and selection; reserved test records are removed before feature work. The older all-split feature cache is not reused.

The encoder comes from the existing registered frozen ResNet-18, without downloading weights. Linear heads compare C values 0.01, 0.1 and 1.0, using balanced training weights and train-only standardization. The clinical arm fits age/gender/region encoding on training rows only. Diagnosis, biopsy indicators, patient IDs and lesion IDs are not input features. Selection and temperature fitting reuse validation, so all results remain exploratory development evidence.

Each candidate is serialized with its encoder and head; the clinical arm also stores its metadata encoder and clinical coefficients. Reopening each candidate and inferring 16 real validation images produced zero label disagreements. Maximum logit differences were 0.000001431 and 0.000002384. This verifies serialization for those examples, not independent performance.

## Measured development results

The [native execution receipt](../../../artifacts/development-2026-11-18/pad-paired-execution.json) records exit code zero, 100.63 seconds, two CPU threads and unchanged source files during the experiment. The original encoder and model registry were preserved.

| Arm, same 357 validation examples on CPU | Original checkpoint accuracy | New head accuracy | Original macro F1 | New macro F1 |
| --- | ---: | ---: | ---: | ---: |
| Image only | 59.10% | 58.82% | 0.5201 | 0.5121 |
| Image + age/gender/region | 70.03% | 70.03% | 0.57804 | 0.57811 |

The [image report](../../../artifacts/development-2026-11-18/pad-paired-development-v1/image_only/development.json) and [clinical-arm report](../../../artifacts/development-2026-11-18/pad-paired-development-v1/image_tabular/development.json) retain per-class sensitivity/recall, specificity, precision, F1 and AUROC, confusion matrices, Brier score, calibration and confidence intervals. New-head macro precision was 51.24% for image-only and 60.92% for the clinical arm. Accuracy intervals were 53.40–64.15% and 64.52–74.94%, respectively. Neither trial supplies evidence of a meaningful gain over its original same-cohort baseline.

Intervals use 200 bootstrap resamples of copy-linked publisher patient keys and condition on the models fitted using this reused validation cohort. The shared helper uses a generic near-duplicate-group label in its interval JSON; the actual key map is bound in the canonical preparation record. It does not establish biological patient independence or account for all selection uncertainty.

These are full-cohort forced-score diagnostics. No rows were removed to improve metrics. All clinical attribute records passed the documented age/gender/region input checks, but image quality and feature-space applicability gates were not evaluated as deployment coverage. These values must not be described as serving or clinical accuracy.

The original 304-image historical test results remain 55.92% image-only accuracy and 65.79% clinical-arm accuracy in their original reports. They were not replaced by the new validation results. The development pipeline opened zero test images. A separate regression test rechecked saved original predictions; it did not optimize a model or threshold.

## Full-input ambiguity and remaining science

The pixel audit had identified thirteen PAD identical-image sets with different source labels. The [full-input check](../../../artifacts/development-2026-11-18/pad-full-input-ambiguity.json) applied the original clinical model's exact encoded age/gender/region contract. Three sets still contain identical image and encoded clinical inputs with differing recorded labels. Ten sets become distinguishable through those additional attributes. This does not adjudicate which diagnosis is correct or establish that the clinical features identify the intended lesion.

The next useful phase is qualified source/lesion-reference review, including those three full-input ambiguity sets and the reused lesion identifiers. If a photograph can refer to multiple lesions, a future lesion-specific task may need a source-bound lesion reference and independently annotated ROI. The dataset does not currently supply such masks or boxes, so none were invented. Any new feature or ROI contract needs separate training and evaluation; changing the task must not be presented as a higher score on the original benchmark.

Independent annotated external cohorts, rare-class reference support, task-specific evaluation and applicable rights reviews still gate promotion. No new clinical annotations, identity proofs or approval records were invented. The [updated 47-model JSON matrix](../../../artifacts/development-2026-11-18/qualification-matrix-pad-current.json) and [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-pad-current.csv) add the canonical binding, exact remaining data/rights conditions and trial evidence while preserving prior model measurements.

## Reproduction and checks

Re-inspect without changing the existing canonical registry, or run another exploratory trial in a fresh directory:

```powershell
.venv\Scripts\python.exe scripts/register_pad_dataset.py --output artifacts/development-2026-11-18/pad-inspection-reproduction
.venv\Scripts\python.exe -m ml_training.skin_fusion --development-only --exploratory --output artifacts/development-2026-11-18/pad-development-reproduction --threads 2 --bootstrap 200
```

`--apply` is only for a new canonical registration; it refuses to overwrite an existing dataset identity. [Reinspection](../../../artifacts/development-2026-11-18/pad-reinspection/receipt.json) completed after registration and preserved the registry. The original registration's staged gate hash matches the committed task registry; the execution inventory records a fresh gate check against the live path.

The [combined regression result](../../../artifacts/development-2026-11-18/pad-development-regression.xml) has 28 passes, zero failures/errors/skips. It covers authenticated registry output, preserved original skin inference, source joins, feature leakage, fresh output requirements, test-image exclusion and paired portable checkpoints. Eight registration checks passed again after the inspection/receipt-path correction. That correction changed only registration bookkeeping after the trial; the development modules and numerical results are unchanged. The [execution inventory](../../../artifacts/development-2026-11-18/pad-development-inventory.json) binds these artifacts and the before/after evidence.
