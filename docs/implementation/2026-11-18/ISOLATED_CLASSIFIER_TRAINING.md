# Isolated classifier training and real-cohort preparation

18 November 2026. The shared image-classification CLI now requires an explicit development run and a fresh output directory. Its historical default test evaluation, fixed report/card replacement and automatic model registration are retired. No medical model was trained, scored or promoted in this phase.

The current [47-model JSON matrix](../../../artifacts/development-2026-11-18/qualification-matrix-classifier-isolation-current.json) and [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-classifier-isolation-current.csv) preserve every earlier model entry and measurement, and add the new preparation evidence for seven registered classifiers. The TB preparation is recorded separately as an unregistered development task.

## Implemented behavior

- `python -m ml_training.classify` delegates to `ml_training/classification_development.py`. Both commands require `--development-only --output`; the output must be fresh and inside the permitted private artifact area.
- The complete manifest is checked before sample caps: split roles, unique source entries, groups, source paths, recorded content hashes and available patient/subject-cluster/study identities. Test labels do not define the class vocabulary, class weights, model selection or temperature fitting.
- Actual fitting additionally requires a complete native-RGB audit bound to the exact manifest, hash-verified row records and findings. Duplicate/conflicting-label summaries are recomputed from the row receipts. All current image bytes, including protected test bytes, must match those receipts before fitting and again before a review candidate is finalized. Reading test bytes for integrity does not decode, fit or predict test images.
- Native-RGB copies across splits and unresolved identical-image label conflicts block fitting. Preparation may record these blockers without opening images or constructing models.
- Model construction is offline. Warm starts must match the registered checkpoint hash, task, dataset version, ordered classes, image size and architecture. Training and modification rights for the source weights are checked separately from the dataset research-use gate. CPU is the default; CUDA requires an explicit request and an available device.
- Every selected training row is visited, including a partial final batch. Nonfinite loss/gradients are rejected. Short controls use a constant learning rate rather than an ill-defined short one-cycle schedule.
- Fresh outputs contain validation predictions and eight hash-bound review roles: weights, preprocessing, labels, decision rule, calibration, evaluation, split manifest and model card. Validation accuracy, class precision, sensitivity/recall, specificity, F1, AUROC and calibration are reported. Confidence intervals are withheld on this reused model-selection/calibration set; it is not independent final evidence.
- All 20 existing shared helper/class definitions remain AST-identical, including image transformations, scoring and the builders used by earlier development pipelines. The old fixed-path card publisher now refuses execution.

## Actual preparation results

All eight preparations completed using the real local registries and manifests: **110,515 rows**. Guards refused any image decode, model construction or checkpoint deserialization during these preparations. Source registries, rights records, manifests, original checkpoints, reports and cards remained unchanged.

| Cohort | Train / validation / protected test | Data prerequisite for new fitting | Source-weight prerequisite |
| --- | --- | --- | --- |
| Kvasir v2 | 5,599 / 1,199 / 1,202 | Review one identical-RGB conflicting-label set | Training and modification review required |
| GastroVision | 5,587 / 1,188 / 1,225 | Existing rare-class limitations require exploratory interpretation | Training and modification review required |
| C-NMC leukemia | 8,157 / 1,430 / 1,867 | Existing patient/annotation and independent-evaluation limitations remain | Training and modification review required |
| MURA | 30,370 / 6,438 / 3,197 | Curate one cross-split native-RGB copy set, preserving test rows | Training and modification review required |
| NLM TB chest radiographs | 559 / 118 / 123 | Complete a bound native-RGB audit; no registered warm start was used | Explicit random-initialization preparation only |
| Malaria cells | 19,156 / 4,012 / 4,390 | Existing patient/annotation and independent-evaluation limitations remain | Training and modification review required |
| Fetal planes | 5,973 / 1,156 / 5,271 | Curate two cross-split copy sets and review ten conflicting-label sets | Training and modification review required |
| PAD-UFES-20 | 1,637 / 357 / 304 | Review thirteen conflicting-image label sets and the existing clinical-input findings | Training and modification review required |

The dataset research-use gates passed for preparation. The seven selected existing weight resources are still `REVIEW_REQUIRED`; their training-use and modification fields do not authorize refitting. `DATASET_USE_NOT_AUTHORIZED` appears as a generic operation-gate code in these **weight-resource** results; it does not revoke or replace the separate dataset research-use declaration. No permission, reviewer identity or approval was invented.

The seven existing RGB reviews cover 109,715 rows. They were rebound to exact manifests and checked as receipts here; preparation did not repeat image decoding or current image-byte hashing. The additional 800 TB rows have metadata preparation only. None of these checks establishes annotation correctness or independently verified patient identity.

Actual run evidence: [eight-cohort execution](../../../artifacts/development-2026-11-18/classifier-isolation-native-v1/execution.json). The [source revision record](../../../artifacts/development-2026-11-18/classifier-source-revisions.json) points to byte-exact backups for the two revised sources already referenced by earlier sealed inventories. Those inventories remain historical records.

## Verification and remaining implementation

**137 tests passed, with 10 passing subtests.** The suite covers this entry point, dataset auditing, frozen-head and final-block pipelines, pixel auditing, isolated segmentation, RSNA threshold development, class readiness, target qualification and calibration boundaries. The generated software training control performed real gradient updates, retained all five training rows with a partial batch, replayed saved validation probabilities, checked all eight candidate hashes and preserved its original files. Generated controls are not medical performance measurements.

The updated [bounded write-site census](../../../artifacts/development-2026-11-18/training-output-write-sites-after-classifier.json) identifies **ten** remaining modules with legacy report/card/registry write sites, including **eight** direct registry-registration callers. This static census is not a whole-program safety proof. Detector, ECG, echo, survival and other remaining entry points still require review and migration.

The next permitted development steps are to extend source-byte/pixel evidence to the TB cohort, migrate the detector's output path, and prepare annotation-review decisions and source-weight rights evidence for controlled future comparisons. A useful subsequent experiment would compare train-only augmentation and imbalance handling against a frozen, rights-qualified baseline, with class recall and calibration as explicit constraints. It remains a proposal until its prerequisites are satisfied.

No new 98% score, independent clinical accuracy, performance improvement or promotion is claimed. Rights review, adjudicated annotations, valid patient separation and an untouched independent final cohort remain model-specific requirements.
