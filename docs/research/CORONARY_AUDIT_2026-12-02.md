# Coronary angiography: audit, metrics and training status · 2 December 2026

**Scope.** The ARCADE-based stenosis detector and the SYNTAX vessel/segment segmenter. This page takes the facts from the repository; it does not reproduce outside comparisons, such as DeepSA, as MedTwin results.

## What exists (verified)

| Model | Architecture | Data and split | Recorded results | Status |
|---|---|---|---|---|
| `angiography_stenosis_detector` | torchvision Faster R-CNN ResNet50-FPN v2, 512–1024 px, 20 epochs, about 49 min GPU | ARCADE stenosis (CC0 1.0); 1,000 train / 200 val / 300 test; manifest `a5a69415…` verified | **Test (300 images, already exposed):** mAP@[.5:.95] 0.062, AP50 0.203, AP75 0.015, AR@100 0.359. Selection: val AP50 0.226. Region F1 0.275 (v9 baseline record). | `READY_UNVALIDATED`, research only. Strict > 0.98 target **unmet**, by about 0.92 on mAP. |
| `angiography_syntax_segmenter` (24 Oct baseline) | MONAI UNet 2D | ARCADE SYNTAX; same split sizes | **Test (exposed):** vessel Dice 0.683, vessel IoU 0.535, macro segment Dice 0.20, HD95 80 px | `READY_UNVALIDATED`. SYNTAX Stage 1 is closed. Candidate A3 is frozen and not promoted, and the confirmation cohort is sealed. |
| `deepsa_angiography_adapter` | not implemented | — | — | `UNSUPPORTED` |

**Historical-metric integrity check.** pycocotools treats a COCO annotation id of 0 as unmatched. MedTwin's `detect.py` numbers annotations from 1 (`len(annotations) + 1`), so the recorded detector numbers are not affected.

## Metrics added (`ml_training/coronary_metrics.py`, tested in `scripts/tests/test_coronary_metrics.py`)

| Level | Metrics |
|---|---|
| Pixel (vessel or segment masks) | Dice, IoU, sensitivity, precision, specificity, pixel accuracy, and the confusion counts. Empty-vs-empty is undefined (None), never 1. |
| Box and region | Box IoU; greedy COCO-style matching; region precision, recall and F1 at a chosen IoU and score threshold; mean matched box IoU |
| Detection AP | COCO 101-point AP: AP@0.5, AP@0.75, mAP@[0.50:0.95]. **Identical to pycocotools COCOeval** on a 40-image synthetic set (0.2313 / 0.6262 / 0.0681). |
| Image level | Positive means the image has a reference box; the score is its highest detection. Sensitivity, specificity, precision, accuracy, F1, the 2×2 confusion matrix, and ROC AUC (Mann–Whitney, ties count ½). |
| Uncertainty | Percentile bootstrap confidence intervals over images, reproducible by seed |

**Not computed yet.** Only test-split predictions were saved, and that split is already exposed. The new metrics will be computed on validation predictions from the run below, not by further mining the test predictions.

## Training: one bounded run approved by the owner (2 Dec), blocked by the leakage guard

**Approval:** one bounded development-split run for the weakest coronary model; no held-out or sealed data; no promotion.

**Planned run (stated before launch):**

- `angiography_stenosis_detector`, Faster R-CNN, registered initialisation;
- 768–1024 px (the v9 protocol's higher resolution), 12 epochs, batch 2, learning rate 0.005;
- on the GPU under `gpu_guard`: 77 °C pause, 70 °C resume, 20 s on / 5 s off duty cycle, 75 % VRAM cap;
- at most 1.5 GPU-hours;
- train → validation only; no test evaluation; no registry change.

**Result: not launched.** `ml_training/detector_development.py` refused at data preparation with `CROSS_SPLIT_DETECTOR_IDENTITY:group_id`. The ARCADE manifest places near-duplicate image groups in more than one split; the v9 protocol notes 9 groups shared by train and validation. The guard is correct: selecting a model on leaked validation images would inflate every development metric. No GPU time was used.

**Owner decision needed (a split amendment):**

- **Option A (recommended):** exclude the images of cross-split groups from validation only. Training is unchanged, and validation loses at most the shared groups (9 groups on the protocol's count). Record the excluded group hashes in an amendment file, then run the planned job unchanged.
- **Option B:** regroup train and validation by `group_id` with a seeded hash, as v9 proposes for its select/confirm partition. This changes the training set, so the baseline is no longer directly comparable.

The test split stays untouched in both options.

## Where this leaves the > 98 % objective

Neither model is near the strict target. Stenosis detection is about 0.06–0.20 against 0.98; SYNTAX segment Dice is about 0.20. One resolution change will not close a gap of that size. The v9 protocol's candidates (small anchors, RetinaNet with focal loss), multi-frame cine input and external validation are the documented next steps. Each needs its own approved budget. No result is promoted, and none is claimed as clinical.
