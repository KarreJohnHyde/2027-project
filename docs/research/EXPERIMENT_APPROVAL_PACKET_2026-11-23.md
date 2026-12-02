# MedTwin 2.0 — Experiment & Compute Approval Packet (2026-11-23)

**Current Governance Summary (Reconciled 2026-11-23 Evening IST):**
- **Decision 1A-i (Polyp v2 GPU resume):** **`COMPLETE`** — finished `150/150` epochs + once-only `--final-test` under unchanged `77/70 °C` guard (peak `69.0 °C`, `0` pauses, exit `0`); sealed unpromoted candidate (`f8aa816d383b…`, `n=120` Dice **`0.8589 [0.8252, 0.8955]`**, IoU `0.7913`, HD95 `46.55 px`, `clinical_activation: false`). CPU-only SYNTAX options subsequently integrated into `ml_training/segment.py` (`0ec8e3c1a8`, `11/11` tests pass).
- **Decision 1B (Pancreas r1 -> Kidney r2 CPU queue):** **`Pancreas r1 COMPLETE; Kidney r2 ACTIVE`** (`task-1366`, `cpu_queue_2026-11-19.cmd`) — Pancreas r1 exited `0` at `22:02:30.14 IST` (`best_epoch=45`, `42`-patient once-only held-out test: **pancreas `0.6170 [0.5713, 0.6661]`**, **tumour `0.3373 [0.2574, 0.4185]`**, macro `0.4772`, `0/42` zero-pred voxels / `7/42` zero tumour Dice, meets `msd-pancreas-cpu-v1` research gate, unpromoted/unregistered); **Kidney r2 (`ct_kidney_tumour_segresnet_cpu_r2`, PID `25344`) automatically started at `22:02:30.14 IST`** (`~9 h` CPU).
- **Decision F (PostgreSQL verification):** **`PARTIAL`** — 12 PostgreSQL-backed suites passed (`553/553` against `127.0.0.1:55439`); full `scripts/run_verification_package.py` remains honestly `DEFER_LOW_RAM` at unchanged `6.0 GiB` gate when Docker (`vmmemWSL` ~4.0–4.4 GiB) is running.
- **Decision 2 (SYNTAX GPU runs `A0–A3`) & Decision 3 (Optional GPU thermal trial):** **`AWAITING_OWNER_APPROVAL`** — no unapproved GPU compute launched.

---

**Historical Morning Snapshot (2026-11-23 06:45–06:52 UTC / 12:15–12:22 IST, preserved verbatim below):**
- Active `ml_training` processes: **0** (both polyp and pancreas trainers and the GPU guard are stopped).
- GPU: NVIDIA GeForce RTX 5060 Laptop GPU, 44 °C, 0 % utilisation, 0 / 8,151 MiB VRAM, 10.78 W.
- Host RAM / disk: 7.0–7.68 GiB available / 23.4 GiB total; C: 43.91 GiB free; D: 40.75 GiB free.
- Model registry (`model_registry/models.json`): SHA-256 `d79ba8db292f0782218c5a77ee4f406db83d362d209352ed1b6c608a0193568c`, unchanged; **37/37 checkpoints** verified intact.
- Held-out evaluation ledger: **0 / 39** records meet the universal 0.98 ambition (`37 TARGET_NOT_MET`, `1 NOT_COMPARABLE_TO_98_PERCENT`, `1 NO_METRICS_RECORDED`).

---

## Decision 1 — Disposition of Unfinished Protected Training Runs (Prerequisite to Unblock SYNTAX Integration)

Neither trainer was automatically resumed during this session (per non-negotiable safety rules). Both have intact, verified `resume.pt` archives:

