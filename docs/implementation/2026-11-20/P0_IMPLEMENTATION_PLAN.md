# MedTwin 2.0: P0 implementation plan, 20 November 2026

This is the first deliverable the owner's development directive asks for: a P0 plan grounded in the repository, written before any major change. It answers an external review of the public snapshot `388cded` (15 November). The plan is based on the local repository at commit `a8d475e2ff` (`feature/medtwin-2-integration`, local only, not pushed) and on runs recorded since then.

Nothing below changes a historical result, raises a threshold, unblocks a dataset or activates a model. Every training run declares its protocol before it starts, scores its test split once, and gets a write-once verdict. Registry changes still need the owner's decision.

## 1. What changed since the reviewed snapshot

| The review says (15 November) | Current state (20 November) | Evidence |
| --- | --- | --- |
| 1,299 backend tests and 30 browser tests pass | 2,301 backend and script tests pass, 5 skipped (full suite, 20 November). The browser suite has not been rerun since 15 November | `artifacts/implementation-2026-11-20/full-suite-final` |
| BiomedCLIP fails with OpenCLIP and Transformers 5 | Owner decision: the capability is declared unavailable. No application code imports it | commit `3a6f3f26f2`; open blocker R-2026-11-15-01 |
| Patient PDFs not processed | Processed from redacted copies with the owner's approval: 72 of 83 printed values found, none wrong; 23 of 24 statements correct and 1 flagged for review | `docs/qa/2026-11-20/REAL_DOCUMENT_VERIFICATION.md` |
| No HC18 checkpoint; hippocampus stopped | Both trained on CPU and registered as research models | commit `9a611767d3` |
| Polyp segmenter (no number given) | Replaced on the owner's decision: test Dice 0.849 [0.816, 0.885] against 0.768. Applicability reference rebuilt; serving parity 99.97 % of pixels | ledger row 13 |
| Fusion advantage unproven (ECG + age/sex) | Unchanged. A new skin image + metadata pilot finds no arm better than image-only with a confidence interval excluding zero | `artifacts/phase2-2026-11-20/padufes-fusion-pilot/result.json` |
| Stronger OCR is needed | EasyOCR and PaddleOCR were compared under a declared protocol; neither is adopted | `docs/validation/protocols/evidence/ocr-candidate-v1-results-2026-11-20.md` |
| Kidney tumour Dice 0 | Unchanged and still blocked. A CPU replacement with foreground sampling, class weights and 4 times the training steps is queued under a declared protocol | `docs/validation/protocols/kits19-tumour-replacement-cpu-v1.json` |

The review's main conclusion still holds: the most valuable work is model accuracy, applicability, independent NLP evaluation and validated fusion, not more pages.

## 2. P0 items

### P0-1. A reproducible evidence baseline for a committed source state

- **Defect.** The 13 November evidence packages cannot be reproduced, because their source states were never committed (R-2026-11-15-02). That cannot be repaired and must not be rewritten. The current work was uncommitted until today, so the same problem would recur.
- **Change.**
  - Build a new dated package for `a8d475e2ff` with `scripts/evidence_packages.py build-current`. It records the Git SHA, the dirty state, hashes of tracked files, registry and checkpoint hashes, and test records.
  - Run every required CI job against a clean `git worktree` of that commit, so the running app and its database are untouched: `.github/workflows/ci.yml` steps for core Python, `npm run check`, the runtime and anatomy-asset tests, and Playwright in Edge.
  - Run the live QA-stack scripts that were not run on 15 November (R-2026-11-15-05) on the `dev.ps1 -Mode qa` stack: `universal_verify_integration`, `universal_verify_workflows`, `verify_phase1_gate`, `completion_live_audit` and `completion_research_audit`.
- **Files.** `scripts/evidence_packages.py`, `.github/workflows/ci.yml`, `scripts/dev.ps1`, `tools/browser-qa/`.
- **Tests.** The package verifier's own tests in `scripts/tests`, plus the CI jobs above.
- **Acceptance.**
  - The package verifies as intact against `a8d475e2ff` with no modified or missing files.
  - Every required CI job passes. Any failure is recorded with its output, not skipped.
  - The verdicts on the 13 November packages are unchanged.
- **When.** After the CPU training queue reaches a gap (the full suite takes about 40 minutes of CPU) or tomorrow morning.

### P0-2. Wrong-modality images that pass applicability checks (safety)

