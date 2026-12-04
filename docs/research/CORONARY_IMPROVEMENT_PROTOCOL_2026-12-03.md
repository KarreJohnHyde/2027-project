# Coronary stenosis detector: root-cause analysis and improvement protocol (3 December 2026)

**Status: proposal.**
- No GPU time is spent under this protocol until the owner approves each experiment and its budget.
- The Option B checkpoint (`b48efc47…`) stays a development candidate. It is not promoted.
- The registry is unchanged.

## 1. What the analysis found

Record: [`arcade-stenosis-optionB-error-analysis-2026-12-04.json`](../validation/protocols/evidence/arcade-stenosis-optionB-error-analysis-2026-12-04.json). It replaces the 3 December file, which labelled the proposed small anchors as belonging to the registered model. Every measured value is the same.
- It was produced by `scripts/analyze_detector_errors.py` from the run's saved validation predictions and the training and validation annotations.
- No model was run, and no test annotation was read: the loader refuses test rows.
- Validation figures reuse the images that chose the epoch and the cutoff.

| Question | Finding | Verdict |
|---|---|---|
| Are the box annotations internally correct? | All 1,985 training and validation boxes equal the bounds of their segmentation polygon (0 px deviation). Stored areas match the polygon areas (median relative difference 0.3 %, maximum 3.9 %). No box is degenerate, touches the image border, or duplicates another (IoU ≥ 0.5 in the same image). Three training images have no stenosis box. | No annotation coordinate error |
| Is there a coordinate or resizing error? | Every image is 512 × 512. torchvision resizes to 768 inside the model and maps boxes back. True positives are centred within 1 % of the box size, and their median log size ratio is ±0.004. | No transform error |
| Do training and validation differ in geometry? | Median box side 52 px (training) against 49 px (validation). Aspect-ratio quartiles 0.59–1.89 against 0.59–1.75. Size mix: 15 / 72 / 14 % against 20 / 69 / 11 % small / medium / large. | No material shift |
| Do the anchors fit the boxes? | Default anchors, validation boxes at the model's input scale: 96 % reach a shape IoU ≥ 0.5 with some anchor, 45 % ≥ 0.7 (training boxes: 96 % and 42 %). The small anchors (8–128 px, ratios 0.25–4) proposed in the approval-gated `arcade-stenosis-highres-v9.json`: 94 % and 49 %. Both trained detectors use the default anchors. | Not the main limit; at most a marginal gain |
| Where do the 301 false positives come from? | 186 (62 %) overlap a real stenosis at IoU 0.1–0.5 (localisation). 105 (35 %) are on background. 10 (3 %) are duplicates. | Mainly localisation |
| Where do the 294 misses come from? | 134 (46 %) were detected at IoU ≥ 0.5 but scored under the cutoff. 88 (30 %) have a kept but poorly localised detection. 49 (17 %) have only weak, low-score overlaps. 23 (8 %) have no detection nearby. | Mainly ranking and localisation, rarely blindness |
| Do scores separate true from false detections? | Median score 0.70 for true positives against 0.67 for false positives; the interquartile ranges overlap. | Poor ranking |
| Why is AP75 so far below AP50? | Only 31 % of true positives reach IoU ≥ 0.75. At any score, only 27 % of reference boxes have any detection at IoU ≥ 0.75, against 80 % at ≥ 0.5. Poorly localised detections are smaller than the reference: median 21 % narrower and 25 % shorter. | A localisation ceiling |
| What is the box made of? | The stenosis polygon fills a median of 35 % of its box (a quarter fill less than 25 %). Stenoses are thin, curved vessel segments, so the box extent depends on where the annotator started and ended the segment. | Extent ambiguity is the most likely cause of the AP75 ceiling |
| Small lesions? | Recall at IoU 0.5 at the operating point: small 0.23, medium 0.37, large 0.33. | Small lesions are weakest |
| Over-fitting? | Training loss fell from 0.32 to 0.04 over 12 epochs, while validation AP50 peaked at epoch 3 (0.233) and then stayed between 0.19 and 0.23. The run used no geometric augmentation, only brightness and contrast within ±10 %. | Confirmed; regularisation was minimal |
| Leakage and duplication | Option B groups near-duplicates into components and keeps each component on one side; the audit is in `CORONARY_AUDIT_2026-12-02.md`. ARCADE has no patient identifiers, so patient-level independence cannot be verified. | Controlled at component level only |
| Per class | One class (stenosis); no coronary-segment labels in this task. | Not applicable |

