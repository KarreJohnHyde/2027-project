# ECG reliability repair and paired research pilot

18 November 2026. Both ECG training entry points now produce isolated research candidates, protect source artifacts and exclude test signals from model development. A real one-epoch, full-development-cohort comparison completed. Neither arm meets the requested 98% accuracy and precision target; no model was promoted.

The [current 47-model JSON matrix](../../../artifacts/development-2026-11-18/qualification-matrix-ecg-current.json) and [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-ecg-current.csv) preserve historical measurements and append model-specific source, annotation, rights, pilot and activation evidence. Dated fields retain their original observation scope. The two ECG manifest descriptors now reflect the repaired registry metadata; their earlier incorrect descriptors remain in dated fields.

## Actual source integrity and leakage findings

The real source is `D:\project\ptb-xl-a-large-publicly-available-electrocardiography-dataset-1.0.1`. Of 21,837 metadata entries, 407 have no diagnostic superclass and are excluded by the existing endpoint. All **21,430 retained records** passed publisher-bound header/signal byte verification and physical-waveform decoding: **42,862 files**, including the two label tables, and **257,160 lead checksum/initial-value pairs**. Each waveform has 12 leads, 100 Hz and 1,000 samples; units and positive finite gains are enforced. One record has one zero-variance lead. Decodability does not establish clinical input quality.

Original source roles are **17,111 training / 2,156 validation / 2,163 test**, with 14,834 / 1,922 / 1,881 disjoint source patient keys. These are source pseudonyms, without independently established longitudinal patient identities.

Both raw-byte and physical-waveform review found **19 duplicate sets**, including **three crossing splits**. Patient/content component closure excludes **four training records**, preserving all validation records and all **2,163 original test records** with the same full-row digest. The resulting research view has **17,107 / 2,156 / 2,163** records. This is an unregistered derived view; original source files and splits remain preserved. Previously exposed weights cannot have that exposure removed by further fine-tuning, so the pilot used fresh random initialization.

**Seven** physical-waveform duplicate sets have differing recorded superclass labels. Five development-only conflict groups remain after curation. The [blank review requests](../../../artifacts/development-2026-11-18/ptbxl-source-review-v1/development-label-review-requests.json) contain source evidence with no invented reviewer or decision. Test labels do not control development conflict policy. Explicit exploratory scope permits recording a research baseline despite these unresolved development labels; it does not adjudicate them.

See the [complete audit receipt](../../../artifacts/development-2026-11-18/ptbxl-source-audit-v1/source-audit.json) and [source review](../../../artifacts/development-2026-11-18/ptbxl-source-review-v1/report.json). Test waveforms were decoded for this integrity review, never for model fitting, validation selection or new performance measurement.

## Implemented development pipeline

`python -m ml_training.ecg` and `python -m ml_training.ecg_fusion` delegate to `ml_training.ecg_development`. Runs require `--development-only --output` and an unused private output directory. Research authorization, endpoint metadata, source receipts and current bytes are checked before fitting; original checkpoints, reports, cards and registries are checked again before candidate finalization.

The pipeline streams selected training/validation signals into a private memory-mapped cache, computes lead means and standard deviations from training records only, and supports deterministic whole-patient caps. Test records remain in the protected manifest without entering the model cache. Native unit/rate/length constraints prevent silent resampling or unsupported input conversion.

The paired mode matches the two arms' initial ECG encoder state, epoch order and augmentation seeds. Every selected training record is visited, including the partial last batch. Finite loss/gradient checks and explicit device/thread settings apply. Calibration and maximum-F1 thresholds use development validation; the exact cutoff sweep preserves full precision and complete score ties. Eight hash-bound artifact roles form each unpromoted candidate. The nine original ECG and five fusion public helper/class definitions remain AST-identical for compatibility.

Five actual metadata-only preparations exercised raw-source blocking, copy curation, unresolved-label review and explicit exploratory scope. No signal was decoded or medical model constructed during these preparation calls. [Preparation evidence](../../../artifacts/development-2026-11-18/ecg-isolation-native-v1/execution.json) records the exact code snapshot used.

## Actual paired pilot

Existing recorded permission authorizes non-commercial research under the source CC BY 4.0 terms. The preflight records dependency licence files, available memory/disk and the existing research release context. No new rights approval was created. Two fresh arms completed **one epoch each**, using two CPU threads and batches of 64, in **508.1 seconds**. Each arm processed all **17,107 training records in 268 batches** and measured all **2,156 validation records**. The private cache contains 19,263 development records and **zero test records**.

| Reused validation measure | ECG only | ECG + demographics |
| --- | ---: | ---: |
| Exact match across all five labels | 56.22% | 54.92% |
| Labelwise accuracy | 86.29% | 86.03% |
| Macro precision (PPV) | 68.23% | 67.14% |
| Macro F1 | 71.78% | 71.84% |
| Macro AUROC | 0.9068 | 0.9053 |

