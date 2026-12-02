# Slide and architecture claims, checked against the repository (19 November 2026)

Read-only check of the Phase I/II slide text and proposed architecture the owner supplied on 19 November. Sources:

- `model_registry/validation_status.json` (generated record of internal evaluations);
- `model_registry/models.json`;
- `public/anatomy/manifest.json`;
- the repository tree.

"Internal" means a held-out split of the training dataset evaluated by this project. None of these is an independent or clinical validation. The registry summary reports **44 models, 0 clinically activatable, 31 research-runnable**.

## Evaluation figures

| Slide claim | Recorded value | Source (model id) | Verdict |
| --- | --- | --- | --- |
| Kvasir v2 classification, 92.6 % accuracy | accuracy 0.926, macro-F1 0.926 | `gi_kvasir_v2_classifier` | Matches |
| Kvasir-SEG polyp segmentation, 0.768 Dice | mean foreground Dice 0.7679 | `gi_kvasir_seg_polyp_segmenter` | Matches. The record stores the same value under a misleading second key, `vessel_dice`, which needs a registry fix |
| ACDC cardiac MRI, 0.750 macro-Dice | mean case macro-Dice 0.75 | `acdc_cardiac_mri_3d_unet` | Matches |
| PTB-XL ECG, 0.917 macro-AUROC | macro-AUROC 0.9174 | `ptbxl_ecg_baseline` | Matches (the demographic-fusion variant records 0.9196) |
| "Evaluated eleven trained research models" | At least 24 models now carry recorded internal metrics, across classification, segmentation, ECG, survival and tabular tasks | `validation_status.json` | Historical Phase-I count; the current count is higher |

Every one of these models has status `READY_UNVALIDATED`. One model is recorded as **FAILED**: `ct_kidney_tumour_segresnet` (tumour Dice 0.0 on 32 test patients). A replacement is training on CPU now under a predeclared protocol. Weak results that the slides should not hide:

- angiography stenosis detector: mAP 0.062;
- EchoNet ejection fraction: R² −0.07;
- MIT-BIH beat classifier: macro-F1 0.42;
- GastroVision 27-class: accuracy 0.74, macro-F1 0.55.

## Anatomy

| Slide claim | Repository | Verdict |
| --- | --- | --- |
| 43 reference anatomy variants | 43 variants in `public/anatomy/manifest.json` | Matches |
| 11 anatomical systems | 10 system entries: heart (4), lungs (7), brain (7), liver (4), pancreas (3), intestines (2), nervous (2), skeletal (3), kidneys (10) and one combined whole-body "hybrid" view (1) | Not supported. Say "9 organ systems plus a combined whole-body view". Muscular and vascular are not separate systems in the manifest |

The evidence levels in the proposed architecture match the implementation's intent:

- L1 is generic reference anatomy;
- L2 is evidence-linked association;
- L3 is registered patient anatomy.

L3 is **not** established: no independent atlas-registration references exist (master directive, M7).

## Proposed architecture versus the current system

| Proposed component | Current state |
| --- | --- |
| Node.js API gateway | Not present. The browser talks to FastAPI `/api/v1` through the Vite dev/preview proxy; there is no separate gateway service |
| PostgreSQL | Supported and tested: the queue and worker suites run against a disposable PostgreSQL container. The local development database is SQLite, with optional SQLCipher encryption |
| Supabase, database RLS | `supabase/` holds only `config.toml` and a README: no migrations and no row-level-security policies. Access control is enforced in FastAPI (session and case authorization, guest isolation) |
| Object storage, file integrity | Uploads are content-addressed with SHA-256 and encrypted with AES-256-GCM when a key is configured; an optional object store is supported |
| ResNet, EfficientNet, Faster R-CNN, U-Net, 3D U-Net/SegResNet | Present as trained research checkpoints; per-model status is in `models.json`. nnU-Net is vendored source, not a trained MedTwin model |
| BERT / BioBERT / ClinicalBERT | Adapters exist; no task-specific checkpoint with an independently annotated evaluation. The rule-based extractor is the measured baseline. MedCAT: model pack unavailable |
| Masked gated fusion | Implemented as an experimental layer (synthetic gradient tests only); case prediction is gated off until paired data exist |
| Forecasting | Historical comparison and trend baselines exist. Future-value forecasts abstain: no eligible longitudinal cohort (`LONGITUDINAL_DATASET_UNAVAILABLE`) |
| Digital ECG (filtering, 1D CNN/ResNet) | PTB-XL baseline and fusion models are recorded; the MIT-BIH beat classifier is weak |

## Suggested wording for the slides

- "Internally evaluated research models (held-out splits of public datasets); not independently or clinically validated."
- "43 reference anatomy variants across 9 organ systems plus a whole-body view."
- "Access control enforced in the FastAPI backend; PostgreSQL support tested; local development uses encrypted-capable SQLite."
- Phase II "calibrated disease-risk forecasting" depends on an eligible longitudinal cohort, which is not yet available.
