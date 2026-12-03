# Coronary angiography: audit, metrics and training status · 2 December 2026

> **Updated 3 December 2026.** The split decision, the rebuilt split and the bounded run are recorded under [Update, 3 December 2026](#update-3-december-2026) at the end. The 2 December text above it is kept as it was written.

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

## Update, 3 December 2026

### Split decision: Option A failed, Option B passed

The owner's directive was conditional: use Option A if it keeps the data independent with enough validation coverage, otherwise rebuild the split with patient- or study-level grouping.

**Option A failed** (source commit `1ec82b57bb`). The audit links images by five relations: manifest group, identical file bytes, identical decoded pixels, perceptual hash under the 8 flips and rotations, and band-pass structural correlation. It unions the linked images into components. Dropping every validation image linked to training left 177 of 200 validation images, below the predeclared 90 % coverage. The trainer refuses Option A.

**Option B passed** (source commit `df321a9991`; record [`arcade-stenosis-split-rebuild-2026-12-02.json`](../validation/protocols/evidence/arcade-stenosis-split-rebuild-2026-12-02.json)):

- **Grouping unit.** ARCADE has no patient or study identifiers; six identifier fields were checked. The grouping unit is therefore the duplicate component, using Option A's relations and thresholds unchanged. Patient-level independence cannot be verified, and this is recorded as a limitation.
- **Relations found.** Pairs per relation: group id 72, bytes 4, pixels 4, perceptual hash 51, structure 603. These form 1,062 eligible components; the largest holds 65 images.
- **Allocation.** Each component goes whole to training or to validation, in a seeded order (seed 20261202), until every lesion-size class reaches the publisher's validation box count.
- **Quarantine.** A component that contains any test image is quarantined: 29 development images (22 training, 7 validation) are not used. The test annotations were never opened; test pixels were used only for duplicate detection.
- **Result.** Training has 903 images and 1,539 boxes; validation has 268 images and 446 boxes (88 small, 307 medium, 51 large). Every acceptance check passed: image, box and size-class coverage, at least 90 % of the training images, no component on both sides, and no development image linked to a test image.
- **Manifests.** The canonical manifest (`a5a69415…`) is unchanged. The rebuilt manifest is `782568f4…`.
- **The test split is not an independent final test.** The 300 test images were already evaluated for the registered model, so they are recorded as `PREVIOUSLY_EVALUATED_NOT_AN_INDEPENDENT_FINAL_TEST` and are not used here.
- **Initialisation.** The registered checkpoint was fitted on canonical training images, some of which are now validation images, so it may not initialise this run. The run starts from torchvision's COCO-pretrained Faster R-CNN v2 instead. The weights come from the local cache only, their SHA-256 is checked, and the class head is new.

### Defects found and fixed on the way

| Attempt | Failure | Cause | Fix |
|---|---|---|---|
| Calibration 1 (2 Dec) | `UNIQUE_SELECTED_COCO_ANNOTATION_IDS_REQUIRED` | ARCADE's stenosis `train.json` joins two annotation batches whose ids both start at 1, on disjoint images. The check keyed on the id alone. | Key uniqueness on (image id, annotation id). A record repeated for one image is still refused. (`a0691daeac`) |
| Resume 1 (3 Dec) | `torch.load(weights_only=True)` refused the epoch-1 state | The resume identity stored a `WindowsPath`, which the safe loader does not allow. | Store paths in the identity as text, with a resume test that uses a split amendment. The trainer's hash changed, so calibration was re-run from scratch. (`1a3afb1a2d`) |

Both failed in the first seconds, before or at state loading. The second calibration (2 Dec, 246 s) produced a state that cannot be resumed; it is kept as a record.

### Continuous integration on the public snapshot

CI run #24 on the published snapshot hung for six hours and showed 23 failures. Both are fixed in `cebc16ae89`, and no assertion was weakened:

- **The hang.** A two-worker pixel-audit test forked a process that was already running threads, which can deadlock on Linux. The pool now uses the spawn start method, and the backend job has a 90-minute timeout.
- **The failures.** The tests depended on private local artifacts (checkpoints, OOD references, evidence files) that are not in the public repository. They now skip with a message that names each missing file. On a replica of the public tree the guarded tests gave 105 passed, 61 skipped and 0 failed; locally, with the artifacts present, 166 passed and 0 skipped.

### Results of the Option B development run

**Status: trained development candidate. Measured on reused validation only. Not independently validated and not promoted; the model registry is unchanged.**

- **Run.** One calibration epoch, then epochs 2 to 12 resumed from its saved state, all under the GPU guard. Run id `angiography_stenosis_detector-8268586c873f-20261203T160112Z`; folder `artifacts/development/coronary-stenosis-rebuild-2026-12-02/run-epochs2-12-a2` (local only).
- **GPU time.** Five guarded sessions took 1.025 h of wall time in all, within the approved 1.5 GPU-hours. The total includes the two failed starts in the table above (10 s and 11 s).
- **Integrity.**
  - The selected checkpoint hashes to `b48efc47…4370be`, the value the report records.
  - The trainer's final re-hash of the registries, manifests and amendment record passed (exit 0).
  - The run's last event records 0 test images fitted or predicted, and no promotion.
  - Every resume state is kept: epoch 1 of the calibration run and epochs 2 to 12.
- **Selection and overfitting.** The run picked the epoch with the best reused-validation AP50, which was epoch 3 (0.233). Training loss kept falling, from 0.322 at epoch 1 to 0.040 at epoch 12, while validation AP50 drifted between 0.19 and 0.23 after epoch 3. The later epochs overfit the 903 training images and gained nothing.

Validation metrics for the selected checkpoint on 268 images and 446 reference boxes. Each interval is a 95 % percentile bootstrap over images (2,000 resamples, seed 20261202). The pooled values equal the trainer's pycocotools result exactly. Record: [`arcade-stenosis-optionB-validation-metrics-2026-12-03.json`](../validation/protocols/evidence/arcade-stenosis-optionB-validation-metrics-2026-12-03.json).

| Metric | Value | 95 % CI |
|---|---|---|
| AP50 | 0.233 | 0.207–0.275 |
| AP75 | 0.024 | 0.016–0.039 |
| mAP50–95 | 0.073 | 0.063–0.088 |
| mAP50–95, small / medium / large boxes (88 / 307 / 51) | 0.048 / 0.080 / 0.095 | 0.028–0.081 / 0.068–0.102 / 0.063–0.154 |
| AP50, small / medium / large boxes | 0.196 / 0.249 / 0.268 | 0.122–0.302 / 0.214–0.302 / 0.178–0.397 |
| Precision at the operating point | 0.336 | 0.300–0.374 |
| Recall (box sensitivity) at the operating point | 0.341 | 0.301–0.380 |
| F1 at the operating point | 0.338 | 0.304–0.371 |
| False positives per image | 1.12 | 0.97–1.28 |
| FROC mean sensitivity (1/8 to 8 false positives per image) | 0.332 | 0.302–0.363 |

- **Operating point.** The score cutoff (0.6005) maximises F1 on the same validation images, so the precision, recall and F1 figures are optimistic.
- **Error counts.** At the operating point, at IoU 0.5: 152 true positives, 301 false positives and 294 false negatives. Matched boxes have a mean IoU of 0.680.
- **Per class.** The label definition has one class, stenosis, so per-class performance is the overall performance. The size breakdown above is the only finer split. ARCADE's coronary-segment labels are not part of this task.
- **Image level.** 205 of 268 images have at least one detection above the cutoff (sensitivity 0.765, CI 0.713–0.813). This does not require the detection to be in the right place. Every validation image contains a stenosis, so specificity, accuracy, ROC AUC and PR AUC cannot be estimated.
- **Score calibration.** Per-detection Brier score 0.080 and ECE 0.166. The scores are ranking scores, not calibrated probabilities, and no calibration was fitted.
- **Against the previous checkpoints.** The registered checkpoint `d06224b4…` reached AP50 0.226 on the publisher's validation split and 0.203 on the test split. Both splits shared near-duplicate images with its training data, and the test split has now been used.
  - The new 0.233 comes from a different, de-duplicated validation set, so the two numbers are not a like-for-like comparison.
  - The registered model's figure lies inside the new interval. The rebuild therefore shows no evidence of improvement, but it gives an estimate that no known near-duplicate leakage inflates.
  - The calibration epoch alone reached AP50 0.106.
- **The 98 % target** is not met. AP50 is 0.233 against 0.98, and the evaluation flags the target as not qualified, because a reused-validation estimate cannot qualify for it. No threshold, split or label was changed to move toward it.
- **Limitations.**
  - Epoch selection and the operating point both reuse the validation set.
  - Independence is at the duplicate-component level, not the patient level.
  - No independent test cohort exists.
  - Bootstrap intervals cover image sampling only, not training variance: this is one seed.
- **Next steps.** Each needs owner approval: early stopping around epochs 3 to 4 with stronger augmentation or regularisation; the RetinaNet comparison already planned; an independent, never-evaluated test cohort before any promotion decision.
