# HC18 paired decoder-loss development

Two actual CPU training arms completed four epochs each using the existing 694 HC18 training images. Neither improved on the original full-validation native Dice of **0.97342**, so the original weights remain selected. All 155 test images stayed out of feature encoding, fitting and prediction. The registered model, dataset binding, source references and historical test results remain preserved. No candidate was promoted.

| Configuration | Epoch 1 native validation Dice | Epoch 2 | Epoch 3 | Epoch 4 |
| --- | ---: | ---: | ---: | ---: |
| Original, no new fitting | 0.97342 | — | — | — |
| Dice + cross-entropy | 0.97333 | 0.97330 | 0.97335 | 0.97336 |
| Dice + boundary-weighted cross-entropy | 0.97327 | 0.97322 | 0.97331 | 0.97329 |

These are development comparisons on the same 150 validation images and 121 recorded filename groups. Training loss decreased in each arm, but validation Dice stayed below the baseline. The two training losses have different weighting and should not be compared as if their scales were interchangeable. The original included in each comparison won at epoch zero.

## Implemented training and recovery

The [new isolated trainer](../../../ml_training/finetune_hc18.py) fits only the final two decoder stages: 47,471 of 6,500,189 parameters. All earlier weights and every batch-normalization running statistic remain fixed. The experiment uses AdamW with learning rate 0.00002, weight decay 0.0001, batch size two, four epochs per arm, no augmentation and two CPU threads. Both arms start from the same original parameters and use identical per-epoch shuffle seeds. Network weights are never fitted to validation or test labels; validation selects the loss arm and epoch.

The baseline arm combines mean per-image soft foreground Dice loss and cross-entropy. The boundary arm weights cross-entropy by `1 + 4 exp(-d² / (2 × 2²))`, where `d` is distance in the model grid to a nonborder reference-boundary pixel. Each image's weighted cross-entropy is normalized by its own total weight. Boundary weights come from that training image's reference only. Artificial image-border edges are excluded; a mask with no remaining boundary uses unit weights. This is a prespecified research objective, not a new clinical reference or validated physical boundary tolerance.

Frozen features were cached in float32 for the 694 training and 150 validation images, with their roles retained separately. Training samplers use only training indices. The cache contains no test features and occupies approximately 3.35 GiB including targets. Memory-mapped reads avoid allocating the entire cache as a training tensor; the preflight requires sufficient disk space plus a five-GiB reserve. No GPU or new download was used.

Feature caching records flushed progress every 25 images and resumes from the last recorded boundary. Each training arm saves its decoder, optimizer and history atomically at epoch boundaries. Resume checks the original source identities, source/code hashes, cache hashes, loss-arm identity and configuration. The seed for each epoch reproduces an interrupted epoch from its last complete checkpoint. A completed experiment refuses another resume. Earlier checkpoints are not overwritten by a new trial directory.

## Verified data, source preservation and predictions

The existing [HC18 integrity audit](../../../artifacts/development-2026-11-18/hc18-postprocessing-v1/source-integrity.json) was rechecked against all 2,997 source/outline/filled-mask files. The publisher archive, reference-table receipt and manifest's physical values are checked again. The live recorded noncommercial research-use gate passed. Original filename grouping and split membership remain fixed. The existing within-validation identical copy pair remains scored and grouped; no difficult image was removed.

Each arm processed all 694 training images in each epoch: 5,552 training-image visits in total. Seventeen decoder parameter tensors changed in each arm's retained last-epoch state, showing that training actually ran. The selected epoch-zero model preserves the original weights. All 131 frozen state tensors, including batch-normalization buffers, remained unchanged during training.

The final saved checkpoint was reopened, and actual full-network inference was rerun on every validation image. All 150 outputs matched the frozen-feature decoder path with maximum logit error zero and zero pixel-argmax disagreements. This verifies the cached path and saved-model portability for the full validation cohort, not clinical correctness. The selected result's foreground precision remains 0.97276 and recall 0.97516. Background-inclusive pixel accuracy remains 0.98696; it does not establish the requested foreground target.

The report retains mean per-image Dice, IoU, precision, recall/sensitivity, specificity, pixel accuracy, native HD95 in millimetres, circumference error and full-denominator measurement success. Confidence intervals remain conditional diagnostics after reuse of development validation. Independent patient/acquisition identity, reference-annotation quality, applicability, rights and external final evaluation remain unresolved promotion requirements.

## Actual execution and verification

The [native execution receipt](../../../artifacts/development-2026-11-18/hc18-decoder-execution-v1.json) records exit zero, 247.63 seconds and unchanged source during execution. The [measured report](../../../artifacts/development-2026-11-18/hc18-decoder-v1/development.json), [cache and role receipt](../../../artifacts/development-2026-11-18/hc18-decoder-v1/cache/complete.json), and both loss-arm recovery checkpoints remain private local artifacts.

Twenty-one [targeted Python regressions](../../../artifacts/development-2026-11-18/hc18-decoder-regression.xml) passed with zero failures, errors or skips. They include frozen-feature/full-network equivalence, decoder-only updates, frozen batch-normalization buffers, boundary-weight normalization, loss-arm and decoder-state identity refusal, partial-cache recovery and mutation rejection, and an interrupted/resumed training run that reproduces an uninterrupted run exactly. A sentinel test image must never enter the software-fixture training or inference path. These tests verify software behavior and recovery, not medical accuracy.

From `D:\project`, use a fresh output directory:

```powershell
.venv\Scripts\python.exe -m ml_training.finetune_hc18 --development-only --output artifacts/development-2026-11-18/hc18-decoder-reproduction --integrity-audit artifacts/development-2026-11-18/hc18-postprocessing-v1/source-integrity.json --epochs 4 --batch-size 2 --threads 2 --bootstrap 200 --learning-rate 0.00002
```

For an interrupted run, pass the same arguments and `--resume`. Do not use resume to extend a completed run or change its study settings.

The [sealed inventory](../../../artifacts/development-2026-11-18/hc18-decoder-inventory.json) and updated [47-model JSON](../../../artifacts/development-2026-11-18/qualification-matrix-decoder-current.json) / [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-decoder-current.csv) append this measured failure to improve without replacing earlier evidence. The overall above-98% goal remains unachieved.

## Subsequent research questions

The fixed source representation plus two decoder stages did not improve this cohort. Further permitted development can compare scale-aware representation adaptation or inverse-mapped multiscale inference, with configurations declared before measurement, full-view error counts and unchanged final-test protection. Image transforms must preserve native geometry when predictions are restored. Such experiments would create new development hypotheses; they would not resolve the missing independent scientific qualification by themselves.
