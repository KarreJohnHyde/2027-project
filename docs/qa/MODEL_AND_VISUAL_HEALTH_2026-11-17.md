# Model, 2D/3D and prediction health audit

Follow-up: [model and visualization repairs](MODEL_REPAIR_2026-11-17.md) restored the local runtime, repaired all four Blender candidate exports and added bounded research survival inference. The observations below describe the earlier audit, before those repairs.

Overall result: **PARTIALLY WORKING; NOT ALL MODELS OR CAPABILITIES ARE COMPLETE.**

Checked 2026-11-17T18:10:49.805025+05:30 (Asia/Kolkata). This was a read-only operational audit: no model training, source asset changes, registry promotion or normal runtime launch.

## What was checked now

- Inspected all 47 model registry entries and attempted actual construction of every supported, gate-allowed upload checkpoint: **22 loaded; zero attempted loads failed**. Twelve other gate-allowed entries need their own task-specific execution. Loading weights is not end-to-end or clinical accuracy validation.
- **39 targeted Python checks passed** for inference output contracts, native mesh export, volume slice corrections, tabular inference and longitudinal/temporal boundaries.
- **Three anatomy software tests passed** for GLB response validation, recovery and labelled software-fixture parsing.
- **173 published local GLB files passed** current hash, declared-size and GLB header checks: 41 variant tier files plus 132 atlas chunk tier files. This checks file integrity, not every surface, label or interaction.
- Earlier authoritative Blender acceptance receipts were re-bound to current source and output bytes. All four original source hashes and all recorded candidate output hashes still match. Blender exports were not rebuilt in this audit.
- Default local backend port 8000 and preview port 8443 did not respond. The normal live application could not be exercised in this audit. A different endpoint was not assumed.

## Capability status

| Area | Assessment | Practical limit |
| --- | --- | --- |
| 2D classification | Selected research models load; recent isolated browser flows cover representative real inputs. | Not every registry entry was freshly exercised on an applicable image; no assurance of every image being classified correctly. |
| 2D boxes, masks, contours and highlighting | Output-coordinate and correction controls pass targeted tests; recent complete browser acceptance passed. | Classification alone does not supply a lesion boundary. Explanation heatmaps, detector boxes and segmentation masks have different meanings. Independent spatial accuracy remains unestablished. |
| Native 3D imaging and surfaces | Geometry/export/correction tests pass; published file integrity passes. | A 2D photograph/PDF does not establish a native 3D volume or calibrated lesion geometry. |
| Atlas selection and highlighting | Viewer behavior is covered by the earlier browser suite; local assets remain intact. | Generic organ association is not patient-to-atlas lesion registration. All 4,484 atlas hierarchy entries are marked unreviewed; the atlas index lists 18 known issues. |
| Blender candidate conversion | Two static source candidates passed technical checks; two deformable candidates failed and were withheld. | Sources 01/03 have topology/name/bounds failures and require morph/skin-preserving repair. Sources 02/04 still require anatomical review. These candidate exports are separate from the canonical published viewer assets. |
| Future predictive analytics | General live longitudinal forecasts and future 2D/3D anatomy are unavailable by design. | No validated chronological forecasting/image-evolution/spatial-progression model is registered for these features. Retrospective baselines and task-specific research risk/survival models do not establish general patient future prediction. |
| Application overall | Many tested research workflows work in isolated stacks. | Default live endpoints are unavailable, and missing/failed/unsupported entries prevent an all-working claim. |

## Model-by-model inventory

There are 47 catalogue entries, including processors, placeholders and dedicated adapters; this is not a list of 47 interchangeable trained image classifiers. The older generic brain/lung/GI placeholders are separate from the specialized trained models listed below.

