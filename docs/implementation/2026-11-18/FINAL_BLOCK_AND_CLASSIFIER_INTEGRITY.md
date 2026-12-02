# Final-block experiment and complete classifier-manifest checks

The completed Kvasir fine-tuning experiment did not improve validation performance. Its selection retained the original weights. The expanded integrity audit found one exact MURA content hash crossing train and test, which is now disclosed in the [47-model qualification matrix](../2026-11-17/RESEARCH_QUALIFICATION_MATRIX.md). The above-98% accuracy and precision goal remains unmet. No model was promoted and no independent external cohort was consumed.

## Implemented training path

The [resumable CPU fine-tuner](../../../ml_training/finetune_classifier.py) starts from a registered ResNet-18 checkpoint whose source hash, dataset version, classes and preprocessing match its bundle. Recorded research rights and operational holds are checked on every start, including recovery. A complete matched byte-audit receipt is required and exact cross-split content duplicates cause refusal before model allocation.

Only the final feature block (`layer4`) and classification head receive gradients. Early parameters and all batch-normalization running statistics remain frozen and are checked after every epoch. Training uses the original training split with augmentation, training-count inverse-frequency loss weights, AdamW, a learning rate of 0.0001 and weight decay of 0.0001. CPU execution uses two threads, batch size 16 and zero data-loader workers. Validation selects between the original weights and the three completed epochs by macro F1, then accuracy. Calibration reuses validation labels, so its outputs remain development diagnostics.

Epoch checkpoints are written by atomic replacement and bind recovery to the source checkpoint, manifest, content audit, relevant code hashes and all optimization settings. Per-epoch seeds reproduce ordering and augmentation after recovery. The regression fixture confirmed exact final weights after a simulated interruption at an epoch boundary. This test does not establish determinism across arbitrary hardware or dependency versions.

## Actual Kvasir experiment

The run used all 5,599 training and 1,199 validation images from the existing prepared manifest. No test image was opened by the trainer. The [native execution receipt](../../../artifacts/development-2026-11-18/kvasir-final-block-execution.json) records exit code zero, 904.73 seconds and an unchanged source snapshot during execution.

| Weights | Validation accuracy | Validation macro F1 | Selected |
| --- | ---: | ---: | --- |
| Original registered baseline | 94.41% | 0.9440 | Yes |
| Epoch 1 | 92.91% | 0.9289 | No |
| Epoch 2 | 93.16% | 0.9315 | No |
| Epoch 3 | 92.74% | 0.9271 | No |

The [development report](../../../artifacts/development-2026-11-18/kvasir-final-block-v1/development.json) retains every epoch, per-class sensitivity/recall, specificity, precision, F1 and AUROC, the confusion matrix, calibration diagnostics and conditional group-bootstrap intervals. The selected original weights have a conditional validation accuracy interval of 92.99–95.84% and macro F1 interval of 0.9296–0.9572. These are 200-resample development intervals; validation was reused for selection and calibration, and manifest groups do not establish patient independence.

The serialized selection contains the original weights with experiment-specific temperature fitting. The original registered file and its original calibration are unchanged. Reopening the serialized selection and inferring 16 real validation images produced zero logit error and zero label disagreements. The final training state is also retained, so the failed training trajectory remains inspectable. Reusing the selected original model does not establish new independent performance evidence.

For a fresh experiment directory, run:

```powershell
.venv\Scripts\python.exe -m ml_training.finetune_classifier --model-id gi_kvasir_v2_classifier --output artifacts/development-2026-11-18/kvasir-final-block-reproduction --content-audit artifacts/development-2026-11-18/gi-full-byte-integrity.json --epochs 3 --batch-size 16 --threads 2 --learning-rate 0.0001 --bootstrap 200
```

After an interruption, repeat the same command with `--resume`. Settings and code must match the saved protocol. Completed runs and changed settings are refused. The [44-test regression receipt](../../../artifacts/development-2026-11-18/final-block-regression.xml) has zero failures, errors or skips and covers recovery, frozen gradients/statistics, reserved-image exclusion, rights checks, CPU startup and classification reporting. Nine tests specifically exercise the new fine-tuning path.

