# Owner decision packet · 6 December 2026

Prepared by Claude Code for the project owner. Each item below is a decision only you can make. Nothing here is
approved, and nothing listed starts until your decision is recorded in the execution ledger. Answer by item ID: approve,
approve with changes, decline or defer. A decision covers only the item and scope named; it does not carry over to
later items.

## A. V9 development training (15 protocols)

All 15 protocols in `docs/validation/protocols/*-v9.json` are in state `PROPOSED_AWAITING_OWNER_APPROVAL` with
`runs_approved: false` and `promotion_approved: false`. Codex's medical-AI decision packet,
`docs/research/medical-ai-program/MEDTWIN_EXECUTION_DECISION_PACKET_2026-12-06.md` on branch
`codex/medical-ai-execution-2026-12-06` (`ba5fccc2b8`), lists their manifest, protocol and baseline hashes. This section adds the
experiments, budgets, gates and risks for each, so the decision can be made per protocol.

**What an approval would allow:** development training of the listed candidates, model selection on the validation
split only, and a frozen candidate with its checkpoint hash recorded. GPU work runs only through
`ml_training/gpu_guard.py` (77 °C pause, 70 °C resume, 75% VRAM cap), detached and resumable, one trainer at a time,
never beside a heavy test suite.

**What it would not allow:** opening any test set, calibrating on test data, promotion, or any change to what the
application serves. Each of those needs its own decision.

**Before each approved run, Claude Code records** the frozen training-code hash, split hashes, the starting checkpoint
identity, a re-verified dataset manifest and a rights review for the exact use.

### Protocols, cheapest first

Short hashes are the SHA-256 of each protocol file at `64734b6e01`. Baselines are the historical figures each protocol
declares; most were measured on test sets that are now exposed. The estimated total, if all 15 run, is **64 GPU hours**.
These estimates are the protocols' own and no budget has been released.

