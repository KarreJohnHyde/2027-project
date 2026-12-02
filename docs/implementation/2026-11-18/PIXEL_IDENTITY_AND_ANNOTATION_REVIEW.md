# Complete decoding and image-identity review

All 109,715 declared classifier images decoded successfully. The new review found two fetal-plane train/validation copy sets that file hashing had missed, one image shared between GastroVision and Kvasir, and 24 within-dataset sets of identical RGB inputs with different recorded labels. These findings add concrete annotation and provenance work to the [47-model qualification matrix](../2026-11-17/RESEARCH_QUALIFICATION_MATRIX.md). They do not establish new model performance, patient independence or clinical validity. The 98% goal remains unmet and model promotion remains blocked by the applicable scientific and rights prerequisites.

## Implemented and executed checks

The [pixel audit tool](../../../scripts/audit_classifier_pixels.py) requires complete, matching byte-audit evidence before opening a prepared manifest. It rechecks every source file's SHA-256 against that evidence, verifies the image container and fully decodes the image with truncated-image acceptance disabled. File size and decoded-pixel limits are explicit. Over-limit files and failures would be reported as deferred or failed, never clean.

Pixel identity includes native dimensions and the first decoded frame converted to RGB, without EXIF rotation, ICC transformation or resizing. This follows the still-image classifier's source conversion. It detects identical inputs saved with different encoding or metadata. It does not establish identity under crops, compression changes that alter pixels, arbitrary geometric transforms or the model's subsequent resize/crop. Native RGB identity also does not establish that two records represent the same patient.

The full run used two worker processes, a 64 MiB per-file limit and a 32-million-pixel per-image limit. The [execution receipt](../../../artifacts/development-2026-11-18/classifier-pixel-execution.json) records native exit code zero, 1,103.47 seconds and unchanged source files during execution. Every selected row decoded: zero changed source hashes, failed images, deferred images or changed manifests. No spatially constant RGB inputs, multiframe inputs or nontrivial EXIF orientations were found. Alpha-channel or transparency metadata was recorded for 1,440 PAD and 45 fetal images; presence alone does not establish nonopaque pixels or a defect, and did not create adjudication requests.

| Prepared cohort | Decoded rows | Cross-split identical-RGB sets | Sets with differing recorded labels |
| --- | ---: | ---: | ---: |
| GastroVision | 8,000 | 0 | 0 |
| Kvasir v2 | 8,000 | 0 | 1 |
| CNMC | 11,454 | 0 | 0 |
| MURA | 40,005 | 1 | 0 |
| PAD-UFES | 2,298 | 0 | 13 |
| Malaria cells | 27,558 | 0 | 0 |
| Fetal planes | 12,400 | 2 | 10 |

The [full report](../../../artifacts/development-2026-11-18/pixel-review-v1/report.json) links hash-bound per-image JSONL records and identity findings for all seven manifests. Source modes, dimensions, frames, original byte hashes, RGB hashes, labels and grouping keys remain inspectable. Technical execution success does not mean that no leakage or annotation issue was found.

## Fetal-plane development overlap

Two native-RGB signatures connect publisher group `patient-0820` in training with `patient-0830` in validation. The PNG byte hashes differ, which is why the earlier exact-file checks reported zero crossing file hashes. One signature covers five repeated images in each group; the second covers one image in each group. These are twelve rows in two copy sets. Their shared recorded target is maternal cervix. No test row is part of these two sets.

The [review-only proposal](../../../artifacts/development-2026-11-18/fetal-pixel-quarantine-proposal/protocol.json) joins recorded groups connected by identical native-RGB inputs, gives test priority over validation and validation over training, then excludes lower-priority development members. This excludes all 16 training rows under `patient-0820`, leaving 5,957 training, 1,156 validation and all 5,271 original test rows. Every test row is preserved in original order. No remaining exact native-RGB signature crosses the proposed splits.

