# MedTwin 2.0 master plan: organ AI coverage, scientific gates and disk optimization

**Edition:** 19 November 2026.

**Supersedes for planning:** the 17 November master directive (`MASTER_DIRECTIVE_2026-11-17.md`). Its evidence records stay valid.

**Repository:** `D:\project`. The local HEAD is `df8e8054` with large preserved uncommitted work. The public target is `KarreJohnHyde/2027-project`. Local and remote histories are unrelated: never push from `D:\project`.

**Roles:**

- Codex is the implementation lead; Claude Code is the independent reviewer.
- There is one writer per file at a time.
- This document and the disk operations in section 6 were made by Claude Code on the owner's instruction of 19 November. No application source was edited.

**Status:** research software, not a medical device. No model is clinically activated. Nothing here is proof of clinical accuracy.

## 1. Non-negotiable rules

1. Preserve every registered user, case, upload, annotation, review, history, checkpoint, dataset, licence record, Blender original, 3D asset and Git history. Archives are not deleted without the owner approving the exact path.
2. A dataset, an architecture name, a UI page or a loadable checkpoint is not a validated model. Keep these states separate:
   - present;
   - rights-cleared;
   - trained;
   - runnable;
   - internally evaluated;
   - independently evaluated;
   - clinically authorised.
3. No claims of all-disease diagnosis, 98–99 % accuracy, zero failures, patient-specific registration, validated fusion or individual future-disease prediction without reproducible independent evidence.
4. **GPU training hold** (three workstation crashes up to 2026-11-13). No GPU training until the owner clears it with bounded resources. CPU smoke tests and static audits may proceed.
5. **Rights.** All 544 resources in `rights_registry/resources.json` are `REVIEW_REQUIRED`. A licence string or a past download does not clear training, weight-release or commercial use.
6. **Privacy.** Never copy PHI or secrets into Git, logs, screenshots, prompts or external services. Test with synthetic or authorised de-identified data only.
7. No `git reset --hard`, `git clean -fdx`, history rewrite, force-push, deployment, unapproved upload or recursive deletion of project roots.

## 2. Is there a dataset, a model and source code for every organ? No

Live state, read from `model_registry/models.json` (47 entries) and `D:\project` on 19 November. A checkpoint file is present for every trained entry listed. Every model is `READY_UNVALIDATED` (research only) unless marked otherwise.