## Complete checks of seven prepared manifests

All 109,715 declared files in the seven classifier manifests were read and SHA-256 hashed, totaling 20,692,891,280 bytes. There were zero missing files, deferred reads, manifest audit errors or recorded-hash mismatches. These manifests lack historical image SHA-256 values, so the new hashes establish current baselines rather than proving identity with the original training-date bytes. This coverage is bounded to the listed prepared manifests, not every raw or archived dataset in the project.

| Prepared cohort | Files hashed | Exact content hashes crossing splits |
| --- | ---: | ---: |
| GastroVision | 8,000 | 0 |
| Kvasir v2 | 8,000 | 0 |
| CNMC | 11,454 | 0 |
| Fetal planes | 12,400 | 0 |
| MURA | 40,005 | 1 |
| Malaria cells | 27,558 | 0 |
| PAD-UFES | 2,298 | 0 |

The [GI audit](../../../artifacts/development-2026-11-18/gi-full-byte-integrity.json) and [remaining-classifier audit](../../../artifacts/development-2026-11-18/remaining-classifier-byte-integrity.json) preserve content hashes and manifest digests. The generic audit schema still calls its byte section a sample; checked counts equal every declared row in these seven manifests. Disjoint recorded group IDs and zero exact byte overlap do not prove patient independence, absence of transformed duplicates or correct annotations. Recorded dHash collisions remain appearance candidates only; this extension did not run a new full pairwise perceptual-image search. PAD's canonical binding and training eligibility remain unresolved despite successful byte checks.

## Confirmed MURA overlap and preserved test set

SHA-256 `75b3a08dbb08a3482c9ff2407f99019e2c7c8599fe06cabe99ffb33088e2f7c4` is shared by a training wrist image under publisher group `patient06960` and a reserved test image under `patient11359`. The [quarantine addendum](../../../artifacts/development-2026-11-18/classifier-quarantine-addendum.json) records the exact absolute source paths. Byte identity is confirmed; the relationship between the publisher's patient identifiers still needs provenance review. No diagnosis or patient identity is inferred from the images.

The [review-only cohort proposal](../../../artifacts/development-2026-11-18/mura-quarantine-proposal/protocol.json) joins group IDs connected by exact content and excludes all four development images in the component linked to test. It retains 30,366 training rows, 6,438 validation rows and all 3,197 original test rows in their original order. No remaining exact content hash crosses its proposed splits. The original manifest, source images, weights and scores are preserved; the proposal is separate and has not been registered or trained.

Deleting development rows does not remove their prior influence from the existing checkpoint. Following provenance review, a fresh candidate must start from weights without the contaminated study exposure, with the reviewed derived cohort bound to the existing research-use terms. The test set must remain reserved and fixed. Historical MURA scores now carry confirmed train/test content-overlap limitations; they cannot support independent accuracy claims.

## Qualification and next work

The [current JSON matrix](../../../artifacts/development-2026-11-18/qualification-matrix-current.json) and [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-current.csv) preserve all 47 original entries and add complete-manifest findings to eight model entries, because the two PAD models share one manifest. They retain the earlier rights and annotation evidence as dated observations and separately record all three new development comparisons. The [execution inventory](../../../artifacts/development-2026-11-18/final-block-inventory.json) binds the new artifacts and verifies the original Kvasir checkpoint, manifests and registry remained unchanged.

The next useful phase is source and annotation review: resolve MURA's copy-linked groups, confirm acquisition/patient grouping, review the rare GastroVision classes and quantify label disagreement. Further hyperparameter searches on the same validation labels would not supply the missing independent evidence. Independent annotated external cohorts, applicable resource rights and task-specific evaluation criteria remain required before promotion. No independent annotations, approvals or clinical performance scores have been invented.
