# Isolated detector development and source review

18 November 2026. The detector training CLI now writes fresh private development candidates and cannot automatically replace a registered checkpoint, fixed report or model card. Actual source review covered all three existing detector cohorts. No medical model was fitted, scored or promoted in this phase.

The [current 47-model JSON matrix](../../../artifacts/development-2026-11-18/qualification-matrix-detector-current.json) and [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-detector-current.csv) preserve all previous scores and append the new model-specific data, rights and implementation evidence.

## Implemented behavior

`python -m ml_training.detect` delegates to `ml_training.detector_development`. New runs require `--development-only --output`, with a fresh directory under the permitted private artifact area. CPU is the default; CUDA is explicit and checked. Model construction uses neither network downloads nor implicit pretrained backbone downloads. Registered warm starts require the source hash, task, dataset version and output ontology to match, plus applicable source-weight training/modification rights.

Full-manifest checks run before development sample caps. They cover groups, paths, recorded patient/study/session identities, source entries and COCO image references. A full source-content receipt binds every source image and annotation file. Actual fitting rechecks current bytes before using references and before finalizing a candidate. Test image pixels may be read by the separate integrity auditor, but test targets do not enter fitting, validation scoring or threshold selection.

Strict development reference parsing rejects nonfinite, malformed, nonpositive or out-of-bounds boxes instead of silently clipping or dropping them. It supports explicitly declared YOLO class merges and polygon-to-box conversion. An existing empty YOLO label file can declare a negative; a missing label file is not silently treated as negative. COCO category/image/annotation identities and dimensions are checked. Crowd/ignored annotations require a separately defined protocol. COCO test-image IDs are filtered before target values are interpreted.

Selection uses development validation AP50. Display-threshold selection checks complete groups of identical scores over all returned score endpoints and retains full floating-point precision. Matching at IoU 0.5 is deterministic for prediction-score ties, using box coordinates to order ties. Detection AP, precision, recall and F1 retain their task-specific meaning; no image-level accuracy, specificity or AUROC is invented. Undefined precision remains null. Detection scores remain uncalibrated. Confidence intervals are withheld on validation reused for epoch and threshold selection.

Every selected training row is visited, including the partial final batch. Loss and gradient finiteness are checked. Small controls use a constant learning rate. Eight hash-bound candidate roles contain weights, preprocessing, labels, decision rule, calibration, evaluation, split manifest and model card; candidates remain unpromoted.

Epoch states are written exclusively inside each new run. `--resume-from` reads a prior private epoch state without overwriting it; the old arbitrary read/write `--resume-file` path is retired. Resume identity binds the planned schedule, manifest/content receipts, source/target settings and code. Per-epoch seeds reproduce future sample ordering and augmentation draws. `--stop-after-epoch` provides a controlled interruption without changing the planned epoch count. The CPU software control verifies matching interrupted/resumed parameters and history; cross-device bitwise identity is not established.

All ten legacy public helper/class definitions remain AST-identical for inference, upload parity and kit cross-check compatibility. The strict parser and threshold sweep apply to new development runs. Earlier helper behavior and historical evaluations are not silently redefined.

## Actual three-cohort review

All **6,948 images** were newly byte-hashed and decoded: **267,399,706 image bytes**. All **5,451 annotation files** were byte-bound, including protected test annotations without interpreting their target values for optimization. No image was missing, deferred, spatially constant or transparent. Exact source-pixel identity does not establish independent patient identity or annotation correctness.

| Model | Original train / validation / protected test | Actual source findings and preparation |
| --- | --- | --- |
| Angiography stenosis | 1,000 / 200 / 300 | 11 recorded groups cross splits; one exact RGB-copy set crosses splits. Strict reference parsing refuses repeated training COCO annotation IDs. Preparation refuses leakage before creating an output directory. |
| Kidney stone | 909 / 195 / 196 | No exact cross-split RGB copies found. All 1,104 development images and 2,425 selected boxes passed strict reference parsing. Preparation completed; weight training/modification rights remain unresolved. |
| Bone fracture | 3,631 / 348 / 169 | No exact cross-split RGB copies found. All 3,979 development images and 1,945 boxes under the existing declared class merge passed strict parsing. Preparation completed; weight training/modification rights remain unresolved. |

The [actual execution](../../../artifacts/development-2026-11-18/detector-isolation-native-v1/execution.json) binds all three receipts and preparation/refusal results. Guards prohibited medical model construction or checkpoint loading throughout this review. All 665 original test rows, source checkpoints, reports, cards and canonical registries remain preserved.

The existing source-weight resources remain `REVIEW_REQUIRED`; no reviewer, evidence, permission or approval was added. Generic operation-gate codes such as `DATASET_USE_NOT_AUTHORIZED` in the warm-start blocker list refer here to the selected **weight resource**, separately from the existing dataset research-use declaration.

## Unregistered ARCADE curation proposal

The raw training file has 1,625 annotation records but only 1,065 unique annotation IDs: 560 ID values repeat. Validation IDs are unique. The proposed correction changes development annotation IDs only; it does not delete annotation records because their IDs repeat or alter their boxes/categories. The old evaluator already generated unique COCO reference IDs internally, so this finding does not mean the old measured scores changed.

The [source-preserving proposal](../../../artifacts/development-2026-11-18/arcade-detector-curation-proposal-v1/proposal.json) joins recorded groups and exact RGB identities into components. It retains test-role rows first, then validation, and excludes development rows in another role from those components. This removes 30 training and seven validation rows while preserving every original test row and its fields. The proposed counts are **970 train / 193 validation / 300 original test**.

The derived development JSON files have unique annotation IDs and an exact source-index/ID map. Their geometry, categories and remaining annotation fields match the selected original records. All **1,975 retained development reference boxes** pass strict parsing. The content receipt explicitly derives its pixel evidence from the original full decode, rechecks current bytes of every retained image, rehashes the derived annotations and confirms no remaining cross-split group/pixel copies. It does not pretend that copied pixel receipts were new decodes.

The proposal is not registered or fitted, and the current generic trainer continues to use its canonical source binding. Activating a derived training view remains separate implementation/review work. Fresh training from an initialization with qualified source history is required: fine-tuning the old checkpoint cannot erase earlier duplicate exposure. The changed validation membership also prevents treating a future difference from the old validation score as direct evidence of model superiority. Independent patient identities, reference review, source rights and a reserved external final cohort remain required.

## Verification and remaining work

**45 targeted tests passed.** Generated controls perform actual gradient updates, visit all training rows, compare interrupted/resumed execution, preserve all source artifacts, verify all eight candidate roles, reject altered source/test annotation bytes, enforce rights/operator holds, and confirm that test targets never enter development parsing. Fifty generated prediction sets compare the efficient threshold sweep against exhaustive operating-point checks. The existing kit cross-check regressions also pass. Generated controls are not clinical performance evidence.

The [source revision record](../../../artifacts/development-2026-11-18/detector-source-revisions.json) retains exact previous sources for earlier inventories. The [updated bounded write-site census](../../../artifacts/development-2026-11-18/training-output-write-sites-after-detector.json) identifies **nine** remaining modules with legacy report/card/registry writes, including **seven** direct registry-registration callers. This is a bounded static inventory, not whole-program certification.

The overall 98% objective remains unproven. Other reliability migrations, source/annotation/weight rights, independent clinical reference review, permitted model-improvement experiments and final external evaluation remain open. No new medical performance or promotion is claimed.