| Organ / system | Datasets on disk | Registered research models | Missing before an organ claim |
| --- | --- | --- | --- |
| Heart and coronary | ACDC, PTB-XL, ARCADE, EchoNet-Dynamic (MIT-BIH source folder not found at the top level; its checkpoint is present) | ACDC 3-D U-Net; PTB-XL ECG baseline and demographic fusion; MIT-BIH beat classifier; EchoNet EF (R² −0.07); coronary stenosis detector (mAP 0.062) and SYNTAX segmenter; heart-failure Cox; UCI tabular. DeepSA adapter UNSUPPORTED (no weights). | External cardiac and ECG validation; stenosis detector quality; EF model is not reliable |
| Brain | RSNA ICH, ISLES 2022, MSD Brain Tumour; CQ500 as a single public control series in `.cache` only | RSNA haemorrhage classifier, including the per-slice series path; ISLES stroke SegResNet; MSD glioma SegResNet; hippocampus SegResNet. Legacy brain adapter has no weights. | Multicentre independent tests; lesion-level references |
| Lungs | LIDC (extracted and prepared), Tuberculosis, SIIM-ACR, NIH ChestX-ray image folders | TorchXRayVision DenseNet-121 (third-party pretrained). Legacy lung adapter has no weights. Local TB chest X-ray classifier queued (`nlm-tb-cxr-cpu-v1`). | No locally trained lung CT model; task-specific chest model with independent evaluation |
| Liver | **MSD Liver present** | **No imaging model.** Only PBC-Mayo Cox and UCI tabular entries; TotalSegmentator v2 segments the organ but is not a disease model. | Rights review, then a gated liver/tumour segmentation experiment |
| Kidneys | KiTS19 (210 cases), RCC-AID, kidney-stone CT | Kidney-stone Faster R-CNN (mAP 0.231); KiTS tumour SegResNet **FAILED** (tumour Dice 0 on 32/32); CKD tabular | Kidney tumour replacement, protocol in section 4 |
| Pancreas | **MSD Pancreas present** (canonical archive in `D:\MedTwin_Archives\MSD`) | **None.** TotalSegmentator organ segmentation only. | Rights review, labels check, then a dedicated segmentation experiment |
| Small intestine | None specific | None (Kvasir/GastroVision are not small-bowel evidence) | Licensed small-bowel or capsule labels |
| Large intestine | Kvasir v2, Kvasir-SEG, GastroVision | Kvasir v2 classifier; Kvasir-SEG polyp U-Net; GastroVision 27-class (macro-F1 0.553). Legacy GI adapter has no weights. | External polyp generalisation; per-patient video separation |
| Skeletal | MURA v1.1, fracture annotations | MURA study baseline; bone fracture detector (dated recall 22.2 %) | Independent fracture labels; recall root cause |
| Muscular | Transverse muscle ultrasound, CC BY 4.0 (8,169 pairs, 1,363 subjects; added 19 November) | 2-D UNet segmentation queued (`muscle-ultrasound-cpu-v1`); no trained model yet | Training, test against predeclared criteria, review |
| Peripheral and spinal nerves | Median nerve at the wrist: BiElast-CTS, CC BY 4.0 (147 wrists with radiologist masks; added 19 November). No spinal-nerve or brachial-plexus cohort with a usable licence. | 2-D UNet segmentation queued (`nerve-median-ultrasound-cpu-v1`); no trained model yet | Training, test against predeclared criteria, review; a larger licensed nerve cohort |
| Whole body | Per-organ data | TotalSegmentator v2 (third-party organ segmentation) | No universal diagnosis model; per-task routing only |
| Also present | C-NMC, malaria, PAD-UFES-20, fetal planes, HC18, UCI tables | Blood-cell, malaria, skin (image and image+tabular), fetal plane and head, breast, endocrine, cervical, Parkinson's | Task-specific independent evaluation |

The anatomy viewer (43 reference variants, 25 navigation families) shows generic L1 reference anatomy. It is not a diagnostic model and not patient registration.

## 3. Priorities