| Registry entry | Registry state | Current audit outcome |
| --- | --- | --- |
| `clinical_rules_v1` | READY_UNVALIDATED | Processor/framework entry; requires workflow-specific checks |
| `monai_runtime` | READY_UNVALIDATED | Processor/framework entry; requires workflow-specific checks |
| `medcat_adapter` | CHECKPOINT_MISSING | Missing general clinical model pack |
| `scispacy_adapter` | READY_UNVALIDATED | Processor/framework entry; requires workflow-specific checks |
| `medspacy_context_adapter` | READY_UNVALIDATED | Processor/framework entry; requires workflow-specific checks |
| `radgraph_adapter` | READY_UNVALIDATED | Processor/framework entry; requires workflow-specific checks |
| `brain_imaging_adapter` | CHECKPOINT_MISSING | No execution route for this registry entry |
| `lung_imaging_adapter` | CHECKPOINT_MISSING | No execution route for this registry entry |
| `gi_endoscopy_adapter` | CHECKPOINT_MISSING | No execution route for this registry entry |
| `deepsa_angiography_adapter` | UNSUPPORTED | No execution route for this registry entry |
| `gi_kvasir_v2_classifier` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `angiography_stenosis_detector` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `kidney_stone_detector` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `angiography_syntax_segmenter` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `gi_gastrovision_27class_classifier` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `ptbxl_ecg_baseline` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `heart_failure_survival_cox` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `pbc_mayo_survival_cox` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `gi_kvasir_seg_polyp_segmenter` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `hematology_cnmc_all_classifier` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `acdc_cardiac_mri_3d_unet` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `cxr_torchxrayvision_densenet121` | READY_UNVALIDATED | Dedicated route; not covered by generic checkpoint loading |
| `ct_totalsegmentator_v2` | READY_UNVALIDATED | Dedicated route; not covered by generic checkpoint loading |
| `mura_study_baseline` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `brain_ct_rsna_ich_classifier` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `ptbxl_ecg_demographic_fusion` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `brain_mri_stroke_lesion_segresnet` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `brain_mri_glioma_segresnet` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `skin_padufes_image_classifier` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `skin_padufes_image_tabular_classifier` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `ct_kidney_tumour_segresnet` | FAILED | Failed declared evaluation target; execution correctly blocked |
| `bone_fracture_detector` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `tabular_breast_fna_uci` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `tabular_ckd_uci` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `tabular_diabetes_readmission_uci` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `tabular_heart_disease_uci` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `tabular_hepatitis_mortality_uci` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `tabular_hypothyroid_uci` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `blood_smear_malaria_cell_classifier` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `tabular_liver_patient_uci` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `tabular_cervical_biopsy_uci` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `tabular_parkinsons_voice_uci` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `ecg_mitbih_beat_classifier` | READY_UNVALIDATED | Research gate permits use; this audit did not execute its dedicated input path |
| `ultrasound_fetal_plane_classifier` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `mri_hippocampus_segresnet` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `ultrasound_fetal_head_segmenter` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |
| `echonet_ef_r2plus1d` | READY_UNVALIDATED | Checkpoint loaded; not proof of correct predictions on every input |

The kidney-tumour model `ct_kidney_tumour_segresnet` is blocked by `STATUS_FAILED` and `DECLARED_TARGET_FAILED_EVALUATION`. MedCAT needs its general clinical model pack. The generic brain/lung/GI adapters lack checkpoints; the DeepSA angiography adapter is unsupported. No gate was bypassed.

## Visual and anatomical completeness

The manifest has 43 variants: nine are atlas references using shared chunks, not missing standalone files. Their declared registration statuses are 32 `NOT_PATIENT_REGISTERED`, nine `SOURCE_FRAME_SHARED` and two `BBOX_TRANSLATION_ALIGNED`. Shared source frames and bounding-box translation do not establish patient-specific registration.

Of 243 variant structure entries, 120 have no source label, 100 use source names, and 23 use curated inference/translation/expansion. These counts describe manifest metadata, not validated anatomical labels. Rendering success or a matching hash does not prove that a selected highlight is the correct patient lesion.

## Existing broader verification

The earlier same-day full run recorded **1,519 Python passes, five optional integration skips and 60 browser passes**, plus a passed frontend build. Those checks remain useful engineering evidence; the current feature-source hashes match that receipt. The five optional skips include WSL clinical NLP/scispaCy/RadGraph and disposable PostgreSQL. They cannot be described as freshly verified integrations in this audit.

## Evidence files

- [Current model audit](../../artifacts/model-health-2026-11-17-01/model-audit.json)
- [Current anatomy integrity audit](../../artifacts/model-health-2026-11-17-01/anatomy-audit.json)
- [Blender receipt/source binding](../../artifacts/model-health-2026-11-17-01/blender-audit.json)
- [Targeted test results](../../artifacts/model-health-2026-11-17-01/targeted-junit.xml)
- [Earlier full-suite receipt](../implementation/2026-11-17/RESEARCH_OPERATIONS_EXECUTION.json)

No clinical readiness or universal diagnostic accuracy is established by this audit.