The original manifest, images, model and measurements are preserved. The proposal has not been registered or trained. Source/acquisition provenance, copy-linked grouping, the ten label-conflict sets and the derived cohort binding require review. The original development selection encountered copied validation inputs; deleting rows cannot undo that exposure. Future comparison needs fresh training and a predeclared development protocol. The original test was not resampled or used to select an improvement.

## Label and cross-dataset review

Kvasir has one training-only duplicate set labeled both `dyed-lifted-polyps` and `dyed-resection-margins`. PAD has thirteen sets with differing diagnosis labels, and fetal planes has ten sets with differing task labels. These are recorded-label differences on identical image inputs, not independent clinical adjudications of which label is correct. Multiple lesions, partial annotation, nonexclusive concepts and source errors need qualified review. PAD's image-plus-clinical-feature model also has additional inputs; identical RGB images alone do not establish contradictory full multimodal inputs.

One native-RGB image appears in both GastroVision and Kvasir, with different file bytes and filenames. Both occurrences are in training and both use their dataset's dyed-resection-margins label. Different dataset ontologies are not automatically label conflicts. This overlap does mean that the two prepared cohorts cannot simply be assumed wholly disjoint when designing external evaluation. Source/acquisition provenance and any eligible frozen external subset must be established before an independence claim. No cross-dataset prediction score was computed.

The MURA pixel copy is the same training/test byte-identical pair already recorded in the [earlier quarantine addendum](../../../artifacts/development-2026-11-18/classifier-quarantine-addendum.json). The pixel scan found no additional cross-split MURA signatures. Its four-image development exclusion proposal and requirement for fresh training remain unchanged.

## Concrete review deliverables

The [review-request packet](../../../artifacts/development-2026-11-18/pixel-review-requests-v1/requests.json) contains 28 requests and 64 source-row references: three cross-split image-copy requests, twenty-four within-dataset label requests and one cross-dataset source-overlap request. The [CSV template](../../../artifacts/development-2026-11-18/pixel-review-requests-v1/review-template.csv) retains exact local paths, source labels, grouping keys and splits. Reviewer identity, timestamp, decision, proposed label and evidence reference are blank. Completed independent clinical adjudications: zero.

This packet supports unblinded source-integrity reconciliation. It is not an independent gold-standard validation cohort. No label was selected as correct, no class was merged, no patient identity was invented and no approval was granted. Any justified annotation change must be separately versioned with reviewer evidence; external reference labels must remain outside optimization.

The [current JSON matrix](../../../artifacts/development-2026-11-18/qualification-matrix-pixel-current.json) and [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-pixel-current.csv) retain all 47 original entries, original measurements and rights/annotation gaps. Eight model entries receive pixel addenda because the two PAD models share a manifest. The [pixel execution inventory](../../../artifacts/development-2026-11-18/pixel-review-inventory.json) binds the new records, proposals, matrix and source checks. Earlier matrices and experiment receipts remain preserved.

## Reproduction and verification

For example, reproduce the fetal manifest check in a fresh output directory:

```powershell
.venv\Scripts\python.exe scripts/audit_classifier_pixels.py --manifest _derived/datasets/fetal-planes-classification/samples.csv --byte-audit artifacts/development-2026-11-18/remaining-classifier-byte-integrity.json --output artifacts/development-2026-11-18/fetal-pixel-reproduction --workers 2
```

The execution receipt retains the full seven-manifest command. A fresh byte audit is required if source files or manifests change. The [focused regression result](../../../artifacts/development-2026-11-18/pixel-integrity-regression.xml) contains 18 passes with zero failures, errors or skips. Tests include different file bytes with identical RGB pixels, conflicting labels, full decoding of a truncated file, explicit resource deferrals, source drift, dimension-sensitive identity, unchanged EXIF behavior and matching one-/two-worker results.

Further work should resolve source provenance and obtain qualified annotation review before another model-selection sweep on these cohorts. Current source equality, byte and pixel integrity do not supply independent external annotations, complete patient-level linkage, domain validity or the missing promotion evidence.
