# End-to-end evidence contract

## Implemented report and scan comparisons

The case concordance endpoint and evidence graph align current report statements with eligible image outputs from the same examination. Each row identifies the model run, image upload, report upload, statement, page when recorded, and source text. Reading the case computes a current view. An explicit concordance evaluation records a snapshot. Approved corrections, rejected findings, withdrawn uploads and replaced reports affect the next view.

| Registered model | Comparable native output |
| --- | --- |
| `cxr_torchxrayvision_densenet121` | Named chest finding above or below its publisher operating point, outside the weak-score band |
| `gi_kvasir_v2_classifier` | A top class of `polyps` or `esophagitis` |
| `bone_fracture_detector` | A fracture box above the saved display threshold |

The report must name a compatible entity and organ, describe the current patient, and have a definite assertion. Side-specific and site-specific report statements need a matched spatial scope before they can enter this comparison. Disagreements keep both sources available for review. The graph reports its row limits and truncation. Clinical agreement rates require independently adjudicated image and report pairs.

Prognosis Studio selects active organ-specific images using DICOM body-part metadata or a reviewer-confirmed, source-linked model association. Whole-body mode inventories active images in the case. Lesion measurements with unresolved identity retain their individual observations. Organ views require an explicit anatomical association for those measurements. Current patient-specific disease forecasts remain unavailable.

## Acceptance criteria

This specifies acceptance for the existing `/api/v1` application. It does not claim that every requirement is implemented or independently validated. The master requirements ledger remains authoritative for open work.

1. **Ingest:** retain original immutable source bytes and SHA-256; validate signature, size, archive boundaries, declared modality, privacy/de-identification and use scope. Bind the upload to an authorized case and documented examination identity/date. Unknown identity/date remains unknown.
2. **Interpret input:** distinguish native scan geometry from raster previews and photographed film. Preserve dimensions, spacing, orientation/affine, frame/channel, anatomy, acquisition protocol, source units and report page/span. Refuse invalid or unsupported geometry rather than guessing.
3. **Select a task:** require compatible input/label ontology, checkpoint identity, preprocessing version, permitted use and evaluation state. Failed targets, absent weights and unavailable terminology must yield typed refusals. A specialist provider does not restore a missing original architecture.
4. **Execute durably:** enqueue an idempotent bounded job; retain requester/case/source identity, attempts, lease token and cancellation. Defer resource pressure without turning it into a clinical negative. Reauthorize at execution. Separate job completion from whether predictions were produced.
5. **Record output:** bind every prediction, abstention or technical failure to immutable source/model/preprocessing identities and its actual task. Preserve confidence/calibration limitations. Masks, boxes, attention and reviewer corrections are distinct layers; the source is unchanged.
6. **Review and change:** retain original output, corrected values/geometry, reviewer identity, decision and time. Independent reference labels cannot be derived from model predictions. Corrections/withdrawals must identify dependent summaries/comparisons/exports as stale; no silent rewriting of earlier evidence.
7. **Compare:** join only verified patient/examination identities with appropriate dates, units, anatomy and acquisition compatibility. Native scan-space surfaces do not imply an atlas transform; declared synthetic coordinates do not validate L2. Historical measurements and descriptive trends do not imply a learned disease forecast.
8. **Export:** preserve protocol/run/evidence identities, rights/scope, review status, metrics/cohort/uncertainty and limitations. Export authorization follows the case. Synthetic records remain unmistakably labelled. Missing metrics remain `NOT_EVALUATED`.

Negative controls must cover wrong case/patient/organ, stale requests after case switching, film versus native DICOM, missing/irregular spacing, invalid affine, changed checksum, revoked access, withdrawn source, unknown rights, uncertain/negated or undated evidence, incompatible units, unsupported model class, absent cohort/terminology and infrastructure errors. Preserve the original outcome and expose its reason consistently in API, viewer, charts and reports.

No user record, original checkpoint, source asset or earlier mapping evaluation may be deleted as a shortcut. Migration/recovery evidence must include disposable backup/restore before application data changes and an independent off-host restore before release acceptance.
