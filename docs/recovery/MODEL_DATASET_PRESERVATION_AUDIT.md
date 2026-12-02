# Model and dataset preservation audit, with recovery register (22 November 2026)

**Verdict: no trained model needs restoring.** Every registered checkpoint is present and matches its registry SHA-256. Every one with a checkpoint loads through its own serving path. Nothing was restored, copied or retrained, and no canonical file was touched.

All facts are OBSERVED with the tool named. None is copied from an earlier report.

## Checkpoints and serving

Observed 2026-11-22 at 10:56 and 11:00 UTC:

- `model_registry/models.json` lists **47 models**: 37 with a checkpoint and 10 without one.
- **37/37 checkpoints are VERIFIED_INTACT**: the observed SHA-256 equals the registry value (`scripts/run_verification_package.py`, `checkpoint_snapshot`).
- **Readiness** (`scripts/audit_model_readiness.py`; generated table in `MODEL_READINESS_AUDIT.md`; raw output `artifacts/ops-staging/model-readiness-20261122T110051Z.json`, SHA-256 prefix `647b3ba6f3e54e5d`):
  - **34 INFERENCE_LOADABLE**: integrity verified, the serving gate allows research inference, and the model's own loader built the network. For 15 two-dimensional image models, one synthetic forward pass also produced the expected output shape. This shows the network runs, not that it is accurate.
  - **3 LOADABLE_BUT_GATED**:
    - `ct_kidney_tumour_segresnet`: STATUS_FAILED, measured tumour Dice 0.000;
    - `cxr_torchxrayvision_densenet121`: not registered for research inference, and its evaluation report is missing;
    - `ct_totalsegmentator_v2`: not registered for research inference.

    The last two are third-party full-pickle files served by their own libraries. Their `availability()` checks reported dependency and weights present. They are never unpickled by the generic loader, which correctly refuses them under `weights_only`.
  - **10 NO_CHECKPOINT** by design: rule, NLP and runtime adapters, and planned imaging adapters. Of these, 4 are `WEIGHTS_MISSING` and 1 is `UNSUPPORTED`. None of them ever had trained weights in this project, so none is a deletion:
    - MedCAT has no licensed model pack;
    - three `planned.imaging.*` placeholders;
    - a planned DeepSA adapter.

**Correction during the audit.** The first audit pass reported `gi_kvasir_seg_polyp_segmenter` as LOAD_FAILED (`No module named 'ml_training'`). That came from the audit's own import path, not from serving:
- Docker sets `PYTHONPATH=/app/project` and copies `ml_training/*.py`;
- `scripts/dev.ps1` runs uvicorn with `python -m` from the repository root.

The audit now mirrors both, and the model loads.

## Data and protected state

| Item | Observed | Evidence |
|---|---|---|
| Development database | integrity `ok`, 835 rows | 10:36 UTC; baseline with row fingerprints in `artifacts/ops-staging/preservation-baseline-20261122T103649Z.json` (local) |
| Uploads | 217, content-hashed in the same baseline | same |
| Moved archives | 283/283 SHA-256 verified at copy time and again independently | `docs/ops/C_D_STORAGE_AUDIT.md`, EX-04 |
| MSD brain-tumour source (behind the deleted 9.2 GB cache) | 968/968 image and mask files present; 822 train and validation files match their manifest SHA-256; test files checked for presence only | `docs/ops/C_D_STORAGE_AUDIT.md`, deviation record |
| KiTS19 training cache | 146 training cases, each with tumour label 2 | `docs/research/WEAK_MODEL_ERROR_ANALYSIS_2026-11-22.md` |

**Derived caches deleted on 2026-11-22.** Both are rebuildable on demand, and neither is a model:
- `_derived/cache/msd_brain_tumour` (REBUILDABLE_CACHE_MISSING): the glioma checkpoint is intact and loads.
- `.cache/ocr-candidates`: comparison tooling only.

Neither is being rebuilt during active training.

## Recovery register

| Asset | Status | Action taken | Next action |
|---|---|---|---|
| 37 registered checkpoints | VERIFIED_INTACT | none | keep |
| 34 serving models | INFERENCE_LOADABLE | none | none |
| `ct_kidney_tumour_segresnet` | QUALITY_FAILED (gated) | none | replacement run r2 is queued under its predeclared protocol |
| 2 third-party models | LOADABLE_BUT_GATED | none | registration for research inference is an owner decision |
| MSD brain-tumour cache | REBUILDABLE_CACHE_MISSING | none | rebuild only when brain-tumour training runs again |
| OCR candidate cache | REBUILDABLE_CACHE_MISSING | none | re-download only if the OCR comparison is rerun |
| 4 WEIGHTS_MISSING and 1 UNSUPPORTED adapters | never present | none | rights and weights acquisition, an owner decision |

## Backup gap (proposal; not executed)