### 1A. Polyp v2 (`kvasir-seg-resnet18-unet-gpu-v2-rerun2`)
- **Protocol:** `docs/validation/protocols/kvasir-seg-resnet18-unet-gpu-v2.json` (`DECLARED_BEFORE_RUN`, target test Dice ≥ 0.85 on 120 images, `--tta hflip`, `--final-test`).
- **Resume state:** `artifacts/development/kvasir-seg-resnet18-unet-gpu-v2-rerun2/run/resume.pt` saved `2026-11-23T08:54:33+00:00` (completed epochs 127–131 before server restart cleanly stopped background tasks).
  - Progress: **epoch 131 of 150** (19 epochs remaining).
  - Best validation mean Dice so far: **0.8696** at **epoch 55**; epoch 130 validation Dice: **0.8652**; epoch 131 validation Dice: **0.8544**.
  - Test split (120 images): **UNOPENED**.
  - Trainer hash lock: `resume.pt` requires `trainer_sha256 == 6a80b40cbd433e734404ea829a18a52ddd18d12ca1ace628c3a6c2f5fff95b6a`, which **matches current `ml_training/segment.py`**.
- **Critical dependency:** **`ml_training/segment.py` MUST NOT BE EDITED while this run awaits resume**, or `load_resume()` will reject `resume.pt` and strand 131 epochs of completed training. This is the exact reason WP-2 (`--imbalance-protocol` / `--imbalance-arm` wiring into `ml_training/segment.py`) is held safely at this gate.
- **Estimated compute to finish:** 19 epochs × ~52–83 s/epoch ≈ **18–30 minutes** on GPU under unchanged `ml_training.gpu_guard` limits (77 °C pause / 70 °C resume / 20 s on / 5 s off / 75 % VRAM cap).
- **Owner options:**
  - **Option 1A-i (Recommended):** Approve resuming `artifacts/training/resumable/gpu_polyp_v2_rerun2_2026-11-22.cmd` under unchanged guard limits to complete epochs 132–150 and its predeclared once-only `--final-test`, sealing the candidate bundle; immediately thereafter, wire the approved CPU-only SYNTAX options into `ml_training/segment.py` safely.
  - **Option 1A-ii:** Explicitly archive/close `rerun2` without resuming (forfeiting epochs 132–150) to immediately authorise editing `ml_training/segment.py`.

### 1B. Pancreas r1 (`ct_pancreas_tumour_segresnet_cpu_r1`) & Queued Kidney r2 (`ct_kidney_tumour_segresnet_cpu_r2`)
- **Pancreas protocol:** `docs/validation/protocols/msd-pancreas-cpu-v1.json` (`PREDECLARED_BEFORE_TRAINING`, CC-BY-SA 4.0, CPU only, 50 epochs, 197 train / 42 val / 42 test patients).
- **Resume state:** `artifacts/training/ct_pancreas_tumour_segresnet_cpu_r1/resume.pt` saved `2026-11-22T17:44:01+00:00`.
  - Progress: **epoch 37 of 50** (13 epochs remaining; `test_guard_schema = 1`).
  - Best validation recorded at **epoch 35**: pancreas Dice **0.6430**, tumour Dice **0.3249** (selection score), case macro Dice **0.4839**. (Predeclared test thresholds: pancreas ≥ 0.60 [CI low ≥ 0.50], tumour ≥ 0.25 [CI low ≥ 0.15], ≤ 40 % zero-predicted tumour cases.)
  - Test split (42 patients): **UNOPENED**.
  - Estimated CPU time to finish pancreas: 13 epochs × ~572 s + 3 validations × ~929 s ≈ **2.8 hours CPU only**.
- **Queued Kidney r2:** `docs/validation/protocols/kits19-tumour-replacement-cpu-v1.json` (`CPU_TRAINING_APPROVED`, CC BY-NC-SA 4.0 local non-commercial research, 50 epochs / 10,000 steps ≈ **9 hours CPU only**). Has not started; queued after pancreas in `artifacts/training/resumable/cpu_queue_2026-11-19.cmd`. Addresses the recorded 0.000 renal-tumour Dice (32 test patients) with class weights `[0.5, 1.0, 3.0]`, 67 % foreground crop sampling, and `minimum_structure` selection. Note: 3 mm spacing remains a documented risk for the smallest 10 % of tumours (≤ 150 voxels / ~4 mL); tumour Dice will be reported by size stratum.
- **Owner decision needed:** Approve relaunching `artifacts/training/resumable/cpu_queue_2026-11-19.cmd` (CPU only, preferably after any admitted full verification run so RAM stays above 6 GiB).