- **Defect.** For a photo or PNG, routing relies on the user's declared modality plus each model's own applicability reference (`backend/app/services/model_router.py`, `image_ood.py`, `model_inference.check_distribution`). Several references refuse too few images from other modalities. The share refused on the recorded cross-domain sets:

  | Model | Weakest other modality | Refused |
  | --- | --- | --- |
  | `mura_study_baseline` (musculoskeletal X-ray) | coronary angiography | **4.7 %** |
  | `gi_gastrovision_27class_classifier` | coronary angiography | 14.7 % |
  | `skin_padufes_image_classifier`, `…_image_tabular_classifier` | coronary angiography; GI endoscopy | 23.7 %; 54–61 % |
  | `angiography_syntax_segmenter` | GI endoscopy | 67.7 % |
  | `bone_fracture_detector` | coronary angiography | 73.3 % |
  | `echonet_ef_r2plus1d` | none evaluated | — |

  So an angiogram declared as a musculoskeletal X-ray reaches the MURA model 95 % of the time.
- **Change.**
  - Add an image-modality recogniser as a contradiction check in front of the per-model references. Train it on the training splits of the registered image datasets, one class per registered modality. Its test split is drawn from the same patients or procedures held out by each source dataset.
  - It refuses only when it confidently names a different modality from the declared one. It never routes, and it never overrides a refusal.
  - Add a cross-domain evaluation for the echo model.
  - Use per-model reference rebuilds (`scripts/build_image_ood_references.py`) only where a model's own reference is the cause. Never raise an in-distribution threshold to pass.
- **Files.** New: `ml_training/modality_recogniser.py`, a protocol `docs/validation/protocols/modality-recogniser-v1.json`, and a contradiction check in `backend/app/services/model_inference.py` next to the existing DICOM contradiction checks. Changed: `model_router.py` and `docs/validation/models/*.ood.json`, which get regenerated, not edited.
- **Tests.**
  - Unit tests: the contradiction check refuses an image confidently recognised as another modality, and passes a matching one.
  - The 16 existing cross-domain sets rerun through the app path.
  - The serving-parity script for the recogniser.
- **Acceptance (declared before training).**
  - Every 2-D image model refuses at least 95 % of each listed other modality.
  - In-distribution false refusals rise by no more than 2 percentage points per model.
  - Results are reported per model and per modality with Wilson intervals.
- **When.** GPU, after polyp v2, so about tomorrow morning. This comes before any detector retraining, because it is a safety defect.

### P0-3. Kidney tumour segmentation

- **Defect.** `ct_kidney_tumour_segresnet` gets kidney Dice 0.833 but renal tumour Dice 0.000 on 32 test patients. Its tumour volume bias is −145 ml, so it predicts no tumour. It trained for only 2,400 steps. It is correctly FAILED and blocked from inference.
- **Change, already declared.** `ct_kidney_tumour_segresnet_cpu_r2` runs under `kits19-tumour-replacement-cpu-v1`: foreground sampling 0.67, class weights 0.5/1/3, 10,000 steps, patients unchanged at 146/32/32, and acceptance copied unchanged from v1. It runs on the CPU only (the `ml_training/authorization.py` hold) and starts after pancreas, about 09:30 on 21 November.
- **Additional check before interpreting r2.** A label-survival audit counts tumour voxels per patient after 3 mm resampling. It shows whether small tumours vanish at this spacing, which would cap the achievable Dice regardless of the model.
- **If r2 fails.** Write a v2 protocol comparing SegResNet with an nnU-Net-style configuration on the same patients: finer spacing, larger patches, Dice plus cross-entropy loss and foreground-oversampled patches. Report per-class Dice, tumour recall, false-positive tumours and small-lesion performance. The failed checkpoint and its evidence stay unchanged.
- **Files.** `ml_training/volumetric_multichannel.py`, `ml_training/ct_preprocessing.py`, `scripts/judge_training_runs.py`.
- **Acceptance.** As declared: tumour mean case Dice at least 0.5, with the bootstrap lower bound at least 0.4. The guards are kidney Dice at least 0.8, at most 3 tumour-positive patients with no predicted tumour, and tumour volume bias at most 50 ml. A high kidney Dice never activates the model.

### P0-4. Dataset eligibility and data quality

- **Defect.**
  - 19 of 52 dataset tasks in `dataset_registry/tasks.json` are not training-eligible, and most carry no machine-readable reason.
  - The 15 November dataset audit hashed only 144 sampled files and reached 18 of 25 manifests before its byte budget ran out.
  - The full-archive audit (`scripts/dataset_task_audit.py`) has not been run.
  - Found by P0-1: two research-runnable models, `brain_ct_rsna_ich_classifier` (task `rsna-ich-slice-multilabel`) and `ecg_mitbih_beat_classifier` (`mitbih-aami-beats`), name tasks that do not exist in `tasks.json`. Their rights are recorded only in the model bundles.