The checkpoints, resume states, `best.pt`/`last.pt` files and the content baseline all sit on the same physical workstation. Of this, the checkpoints are on D:\project and the moved archives on C:. **A manifest on the same disk is not a disaster-recovery backup.**

A second-location, encrypted copy of the 37 checkpoints, the active `resume.pt` files and the registry needs owner approval of a destination and its capacity, followed by a restore drill into an isolated folder. No external upload or spending has been done.

## Coverage gap to check

14 loadable models are not named literally in any test file. They are listed by `scripts/audit_model_readiness.py`, and include several tabular models, three MRI SegResNets, the fetal plane and head models, malaria, C-NMC and GastroVision. Tests that iterate over the whole registry may still exercise them, so this is a gap to verify, not a finding of untested code.

*(Historical coverage gap above closed on 2026-11-23: all 34 loadable serving models now have end-to-end HTTP or gated refusal contracts, leaving 0/47 entries untested; see [CURRENT_CAPABILITY_AND_EVIDENCE_MATRIX.md](../implementation/CURRENT_CAPABILITY_AND_EVIDENCE_MATRIX.md).)*

## V8-002 / V8-004 Live Reconciliation Addendum (2026-11-24, Read-Only)

Reconciled with `scripts/audit_v8_asset_inventory.py --verify-hashes` (`artifacts/audits/v8-asset-inventory-2026-11-24.{json,csv}`, PHI-free, excluded from Git by `.gitignore`, sealed test splits unopened):

- **Correcting the `"82/83 locations exist"` miscount (`dataset_registry/tasks.json`, 83 entries):** `61/83` entries store `location = "D:/project"`, so checking directory existence alone overstates present datasets. Resolving each dataset against its actual payload paths, `D:\MedTwin_Removed_Datasets_2026-11-06\moved.json` (`925` items), and `artifacts/audits/cleanup-2026-11-06/permanent-cleanup-result.json` (`941` deleted items) yields **`40 VERIFIED_PRESENT`** and **`43 INTENTIONALLY_ABSENT`** (owner-deleted unlicensed/superseded datasets from `2026-11-06`, including `brain-ct-hemorrhage-binary` at `_imports/archives/archive_00`, `brain-mri-tumor-4class-b`, and `17` deleted root CSV/corpus/VOC sets such as `heart-csv`, `epileptic-seizure-csv`, `mtsamples`, `mtsamples-final`, `nbme-patient-notes`, `medquad`, and `voc-images-root`).
- **Source archive reconciliation (`source_archive`, 83 entries):** `6 AT_ORIGINAL_PATH`, `23 RELOCATED_SHA256_MATCH` (`C:\MedTwin_Archives_moved\medtwin-storage-recovery-20261027\MOVE-MANIFEST.json`), `14 PUBLISHER_URL_OR_SERIES_SPEC`, `14 HISTORICAL_ZIP_NOT_RETAINED_PAYLOAD_PRESENT`, `25 HISTORICAL_ZIP_NOT_RETAINED_INTENTIONALLY_ABSENT`, and `1 NO_ARCHIVE_RECORDED` (`nih-chestxray14`).
- **Derived datasets (`_derived/datasets/`, 31 dirs) & caches (`_derived/cache/`, 4 dirs):** `30` populated manifests (`rsna-ich/samples.csv` indexes `753,015` slices inside `RSNA_PNG/rsna-ich-png.zip`; `ood_sample.csv` indexes extracted PNGs) and **`1 EMPTY_DEFERRED`** (`_derived/datasets/rsna-ich-25d`, because `ml_training/rsna_ich_25d.py` training is unrun and blocked under `P1-L1` RSNA rights). All `4` active volumetric caches (`isles22` `522`, `kits19-3mm` `876`, `msd-liver-3mm` `273`, `msd-pancreas-2mm` `591` = `2,262` top entries) are intact; `msd_brain_tumour` and `.cache/ocr-candidates` remain rebuildable caches intentionally deleted on `2026-11-22`.
- **Rights registry (`rights_registry/resources.json`, 544 entries):** `295 code`, `80 dataset`, `80 annotations`, `46 weights`, `43 anatomy_asset`, **all `544/544 REVIEW_REQUIRED`**. Exact deltas missing from `rights_registry`: `3` datasets (`mitbih-arrhythmia-1.0.0`, `pad-ufes-20`, `rsna-ich-2019-png`) and `1` model (`echonet_ef_r2plus1d`). By V8 task/licence rules across `83` datasets: `50 BLOCKED`, `33 REVIEW_REQUIRED`.
- **Model registry (`model_registry/models.json`, 47 entries) across 4 independent V8 axes:**
  - `physical`: **`42 VERIFIED_PRESENT`** (`37/37` canonical checkpoint SHA-256 hashes re-verified intact today + `5` null-checkpoint `READY_UNVALIDATED` adapters including `radgraph_adapter`) and **`5 INTENTIONALLY_ABSENT`** (`4 WEIGHTS_MISSING`: `medcat_adapter`, `brain_imaging_adapter`, `lung_imaging_adapter`, `gi_endoscopy_adapter`; `1 UNSUPPORTED`: `deepsa_angiography_adapter`).
  - `runtime`: **`29 E2E_PASSED`**, **`8 EVIDENCE_GATED`** (`5` gated-by-evidence + `ct_kidney_tumour_segresnet` [`FAILED`] + `cxr_torchxrayvision_densenet121` + `ct_totalsegmentator_v2`), **`5 ADAPTER_ONLY`**, **`5 DEPENDENCY_BLOCKED`**.
  - `science`: **`35 RESEARCH_ONLY`**, **`1 FAILED_VALIDATION`** (`ct_kidney_tumour_segresnet`), **`11 NOT_EVALUATED`** (`10` adapters + `cxr_torchxrayvision_densenet121` with `NO_METRICS_RECORDED`). Historic ledger remains **`0/39` >= `0.98`** (`0` clinically activated).