---

## Decision 2 — GPU Budget Approval for Pre-Registered SYNTAX Class-Imbalance Experiment

- **Protocol:** `docs/validation/protocols/arcade-syntax-class-imbalance-v1.json` (SHA-256 `75a04fce3ee81ed99231a71133df12a3f46d0163a1286800cbe5d4229a0bbed3`).
- **Rationale:** `docs/research/SYNTAX_CLASS_IMBALANCE_PROTOCOL.md`.
- **Current state:** `DESIGN_APPROVED_RUN_NOT_APPROVED`.
- **Verified CPU prerequisites already completed (`ml_training/segment_imbalance.py`):**
  - `python -m ml_training.segment_imbalance check` verified on live ARCADE data: `select` 99 images / `confirm` 101 images (0 shared near-duplicate groups); confirm rare-segment support: `"10"` = 10 images, `"16c"` = 9 images; all 25 per-class CE weights and 25 image-sampling factors reproduced (`mismatched_labels: []`); test split (300 images, `TEST_EXPOSED`) never opened.
- **Remaining CPU prerequisite (held safely behind Decision 1A):** Wire `--imbalance-protocol` and `--imbalance-arm` into `ml_training/segment.py` once polyp v2 completes (or is explicitly closed), preserving exact default identity when omitted, and run the segmentation test suite + `scripts/tests/test_segment_imbalance_training.py`.
- **Requested GPU compute budget (separate approval required; ONLY after polyp v2 finishes):**
  - **Arms:** `A0_baseline_retrain`, `A1_weighted_dice_ce`, `A2_class_aware_sampling`, `A3_weighted_and_sampled`.
  - **Schedule:** Stage 1 = 4 runs (seed `20261122`); Stage 2 = 4 runs (stage-1 winner + `A0`, seeds `20261123` and `20261124`). Maximum **8 runs**, 40 epochs each, 512 px greyscale, batch 8, under unchanged `ml_training.gpu_guard` limits (77/70 °C, 20/5 s duty, 75 % VRAM).
  - **Estimated wall time:** ~**2.6 GPU hours** baseline, up to **~4.0 GPU hours** with thermal pauses.
- **Predeclared acceptance gate (on `confirm` half, evaluated ONCE per frozen candidate):**
  - Primary: `"10"` predicted on ≥ 5/10 confirm images, `"16c"` predicted on ≥ 5/9 confirm images; mean per-image Dice ≥ 0.20 for each, with paired group-bootstrap 95 % CI lower bound > 0.0 vs baseline (2,000 resamples, seed `20261122`).
  - Regression guards: false positives ≤ 10 % on negative confirm images for `"10"` and `"16c"`; overall foreground Dice drop ≤ 0.01 vs baseline; drop ≤ 0.05 on each of the top 10 training segments (`6, 5, 1, 2, 3, 7, 11, 8, 13, 4`).
  - Target 98 % framing: `NOT_COMPARABLE_TO_98_PERCENT` (n = 9–10 confirm images; baseline = 0.000).
  - Promotion: **NOT AUTHORISED** by this protocol; candidates remain research artifacts only. Failure records `FAILED_DECLARED_TARGET` with no post-hoc threshold edits.
- **Rollback:** Original serving checkpoint (`3a3882071f72192e…`) and `model_registry/models.json` are never modified; all runs write into isolated `artifacts/development/` directories.

---

## Prioritised Weak-Model Failure Register & Next Research Queue (Read-Only Summary)