| Protocol | Model · dataset | Experiment (candidates) | GPU h (est.) | Historical baseline, as declared | Development gate | Strict objective | Licence as declared |
| --- | --- | --- | ---: | --- | --- | --- | --- |
| [hc18-fetal-head-highres-v9](../validation/protocols/hc18-fetal-head-highres-v9.json) <code>e9df2ee0134c</code> | `ultrasound_fetal_head_segmenter` · hc18-fetal-head | `resnet34_unet_pretrained`, `convnext_tiny_unetpp_pretrained` | 2 | mean_foreground_dice 0.976; gap -0.004 | mean_foreground_dice >= 0.980 on n=155 with paired patient-bootstrap CI lower bound > baseline | mean_foreground_dice > 0.98 on frozen candidate + external fetal US cohort calibration/HC error <= 2.0 mm MAE | CC BY 4.0 |
| [pad-ufes-multimodal-v9](../validation/protocols/pad-ufes-multimodal-v9.json) <code>e609e4d362d2</code> | `skin_padufes_image_tabular_classifier` · pad-clinical-image | `convnext_tiny_cross_attn_tabular`, `efficientnet_b3_gated_fusion` | 2 | accuracy 0.6579, balanced_accuracy 0.6076, macro_f1 0.6146; gap -0.372 | accuracy >= 0.78, balanced_accuracy >= 0.75, macro_f1 >= 0.75, melanoma sensitivity >= 0.90, ECE <= 0.04 | accuracy > 0.98 and melanoma sensitivity > 0.98 (requires external biopsy-proven clinical+dermoscopy cohorts beyond n=1,637 smartphone images) | CC BY 4.0 (PAD-UFES-20); pretrained encoder terms require separate review |
| [cnmc-all-convnext-v9](../validation/protocols/cnmc-all-convnext-v9.json) <code>2b9cf3efc33e</code> | `hematology_cnmc_all_classifier` · cnmc-all-vs-normal | `convnext_tiny`, `efficientnet_b2`, `swin_tiny_patch4_window7_224` | 2.5 | accuracy 0.8072, balanced_accuracy 0.7938, macro_f1 0.7899; gap -0.190 | accuracy >= 0.90, balanced_accuracy >= 0.89, macro_f1 >= 0.89, AUROC >= 0.95 | accuracy > 0.98 and macro_f1 > 0.98 on unseen subjects across independent hematology slide cohorts | CC BY 3.0 (TCIA Data Usage Policy; citation required) |
| [kvasir-v2-convnext-v9](../validation/protocols/kvasir-v2-convnext-v9.json) <code>d382ab5107b9</code> | `gi_kvasir_v2_classifier` · kvasir-v2 | `convnext_tiny`, `efficientnet_b2`, `swin_tiny_patch4_window7_224` | 2.5 | accuracy 0.926, balanced_accuracy 0.926, macro_f1 0.926; gap -0.054 | accuracy >= 0.955 and macro_f1 >= 0.955 with ECE <= 0.02 and esophagitis/z-line confusion reduction | accuracy > 0.98 and macro_f1 > 0.98 (documenting irreducible inter-rater z-line vs grade-A esophagitis boundary ceiling if capped) | Kvasir terms of use (research and educational purposes only) |
| [msd-hippocampus-gpu-v9](../validation/protocols/msd-hippocampus-gpu-v9.json) <code>dcb205fc1e29</code> | `mri_hippocampus_segresnet` · msd-hippocampus | `nnunet_3d_fullres_hippocampus`, `uxnet_or_segresnet_ds` | 2.5 | mean_case_macro_dice 0.8753, dice_posterior 0.8671; gap -0.113 | mean_case_macro_dice >= 0.905 and posterior Dice >= 0.895 | anterior & posterior hippocampus Dice > 0.98 (documenting T1w boundary manual-tracing ceiling if capped) | CC BY-SA 4.0 (Medical Segmentation Decathlon Task04 Hippocampus) |
| [arcade-stenosis-highres-v9](../validation/protocols/arcade-stenosis-highres-v9.json) <code>552b8bdc68ed</code> | `angiography_stenosis_detector` · arcade | `fasterrcnn_resnet50_fpn_v2_small_anchors`, `retinanet_resnet50_fpn_v2_focal` | 3 | map_50_95 0.062, ap_50 0.203, f1 0.275; gap -0.918 | confirm AP50 >= 0.45 and mAP@[.5:.95] >= 0.18 with explicit FROC & COCO small-box AP breakdown | mAP / AP50 > 0.98 (documenting static single-frame vs multi-frame cine limitation if capped) | CC0 1.0 |
| [fetal-planes-highres-v9](../validation/protocols/fetal-planes-highres-v9.json) <code>14230e9d64cc</code> | `ultrasound_fetal_plane_classifier` · fetal-planes-db | `convnext_tiny`, `efficientnet_b2` | 3 | accuracy 0.935, balanced_accuracy 0.955, macro_f1 0.931; gap -0.049 | balanced_accuracy >= 0.965 and macro_f1 >= 0.955 across machine/operator strata | accuracy > 0.98, balanced_accuracy > 0.98, and macro_f1 > 0.98 | CC BY 4.0 |
| [gastrovision-convnext-v9](../validation/protocols/gastrovision-convnext-v9.json) <code>69c2b171ceea</code> | `gi_gastrovision_27class_classifier` · gastrovision-27class | `convnext_tiny`, `efficientnet_b2`, `eva02_tiny_patch14_336` | 3 | accuracy 0.7371, balanced_accuracy 0.6221, macro_f1 0.5526; gap -0.427 | macro_f1 >= 0.78, balanced_accuracy >= 0.80, accuracy >= 0.88, ECE <= 0.03 | accuracy > 0.98 and macro_f1 > 0.98 across all 27 classes (long-tail rare-class sample scarcity requires additional external samples if < 0.98) | CC BY 4.0 |
| [echonet-ood-recal-v9](../validation/protocols/echonet-ood-recal-v9.json) <code>1a0e818f746f</code> | `echonet_ef_r2plus1d` · echonet-ef-regression | `val_ood_recalibrated_r2plus1d`, `multi_clip_r2plus1d_32frame`, `echoprime_or_timesformer_ef` | 3.5 | mae 6.451, rmse 7.8426, r2 -0.0697; gap METRIC_NOT_COMPARABLE (LVEF error in percentage points; target MAE <= 4.5%) | clip acceptance >= 0.95, LVEF MAE <= 4.5%, R2 >= 0.78, <40% LVEF AUROC >= 0.95 | METRIC_NOT_COMPARABLE to > 0.98 (regression MAE target <= 4.0% EF; secondary EF < 40% classification AUROC > 0.98) | Stanford AIMI Research Use Agreement: personal, non-commercial research only; no redistribution; each user registers individually |
| [acdc-cardiac-gpu-v9](../validation/protocols/acdc-cardiac-gpu-v9.json) <code>8723e7a3223a</code> | `acdc_cardiac_mri_3d_unet` · acdc-cardiac-segmentation | `nnunet_2d_3d_ensemble`, `swin_unetr_cardiac`, `segresnet_anisotropic_1_25mm` | 4.5 | mean_case_macro_dice 0.75, dice_right_ventricular_cavity 0.7073; gap -0.273 | mean_case_macro_dice >= 0.89 and RV cavity Dice >= 0.87 with HD95 <= 8.0 mm | all cardiac structure Dice > 0.98 (subject to multi-observer short-axis basal slice variability ceiling ~0.92-0.94) | CREATIS ACDC public research release; mandatory citation; explicit licence terms not published |
| [isles22-stroke-gpu-v9](../validation/protocols/isles22-stroke-gpu-v9.json) <code>3e02ca3a22bc</code> | `brain_mri_stroke_lesion_segresnet` · isles22-dwi-adc | `segresnet_ds_dwi_adc_flair_v2`, `nnunet_3d_fullres_dwi_adc`, `swin_unetr_stroke` | 5.5 | mean_case_macro_dice 0.7521, dice_ischaemic_stroke_lesion 0.7521; gap -0.228 | ischaemic_stroke_lesion Dice >= 0.81 and lesion-wise F1 >= 0.82 on multi-centre splits | ischaemic_stroke_lesion Dice > 0.98 and lesion-wise recall > 0.98 (documenting small-embolus inter-rater ceiling if capped) | CC BY 4.0 (ISLES 2022, multi-centre stroke MRI) |
| [mura-study-convnext-v9](../validation/protocols/mura-study-convnext-v9.json) <code>73a26e635e18</code> | `mura_study_baseline` · mura-study-abnormality | `convnext_small_mil_study_pool`, `densenet169_study_pool`, `swin_small_384` | 6 | accuracy 0.8217, balanced_accuracy 0.8197, macro_f1 0.8205; gap -0.160 | study-level accuracy >= 0.88, macro_f1 >= 0.88, AUROC >= 0.93 across all 7 body parts | accuracy > 0.98 and macro_f1 > 0.98 (documenting MURA inter-radiologist kappa agreement ceiling if capped) | Stanford AIMI Research Use Agreement: personal, non-commercial research only; no redistribution; each user registers individually |
| [msd-glioma-gpu-v9](../validation/protocols/msd-glioma-gpu-v9.json) <code>1e1ad4cf1026</code> | `brain_mri_glioma_segresnet` · msd-brain-tumour | `segresnet_region_hierarchy_brats`, `swin_unetr_4ch_128`, `nnunet_3d_fullres` | 8 | mean_case_macro_dice 0.7516, dice_necrotic_or_non_enhancing_tumour_core 0.6436; gap -0.336 | mean_case_macro_dice >= 0.85 and necrotic/non-enhancing core Dice >= 0.78 | all BraTS tumour compartment Dice > 0.98 (documenting inter-rater tumour-margin ceiling if capped) | CC BY-SA 4.0 (Medical Segmentation Decathlon Task01, BraTS 2016/2017) |
| [msd-liver-cascaded-gpu-v9](../validation/protocols/msd-liver-cascaded-gpu-v9.json) <code>073a44df2c6c</code> | `ct_liver_tumour_segresnet_gpu_v9` · msd-task03-liver | `see protocol` | 8 | liver_dice 0.9335, tumour_dice_all20 0.35, tumour_dice_positive19 0.3684; gap -0.630 | liver mean Dice >= 0.95, tumour mean Dice over positive test cases >= 0.70, zero-predicted tumour cases <= 10%, with explicit <2 mL vs >=2 mL tumour size strata | tumour Dice > 0.98 and liver Dice > 0.98 (documenting irreducible inter-rater/sub-2 mL boundary ceiling if capped below 0.98) | CC-BY-SA 4.0 (MSD Task03 dataset.json) |
| [msd-pancreas-cascaded-gpu-v9](../validation/protocols/msd-pancreas-cascaded-gpu-v9.json) <code>6086980731c1</code> | `ct_pancreas_tumour_segresnet_cpu_r1` · msd-pancreas | `cascaded_pancreas_roi_segresnet_32`, `nnunet_3d_cascade_fullres` | 8 | pancreas_dice 0.617, tumour_dice 0.3373, macro_dice 0.4772; gap -0.643 | pancreas Dice >= 0.82, tumour Dice >= 0.58, <= 2/42 zero tumour Dice | pancreas & tumour Dice > 0.98 (documenting iso-attenuating <2 mL pancreatic lesion imaging ceiling if capped) | CC BY-SA 4.0 (Medical Segmentation Decathlon Task07 Pancreas) |