- **Third-party weights & unregistered candidates:** `artifacts/third_party` holds `totalsegmentator` (`76` files, `1521.26 MiB`), `radgraph` (`8` files, `841.58 MiB`), `biomedclip` (`9` files, `748.27 MiB`, runtime **`KNOWN_UNAVAILABLE`** under `transformers 5.22.2` + `open-clip-torch 3.2.0` per owner decision `2026-11-15`), `torchxrayvision` (`3` files, `406.95 MiB`). Unregistered candidates (`kvasir_polyp_v2_candidate` complete unpromoted, `ct_pancreas_tumour_segresnet_cpu_r1` complete unpromoted, `ct_liver_tumour_segresnet_cpu_r1` failed gate unpromoted, `ct_kidney_tumour_segresnet_cpu_r2` active on CPU epoch `26/50`) remain isolated outside `models.json`.
- **Upstream source trees & 3D assets:** `10` upstream repositories/local forks (`MONAI-dev`, `MONAILabel-main`, `TotalSegmentator-master`, `nnUNet-master`, `radgraph-master`, `_derived/vendor/radgraph-tf5-v2`, `scispacy-main`, `cogstack-nlp-main`, `MedCAT-main`, `EchoNet-Dynamic`) plus dataset directory `Kvasir-SEG` (`1911.07069.pdf`, `images`, `masks`, `bbox`). `public/anatomy/manifest.json` lists `10` systems, `43` variants, and `3,898` structures across `182` `.glb` files under `public/` and `6` `.blend` source files (not `188` independent anatomical variants).
- **Offline NLP / BERT / OCR / ECG / EDF readiness (`CUDA_VISIBLE_DEVICES=-1`, `HF_HUB_OFFLINE=1`):**
  - **RapidOCR (`rapidocr-onnxruntime 1.4.4`):** all `3` bundled ONNX sessions (`det`, `rec`, `cls`) verified live via `app.services.ocr._read_page` on CPU (`2.77 s`, conf `0.9921`) and upright/180-rotated synthetic pages (`3.41 s`); optional comparison packages (`paddleocr`, `pytesseract`, `tesseract.exe`) absent and unnecessary.
  - **RadGraph-XL (`radgraph_adapter`):** offline CPU load & inference verified (`4.21 s`, `4` observations, `2` relations; `19/19` live opt-in `MEDTWIN_TEST_WSL=1 MEDTWIN_TEST_RADGRAPH=1` tests passed).
  - **WSL NLP (`venv-nlp` `en_ner_bc5cdr_md 0.5.4` + `venv-clinical` `medSpaCy 1.3.1` + `MedCAT`):** live WSL worker checks passed (`scispacy_adapter.model_statements` + `clinical_nlp_adapter.analyse` `2/2` context agreement); `medcat_pack.checked_pack()` stays fail-closed `MEDCAT_MODEL_PACK_UNAVAILABLE` (`example-medcat-v2-model-pack` rejected).
  - **Standalone Clinical BERT / Multimodal / ECG / EDF:** `ml_training/clinical_bert.py` passes offline synthetic tests (`34/34` script BERT/multimodal/OCR suites), zero standalone BioBERT/BioClinicalBERT/PubMedBERT weight bundles exist on disk, `BiomedVLP-CXR-BERT-general` cache (`0.24 MB`) holds tokenizer/config metadata only. `scripts/verify_multimodal_stack.py` passed (`PASSED_WITH_UNAVAILABLE_CAPABILITY`, only owner-declared `biomedclip_encoders` unavailable). PTB-XL WFDB ECG uses pure-NumPy `read_wfdb()` (`wfdb` package not needed); `edf_reader.py` provides structural preview only with EEG diagnosis `NOT_IMPLEMENTED`.