| Priority | Model / Task | Recorded Held-Out Result (Ledger) | Primary Failure Mechanism | Status / Blocker |
|---|---|---|---|---|
| 1 | `ct_kidney_tumour_segresnet` (KiTS19) | Tumour Dice **0.000** (`n=32`, `MEASURED_ZERO`); kidney 0.833 | Macro-mean selection + 2,400-step budget + 0.01 % tumour voxel share (missing-label hypothesis rejected: 146/146 cached train cases contain label 2) | CPU replacement `r2` approved & queued behind pancreas (Decision 1B) |
| 2 | `angiography_syntax_segmenter` (ARCADE) | Seg `"10"` **0.000** (`n=14`), `"16c"` **0.000** (`n=25`); macro Dice 0.201 | Extreme class/pixel imbalance (96.95 % bg; 21/31 train images) + neighbour-branch confusion | Protocol design approved; `segment.py` held for polyp resume; GPU run needs Decision 2 |
| 3 | `ct_pancreas_tumour_segresnet_cpu_r1` (MSD Task07) | Unfinished (val best epoch 35: tumour 0.3249, pancreas 0.6430; test unopened) | Small low-contrast lesions on 2 mm CPU patches | Incomplete at epoch 37/50; needs Decision 1B |
| 4 | `bone_fracture_detector` (Roboflow v4) | mAP@[.50:.95] **0.047**, AP50 0.155, recall 0.222 (`n=169`); small AP 0.004 | Tiny objects at training resolution + no patient IDs (independence unverifiable) | Needs validation AP-by-size audit + patient-grouped licensed dataset before GPU retrain |
| 5 | `angiography_stenosis_detector` (ARCADE) | mAP@[.50:.95] **0.062**, AP50 0.203, F1 0.275 (`n=300`) | Small focal vessel narrowings; patient IDs unavailable | Needs validation error/size slicing before proposing GPU protocol |
| 6 | `ecg_mitbih_beat_classifier` (MIT-BIH) | Macro F1 **0.423** (`n=49,661`, acc 0.930); gated (`GATED_BY_EVIDENCE`) | Rare-rhythm sensitivity/PPV deficit | **BLOCKED_BY_LICENSE** (fail-closed per-archive dataset/annotation rights needed) |
| 7 | `brain_ct_rsna_ich_classifier` (RSNA ICH) | EDH F1 **0.311**, EDH sens 0.424 (`n=304`); study-level any AUROC 0.980 (`n=2162`) | Rare epidural subtype imbalance; external CQ500 EDH sens 0.667 (`n=12`) | **BLOCKED_BY_LICENSE** (fail-closed per-archive rights required for retraining) |
| 8 | `tabular_parkinsons_voice_uci` (UCI) | Specificity **0.000** (`n=25`, `MEASURED_ZERO`) despite AUROC 0.877; gated | 31 subjects total (only 8 healthy; 1–2 healthy speakers in test) | **BLOCKED_BY_DATA** — no retraining on this cohort can estimate specificity; needs licensed external subject-grouped cohort |
| 9 | `gi_gastrovision_27class_classifier` (GastroVision) | Macro F1 **0.553** (`n=1225`), bal. acc 0.622 | 4 classes below minimum sample floor (`Ulcer` n=6, `Esophageal varices` n=7, `Erythema` n=15, `Angiectasia` n=17) | **EXPLORATORY_ONLY** — insufficient data for those 4 classes |
| 10 | `skin_padufes_image_*` (PAD-UFES-20) | Macro F1 **0.539** (img) / **0.615** (img+tabular) (`n=304`) | High inter-class clinical photo ambiguity + small cohort | Fusion pilot protocol exists (`padufes-fusion-pilot-v1.json`); requires separate budget approval |

---

## Decision 3 — Optional GPU Thermal Trial (Strictly After Polyp v2 Completes)

Per `docs/ops/GPU_THERMAL_PAUSE_ANALYSIS_2026-11-22.md`:
- Immediate no-risk action (no software change): improve physical laptop airflow / cooling pad.
- Guard limits (**77 °C pause / 70 °C resume / 20 s on / 5 s off**) remain **UNCHANGED**.
- Any moderate GPU power cap (60–80 W) or guard adjustment requires a separate owner-approved measured trial strictly **after** polyp v2 finishes.