### Risks that apply to every protocol

1. **No first-look test is left.** Fourteen protocols label their historic test set as exposed, and the liver protocol
   reports earlier test results. A development gain cannot be confirmed as a held-out result without a new independent
   cohort and a separate approval. Where a development gate names a test set, the validation split stands in for it.
2. **The strict target may not be reachable.** Several protocols name inter-rater ceilings below 0.98 (for example ACDC
   basal slices at about 0.92 to 0.94). A run that ends below the target is a valid result and is recorded as such in
   the V9 ledger.
3. **Calibration needs its own split.** The Kvasir, GastroVision and PAD-UFES gates include an ECE limit. Each of these
   needs a calibration split named before the run, separate from both the selection and the evaluation data.
4. **Rights for the exact use.** EchoNet and MURA are under the Stanford AIMI agreement (personal, non-commercial
   research; no redistribution; individual registration), so confirm that this project's use and storage meet it.
   ACDC has no published licence terms. PAD-UFES needs a separate review of the pretrained encoder's terms. For the
   CC BY-SA datasets (MSD), a rights review should settle whether share-alike applies to trained weights before any
   weights are shared.
5. **Laptop limits.** Runs pause under the thermal guard, need mains power and at least 6 GiB of free memory, and can
   be interrupted by sleep or Windows updates. They resume from their last checkpoint, so the estimates are
   uninterrupted GPU time, not wall-clock time.

