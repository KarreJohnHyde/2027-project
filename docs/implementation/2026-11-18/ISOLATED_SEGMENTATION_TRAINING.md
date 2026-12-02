# Isolated 2D segmentation training outputs

The 2D segmentation training entry point now requires `--development-only` and a fresh `--output` directory. New checkpoints, mask caches, validation masks, reports, model cards and candidate metadata stay within that directory. Training no longer writes fixed-path reports/cards or calls model-registry registration. Original checkpoints, historical measurements, manifests and registries remain preserved.

This is a reliability repair, not a performance improvement claim. No new real-data training experiment or medical score was produced in this phase. The overall above-98% project goal remains unmet.

## Actual dataset preparation

The [native preparation receipt](../../../artifacts/development-2026-11-18/isolated-segmentation-preparation-v1/execution.json) records the following actual local command outcomes:

| Source | Training rows | Validation rows | Outcome |
| --- | ---: | ---: | --- |
| HC18 | 694 | 150 | Prepared; no model constructed or image opened |
| Kvasir-SEG | 748 | 132 | Prepared; no model constructed or image opened |
| ARCADE syntax | — | — | Refused with `CROSS_SPLIT_GROUP_LEAKAGE` before creating the output directory |

The original HC18 155-row and Kvasir-SEG 120-row test cohorts remain preserved. The ARCADE refusal confirms the recorded overlap already identified by the source audit; the command did not resplit data, relabel images or adjust test membership. A reviewed, versioned development manifest is required before that source can use the new training path.

Preparation checks canonical research training eligibility/rights and complete split/group/path metadata, then records source hashes and copies the original manifest byte-for-byte. It does not constitute a new full image-byte audit, reference-quality review or independent clinical evaluation. Earlier source-specific integrity and scientific requirements remain in the qualification matrix.

## Implemented behavior

The [training entry point](../../../ml_training/segment.py) supports its existing binary-mask and COCO-polygon preparation functions and the same MONAI U-Net architecture. Its existing `SegmentationSet`, rasterization, prediction and score helpers are unchanged, as verified against the exact retained pre-repair source. The CLI now:

- Requires explicit development mode and an isolated new output under the project's artifact tree; existing directories, source folders and the original training-artifact tree are refused.
- Checks the operator hold against both the requested model/task name and the canonical dataset identity before model allocation or output creation. An unrelated model alias cannot bypass the recorded KiTS19 rights/hardware hold.
- Accepts the supported 2D segmentation task types, checks recorded cross-split groups, image paths and recorded content hashes across the full manifest, and refuses duplicate or unsafe per-split cache IDs before excluding test rows.
- Builds masks only for train/validation rows, in a fresh local cache. Neither training nor prediction opens test images.
- Uses every training row each epoch, including the final partial batch. The final report contains development validation metrics and explicit undefined surface-distance/empty-mask counts, with low-support or degenerate intervals withheld.
- Exports all eight candidate roles—weights, preprocessing, labels, thresholds, calibration declaration, evaluation, split manifest and model card—plus hashes and an unpromoted candidate descriptor. No independent review, publication permission or clinical activation is implied.

The [new output helper](../../../ml_training/development_run.py) rejects path escape and overwriting of reports, cards, checkpoints and manifests. Each run has a distinct identifier; manifest copying verifies source/copy hashes. Model fitting still requires the recorded dataset research-use gates. `--exploratory` is required for a source whose canonical task is not validation-ready. Promotion and scientific qualification remain separate processes.

CPU is the default execution device; CUDA requires an explicit argument and an available device, subject to the operator hold. Configuration records the device and training parameters. The original image size default is retained; all parameters and scheduler behavior are recorded. For software controls with at most ten optimizer steps, the learning rate stays constant; larger runs retain the one-cycle schedule. No pretrained download is introduced.

For an actual nonexecuting preparation from `D:\project`, choose a fresh directory:

```powershell
.venv\Scripts\python.exe -m ml_training.segment --development-only --prepare-only --output artifacts/development-2026-11-18/hc18-segmentation-preparation-reproduction --task-id hc18-fetal-head-segmentation --model-id ultrasound_fetal_head_segmenter --display-name "Fetal head development" --modality OBSTETRIC_ULTRASOUND --anatomy pregnancy --device cpu
```

For authorized fitting, remove `--prepare-only` and choose the intended resource and training settings explicitly. This starts a fresh, randomly initialized development model, as the original generic trainer did; it does not replace the registered model. The separate [decoder fine-tuning path](HC18_DECODER_LOSS_DEVELOPMENT.md) remains available for the previously measured warm-start experiment.

## Verification and remaining write paths

Twenty-nine targeted Python tests passed with zero failures, errors or skips. They include full binary-mask and COCO-polygon training-entry software controls, source/registry/card preservation, an unopened test-image sentinel, full training-row coverage, candidate-role integrity, safe path and overwrite refusal, preparation without image/model construction, legacy-command refusal, and dataset-alias enforcement of the explicit operator hold. These controls are synthetic software evidence, not medical accuracy measurements. Related HC18 recovery and segmentation helpers also passed in that run.

The bounded [write-site census](../../../artifacts/development-2026-11-18/training-output-write-sites.json) identifies source sites in 12 other files, including nine direct registration callers. It is an AST/source census, not a whole-program safety certificate; branch reachability and additional indirect writers still need review. The migrated 2D entry point has no direct registry registration call.

One priority remains: [the older RSNA operating-point script](../../../ml_training/rsna_ich_operating_points.py) loads a checkpoint from its saved registered report, rewrites that checkpoint, and updates its report/card/registry. This path was inspected and **not executed**. The other legacy classification, detection, ECG, survival, EchoNet and volumetric reporting writers also require separate output migration. This phase does not claim those entry points are repaired or that all project training paths are isolated.

The [sealed inventory](../../../artifacts/development-2026-11-18/isolated-segmentation-inventory.json), [final regression](../../../artifacts/development-2026-11-18/isolated-segmentation-final-regression.xml), and updated [47-model JSON](../../../artifacts/development-2026-11-18/qualification-matrix-isolated-segmentation-current.json) / [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-isolated-segmentation-current.csv) append this repair and the actual preparation/refusal outcomes while preserving all earlier model measurements and scientific gates.