- **Change.**
  - Give every blocked task a typed blocker in `tasks.json`: rights, patient grouping, label quality or missing data. Each blocker names its evidence path.
  - Register the RSNA ICH and MIT-BIH datasets and tasks with their licence evidence. If the evidence is missing, record it as a blocker; do not remove the models.
  - Run the full-archive duplicate and patient-grouping audit once, on CPU, between training jobs.
  - Unblock nothing without the owner's rights evidence.
- **Files.** `dataset_registry/tasks.json`, `scripts/dataset_task_audit.py`, `scripts/audit_datasets.py`, `docs/data/`.
- **Tests.** A registry test that fails when a blocked task has no typed blocker or evidence path.
- **Acceptance.**
  - Every blocked task has a typed blocker with existing evidence.
  - The full audit covers 25 of 25 manifests.
  - Cross-split duplicates are listed per task; none are removed from historical splits.

### P0-5. Close the 15 November open-blocker list

| Blocker | Action |
| --- | --- |
| R-01 BiomedCLIP | Record the owner's decision as the resolution |
| R-02 Historical packages | Stays `HISTORICAL_REPRODUCTION_UNAVAILABLE`; P0-1 provides the current replacement |
| R-03 Patient PDFs | Resolved, redacted copies only (20 November record) |
| R-04 HC18 and stopped queues | Resolved (`9a611767d3`); queues relaunched 20 November |
| R-05 Live QA scripts | Run in P0-1 |

Write the result as a new dated record that leaves the 15 November file unchanged.

## 3. Next after P0 (P1, in this order)

1. **Detectors.**
   - Both are Faster R-CNN ResNet-50 FPN v2 trained briefly at 512 px. The fracture detector (AP50 0.155) had 12 epochs at batch 2; the stenosis detector (AP50 0.203) had 20 epochs.
   - Declare protocols for guarded GPU training with longer schedules, higher input resolution, anchors sized from the training boxes, and lesion-aware sampling. Use `ml_training/detector_development.py`.
   - Select thresholds on validation only.
   - Neither source has patient IDs, so the limitations stay stated. Report AP by lesion size.
2. **GPU serving parity** for the polyp segmenter and the three volumetric models whose CPU float32 parity was near-identical but not exact, run when the GPU is free.
3. **Weak classifiers.** GastroVision (macro F1 0.553), MIT-BIH beats (S-beat sensitivity 0.013) and the echo EF model (R² −0.07 on 16 test videos, too few to judge). Work on rare classes and procedure-level splits, not overall accuracy.
4. **Clinical NLP.**
   - The tooling is ready: `ml_training/clinical_bert.py` covers BioClinicalBERT, BioBERT and BiomedBERT with patient-split checks. `scripts/adjudicate_document_annotations.py` handles double annotation.
   - It is blocked only on an authorised annotated corpus: the owner chooses n2c2 (data-use agreement), MIMIC through PhysioNet credentialing, or a locally double-annotated set.
   - Each task (entities, negation, uncertainty, temporality, lab result/unit/interval/flag, site and laterality) is evaluated separately before any learned model becomes a default.
5. **Fusion.** Late fusion, then masked gated fusion, compared with the strongest single model on the same untouched test patients. The pilot showed gated fusion is unstable across seeds, so report several seeds. Cross-modal attention only with enough matched same-patient data.

P2 work (patient registration with TRE on reviewed landmarks, longitudinal forecasting) stays blocked on data. `model_registry/longitudinal_dataset.json` is `LONGITUDINAL_DATASET_UNAVAILABLE`, and no independent registration references are verified. The code paths keep returning "unavailable" until those exist.

## 4. Compute schedule and constraints

- **GPU, one job at a time under `ml_training/gpu_guard.py`:**
  - malaria, until about 01:00–04:00 on 21 November;
  - polyp v2, until about 07:00–10:00;
  - then the modality recogniser (P0-2);
  - then the detectors (P1).
- **CPU, one job at a time at below-normal priority:**
  - liver, until about 23:30 on 20 November;
  - pancreas, until about 09:30;
  - kidney r2, until about 20:00 on 21 November;
  - then TB, small bowel, muscle and nerve, until about the morning of 22 November.
- P0-1 and P0-4 run in CPU gaps.
- Kidney training stays CPU-only. Nothing is pushed or deployed, and no user record, upload, checkpoint or historical evaluation is changed.

## 5. Decisions only the owner can make

1. **BERT training data:** n2c2 data-use agreement, PhysioNet credentialing, or local double annotation.
2. **A MedCAT terminology pack** with a verified licence (`model_registry/medcat_pack.json` is `NOT_VERIFIED`).
3. **A longitudinal cohort** for forecasting and patient-specific registration.
4. **Agent roles.** The directive assigns implementation to Codex and review to Claude Code. The owner's decision of 19 November gave Claude Code all Codex tasks. Until the owner says otherwise, Claude Code implements and records its own review; either arrangement works with this plan.