**Conclusion.** The detector usually finds the stenotic region but ranks its own detections poorly and draws boxes that disagree with the annotated extent of a thin, curved segment. More epochs of the same set-up would not fix either problem; the run already over-fitted after epoch 3.

**The 98 % target.** It does not look attainable for box AP on this task. Without repeat annotations of the same images, the agreement between annotators on box extent cannot be measured. That agreement bounds any model's AP75. The target is kept as a reference and is reported as not met.

## 2. Comparison of the registered and the new model

To be fair, the cohort must contain no image either model trained on.
- **What each model saw.** The registered model was trained on ARCADE's original training images. Option B validation holds 268 images: 221 come from that original training file and only 47 from the original validation file.
- **The frozen comparison cohort** is therefore those 47 images (number of boxes to be recorded with the result).
- **Both models used it for selection.** The registered model chose its epoch on the original validation split, and the new model on Option B validation. The comparison is paired and descriptive, not independent evidence.
- **Settings.** Both models use the same reference boxes, metric code (`ml_training/coronary_metrics`, checked against pycocotools) and IoU thresholds. The recorded comparison uses each model's trained input size. The resize sensitivity analysis uses the same CPU inference path and image dimensions for both checkpoints. Paired intervals resample whole near-duplicate components (2,000 resamples, seed 20261202). Patient-level grouping is unavailable.
- **Result.** At their trained sizes, Option B's AP50 exceeded the registered point estimate by 0.028 on all 47 images and 0.045 after excluding the nine images in components with registered training exposure. Both intervals crossed zero. At a shared 512 px minimum, Option B's AP50 was lower on both cohorts. See the [paired results and scope](../validation/MEDTWIN_EVIDENCE_REPORT_2026-12-03.md#43-paired-comparison-on-the-frozen-cohort). The candidate remains a development checkpoint.

## 3. Proposed experiments (each needs owner approval)

Rules for every arm:
- **Data.** The same Option B manifest (`782568f4…`), with training on the 903 training images only.
- **Selection.** Each arm is selected on the 268 validation images by AP50, with mAP50–95 recorded alongside. An arm wins only if the lower bound of its paired-bootstrap AP50 difference against the Option B run is above 0.
- **Integrity.** No threshold, split or label changes. The ARCADE test split stays unused: it was already evaluated and is not an independent test.
- **Early stopping.** Patience of 3 epochs on validation AP50, with at most 12 epochs.

| Arm | Change | Hypothesis tested | Estimated GPU-h |
|---|---|---|---|
| E1 regularise | Scale jitter 0.8–1.2, rotation ±10°, gamma and contrast jitter, mild Gaussian noise; early stopping. No flips, because a mirrored angiographic projection is not anatomically valid. | Over-fitting after epoch 3 limits ranking quality | 0.5 |
| E2 mask supervision | Mask R-CNN v2 trained with the stenosis polygons, still scored on boxes. Mask Dice and the existing centre-distance metrics are reported as secondary results. | Supervising the thin segment's shape tightens box extent and improves AP75 | 0.7 |
| E3 focal loss | RetinaNet v2 with focal loss (the comparison already planned) | Score ranking suffers from class imbalance among proposals | 0.6 |
| E4 input resolution | `min_size` 1024 (2× native) | Small-lesion recall (0.23) is limited by resolution | 0.8 |
| E5 seeds | The best arm repeated with 3 seeds | How much of any gain survives training variance | 1.2 |

- **Budget.** The total is 3.8 GPU-hours, approved in stages: E1 to E4 first (2.6), then E5 only if one arm passes the selection rule.
- **Expected benefit.** None is promised. Each arm tests one stated cause, and a failed arm is recorded as a negative result.

## 4. Independent test

No independent coronary test cohort exists. A candidate can be promoted only after all of the following:
- a frozen protocol and a frozen candidate;
- an external cohort that was never used for development, with its rights reviewed;
- one evaluation of that cohort;
- owner approval.

Until then, every coronary number is a development estimate.
