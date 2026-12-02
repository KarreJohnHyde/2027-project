# HC18 native-geometry segmentation development

An isolated CPU experiment compared ten fixed threshold/projection configurations on all 150 HC18 development-validation images, representing 121 recorded filename groups. The original raw 0.5 decision performed best. Ellipse projection did not improve mean Dice, so the original registered model and its decision remain in place. No candidate was promoted and no test prediction was computed.

| Native-image endpoint | Original / selected development result |
| --- | ---: |
| Mean per-image foreground Dice | 0.97342 |
| Mean per-image foreground IoU | 0.94961 |
| Mean per-image precision | 0.97276 |
| Mean per-image recall / sensitivity | 0.97516 |
| Mean per-image specificity | 0.99039 |
| Mean per-image pixel accuracy | 0.98696 |
| Mean HD95 | 1.8947 mm |
| Head-circumference mean absolute error | 2.5964 mm |
| Circumference within 3 mm, all validation images | 75.33% |
| Failed circumference fits | 0 / 150 |

**Pixel accuracy above 98% does not meet the requested foreground performance objective.** Background contributes to that measure. Mean-case Dice, precision and recall remain below 0.98. Pooled foreground pixel precision is 0.97821 and recall is 0.97853; their pixel-weighted denominators differ from the image-level means and do not replace them. No pixel independence or clinical accuracy is inferred.

## Source and reference verification

The [complete integrity audit](../../../artifacts/development-2026-11-18/hc18-postprocessing-v1/source-integrity.json) verified all 999 source images, 999 publisher outline PNGs and 999 derived filled masks: 2,997 files in total. Images and outlines exactly match the members of the local publisher training archive. The archive and reference CSV match their existing download receipts; manifest pixel sizes and head circumferences join that CSV exactly. Every filled mask reconstructs exactly from the ellipse fit to its publisher outline. This establishes reference derivation and file integrity, not independent clinical annotation quality.

One [identical copy pair](../../../artifacts/development-2026-11-18/hc18-copy-review.json), `392_HC` / `392_2HC`, has identical images, outlines and filled references within the same validation group. There are no cross-split exact native-grayscale pixel copies in these 999 images and no recorded filename group crosses splits. All 150 validation rows remain scored; this pair is resampled as one recorded group for uncertainty. Filename groups do not newly establish physical-patient identity.

The original split remains 694 training, 150 validation and 155 test images. The experiment read test-source files only for integrity and reference-derivation checks. Test images were not sent to the network, test scores were not computed, and test labels did not select thresholds or projection. The separate unlabelled publisher challenge test set was not used.

The live recorded noncommercial research-use gate passed. Dataset, annotation, derived-weight and downstream-use rights retain their existing separate review conditions. No new permission, reviewer identity or independent annotation was invented.

## Implemented development pipeline

The [new implementation](../../../ml_training/hc18_development.py) requires an explicit development flag and a fresh output directory. It verifies source identity and rights before network construction, runs the existing source preprocessing and frozen weights on CPU, and preserves original checkpoints, manifests, registries and historical reports.

The prespecified grid compares thresholds 0.3, 0.4, 0.5, 0.6 and 0.7, each with raw output or an ellipse projected in native source coordinates. Selection uses highest full-validation mean native Dice, then closeness to 0.5, then raw output. The baseline threshold reproduces the serving argmax masks exactly, including ties. A failed projection retains the raw mask and remains counted. Failing or undefined measurements are explicit; within-2/3-mm proportions always use the full image denominator.

At threshold 0.5, ellipse projection reduced native Dice to 0.96836. The best projected configuration reached 0.96857, still below the original 0.97342. All ten configurations and processing counts are preserved in the [measured report](../../../artifacts/development-2026-11-18/hc18-postprocessing-v1/development.json). The selected configuration and cached logits replayed every one of the 150 native masks exactly. No network weights were fitted or changed in this experiment.

Metrics use native images and the per-image publisher pixel size for distances and circumference. They differ in resolution and cohort from the historical 256-by-256 test report, which remains preserved. Conditional group-bootstrap intervals are reported; the native mean Dice interval is 0.96742–0.97702. Selection reuses validation, so these are development diagnostics, not independent final estimates. The references themselves are filled ellipses derived from outlines; projection is evaluated against that reference convention.

The original network's model-grid probability diagnostics are also recorded: mean per-image Brier score 0.009663, 15-bin ECE 0.008064 and binary cross-entropy 0.033488. These are raw-network diagnostics. An ellipse-projected binary mask does not acquire calibrated probabilities.

## Foreground-label reliability repair

The original fetal-head payload and report inherited the generic label `vessel`. The [serving adapter](../../../backend/app/services/model_inference.py) now takes the foreground label from the actual class when exactly one class is declared. It supplies explicit foreground classes and area while retaining the older area alias. The research panel uses those classes for display and annotation defaults. The saved-report display adapts the legacy label to `fetal_head` without modifying source report measurements. Multiple-class models retain their declared union label.

An [actual CPU serving check](../../../artifacts/development-2026-11-18/hc18-label-repair-actual.json) on validation image `000_HC` returned class `fetal_head`, native image size 800 by 540 and 40,548 foreground pixels. A [check against the actual saved report](../../../artifacts/development-2026-11-18/hc18-saved-report-label-actual.json) confirmed the corrected display label and unchanged historical mean Dice. The exact pre-repair adapter source is retained privately and matches the native experiment's source hash; preprocessing and mask restoration functions are unchanged by the wording repair.

Nineteen targeted Python regressions and two report-label JavaScript tests passed. Type checking, lint and the frontend check build passed; lint emitted warnings. The scientific experiment completed with native exit zero and unchanged source during execution. Subsequent changes to serving/report labels are recorded separately in the final inventory.

## Reproduction and next work

From `D:\project`, choose a fresh output directory:

```powershell
.venv\Scripts\python.exe -m ml_training.hc18_development --development-only --output artifacts/development-2026-11-18/hc18-native-reproduction --threads 2 --bootstrap 200
```

The [execution receipt](../../../artifacts/development-2026-11-18/hc18-postprocessing-execution-v1.json), [final regression](../../../artifacts/development-2026-11-18/hc18-development-final-regression.xml), [sealed inventory](../../../artifacts/development-2026-11-18/hc18-development-inventory.json), and updated [47-model JSON](../../../artifacts/development-2026-11-18/qualification-matrix-hc18-current.json) / [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-hc18-current.csv) bind this phase to the existing audit.

Subsequent permitted research can compare boundary-aware representation training and training-only selection of geometric constraints, with full-view failure counts and a frozen validation protocol. Independent acquisition/patient identity, source-appropriate annotation review, external validation and applicable rights remain necessary. The above-98% overall project goal remains unachieved.