| Priority | Work | Gate before it counts |
| --- | --- | --- |
| P0 | Kidney tumour replacement: protocol `docs/validation/protocols/kits19-tumour-replacement-v1.json`; preflight 15/16 pass | KiTS19 rights review; GPU hold cleared; one test evaluation after validation-only selection |
| P0 | QA defects F01–F06. As of 19 November: F01, F03 fixed (before today), F04–F06 fixed today, F02 mitigated and under observation. See `docs/qa/2026-11-19/QA_FIXES_F01_F06.md` | Review now by Claude Code (owner reassigned Codex's tasks on 19 November; a self-review, not independent); private regression on the supplied files (owner-run) |
| P0 | Document extraction: the seven extractor errors from the 17 November synthetic stress test. Fixed 19 November: "cholecystitis" added; the OCR vocabulary now includes whole words named by suffix groups ("embolism") and WBC/RBC, so glued OCR such as "Ruleoutpulmonaryembolism" and "TotalWBCCount" splits correctly; the OCR misread "μlU/mL" is accepted as µIU/mL; the stress scorer also matches statements whose source line was glued by OCR, flagged per outcome (`matched_on_glued_source`) and counted, with certainty and negation checks unchanged. Result (`artifacts/document-extraction-stress-2026-11-19-r4`): TXT and born-digital PDF 53/53 values and 8/8 statements; scanned PDF 51/53 values and 8/8 statements (2 via glued-source match). Remaining scanned errors, both deliberate: the TSH raw unit misread by OCR (value, range and normalised unit correct; scored INCORRECT on unit) and SpO2 glued to its value ("Sp0298%", ambiguous, not split) | Real accuracy only from the independent annotation packet (`docs/clinical/annotation-packet`) |
| P0 | Head-CT background-job contention run (four browser configurations: anatomy models present/withheld × no load/12 busy processes) | **Passed 19 November** (asynchronous path, source snapshot `e4429365…`). All four configurations passed 65/65: 0 unexpected, 0 HTTP 500, 0 pool timeouts, 0 tracebacks, and the 12 load processes were verified alive. Evidence: `artifacts/implementation-2026-11-19/p0-browser-matrix-v2` and `-v3-loaded`. All 401s are the anonymous `GET /auth/session` check (verified). Claude Code's earlier 19 November attempt had no effective load in its loaded run; see the `INVALID_LOAD_NOTE.md` there |
| P1 | Liver: MSD Liver segmentation experiment (CPU pipeline smoke first) | Rights, patient split, predeclared criteria |
| P1 | Pancreas: MSD Pancreas, same pattern | Rights, labels, criteria |
| P1 | Skeletal: MURA independent evaluation; fracture recall root cause | Independent labels |
| P1 | Brain: separate ISLES, RSNA and MSD tumour evaluations | Lesion-level references |
| P2 | Lungs CT, small bowel, muscle, peripheral nerve | Licensed labelled cohorts first; until then, explicit "no model" states |

## 4. Training and evaluation rules

- **Raw data.** Keep one canonical, hashed original per release. Derivations point to their parent hash.
- **Splits and leakage.** Use patient-level splits, an exact-duplicate check and a patient-leakage check. The 19 November audit found byte-identical scans inside MSD Brain Tumour (BRATS_663 = BRATS_666, 639 = 642, 549 = 550), ISLES 2022 (cases 0090 and 0169 FLAIR) and LIDC prepared (0029 and 0138). Checked against the split manifests on 19 November:
  - ISLES 0090/0169 and LIDC 0029/0138 each sit entirely in the train split;
  - the MSD pairs are in the unlabelled official test folder, which no manifest uses.

  So there is no train/test leakage. The ISLES and LIDC pairs are duplicated training samples to deduplicate in the next data version.
- **Fixed before test.** Fit thresholds, weights and calibration on development data. Predeclare acceptance criteria, then evaluate the untouched test once, with confidence intervals and failures reported.
- **Candidates and promotion.** A new model is a separate sealed candidate (`scripts/seal_model_candidate.py`). Failed entries such as the kidney tumour model stay in the registry unchanged. Promotion needs independent review and the owner's decision.

## 5. Acceptance gates (all separate)

1. Engineering verification at an exact source snapshot (Python, browser, frontend, worker, restore).
2. Internal research evaluation (held-out, confidence intervals, failure analysis).
3. Independent evaluation (unexposed data, distinct annotators).
4. Rights and licence approval per exact purpose.
5. Release and deployment approval by the owner.

None of these implies the next.

## 6. Disk optimization: measured, 19 November 2026

**Method.** A read-only size survey of D:, the user profile on C:, `C:\ProgramData` and `C:\Windows\Temp` took 60 s. Archives of equal size were then compared by SHA-256.

- Private outputs, including file names, are in `%USERPROFILE%\MedTwin_Disk_Audit_20261119\` and never go into Git.
- The survey does not cover every system folder.

| | C: free | D: free |
| --- | --- | --- |
| Before (12:35) | 71.75 GB | 22.59 GB |
| After | 74.22 GB | 34.88 GB |
| Freed on disk | **+2.47 GB** | **+12.29 GB** |

**Done.** Each action has an audit record with hashes in `deletions.csv` and the Docker logs. Owner-approved actions are marked.

| Action | Effect |
| --- | --- |
| Deleted `D:\project\MedTwin_Datasets\Pancreas_MSD\download\Task07_Pancreas.tar` (approved). The canonical byte-identical copy stays in `D:\MedTwin_Archives\MSD\`, the location `scripts/acquire_approved_public_datasets.py` uses. SHA-256 re-verified at deletion. | 12.29 GB on D: |
| Deleted `C:\Users\johnn\Downloads\archive (16).zip` (approved). A byte-identical copy stays at `D:\medtwin-storage-recovery-20261027\archives\archive (18).zip`. | 2.49 GB on C: |
| Docker: pruned unused build cache (35.4 GB) and images used by no container (13.8 GB) (approved). Running containers, their images and all volumes were untouched; the four running containers stayed healthy. | 49 GB freed inside Docker's disk; see below |
| npm cache cleaned, uv cache pruned, 59-day-old `%TEMP%\DiagOutputDir` removed (regenerable) | about 0.2 GB |

**Not yet returned to C:.** `C:\Users\johnn\AppData\Local\Docker\wsl\disk\docker_data.vhdx` is 56.6 GB and not sparse, so the 49 GB freed inside it stays allocated until the disk is compacted. Run this when Codex's running Docker stack may stop:

```powershell
# 1. Quit Docker Desktop (tray icon > Quit). This stops the running MedTwin containers.
wsl --shutdown
# 2. In an administrator PowerShell:
diskpart
#   select vdisk file="C:\Users\johnn\AppData\Local\Docker\wsl\disk\docker_data.vhdx"
#   attach vdisk readonly
#   compact vdisk
#   detach vdisk
#   exit
# 3. Restart Docker Desktop, then compare (Get-PSDrive C).Free with the value before step 1.
```

Expect the file to shrink towards the remaining content (7.4 GB of images and 1.6 GB of volumes). Record the measured result, not this estimate.

**Remaining candidates, each needing owner review of exact paths:**

| Candidate | Size | Notes |
| --- | --- | --- |
| `D:\medtwin-storage-recovery-20261027` | 23.9 GB (archives 21.2 GB, `dist` 1.1 GB) | Rescue copy from the 27 October C: emergency. Compare each archive with its canonical copy before any removal. |
| Raw archive plus extracted copy of the same dataset (for example `D:\project\RSNA_PNG`, one 28 GB file, beside the 31.7 GB `PNG` folder) | up to tens of GB | Check registry and manifest references and reproducibility first; keep the archive with its licence. |
| Remaining exact duplicates inside datasets | under 0.2 GB | Data-quality findings (section 4), not junk. |
| `C:\Users\johnn\AppData\Local\CrashDumps` | 0.24 GB | Kept as possible evidence for the GPU-crash diagnosis. |

**Protected:**

- datasets (`D:\project\MedTwin_Datasets` 115 GB and the dataset folders under `D:\project`);
- model weights, `artifacts\training`, Hugging Face and torch caches (`C:\Users\johnn\.cache`);
- `D:\project\.venv*`, `node_modules`, `.cache` (holds controls and evidence records), `artifacts` (hash-bound evidence);
- databases, `D:\MedTwin_Private`, the WSL distribution disk (`AppData\Local\wsl`), application data of the Claude, Codex and Google apps.

**Tools for later rounds.** The owner's two companion scripts suit later rounds:

- `MedTwin_Disk_Inventory_ReadOnly.ps1` is read-only.
- `MedTwin_Approved_Duplicate_Quarantine.ps1` defaults to a dry run. It needs per-row `YES` approval with a matching SHA-256.

A same-drive quarantine frees no space until a separately approved purge.

## 6a. Execution status: 19 November, afternoon

On 19 November the owner approved, in chat (evidence: `docs/validation/protocols/evidence/owner-decisions-2026-11-19.md`):

- downloading Kvasir-Capsule;
- CPU-only training, one job at a time;
- training and testing the liver, pancreas, kidney replacement and small-bowel models.

The GPU hold remains.

| Item | State |
| --- | --- |
| Kvasir-Capsule download | Done. 546 MB to `D:\MedTwin_Archives\KvasirCapsule` (SHA-256 `f8fcaee9…`, licence text alongside), plus the official split files |
| Pancreas data | Extracted from the canonical archive. Manifest: 281 patients, 197/42/42, validation passed. `pancreas_290` and `pancreas_291` share one CT with two different masks (both in train). |
| Small-bowel data | 47,229 images, video-disjoint manifest. The publisher's official splits share 7 of 43 videos; resolved by assigning each shared video to one side. |
| Liver (`msd-liver-cpu-v1`), pancreas (`msd-pancreas-cpu-v1`), kidney (`kits19-tumour-replacement-cpu-v1`) | Queued in that order; running on CPU (`artifacts/training/resumable/cpu_queue_2026-11-19.cmd`), about 9 h each, each tested once after validation-only selection |
| Kidney gate | `ml_training/authorization.py` gained a tested CPU-only path. It needs CUDA hidden and hash-matched owner and rights evidence. The GPU hold is unchanged. |
| Small-bowel model (`kvasir-capsule-small-bowel-v1`) | Two-fold video-level cross-validation with a fixed budget, because validation videos lack most classes. Implemented in `ml_training/research_2d.py` (tested in `scripts/tests/test_research_2d.py`) and queued. |
| Lung chest X-ray TB model (`nlm-tb-cxr-cpu-v1`) | First lung model trained inside MedTwin (ResNet-18, patient-grouped NLM split 559/118/123). Queued. |
| Muscle data | Downloaded: Marzola et al. 2021, Mendeley DOI 10.17632/3jykz7wz8d.1, CC BY 4.0, 3,192 MB, SHA-256 `81dbec46…5148a11`, to `D:\MedTwin_Archives\MuscleUltrasound`. Prepared by `ml_training/prepare_muscle_ultrasound.py`: 8,169 image/mask pairs, 1,363 subjects, three muscles, healthy and pathological, subject-disjoint 5,676/1,225/1,268. The publisher's own split puts 76 subject ids in both train and test, so it is not used. |
| Muscle model (`muscle-ultrasound-cpu-v1`) | 2-D UNet segmentation, criteria predeclared (mean Dice ≥ 0.80, CI lower ≥ 0.75, each muscle × condition stratum ≥ 0.70). Development-rows smoke test passed. Queued. |
| Second CPU queue | `artifacts/training/resumable/cpu_queue2_2026-11-19.cmd` waits for the 3-D queue, then runs TB, small bowel and muscle, one at a time |
| Peripheral nerve data | Kaggle "Ultrasound Nerve Segmentation" rejected: its rules limit the data to the purpose and duration of the competition and grant no licence, so signing in would not make it usable. Regional-US brachial plexus rejected (unpublished non-commercial data use agreement, mostly box labels). UBPD needs an application to its authors. Downloaded instead: BiElast-CTS, Zenodo 10.5281/zenodo.20271226, CC BY 4.0, 62.8 MB, MD5 matches the record, to `D:\MedTwin_Archives\NerveUltrasound\BiElast-CTS`. Prepared by `ml_training/prepare_nerve_ultrasound.py`: 147 wrists, 87/30/30; the label-bearing "Fused" images are never extracted. No patient id is published, so both wrists of one person may straddle the split. |
| Nerve model (`nerve-median-ultrasound-cpu-v1`) | 2-D UNet, 150 epochs; criteria predeclared (mean Dice ≥ 0.75, CI lower ≥ 0.65, Control and CTS each ≥ 0.65). Smoke test passed. Queued in `cpu_queue3_2026-11-19.cmd`, which waits for queues 1 and 2. |

| QA defects F01–F06 | F04, F05, F06 fixed and F02 mitigated on 19 November; F01 and F03 were already fixed. Record: `docs/qa/2026-11-19/QA_FIXES_F01_F06.md`. Verified by typecheck, 14/14 runtime tests, build and 5/5 browser specs (Edge channel; the Playwright Chromium build is missing). |
| Backend test status | `tests/test_claim_handoff.py` has 3 failures (`job_queue.py` `vars()` on a slotted object; a missing identity). This is Codex's in-progress job-claim work (files changed 18–19 November) and is unrelated to today's changes. Left for Codex. |

Results will be judged against each protocol's predeclared criteria. A passing model stays a research candidate until sealing, independent review and an owner decision.

## 7. Review protocol

For each milestone, Codex records:

- the exact snapshot and commands;
- non-overlapping test counts;
- measured metrics with references and confidence intervals;
- data and rights hashes;
- disk bytes before and after;
- rollback;
- open blockers.

Claude Code then reproduces the critical checks independently and returns PASS, FAIL, PARTIAL or BLOCKED per requirement, with a reproduction command. Neither agent authorises push, deployment or clinical use. Those stay with the owner.