---

## Decision 4 — V8-004 Acquisition & Scope Proposals (Proposal-Only — Zero Downloads or Training Until Explicitly Approved)

All existing offline NLP/BERT/OCR/ECG/EDF unit contracts were verified on CPU (`82 passed, 3 opt-in skips` in backend OCR/NLP/ECG/EDF suites, `19 passed` with live `MEDTWIN_TEST_WSL=1 MEDTWIN_TEST_RADGRAPH=1`, `34 passed` in scripts BERT/multimodal/OCR suites, and `verify_multimodal_stack.py` exited `0` with only owner-declared `biomedclip_encoders` unavailable). The following gaps remain **unacquired and untrained pending explicit owner authorization**:

1. **4A. Standalone Clinical BERT Candidate (`ml_training/clinical_bert.py`, currently zero standalone BERT weight bundles on disk):**
   - **Recommended initial candidate (pick ONE first, do not bulk-download all four):** `microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext` (MIT license; native WordPiece fast tokenizer; ~`440 MB` disk / ~`1.2 GiB` CPU-or-GPU RAM; compatible with `transformers 5.22.2` and `load_local_backbone(..., use_safetensors=True, local_files_only=True)` in `ml_training/clinical_bert.py`), preferred initially over `emilyalsentzer/Bio_ClinicalBERT` (MIMIC-III pretraining, MIT code/weights) and BioBERT v1.1 for cleaner permissive provenance and Safetensors support unless clinical-note domain shift justifies a follow-up comparator.
   - **Strict qualification:** An encoder checkpoint alone is **NOT** a clinical NER/assertion model; `BertClinicalTagger` (`B/I/O` spans + assertion/negation/temporality heads) requires an owner-authorized, patient/document-disjoint annotated clinical corpus (e.g., credentialed PhysioNet / owner-supplied corpus) before any medical accuracy claim. Keep `models--microsoft--BiomedVLP-CXR-BERT-general` (`0.24 MB` tokenizer/config only) metadata-only and never relabel BiomedCLIP or RadGraph-XL as standalone clinical BERT.
2. **4B. Licensed Clinical MedCAT Pack (`medcat_adapter` = `WEIGHTS_MISSING`):**
   - Keep `medcat_adapter` disabled until the owner supplies valid UMLS / SNOMED CT licensing, a verified pack archive with immutable SHA-256 and version manifest via `MEDTWIN_MEDCAT_MODEL_PACK`, and task evaluation. The bundled `example-medcat-v2-model-pack` (`33.5 MB`, 2 concepts) remains permanently rejected by `app/services/medcat_pack.py`.
3. **4C. Bounded EEG Task Proposal (`edf_reader.py` structural preview only; EEG diagnosis `NOT_IMPLEMENTED`):**
   - Pure-NumPy `backend/app/services/edf_reader.py` verifies EDF/EDF+/BDF+ headers and signal bounds without installing `mne`/`pyedflib`. Propose **one** bounded research task: patient-disjoint binary abnormal vs. normal routine EEG screening on a single licensed dataset (e.g., TUH Abnormal EEG Corpus after owner institutional registration), benchmarked with patient-grouped AUROC, F1, sensitivity/specificity, and false alarms/hour; evaluate whether `mne` is needed only after dataset approval.
4. **4D. `rsna-ich-25d` & `brain-ct-hemorrhage-binary` Disposition:**
   - Keep `brain-ct-hemorrhage-binary` (`_imports/archives/archive_00`) metadata-only (`INTENTIONALLY_ABSENT` + `BLOCKED`; deleted on `2026-11-06` as unlicensed; never restore). Keep `_derived/datasets/rsna-ich-25d` empty/deferred pending `P1-L1` per-archive RSNA rights evidence and separate GPU budget approval for `ml_training/rsna_ich_25d.py`.