AUROC measures ranking, not classification accuracy. The small macro-F1 difference does not establish fusion superiority; fusion had lower exact-match accuracy, precision and AUROC. This is a short pilot, not full optimization or a fair comparison with the original longer-trained checkpoints. Source label conflicts remain unresolved.

The [comparison](../../../artifacts/development-2026-11-18/ecg-paired-pilot-v1/comparison.json), arm reports and prediction CSVs retain per-class sensitivity/recall, specificity, precision, F1, AUROC, AUPRC, Brier scores, calibration errors and confusion counts. Confidence intervals are withheld because validation was reused for epoch selection, calibration and thresholds. No independent final performance or clinical accuracy is claimed. The [execution](../../../artifacts/development-2026-11-18/ecg-paired-pilot-execution-v1.json) and [preflight](../../../artifacts/development-2026-11-18/ecg-paired-pilot-preflight-v1.json) preserve observed configuration and resource checks.

PyTorch reported **CUDA runtime initialized** during the actual CPU-configured pilot. Model/input tensors were configured for CPU, but GPU-allocation telemetry was not recorded, so zero GPU allocation or context cannot be claimed. The installed optimizer's accelerator health check is a plausible explanation, not a traced causal proof. Future CPU CLI launches now set `CUDA_VISIBLE_DEVICES=-1` before framework import. Fresh-process tests cover all eight affected entry points, a CPU optimizer step, and preservation of explicit CUDA/library caller policy. All eight CPU probes observed zero visible CUDA devices and no initialized CUDA runtime. The subsequent serving replay also observed no CUDA initialization. Historical pilot observations remain unchanged.

Both saved checkpoints strictly loaded into the backend serving architectures. [Frozen replay](../../../artifacts/development-2026-11-18/ecg-pilot-serving-replay-v1.json) reproduced all 2,156 validation probabilities per arm with maximum absolute error **0.0** and zero changed binary decisions, without fitting or threshold changes. This establishes saved-network compatibility for the replayed development data, not end-to-end UI or clinical validation.

## Registry metadata and activation repair

Both original ECG registry entries incorrectly pointed their split-manifest field at an evaluation-report JSON. A narrowly scoped repair verifies the original source version, original split counts, original checkpoint contract/hash and full source CSV before correcting only `split_manifest_path` and adding `split_manifest_sha256`. Binding the curated pilot manifest to these original checkpoints is refused.

The canonical model registry changed from `b6861140…611e7` to `79c7aa3e…f6418`; the exact [previous registry](../../../artifacts/development-2026-11-18/ecg-manifest-registry-repair-v1/models-before.json) and [repair receipt](../../../artifacts/development-2026-11-18/ecg-manifest-registry-repair-v1/repair.json) preserve the change. All 47 entries, original weights, reports, cards, scores, validation flags and permissions remain preserved. The dataset registry is unchanged.

The backend activation gate checks a declared manifest digest on every access, including same-size/same-mtime tampering. Legacy entries without a declared digest retain their prior behavior. Both ECG checkpoints and corrected manifests pass their byte checks, but both remain **READY_UNVALIDATED**, `validated=false`, and **ineligible for clinical activation**, including missing abstention criteria. [Observed gates](../../../artifacts/development-2026-11-18/ecg-manifest-registry-repair-v1/backend-gates-after-manifest-hash-check.json) record those blockers.

## Verification and next phase

All **74 targeted tests passed**, covering real gradient updates on generated controls, paired initialization/input streams, protected test exclusion, byte-change refusal, training-only normalization, whole-patient selection, native signal contracts, exact thresholds, metadata repair, inference compatibility, activation hashing and fresh-process CPU isolation. The [JUnit record](../../../artifacts/development-2026-11-18/ecg-isolation-regression.xml) is the aggregate count; the separate 18-test backend run overlaps it and is not an additional total.

[Source revisions](../../../artifacts/development-2026-11-18/ecg-source-revisions.json) retain exact preparation code, pilot code and pre-guard sources. Earlier inventories stay bound to their original bytes. The [current bounded write-site census](../../../artifacts/development-2026-11-18/training-output-write-sites-after-ecg.json) still identifies **seven legacy modules and six direct registry callers** needing review; it is not a whole-program safety proof. The [phase inventory](../../../artifacts/development-2026-11-18/ecg-isolation-inventory.json) records the current evidence hashes and preservation checks.

The next research phase should predeclare a longer fresh-weight schedule with resumable epoch states, compare loss/imbalance strategies using patient-balanced development sampling, and measure robustness to low-quality or missing leads. Matched experiments can test whether demographics improve a defined endpoint or subgroup rather than assuming a benefit. Annotation adjudication should resolve the five development conflict requests before a confirmatory comparison. Coverage/abstention studies must report rejected cases alongside accepted-case performance so a high selective score cannot be presented as overall accuracy.

Independent external cohorts with approved usage and independent references remain reserved for final evaluation. Patient-level uncertainty, calibration, subgroup performance and endpoint-specific acceptance criteria are still required before research qualification or promotion. No independent labels, approvals or 98–99% scores were invented. The overall project goal remains active and unmet.