**Recommendation:** approve in small batches rather than all 15 at once. A first batch of the three protocols
nearest the target at the lowest cost would use about 7.5 GPU hours: `hc18-fetal-head-highres-v9` (2 h, gap −0.004),
`kvasir-v2-convnext-v9` (2.5 h, −0.054) and `fetal-planes-highres-v9` (3 h, −0.049). Kvasir also needs a calibration
split named (risk 3).

## B. Other decisions

| ID | Decision | What it changes | Cost and risk | Recommendation |
| --- | --- | --- | --- | --- |
| B1 | Persistent hosted storage for LIVE-01: a shared hosted PostgreSQL database, durable private object storage and encryption keys | Live guest sessions stop disappearing between instances (root cause in the ledger, 5 December); downloads and history survive restarts | A provider choice; a paid plan needs your financial approval. You enter the credentials in the hosting settings yourself | Choose the provider and plan; Claude Code then configures and verifies it with a synthetic guest only |
| B2 | Guest data retention | Guest accounts, cases and files are currently kept after sign-out and after session expiry | Kept data grows, and privacy exposure grows with it | Set a fixed retention period after expiry, then Claude Code implements and tests the deletion |
| B3 | Release the LIVE-01 download fix and the PostgreSQL runner fixes to public `main` and the live site | `972a76325e`, `47684b8e50`, `8d64424c71`, `64734b6e01`, `36cd23f500`, `e670496b21` and the medical-AI integration, once the integration regressions pass | Rollback revision `6724f1d16f0d2e8c64e219efb9897ff78606198a`; release goes only through the sanitized snapshot workflow and all public CI jobs | Decide after the integration regression receipts are in the ledger |
| B4 | Reinstall the Codex CLI on PATH: `npm install -g @openai/codex@0.174.0` from `registry.npmjs.org` | **Overtaken, 7 December.** Codex reinstalled the package itself at 17:31 on 6 December (its log: "changed 2 packages in 46s"), after this packet was drafted. `codex --version` from PATH now gives codex-cli 0.174.0 | Codex's uncommitted notes say you approved the pinned reinstall in Codex's session; the shared ledger does not hold that record yet | Nothing to decide if that is right; it closes when Codex commits its record |
| B5 | The `codex@openai-codex` entry in `.claude/settings.local.json` | Its plugin source folder `D:\project\codex-plugin-cc-main` does not exist, so the entry does nothing | Restoring the plugin would add its hooks, which need your approval | Leave it as it is until the plugin is needed |
| B6 | Where architecture decision records go, if the reviewed ECC `architecture-decision-records` skill is activated | Decisions such as migration approvals would get numbered ADR files | Overlaps with `docs/architecture/` and the ledger | Choose `docs/adr/` or a folder under `docs/architecture/`, or decline the skill |
| B7 | Dependabot major upgrades (DEP-01): #5 TypeScript 7, #6 `@types/node` 26, and the Playwright 1.65.1 candidate | Toolchain versions only; the production Node.js runtime is not changed | #5's browser-job failure has a fix (`c4a23ca0bc`) not yet run under TypeScript 7. #6 passes with the ES2022 `lib` fix (`7b0e119a47`). Playwright needs rights records | Defer #5 until a TypeScript 7 candidate passes the browser job; decide #6 and Playwright separately |
| B8 | The separately gated medical-AI packages: BreastMNIST and RetinaMNIST, the OrganMNIST sets, the BiomedBERT Phase 2 timing pilot, independent report evaluation, learned fusion, registration and forecasting | Each moves from development preparation to its next gated step | Listed with hashes and exact next steps in the "Separate decisions" table of Codex's packet | Decide each one there; none is included in section A |
| B9 | Bring the local Python environment to the locked Starlette: `pip install starlette==1.10.0` from PyPI into `.venv` | Local tests now run on Starlette 1.9.0, while `backend/uv.lock` pins 1.10.0 and `backend/requirements.txt` pins only FastAPI 0.159.1. Found by Codex's fourth review on 6 December | A small download. Local results could differ from what the hosted build installs until it is fixed | Approve; then rerun the storage tests and decide whether `requirements.txt` should pin Starlette too |
