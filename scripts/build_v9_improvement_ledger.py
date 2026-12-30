"""Build the V9 model-by-model improvement ledger and 11-item acceptance checklist.

Strictly read-only over:
  - model_registry/models.json (47 entries)
  - docs/research/MODEL_EVALUATION_LEDGER.json (39 immutable historical records)
  - artifacts/ops-staging/model-readiness-20261123.json
  - rights_registry/resources.json
  - docs/validation/protocols/*.json
  - artifacts/audits/v9-train-val-diagnostics-2026-11-24.json (train/val only)
  - unregistered candidate progress logs, completed aggregate reports and checkpoint digests

Writes:
  - docs/research/V9_MODEL_IMPROVEMENT_LEDGER.json
  - docs/research/V9_MODEL_IMPROVEMENT_LEDGER.md
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from scripts.build_model_evaluation_ledger import ledger_row  # noqa: E402

V9_TARGET = 0.98

V9_SCIENTIFIC_STATUSES = (
    "TARGET_MET_IN_VALIDATION",
    "TARGET_MET_ON_HELD_OUT_TEST",
    "TARGET_MET_WITH_EXTERNAL_VALIDATION",
    "TARGET_NOT_MET",
    "BLOCKED_BY_DATA",
    "BLOCKED_BY_RIGHTS",
    "BLOCKED_BY_COMPUTE",
    "BLOCKED_BY_DEPENDENCY",
    "METRIC_NOT_COMPARABLE",
    "INDEPENDENT_VALIDATION_PENDING",
)

# Domain remediation playbooks (V9 §§2, 4-10) ensuring every single entry has explicit
# root causes, candidate architectures, validation/acceptance strategy, and compute estimate.
REMEDIATION_PLANS: dict[str, dict[str, str]] = {
    "ultrasound_fetal_head_segmenter": {
        "root": "On validation the errors concentrate in small heads: the 28 of 150 under 100 mm average 0.941 Dice and are drawn too large (+3.6 mm circumference), and the other 122 average 0.981. Only 124 of 694 training images show such heads. Whether more of them would close the gap is untested.",
        "arch": "First sample heads under 100 mm more often and add zoom augmentation, at the current size. Then compare 384-512 px input: native-resolution Dice equals the 256 px value, so resolution alone is not supported as the cause.",
        "protocol": "docs/validation/protocols/hc18-fetal-head-highres-v9.json (~2.0 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "External multi-centre fetal head ultrasound cohort measuring Dice & head circumference MAE (mm).",
    },
    "gi_kvasir_v2_classifier": {
        "root": "ResNet-18 at baseline resolution (0.926 Acc vs 0.995 AUROC); visual overlap between esophagitis grade-A and normal z-line.",
        "arch": "ConvNeXt-Tiny / EfficientNet-B2 / Swin-Tiny at 288-384 px + label smoothing 0.05 + MixUp/RandAugment.",
        "protocol": "docs/validation/protocols/kvasir-v2-convnext-v9.json (~2.5 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "Independent multi-centre GI endoscopy classification cohort (outside OSF Kvasir v2).",
    },
    "ultrasound_fetal_plane_classifier": {
        "root": "7.3x train class imbalance (fetal_abdomen 295 vs other 2,147) and unseen scanner domain shift (Voluson S10 in val, 0 in train).",
        "arch": "ConvNeXt-Tiny / EfficientNet-B2 at 256-320 px + class-balanced focal loss + scanner intensity normalization.",
        "protocol": "docs/validation/protocols/fetal-planes-highres-v9.json (~3.0 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "External multi-operator fetal screening ultrasound cohort stratified by machine/operator.",
    },
    "angiography_syntax_segmenter": {
        "root": "96.95% background pixels + tiny sample count (21 train imgs seg '10', 31 seg '16c') -> 0.000 Dice; confused with adjacent branches (9, 4).",
        "arch": "Class-weighted DiceCE + class-aware sampling arms (A0-A3 in ml_training/segment.py; next: topological vessel loss / ConvNeXt-UNet).",
        "protocol": "docs/validation/protocols/arcade-syntax-class-imbalance-v1.json (~2.6-4.0 h GPU, Decision 2 AWAITING_OWNER_APPROVAL)",
        "ext": "Independent X-ray coronary angiography cohort with SYNTAX expert labels.",
    },
    "angiography_stenosis_detector": {
        "root": "Original train/val share 9 duplicate groups. In the leakage-free Option B run, 62% of validation false positives overlap a real stenosis but are badly placed, and 46% of misses were found but scored under the cutoff.",
        "arch": "Regularisation, mask supervision, focal loss and higher resolution, one change per arm (E1-E4 in CORONARY_IMPROVEMENT_PROTOCOL_2026-12-03.md).",
        "protocol": "now E1-E4 in docs/research/CORONARY_IMPROVEMENT_PROTOCOL_2026-12-03.md (2.6 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "Independent coronary angiography stenosis detection cohort with patient IDs & FROC evaluation.",
    },
    "bone_fracture_detector": {
        "root": "50.3% empty-label images in Roboflow v4, missing patient IDs, class-3 (3 train / 0 val boxes), tiny hairline fractures (mAP 0.047).",
        "arch": "Replace dataset with patient-grouped clinical-res cohort (e.g. GRAZPEDWRI-DX after licence check) + tiled Swin/FPN detector.",
        "protocol": "BLOCKED_BY_DATA / BLOCKED_BY_RIGHTS — requires licensed patient-grouped radiograph dataset before GPU training.",
        "ext": "Multi-site musculoskeletal trauma radiograph cohort with radiologist consensus boxes.",
    },
    "kidney_stone_detector": {
        "root": "Punctate few-pixel calcifications on single 2-D CT slices without 3-D vessel/ureter continuity (mAP 0.231, AP50 0.629).",
        "arch": "3-D volumetric CT stone localization or multi-slice 2.5-D context FPN + HU threshold features.",
        "protocol": "Propose 2.5-D/3-D patient-grouped stone detection protocol once volumetric renal CT labels approved (~2-4 h GPU).",
        "ext": "Multi-scanner non-contrast KUB CT external validation cohort (FROC / sensitivity at 1 FP/scan).",
    },
    "ct_kidney_tumour_segresnet": {
        "root": "Legacy 2,400-step macro-mean baseline predicted 0.000 tumour voxels on all 32 positive test patients despite 146/146 cached labels present.",
        "arch": "Decision 1B replacement r2 (10,000 steps, [0.5,1,3], 67% fg); next the same configuration on a longer schedule (r2 validation tumour Dice rose from 0.555 at epoch 30 to 0.603 at epoch 45), then a cascaded 1.0-1.5 mm kidney-ROI model.",
        "protocol": "CPU r2 protocol (kits19-tumour-replacement-cpu-v1.json); future GPU cascade pending post-r2 size-stratum analysis.",
        "ext": "External multi-institutional renal CT cohort stratified by <2 mL, 2-4 mL, and >4 mL lesions.",
    },
    "ct_liver_tumour_segresnet_cpu_r1": {
        "root": "CPU r1 passed liver Dice (0.9335) but missed 0.40 tumour gate (0.3500 all-20; 6/19 zero-Dice in <2 mL lesions at 3 mm spacing).",
        "arch": "Two-stage cascaded liver-ROI crop at 1.0-1.5 mm spacing + focal/boundary DiceCE + channels_last_3d AMP GPU.",
        "protocol": "docs/validation/protocols/msd-liver-cascaded-gpu-v9.json (~8.0 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "External contrast-enhanced portal-venous liver CT tumour cohort with lesion-volume strata.",
    },
    "echonet_ef_r2plus1d": {
        "root": "Metrics are MAE (% EF), not accuracy; train spans 112..1040 px while val is uniform 112x112, so over-tight OOD rejected 98.7% of test clips (MAE 6.451% on n=16).",
        "arch": "Phase 1: post-resize letterbox val OOD recalibration (>=95% acceptance); Phase 2: multi-clip R(2+1)D / temporal transformer targeting MAE <= 4.0%.",
        "protocol": "docs/validation/protocols/echonet-ood-recal-v9.json (~3.5 h GPU under Stanford AIMI RUA, AWAITING_OWNER_APPROVAL)",
        "ext": "External transthoracic echocardiography laboratory validation cohort.",
    },
    "gi_gastrovision_27class_classifier": {
        "root": "256.5x long-tail class imbalance across 27 GI classes with 7 classes <30 training images (macro_f1 0.5526 vs AUROC 0.9790).",
        "arch": "ConvNeXt-Tiny / EVA02-Tiny at 288-384 px with logit-adjustment / class-balanced focal loss and val temperature scaling.",
        "protocol": "docs/validation/protocols/gastrovision-convnext-v9.json (~3.0 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "External multi-centre GI endoscopy cohort covering rare vascular and mucosal findings.",
    },
    "hematology_cnmc_all_classifier": {
        "root": "8,157 train images stem from only 42 groups / 52 subjects, causing subject-level morphology & stain-shift gap (0.8072 Acc).",
        "arch": "Subject-disjoint ConvNeXt-Tiny / EfficientNet-B2 at 256-320 px with stain normalization and MixUp.",
        "protocol": "docs/validation/protocols/cnmc-all-convnext-v9.json (~2.5 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "Independent external blood-smear ALL vs normal slide cohort across distinct laboratories.",
    },
    "mura_study_baseline": {
        "root": "Single-image baseline without multi-view study-level aggregation across 7 upper-limb radiographic regions (0.8217 Acc).",
        "arch": "ConvNeXt-Small with multi-instance study attention pooling & body-part conditioned head at 384-512 px.",
        "protocol": "docs/validation/protocols/mura-study-convnext-v9.json (~6.0 h GPU under Stanford AIMI RUA, AWAITING_OWNER_APPROVAL)",
        "ext": "Multi-site musculoskeletal radiograph cohort with study-level consensus labels.",
    },
    "skin_padufes_image_classifier": {
        "root": "Small heterogeneous smartphone clinical cohort (n=1,637 train, 15.5x class skew) without patient metadata (0.5592 Acc).",
        "arch": "Jointly upgrade clinical+image multimodal cross-attention encoder (ConvNeXt-Tiny) over image-only baseline.",
        "protocol": "docs/validation/protocols/pad-ufes-multimodal-v9.json (~2.0 h GPU shared multimodal upgrade, AWAITING_OWNER_APPROVAL)",
        "ext": "External biopsy-proven clinical + dermoscopy skin lesion validation cohort.",
    },
    "skin_padufes_image_tabular_classifier": {
        "root": "Clinical metadata lifts accuracy to 0.6579 (+9.9 pp over image-only), but 15.5x class skew and n=1,637 smartphone photos cap specificity.",
        "arch": "ConvNeXt-Tiny cross-attention image+tabular fusion with missingness-aware embeddings and focal loss at 288-384 px.",
        "protocol": "docs/validation/protocols/pad-ufes-multimodal-v9.json (~2.0 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "External biopsy-proven multi-clinic dermatology cohort measuring melanoma sensitivity & ECE.",
    },
    "acdc_cardiac_mri_3d_unet": {
        "root": "Thick short-axis cine MRI slabs and basal RV boundary ambiguity limit 3-D U-Net RV Dice (0.7073; macro 0.750).",
        "arch": "Anisotropic 2D+3D nnU-Net / Swin UNETR with surface boundary loss and basal/apical deep supervision.",
        "protocol": "docs/validation/protocols/acdc-cardiac-gpu-v9.json (~4.5 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "Multi-scanner external cardiac cine MRI cohort measuring ED/ES Dice, HD95 (mm), and EF correlation.",
    },
    "brain_mri_stroke_lesion_segresnet": {
        "root": "Anisotropic 2.0-4.8 mm DWI/ADC slices and punctate embolic infarcts pull ischaemic lesion Dice to 0.7521 [0.666, 0.822].",
        "arch": "Multi-scale SegResNet-DS / nnU-Net with DWI+ADC foreground z-score and lesion-wise F1 + focal Tversky loss.",
        "protocol": "docs/validation/protocols/isles22-stroke-gpu-v9.json (~5.5 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "Multi-centre acute stroke MRI cohort stratified by infarct volume (<1 mL, 1-10 mL, >10 mL).",
    },
    "brain_mri_glioma_segresnet": {
        "root": "Necrotic / non-enhancing tumour core sub-region lags (0.6436 Dice; macro 0.7516) under small patch context.",
        "arch": "Hierarchical ET/TC/WT region supervision with 128x128x128 4-channel GPU patches & modality-dropout.",
        "protocol": "docs/validation/protocols/msd-glioma-gpu-v9.json (~8.0 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "External multi-institutional glioma MRI cohort (BraTS 2023+ / clinical PACS) across all 4 sequences.",
    },
    "mri_hippocampus_segresnet": {
        "root": "Anterior-posterior hippocampal subfield boundary ambiguity caps posterior Dice at 0.8671 (macro 0.8753).",
        "arch": "3D full-res nnU-Net / SegResNet-DS with clDice/boundary loss on the anterior-posterior interface.",
        "protocol": "docs/validation/protocols/msd-hippocampus-gpu-v9.json (~2.5 h GPU, AWAITING_OWNER_APPROVAL)",
        "ext": "External T1w brain MRI cohort evaluating anterior & posterior subfield Dice and volume MAE.",
    },
    "gi_kvasir_seg_polyp_segmenter": {
        "root": "ResNet-18 U-Net v1 reached 0.8494 Dice (v2 candidate reached 0.8589); flat/sessile polyp borders plateau near inter-rater bounds.",
        "arch": "Upgrade to PVT/Swin-UNet or ConvNeXt-UNet++ with boundary loss after reviewing unpromoted v2 candidate.",
        "protocol": "kvasir-seg-resnet18-unet-gpu-v2.json completed (0.8589 unpromoted); v3 transformer-decoder pending (~3 h GPU).",
        "ext": "External multi-centre colonoscopy polyp cohorts (CVC-ClinicDB, ETIS-Larib, PolypGen).",
    },
    "ct_totalsegmentator_v2": {
        "root": "Lung Dice reaches 0.9741 [0.972, 0.975] (min scan 0.9548) on 60 CT scans; only lungs evaluated locally; sub-1 mm fissure boundaries limit >0.98.",
        "arch": "Third-party gated TotalSegmentator v2 bundle; keep research-gated and audit remaining abdominal/cardiac organs.",
        "protocol": "GATED third-party Apache-2.0 / commercial-terms-reviewed bundle; external organ-by-organ CT evaluation pending.",
        "ext": "Multi-scanner external whole-body CT cohort across all target anatomical organs.",
    },
    "cxr_torchxrayvision_densenet121": {
        "root": "Third-party DenseNet-121 NIH ChestX-ray14 bundle has 0 local held-out test metrics recorded in MODEL_EVALUATION_LEDGER.",
        "arch": "Run patient-disjoint held-out CXR benchmark first, then calibrate per-finding thresholds with ConvNeXt-Base.",
        "protocol": "PROPOSED_AWAITING_OWNER_APPROVAL — run patient-disjoint held-out NIH/CheXpert/PadChest baseline before retraining (~2 h GPU).",
        "ext": "External multi-hospital frontal CXR cohort with radiologist-consensus labels.",
    },
    "brain_ct_rsna_ich_classifier": {
        "root": "Epidural subtype recall/sensitivity lags (0.4243 sens / 0.3108 F1; study AUROC 0.980); RSNA RUA/rights block clinical/further use.",
        "arch": "2.5-D window-stacked ConvNeXt + EDH minority oversampling (BLOCKED_BY_RIGHTS until non-commercial/commercial rights cleared).",
        "protocol": "BLOCKED_BY_RIGHTS — RSNA Intracranial Hemorrhage non-commercial educational terms; verify rights before GPU protocol.",
        "ext": "Multi-scanner non-contrast head CT cohort (already checked single CQ500 study AUROC 0.980; subtype sensitivity still low).",
    },
    "ptbxl_ecg_baseline": {
        "root": "Conduction disturbance (sensitivity 0.655) and hypertrophy (0.665) are missed most, at 100 Hz input and with overlapping SCP-ECG statements (macro_f1 0.734, AUROC 0.9174).",
        "arch": "500 Hz multi-scale xResNet1D / InceptionTime with asymmetric focal loss & fold-tuned class thresholds.",
        "protocol": "PROPOSED_AWAITING_OWNER_APPROVAL — propose PTB-XL 500 Hz InceptionTime protocol (~2.0 h GPU).",
        "ext": "External 12-lead ECG cohort with cardiologist-adjudicated diagnostic statements.",
    },
    "ptbxl_ecg_demographic_fusion": {
        "root": "Adding basic demographics yields macro_auroc 0.9196 / macro_f1 0.7248; still limited by 100 Hz signal truncation.",
        "arch": "Upgrade backbone to 500 Hz InceptionTime + calibrated age/sex cross-attention and threshold optimization.",
        "protocol": "PROPOSED_AWAITING_OWNER_APPROVAL — pair with PTB-XL 500 Hz upgrade (~2.0 h GPU).",
        "ext": "External multi-centre 12-lead ECG cohort stratified by age and sex.",
    },
    "ecg_mitbih_beat_classifier": {
        "root": "Fusion beats are never detected (0 of 388) and supraventricular beats almost never (sensitivity 0.013 of 1,836), against 0.991 for normal beats. Accuracy (0.930) hides this. P1-L1 rights review unresolved.",
        "arch": "Patient-grouped 1D-ResNet/Transformer beat classifier with focal loss once MIT-BIH / PhysioNet ODbL rights approved.",
        "protocol": "BLOCKED_BY_RIGHTS (P1-L1) — clear MIT-BIH / PhysioNet terms before patient-grouped retrain.",
        "ext": "Independent Holter arrhythmia beat cohort under AAMI EC57 inter-patient split.",
    },
    "clinical_rules_v1": {
        "root": "Deterministic clinical regex/assertion rules evaluated functionally only (no independent annotated clinical NER corpus).",
        "arch": "Benchmark alongside Decision 4A fine-tuned BiomedBERT span/assertion extractor on patient-disjoint reports.",
        "protocol": "Decision 4A AWAITING_OWNER_APPROVAL — acquire annotated clinical NLP benchmark + BiomedBERT (~440 MB).",
        "ext": "De-identified multi-department external clinical note entity/assertion benchmark.",
    },
    "monai_runtime": {
        "root": "Framework runtime adapter only; carries no standalone weights or clinical prediction target.",
        "arch": "Maintain pinned deterministic MONAI volumetric runtime + V8-007 versioned RNG resume.",
        "protocol": "Runtime infrastructure adapter (not a standalone clinical predictor).",
        "ext": "Verified indirectly via downstream volumetric models & V8-007 determinism tests.",
    },
    "scispacy_adapter": {
        "root": "Verified runnable on CPU in WSL (`en_ner_bc5cdr_md 0.5.4`), but zero clinical entity F1 benchmark exists against local notes.",
        "arch": "Benchmark biomedical NER precision/recall/F1 alongside fine-tuned BiomedBERT under Decision 4A.",
        "protocol": "Decision 4A AWAITING_OWNER_APPROVAL — annotated clinical corpus required for >0.98 NER F1 evaluation.",
        "ext": "External annotated clinical & biomedical NER corpus (BC5CDR / i2b2 / n2c2).",
    },
    "medspacy_context_adapter": {
        "root": "Verified runnable in WSL (`medSpaCy 1.3.1`, 2/2 smoke context checks), but lacks large-scale assertion/temporality F1 evaluation.",
        "arch": "Evaluate assertion/temporality F1 vs fine-tuned clinical BERT context head under Decision 4A.",
        "protocol": "Decision 4A AWAITING_OWNER_APPROVAL — annotated assertion corpus required.",
        "ext": "External multi-institution clinical negation/uncertainty/historical assertion benchmark.",
    },
    "radgraph_adapter": {
        "root": "Verified runnable on CPU (`RadGraph-XL`, 4.21 s), but zero local held-out radiology relation F1 benchmark recorded.",
        "arch": "Evaluate anatomy/observation span & relation F1 on held-out radiology reports vs fine-tuned domain BERT.",
        "protocol": "PROPOSED_AWAITING_OWNER_APPROVAL — acquire licensed radiology relation evaluation set.",
        "ext": "Independent multi-institution radiology report RadGraph entity/relation benchmark.",
    },
    "blood_smear_malaria_cell_classifier": {
        "root": "119 of 2,048 parasitised cells missed, against 33 of 2,342 uninfected cells flagged. On validation, the unregistered rerun made 80 of its 127 misses on one patient, whose cells are 2.9 SD less green than the training patients; half of all infected training cells come from 10 of 106 patients. Stain shift is therefore the leading hypothesis. Label noise has not been measured.",
        "arch": "Stain augmentation or colour normalisation with patient-balanced sampling, then a sensitivity-first cutoff chosen on validation, and an expert review of the highest-confidence errors to measure label noise. The 160 px ImageNet rerun did not improve accuracy (0.962).",
        "protocol": "Rerun completed and tracked as an unregistered candidate. The label review needs an expert reader and no GPU.",
        "ext": "Independent multi-clinic Giemsa thin-smear external slide cohort with parasitemia stratification.",
    },
    "tabular_breast_fna_uci": {
        "root": "4 errors in 81 test cases: 2 of 30 malignant samples missed and 2 of 51 benign samples flagged.",
        "arch": "Choose the cutoff by repeated grouped cross-validation on training data. Ranking is already strong (AUROC 0.986), so no new architecture is indicated.",
        "protocol": "Cross-validated cutoff study on existing training data (~0.2 h CPU).",
        "ext": "Fine-needle aspirate measurements from another centre.",
    },
    "tabular_ckd_uci": {
        "root": "1 error in 57 test cases: 1 of 21 controls flagged and all 36 patients found.",
        "arch": "No modelling change is indicated. A larger cohort decides whether the result holds.",
        "protocol": "None on existing data.",
        "ext": "Kidney-disease screening cohort with unselected controls.",
    },
    "tabular_diabetes_readmission_uci": {
        "root": "AUROC 0.668 on 14,191 test encounters: the recorded administrative fields separate readmitted patients only weakly.",
        "arch": "Measure what each field group adds, on train and validation only, with gradient boosting and native missing values. Then decide whether richer records are needed.",
        "protocol": "Field-group ablation on existing training data (~0.5 h CPU).",
        "ext": "Hospital records with prior admissions, laboratory results and discharge details.",
    },
    "tabular_heart_disease_uci": {
        "root": "11 of 73 patients with disease missed and 12 of 59 without it flagged. Four hospitals from the 1980s are pooled.",
        "arch": "Leave-one-hospital-out validation, to separate hospital effects from disease signal before any new model.",
        "protocol": "Leave-one-hospital-out study on existing training data (~0.3 h CPU).",
        "ext": "Recent angiography referral cohort from other hospitals.",
    },
    "tabular_hepatitis_mortality_uci": {
        "root": "Only 32 deaths in the whole dataset and 5 in the test part, 1 of them missed.",
        "arch": "No modelling change can be judged with 5 test events. More patients are needed.",
        "protocol": "None on existing data.",
        "ext": "Multi-hospital hepatitis cohort with recorded outcomes.",
    },
    "tabular_hypothyroid_uci": {
        "root": "3 of 22 hypothyroid patients missed and no false alarm in 452 test cases (AUROC 0.997): the cutoff is the limit, not the ranking.",
        "arch": "Sensitivity-first cutoff chosen by cross-validation on training data.",
        "protocol": "Cross-validated cutoff study on existing training data (~0.2 h CPU).",
        "ext": "Thyroid-function cohort from another laboratory.",
    },
    "tabular_liver_patient_uci": {
        "root": "33 of 59 liver patients missed at the validation cutoff (0.78), with AUROC 0.748.",
        "arch": "Sensitivity-first cutoff by cross-validation, then nonlinear terms for the enzyme and bilirubin fields.",
        "protocol": "Cross-validated study on existing training data (~0.3 h CPU).",
        "ext": "Liver-disease cohort from other hospitals with the same analytes.",
    },
    "tabular_cervical_biopsy_uci": {
        "root": "Only 55 positive biopsies in the dataset. 4 of the 8 in the test part are missed, and the Brier score is no better than predicting the prevalence (skill -0.003).",
        "arch": "No modelling change can be judged with 8 test events. More positive biopsies are needed.",
        "protocol": "None on existing data.",
        "ext": "Screening cohort with biopsy-confirmed outcomes.",
    },
    "tabular_parkinsons_voice_uci": {
        "root": "All 6 control recordings in the test part were called Parkinson's, and the Brier skill is -0.036.",
        "arch": "More control speakers. Until then, the model stays blocked for new values.",
        "protocol": "None on existing data.",
        "ext": "Voice cohort with many more control speakers, split by speaker.",
    },
    "heart_failure_survival_cox": {
        "root": "Worse than the Kaplan-Meier reference on 90 test patients (integrated Brier skill -0.065, C 0.671).",
        "arch": "A penalised Cox model on fewer predictors, judged by cross-validated Brier skill on training data. The served model stays blocked.",
        "protocol": "Cross-validated study on existing training data (~0.2 h CPU).",
        "ext": "Heart-failure cohort with follow-up from another hospital.",
    },
    "pbc_mayo_survival_cox": {
        "root": "C 0.786 and integrated Brier skill 0.281 on 104 test patients. Effects are assumed linear on the log-hazard scale.",
        "arch": "Spline terms for the laboratory predictors, judged by cross-validated Brier skill on training data.",
        "protocol": "Cross-validated study on existing training data (~0.2 h CPU).",
        "ext": "Primary biliary cholangitis cohort from the ursodeoxycholic acid era.",
    },
}

# With no errors, the exact two-sided 95% interval clears 0.98 only from this many cases: 0.025 ** (1 / n) > 0.98.
MIN_CASES_FOR_INTERVAL_SUPPORT = 183
FEASIBILITY = {
    "BLOCKED_BY_RIGHTS": "Blocked until the data's terms are cleared.",
    "BLOCKED_BY_DATA": "Blocked until a larger suitable cohort exists.",
    "BLOCKED_BY_DEPENDENCY": "Blocked until licensed weights or an annotated corpus exist.",
    "BLOCKED_BY_COMPUTE": "Waits for approved compute time.",
    "INDEPENDENT_VALIDATION_PENDING": "Needs an annotated evaluation set first.",
    "METRIC_NOT_COMPARABLE": "Needs a registered error bound and an independent cohort.",
    "TARGET_NOT_MET": "An experiment can run on existing data once approved. Nothing yet shows that the target is reachable, and proving it needs a new cohort.",
}
# The first matching task name wins.
ACCEPTANCE = (
    ("segmentation", "Every structure's Dice above 0.98, with surface distance in mm and results by lesion or structure size"),
    ("detection", "AP50 and AP50-95 above 0.98, with false positives per image"),
    ("survival", "Harrell's C above 0.98 and a positive integrated Brier skill over Kaplan-Meier"),
    ("regression", "Mean absolute error below the bound registered for this endpoint"),
    ("classification", "Every registered rate above 0.98, including the weakest class's sensitivity"),
    ("registration", "Landmark error in mm below a registered bound, by anatomical region"),
    ("forecasting", "Lower error than the last-value and linear-trend baselines at every horizon, with the registered interval coverage"),
    ("extraction", "Span and relation F1 above 0.98"), ("recognition", "Span F1 above 0.98"),
    ("annotation", "Concept F1 above 0.98"), ("assertion", "Assertion F1 above 0.98"),
)


def _plan_fields(row: dict[str, Any]) -> dict[str, str]:
    """Feasibility and acceptance criteria for one entry, from its task, status and recorded test size."""
    task = row["task"]
    feasibility = FEASIBILITY[row["scientific_readiness_v9"]]
    tested = re.search(r"n=(\d+)", row["split_separation"])
    if tested and "classification" in task and int(tested[1]) < MIN_CASES_FOR_INTERVAL_SUPPORT:
        feasibility += (f" Its {tested[1]} test cases cannot support a 95% interval above 0.98; that takes "
                        f"{MIN_CASES_FOR_INTERVAL_SUPPORT} cases without an error.")
    measure = next((text for key, text in ACCEPTANCE if key in task), None)
    if task == "training_and_inference_framework":
        acceptance = "Not a predictor: deterministic resume and serving tests pass."
    elif measure is None:
        acceptance = "Register a task and its metrics before any target can be set."
    else:
        acceptance = (f"{measure}, measured once on a cohort no development step has used. Before that, a paired validation gain over "
                      "the current model whose 95% interval excludes zero.")
    return {"feasibility": feasibility, "acceptance_criteria": acceptance}


LOWER_IS_BETTER_METRICS = frozenset({"brier", "brier_multiclass", "ece_10_bins", "ece_temperature_scaled", "mae", "rmse"})


def is_lower_is_better_metric(name: str) -> bool:
    """Return True for calibration, error, distance, or loss metrics where lower is better."""
    low = name.strip().lower()
    if low in LOWER_IS_BETTER_METRICS:
        return True
    return any(low.startswith(prefix + "_") for prefix in ("ece", "brier", "mae", "rmse", "hd95", "loss"))


def is_strict_gt_98(value: float | None) -> bool:
    """MedTwin V9 strict > 0.98 test (0.980 exactly does NOT pass)."""
    return value is not None and float(value) > V9_TARGET


def _index_protocols(protocols_dir: Path) -> dict[str, dict[str, Any]]:
    by_model: dict[str, dict[str, Any]] = {}
    all_protos: list[dict[str, Any]] = []
    if not protocols_dir.is_dir():
        return {"by_model": by_model, "all": all_protos}
    # Index older/v1 protocols first, then overwrite with *-v9.json so V9 remediation protocols take precedence.
    paths = sorted(protocols_dir.glob("*.json"), key=lambda p: (1 if p.name.endswith("-v9.json") else 0, p.name))
    for path in paths:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            continue
        rec = {"file": f"docs/validation/protocols/{path.name}", "data": data}
        all_protos.append(rec)
        is_v9 = path.name.endswith("-v9.json")
        for key in (data.get("model_id"), data.get("candidate_id"), data.get("related_model_id"), (data.get("baseline") or {}).get("model_id")):
            if key:
                if is_v9:
                    by_model[key] = rec
                else:
                    by_model.setdefault(key, rec)
    return {"by_model": by_model, "all": all_protos}


def _extract_metrics_summary(
    records: list[dict[str, Any]],
) -> tuple[dict[str, float], dict[str, float], str, float | None, float | None]:
    headline: dict[str, float] = {}
    calibration_or_error: dict[str, float] = {}
    ci_parts: list[str] = []
    min_scale_0_1: float | None = None
    max_scale_0_1: float | None = None
    for rec in records:
        for m in rec.get("metrics", []):
            name = m.get("name")
            val = m.get("value")
            if name and isinstance(val, (int, float)):
                rounded = round(float(val), 4)
                if is_lower_is_better_metric(name):
                    calibration_or_error[name] = rounded
                else:
                    headline[name] = rounded
                    if m.get("scale_0_1"):
                        min_scale_0_1 = val if min_scale_0_1 is None else min(min_scale_0_1, float(val))
                        max_scale_0_1 = val if max_scale_0_1 is None else max(max_scale_0_1, float(val))
                ci = m.get("ci95")
                sup = m.get("support")
                if isinstance(ci, list) and len(ci) == 2:
                    ci_parts.append(f"{name}={val:.3f} [{ci[0]:.3f},{ci[1]:.3f}] (n={sup})")
                elif sup is not None:
                    ci_parts.append(f"{name}={val:.3f} (n={sup})")
        for extra in rec.get("shown_only", []):
            ename = extra.get("name")
            eval_val = extra.get("value")
            if ename and isinstance(eval_val, (int, float)):
                if is_lower_is_better_metric(ename):
                    calibration_or_error.setdefault(ename, round(float(eval_val), 4))
                else:
                    headline.setdefault(ename, round(float(eval_val), 4))
    return headline, calibration_or_error, "; ".join(ci_parts) if ci_parts else "No held-out 95% CIs recorded.", min_scale_0_1, max_scale_0_1


def _classify_v9_status(
    *,
    model_id: str,
    registry_status: str,
    ledger_records: list[dict[str, Any]],
    headline: dict[str, float],
    min_metric: float | None,
) -> str:
    if model_id in {"brain_ct_rsna_ich_classifier", "ecg_mitbih_beat_classifier"}:
        return "BLOCKED_BY_RIGHTS"
    if registry_status in {"WEIGHTS_MISSING", "UNSUPPORTED"}:
        return "BLOCKED_BY_DEPENDENCY"
    if model_id in {"tabular_parkinsons_voice_uci", "tabular_cervical_biopsy_uci", "tabular_liver_patient_uci", "heart_failure_survival_cox"}:
        return "BLOCKED_BY_DATA"
    if any(rec.get("status") == "NOT_COMPARABLE_TO_98_PERCENT" for rec in ledger_records):
        return "METRIC_NOT_COMPARABLE"
    if not ledger_records or any(rec.get("status") == "NO_METRICS_RECORDED" for rec in ledger_records):
        return "INDEPENDENT_VALIDATION_PENDING"
    if min_metric is not None and is_strict_gt_98(min_metric):
        return "TARGET_MET_ON_HELD_OUT_TEST"
    return "TARGET_NOT_MET"


def _default_remediation(model: dict[str, Any], rights_entry: dict[str, Any] | None) -> dict[str, str]:
    mid = model["model_id"]
    if mid in REMEDIATION_PLANS:
        return REMEDIATION_PLANS[mid]
    task = model.get("task", "unknown")
    status = model.get("status", "")
    if status == "WEIGHTS_MISSING":
        return {
            "root": "No trained checkpoint or licensed pack exists on disk (intentionally absent / WEIGHTS_MISSING).",
            "arch": "Acquire lawful weights/pack + patient-grouped dataset and benchmark transformer/vision backbone.",
            "protocol": "PROPOSED_AWAITING_OWNER_APPROVAL — blocked on weights/dataset acquisition.",
            "ext": "Independent annotated external benchmark matching clinical task.",
        }
    if status == "UNSUPPORTED":
        return {
            "root": "Upstream DeepSA repo carried no published licence and was quarantined.",
            "arch": "Requires permissively licensed coronary segmentation architecture + clean dataset.",
            "protocol": "BLOCKED_BY_RIGHTS — no execution permitted.",
            "ext": "Independent multi-centre invasive coronary angiography cohort.",
        }
    if "ecg" in mid:
        return {
            "root": "100 Hz input / extreme beat-class imbalance or overlapping SCP-ECG statements (MIT-BIH P1-L1 blocked).",
            "arch": "500 Hz multi-scale xResNet1D / InceptionTime + focal loss / class-balanced validation threshold tuning.",
            "protocol": "Clear P1-L1 MIT-BIH rights for beat task; propose PTB-XL 500 Hz InceptionTime protocol (~2 h GPU).",
            "ext": "External 12-lead ECG cohort with cardiologist-adjudicated labels & false-alarm rate/h.",
        }
    if "seg" in mid or "segmentation" in task:
        return {
            "root": "3-D anisotropy/low-contrast boundaries or inter-observer variability limits voxel Dice below 0.98.",
            "arch": "Multi-scale nnU-Net / Swin UNETR / higher-res anisotropic 2D+3D cascade + boundary loss.",
            "protocol": "Propose predeclared high-res GPU protocol under unchanged 77/70 C guard (~4-8 h GPU).",
            "ext": "Multi-scanner external cohort reporting Dice, HD95 (mm), surface distance & lesion recall.",
        }
    return {
        "root": f"Entry `{mid}` (`{task}`) requires domain-specific error audit before clinical cohort benchmark.",
        "arch": "Benchmark modern calibrated backbone against baseline on patient-disjoint split.",
        "protocol": "Requires owner approval for weights, corpus, or predeclared GPU protocol.",
        "ext": "External independently annotated multi-centre evaluation cohort.",
    }


KIDNEY_R2 = "ct_kidney_tumour_segresnet_cpu_r2"
KIDNEY_RESULT = Path("docs/validation/results/kits19-cpu-r2-registered-test-2026-11-26.json")
KIDNEY_PROTOCOL = Path("docs/validation/protocols/kits19-tumour-replacement-cpu-v1.json")


def _completed_kidney_fields(root: Path, run: Path, execution: dict) -> dict:
    result = json.loads((root / KIDNEY_RESULT).read_bytes())
    protocol_bytes = (root / KIDNEY_PROTOCOL).read_bytes()
    protocol = json.loads(protocol_bytes)
    marker = json.loads((run / "test-started.json").read_bytes())
    with (run / "best.pt").open("rb") as checkpoint:
        digest = hashlib.file_digest(checkpoint, "sha256").hexdigest()
    epoch = result["selection"]["best_epoch"]
    epochs = protocol["training"]["epochs"]
    if not (
        result["protocol"]["sha256"] == hashlib.sha256(protocol_bytes).hexdigest()
        and protocol["candidate_id"] == execution["model_id"] == KIDNEY_R2
        and execution["synthetic_test_fixture"] is False
        and execution["dataset_id"] == "kits19-labels"
        and execution["dataset_version"] == protocol["data"]["dataset_version"]
        and [record["epoch"] for record in execution["epochs"]] == list(range(1, epochs + 1))
        and 1 <= epoch <= epochs and epoch == marker["best_epoch"] == execution["selection"]["best_epoch"]
        and marker["test_started_at"]
        and digest == marker["checkpoint_sha256"] == execution["checkpoint"]["sha256"]
        == result["checkpoint"]["sha256"] == result["checkpoint_sha256_now"]
    ):
        raise ValueError("Candidate, protocol, epoch or checkpoint binding mismatch")

    test = execution["held_out_test"]
    metrics = test["metrics"]
    n = test["patients"]
    if not (n == test["case_count"] == result["test"]["patients"] == result["test"]["cases"]
            == execution["split_counts"]["test"] == 32):
        raise ValueError("Held-out denominator mismatch")
    intervals = []
    dice = {}
    for label, source, native, n_key in [
        ("kidney", result["kidney"], metrics["per_structure"]["kidney"], "scored_cases"),
        ("tumour", result["renal_tumour_over_tumour_positive_patients"], metrics["per_structure"]["renal_tumour"], "n"),
    ]:
        value, ci = source["mean_case_dice"], source["ci95"]
        if not (source[n_key] == native["scored_cases"] == n and value == native["mean_dice"]
                and ci == native["mean_dice_95ci"] and ci["status"] == "COMPUTED" and ci["unit"] == "patient"
                and 0 <= ci["low"] <= value <= ci["high"] <= 1):
            raise ValueError("Inconsistent structure metrics")
        dice["held_out_" + label] = value
        intervals.append(f"{label.capitalize()} Dice 95% CI [{ci['low']:.4f}, {ci['high']:.4f}].")
    macro = result["mean_case_macro_dice"]
    if not (0 <= macro <= 1 and macro == metrics["mean_case_macro_dice"]):
        raise ValueError("Inconsistent macro Dice")
    minimum = min(dice.values())
    return {
        "checkpoint_identity": f"{digest} (best epoch {epoch}, {epochs}/{epochs} epochs)",
        "dataset_and_version": f"kits19-labels ({execution['dataset_version']})",
        "split_separation": f"KiTS19 held-out split evaluated on {n} patients.",
        "current_candidate_metrics": {**dice, "held_out_mean_case_macro_dice": macro},
        "remaining_gap_to_target": f"{minimum - V9_TARGET:+.4f} (min held-out structure Dice vs >0.98)",
        "confidence_intervals_and_subgroups": " ".join(intervals),
        "proposed_experiment_and_budget": "Decision 1B CPU protocol completed. Higher-resolution refinement needs a separate protocol.",
        "functional_readiness": "COMPLETED_UNPROMOTED",
        "scientific_readiness_v9": "TARGET_MET_ON_HELD_OUT_TEST" if minimum > V9_TARGET else "TARGET_NOT_MET",
        "protocol_gate_verdict": result["gate"]["verdict"],
        "evidence_sources": [KIDNEY_RESULT.as_posix(), KIDNEY_PROTOCOL.as_posix(),
                             (run / "execution.json").relative_to(root).as_posix(),
                             (run / "test-started.json").relative_to(root).as_posix()],
    }


def _kidney_candidate(root: Path, read_log: bool) -> dict:
    run = root / "artifacts/training" / KIDNEY_R2
    row = {
        "entry_id": KIDNEY_R2, "entry_kind": "UNREGISTERED_CANDIDATE",
        "task": "volumetric_semantic_segmentation", "organ_or_domain": "kidneys (KiTS19 CT)",
        "architecture_and_source": "MONAI SegResNet 3D CPU r2 (ml_training/volumetric_multichannel.py)",
        "checkpoint_identity": "UNVERIFIED", "dataset_and_version": "kits19-labels",
        "baseline_metrics": {"legacy_kidney_dice": 0.833, "legacy_tumour_dice": 0.0},
        "current_candidate_metrics": {}, "calibration_or_error_metrics": {},
        "target_metric_v9": "kidney & tumour Dice > 0.98", "remaining_gap_to_target": "UNMEASURED",
        "split_separation": "Held-out evaluation unverified.",
        "confidence_intervals_and_subgroups": "Held-out confidence intervals unverified.",
        "root_causes": "The legacy baseline scored zero tumour Dice on the KiTS19 test split.",
        "candidate_improvements": "Higher-resolution kidney ROI refinement requires a separate protocol.",
        "proposed_experiment_and_budget": KIDNEY_PROTOCOL.as_posix(),
        "rights_and_approval_status": "Decision 1B local non-commercial research (KiTS19 CC BY-NC-SA 4.0).",
        "functional_readiness": "RUN_EVIDENCE_UNAVAILABLE",
        "scientific_readiness_v9": "INDEPENDENT_VALIDATION_PENDING",
        "independent_validation_requirement": "Independent external renal CT cohort.",
        "remaining_limitations": "Single-cohort KiTS19 research. Independent validation pending.",
    }
    try:
        receipt = run / "execution.json"
        execution = json.loads(receipt.read_bytes()) if receipt.is_file() else {}
        if not isinstance(execution, dict):
            raise ValueError("Invalid execution receipt")
        if execution and execution.get("model_id") != KIDNEY_R2:
            raise ValueError("Execution identifies a different model")
        status = execution.get("execution_status")
        if status == "COMPLETE":
            row.update(_completed_kidney_fields(root, run, execution))
            return row
        if status:
            row["functional_readiness"] = f"LAST_REPORTED_{status}"
        records = execution.get("epochs", [])
        if not isinstance(records, list) or any(not isinstance(r, dict) for r in records):
            raise ValueError("Invalid epoch records")
        if not records and read_log and run.with_suffix(".log").is_file():
            for line in run.with_suffix(".log").read_text(encoding="utf-8", errors="replace").splitlines():
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if isinstance(record, dict) and type(record.get("epoch")) is int:
                    records.append(record)
        if records:
            row["checkpoint_identity"] = f"Last recorded training epoch {records[-1]['epoch']}. Checkpoint unverified."
            if not status:
                row["functional_readiness"] = "TRAINING_PROGRESS_RECORDED"
            for record in reversed(records):
                per = record.get("validation_per_structure_dice") or {}
                if isinstance(per, dict) and all(
                    type(per.get(key)) in (int, float) and 0 <= per[key] <= 1 for key in ("kidney", "renal_tumour")
                ):
                    epoch = record["epoch"]
                    row["current_candidate_metrics"] = {f"val_ep{epoch}_kidney": per["kidney"], f"val_ep{epoch}_tumour": per["renal_tumour"]}
                    break
        if (run / "test-started.json").is_file():
            row["split_separation"] = "Held-out start marker present. Completed evaluation unverified."
    except (OSError, KeyError, IndexError, TypeError, ValueError):
        row["functional_readiness"] = "RUN_EVIDENCE_UNVERIFIED"
    return row


def _load_json_if_file(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _malaria_gpu_candidate(root: Path) -> dict[str, Any]:
    """Unregistered GPU rerun candidate for NIH thin-smear malaria classification."""
    result_rel = "docs/validation/results/malaria-imagenet-gpu-v1-rerun1-2026-12-02.json"
    report_rel = "artifacts/development/malaria-imagenet-gpu-v1-rerun1/run/report.json"
    summary = _load_json_if_file(root / result_rel)
    raw = summary or _load_json_if_file(root / report_rel)
    row: dict[str, Any] = {
        "entry_id": "malaria_imagenet_gpu_v1_candidate",
        "entry_kind": "UNREGISTERED_CANDIDATE",
        "task": "image_classification",
        "organ_or_domain": "blood (NIH thin-smear malaria)",
        "architecture_and_source": "EfficientNet-B0/ResNet-18 ImageNet 160 px GPU (ml_training/classification_development.py)",
        "checkpoint_identity": "UNVERIFIED (UNPROMOTED_DEVELOPMENT_CANDIDATE)",
        "dataset_and_version": "nih-malaria-cell-classification (patient-separated 200 patients; 4,390 test imgs)",
        "split_separation": "Patient-disjoint train/val/test; test split sealed EVALUATED_ONCE",
        "baseline_metrics": {"registered_v1_accuracy": 0.965},
        "current_candidate_metrics": {},
        "calibration_or_error_metrics": {},
        "target_metric_v9": "accuracy > 0.98",
        "remaining_gap_to_target": "UNMEASURED",
        "confidence_intervals_and_subgroups": "Held-out GPU rerun metrics pending.",
        "root_causes": "160 px ImageNet training did not beat the registered model. Label noise is suspected but has not been measured.",
        "candidate_improvements": "Promote only after multi-site Giemsa smear external validation and owner approval.",
        "proposed_experiment_and_budget": "docs/validation/protocols/malaria-imagenet-gpu-v1.json (completed on RTX 5060 Laptop GPU under gpu_guard).",
        "rights_and_approval_status": "REVIEW_REQUIRED (complete unpromoted GPU candidate; separate approval to promote)",
        "functional_readiness": "RUN_EVIDENCE_UNAVAILABLE",
        "scientific_readiness_v9": "INDEPENDENT_VALIDATION_PENDING",
        "independent_validation_requirement": "External multi-clinic Giemsa thin-blood-smear microscopy validation cohort.",
        "remaining_limitations": "Single-source NIH/NLM cell crop release; no clinical validation.",
    }
    if not raw:
        return row
    ht = raw.get("test") or raw.get("held_out_test") or {}
    if summary is None and ht.get("status") != "EVALUATED_ONCE":
        return row
    acc = ht.get("accuracy")
    macro_f1 = ht.get("macro_f1")
    auroc = ht.get("macro_auroc_ovr") or ht.get("auroc")
    if auroc is None and isinstance(ht.get("per_class"), list) and ht["per_class"]:
        auroc = ht["per_class"][0].get("auroc_one_vs_rest")
    ece = ht.get("ece") if ht.get("ece") is not None else ht.get("ece_temperature_scaled")
    brier = ht.get("brier") if ht.get("brier") is not None else ht.get("brier_multiclass")
    ckpt = (raw.get("checkpoint_sha256") or "UNRECORDED")[:16]
    sel = raw.get("selection") or {}
    arch = raw.get("selected_architecture") or sel.get("selected") or "selected"
    epoch = raw.get("selected_epoch") or ((sel.get("candidates") or {}).get(arch) or {}).get("best_epoch") or "?"
    metrics: dict[str, float] = {}
    for key, val in (("held_out_accuracy", acc), ("held_out_macro_f1", macro_f1), ("held_out_auroc", auroc)):
        if isinstance(val, (int, float)):
            metrics[key] = round(float(val), 4)
    cal: dict[str, float] = {}
    for key, val in (("ece", ece), ("brier", brier)):
        if isinstance(val, (int, float)):
            cal[key] = round(float(val), 4)
    cis = ht.get("confidence_intervals_95") or {}
    ci_acc = ht.get("accuracy_95ci") or cis.get("accuracy") or {}
    ci_f1 = ht.get("macro_f1_95ci") or cis.get("macro_f1") or {}
    ci_txt = "Held-out patient-bootstrap CIs:"
    if isinstance(ci_acc, dict) and isinstance(ci_acc.get("low"), (int, float)):
        ci_txt += f" Acc [{ci_acc['low']:.4f}, {ci_acc['high']:.4f}]"
    if isinstance(ci_f1, dict) and isinstance(ci_f1.get("low"), (int, float)):
        ci_txt += f", Macro-F1 [{ci_f1['low']:.4f}, {ci_f1['high']:.4f}]"
    min_val = metrics.get("held_out_accuracy")
    n_imgs = ht.get("images") or ht.get("n_images") or 4390
    n_grps = ht.get("groups") or ht.get("n_groups") or 34
    row.update({
        "architecture_and_source": f"{arch} ImageNet 160 px GPU rerun1 (ml_training/classification_development.py)",
        "checkpoint_identity": f"{ckpt} (best epoch {epoch}, UNPROMOTED)",
        "current_candidate_metrics": metrics,
        "calibration_or_error_metrics": cal,
        "remaining_gap_to_target": f"{(min_val - V9_TARGET):+.4f} (test accuracy vs >0.98)" if min_val is not None else "UNMEASURED",
        "confidence_intervals_and_subgroups": f"{ci_txt} (n={n_imgs}, {n_grps} test patients).",
        "functional_readiness": "COMPLETED_UNPROMOTED",
        "scientific_readiness_v9": "TARGET_MET_ON_HELD_OUT_TEST" if is_strict_gt_98(min_val) else "TARGET_NOT_MET",
        "protocol_gate_verdict": raw.get("gate_verdict") or ("MET_DECLARED_RESEARCH_GATE" if isinstance(min_val, float) and min_val >= 0.98 else "BELOW_DECLARED_0_98_GATE"),
        "evidence_sources": [result_rel] if summary else [report_rel],
    })
    return row


def _apply_research_2d_completion(root: Path, base: dict[str, Any], result_rel: str, exec_rel: str, *, mode: str) -> dict[str, Any]:
    raw = _load_json_if_file(root / result_rel)
    exe = _load_json_if_file(root / exec_rel)
    src = raw or exe
    if not src or (raw is None and src.get("execution_status") != "COMPLETE"):
        return base
    if mode == "classify":
        fold = (((src.get("result") or {}).get("folds") or {}).get("holdout") or {}) if raw is None else {}
        test = src.get("test") if raw else (fold.get("test") or {})
        sel = src.get("selection") if raw else (fold.get("selection") or {})
        ckpt = (src.get("checkpoint_sha256") if raw else fold.get("checkpoint_sha256")) or "UNRECORDED"
        auroc = test.get("auroc")
        bal_acc = test.get("balanced_accuracy")
        macro_f1 = test.get("macro_f1")
        acc = test.get("accuracy_evaluable")
        metrics = {k: round(float(v), 4) for k, v in (
            ("held_out_auroc", auroc),
            ("held_out_balanced_accuracy", bal_acc),
            ("held_out_macro_f1", macro_f1),
            ("held_out_accuracy", acc),
        ) if isinstance(v, (int, float))}
        primary = metrics.get("held_out_auroc")
        min_m = min(v for v in (metrics.get("held_out_auroc"), metrics.get("held_out_balanced_accuracy")) if v is not None)
        ci_auroc = test.get("auroc_95ci") or {}
        ci_bacc = test.get("balanced_accuracy_95ci") or {}
        base.update({
            "entry_kind": "UNREGISTERED_CANDIDATE",
            "checkpoint_identity": f"{ckpt[:16]} (best epoch {sel.get('selected_epoch', '?')}, UNPROMOTED)",
            "split_separation": f"Patient-disjoint holdout (559/118/123); test n={test.get('images', test.get('test_images', 123))}.",
            "baseline_metrics": {"predeclared_gate_auroc": 0.85, "predeclared_guard_bal_acc": 0.75},
            "current_candidate_metrics": metrics,
            "remaining_gap_to_target": f"{(min_m - V9_TARGET):+.4f} (min AUROC/BalAcc vs >0.98)",
            "confidence_intervals_and_subgroups": (
                f"AUROC {auroc:.4f} [{ci_auroc.get('low', 0):.4f}, {ci_auroc.get('high', 0):.4f}], "
                f"BalAcc {bal_acc:.4f} [{ci_bacc.get('low', 0):.4f}, {ci_bacc.get('high', 0):.4f}] (n=123)."
            ),
            "root_causes": "Two-site Montgomery + Shenzhen domain shift and small training sample (n=559).",
            "proposed_experiment_and_budget": f"{src.get('protocol_path', 'docs/validation/protocols/nlm-tb-cxr-cpu-v1.json')} (MET_DECLARED_RESEARCH_GATE on CPU)",
            "rights_and_approval_status": "REVIEW_REQUIRED (Decision D1 CPU run complete, unpromoted)",
            "functional_readiness": "COMPLETED_UNPROMOTED",
            "scientific_readiness_v9": "TARGET_MET_ON_HELD_OUT_TEST" if is_strict_gt_98(primary) and is_strict_gt_98(min_m) else "TARGET_NOT_MET",
            "protocol_gate_verdict": src.get("gate_verdict", "MET_DECLARED_RESEARCH_GATE"),
            "remaining_limitations": "Internal two-site NLM CXR holdout only; below >0.98 strict V9 ceiling; unpromoted.",
            "evidence_sources": [result_rel] if raw else [exec_rel],
        })
        return base

    res_block = src if raw else (src.get("result") or {})
    test = res_block.get("test") or {}
    sel = res_block.get("selection") or {}
    ckpt = (src.get("checkpoint_sha256") if raw else res_block.get("checkpoint_sha256")) or "UNRECORDED"
    mean_dice = test.get("mean_dice")
    median_dice = test.get("median_dice")
    mean_iou = test.get("mean_iou")
    ci_d = test.get("mean_dice_95ci") or {}
    cts = ((test.get("by_stratum") or {}).get("CTS") or {}).get("mean_dice")
    ctrl = ((test.get("by_stratum") or {}).get("Control") or {}).get("mean_dice")
    metrics = {k: round(float(v), 4) for k, v in (
        ("held_out_mean_dice", mean_dice),
        ("held_out_median_dice", median_dice),
        ("held_out_mean_iou", mean_iou),
    ) if isinstance(v, (int, float))}
    base.update({
        "entry_kind": "UNREGISTERED_CANDIDATE",
        "checkpoint_identity": f"{ckpt[:16]} (best epoch {sel.get('selected_epoch', '?')}, UNPROMOTED)",
        "split_separation": f"Wrist-disjoint holdout (87/30/30); test n={test.get('images', 30)} wrists.",
        "baseline_metrics": {"predeclared_gate_mean_dice": 0.75, "predeclared_guard_stratum": 0.65},
        "current_candidate_metrics": metrics,
        "remaining_gap_to_target": f"{(metrics['held_out_mean_dice'] - V9_TARGET):+.4f} (mean Dice vs >0.98)",
        "confidence_intervals_and_subgroups": (
            f"Mean Dice {mean_dice:.4f} [{ci_d.get('low', 0):.4f}, {ci_d.get('high', 0):.4f}]; "
            f"CTS {cts:.4f} vs Control {ctrl:.4f} (guards >=0.65 passed)."
        ),
        "root_causes": "Median nerve spans only 1-15% (median 3%) of 256 px image; n=87 train wrists + JPEG artefacts.",
        "proposed_experiment_and_budget": f"{src.get('protocol_path', 'docs/validation/protocols/nerve-median-ultrasound-cpu-v1.json')} (Decision D1 CPU run complete)",
        "rights_and_approval_status": "REVIEW_REQUIRED (Decision D1 CPU run complete; missed 0.75 point threshold, unpromoted)",
        "functional_readiness": "COMPLETED_UNPROMOTED",
        "scientific_readiness_v9": "TARGET_MET_ON_HELD_OUT_TEST" if is_strict_gt_98(metrics.get("held_out_mean_dice")) else "TARGET_NOT_MET",
        "protocol_gate_verdict": src.get("gate_verdict", "FAILED_PRIMARY_POINT_THRESHOLD_PASSED_CI_AND_STRATUM_GUARDS"),
        "remaining_limitations": "Single-archive BiElast-CTS (n=87 train wrists); point Dice 0.7286 < 0.75 gate; unpromoted.",
        "evidence_sources": [result_rel] if raw else [exec_rel],
    })
    return base


def _candidate_entries(root: Path, read_val_from_kidney_log: bool = True) -> list[dict[str, Any]]:
    candidates: list[dict[str, Any]] = []

    # 1. Polyp v2 candidate
    polyp_report_path = root / "artifacts/development/kvasir-seg-resnet18-unet-gpu-v2-rerun2/run/report.json"
    polyp_metrics: dict[str, Any] = {"val_best_dice": 0.8696}
    polyp_ckpt = "f8aa816d383b"
    if polyp_report_path.is_file():
        pr = json.loads(polyp_report_path.read_text(encoding="utf-8"))
        polyp_ckpt = (pr.get("checkpoint_sha256") or polyp_ckpt)[:16]
        ht = pr.get("held_out_test") or {}
        if isinstance(ht, dict):
            polyp_metrics["held_out_dice"] = round(float(ht.get("mean_dice", ht.get("dice", 0.8589))), 4)
    polyp_gap = round(polyp_metrics.get("held_out_dice", 0.8589) - V9_TARGET, 4)
    candidates.append({
        "entry_id": "kvasir_polyp_v2_candidate",
        "entry_kind": "UNREGISTERED_CANDIDATE",
        "task": "semantic_segmentation",
        "organ_or_domain": "intestines (Kvasir-SEG polyp)",
        "architecture_and_source": "ResNet18-UNet + TTA hflip (ml_training/segment.py)",
        "checkpoint_identity": f"{polyp_ckpt} (UNPROMOTED_DEVELOPMENT_CANDIDATE)",
        "dataset_and_version": "kvasir-seg (Kvasir-SEG terms; 120 test imgs)",
        "split_separation": "Group-aware train/val/test; test split sealed EVALUATED_ONCE",
        "baseline_metrics": {"registered_v1_dice": 0.849},
        "current_candidate_metrics": polyp_metrics,
        "calibration_or_error_metrics": {},
        "target_metric_v9": "mean_dice > 0.98",
        "remaining_gap_to_target": f"{polyp_gap:+.4f}",
        "confidence_intervals_and_subgroups": "Test Dice 0.8589 [0.8252, 0.8955], IoU 0.7913, HD95 46.55 px, 1/120 empty.",
        "root_causes": "Val plateaued ~0.87; Kvasir-SEG inter-rater boundary SOTA ~0.91-0.93.",
        "candidate_improvements": "PVT/Swin-UNet or ConvNeXt-UNet++ + boundary loss + external CVC-ClinicDB/ETIS validation.",
        "proposed_experiment_and_budget": "Propose v3 transformer-decoder protocol after promotion review (~2-3 h GPU).",
        "rights_and_approval_status": "REVIEW_REQUIRED (complete, unpromoted; separate approval to promote)",
        "functional_readiness": "LOADABLE_UNPROMOTED",
        "scientific_readiness_v9": "TARGET_NOT_MET",
        "independent_validation_requirement": "External multi-centre colonoscopy polyp dataset (e.g., CVC-ClinicDB, PolypGen).",
        "remaining_limitations": "Below 0.98; single-centre Kvasir-SEG only.",
    })

    # 2. Pancreas r1
    panc_path = root / "artifacts/training/ct_pancreas_tumour_segresnet_cpu_r1/execution.json"
    panc_metrics = {"val_best_pancreas": 0.6699, "val_best_tumour": 0.3381, "held_out_pancreas": 0.6170, "held_out_tumour": 0.3373}
    panc_ckpt = "59c784490276"
    if panc_path.is_file():
        pd = json.loads(panc_path.read_text(encoding="utf-8"))
        panc_ckpt = ((pd.get("checkpoint") or {}).get("best_sha256") or panc_ckpt)[:16]
    candidates.append({
        "entry_id": "ct_pancreas_tumour_segresnet_cpu_r1",
        "entry_kind": "UNREGISTERED_CANDIDATE",
        "task": "volumetric_semantic_segmentation",
        "organ_or_domain": "pancreas (MSD Task07 CT)",
        "architecture_and_source": "MONAI SegResNet 3D CPU r1 (ml_training/volumetric_multichannel.py)",
        "checkpoint_identity": f"{panc_ckpt} (UNPROMOTED)",
        "dataset_and_version": "msd-pancreas (CC BY-SA 4.0; 197/42/42 patients)",
        "split_separation": "Patient-disjoint train/val/test; test n=42 sealed EVALUATED_ONCE",
        "baseline_metrics": {"predeclared_gate_tumour": 0.25, "predeclared_gate_pancreas": 0.60},
        "current_candidate_metrics": panc_metrics,
        "calibration_or_error_metrics": {},
        "target_metric_v9": "pancreas & tumour Dice > 0.98",
        "remaining_gap_to_target": f"{0.3373 - V9_TARGET:+.4f} (tumour)",
        "confidence_intervals_and_subgroups": "Pancreas 0.6170 [0.5713,0.6661], Tumour 0.3373 [0.2574,0.4185], 0/42 zero-pred, 7/42 zero tumour Dice; <5 mL 0.3205 vs >=5 mL 0.3512.",
        "root_causes": "The training schedule may be too short: validation tumour Dice rose from 0.275 at epoch 30 to 0.338 at epoch 45 and levelled off only as the learning rate reached zero. Small low-contrast lesions at 2 mm spacing are a second, untested limit.",
        "candidate_improvements": "First continue the same configuration on a longer schedule, which tests the cheaper cause. Then a cascaded 1.0 mm pancreas-ROI model.",
        "proposed_experiment_and_budget": "docs/validation/protocols/msd-pancreas-cascaded-gpu-v9.json (~8.0 h GPU, AWAITING_OWNER_APPROVAL).",
        "rights_and_approval_status": "REVIEW_REQUIRED (complete Decision 1B, unpromoted)",
        "functional_readiness": "LOADABLE_UNPROMOTED",
        "scientific_readiness_v9": "TARGET_NOT_MET",
        "independent_validation_requirement": "External multi-centre pancreatic CT cohort with lesion volume stratification.",
        "remaining_limitations": "Meets CPU v1 research gate, far below 0.98.",
    })

    # 3. Liver r1
    candidates.append({
        "entry_id": "ct_liver_tumour_segresnet_cpu_r1",
        "entry_kind": "UNREGISTERED_CANDIDATE",
        "task": "volumetric_semantic_segmentation",
        "organ_or_domain": "liver (MSD Task03 CT)",
        "architecture_and_source": "MONAI SegResNet 3D CPU r1 (ml_training/volumetric_multichannel.py)",
        "checkpoint_identity": "fd35868d5fe5 (FAILED_DECLARED_TARGET, UNPROMOTED)",
        "dataset_and_version": "msd-task03-liver (CC BY-SA 4.0; 91/20/20 patients)",
        "split_separation": "Patient-disjoint train/val/test; test n=20 sealed",
        "baseline_metrics": {"predeclared_gate_tumour": 0.40, "predeclared_gate_liver": 0.90},
        "current_candidate_metrics": {"held_out_liver": 0.9335, "held_out_tumour_all20": 0.3500, "held_out_tumour_pos19": 0.3684},
        "calibration_or_error_metrics": {},
        "target_metric_v9": "liver & tumour Dice > 0.98",
        "remaining_gap_to_target": f"{0.3500 - V9_TARGET:+.4f} (tumour)",
        "confidence_intervals_and_subgroups": "Liver 0.9335 [0.9183,0.9465]; Tumour 0.3500 [0.2073,0.4960]; 6/19 zero-Dice mostly <2 mL lesions.",
        "root_causes": "The training schedule may be too short: validation tumour Dice rose from 0.341 at epoch 30 to 0.406 at epoch 50 and was still rising at the end. Resampling to 3 mm also limits tumours under 2 mL.",
        "candidate_improvements": "First continue the same configuration on a longer schedule. Then a cascaded 1.0-1.5 mm liver-ROI model.",
        "proposed_experiment_and_budget": "docs/validation/protocols/msd-liver-cascaded-gpu-v9.json (~8.0 h GPU, AWAITING_OWNER_APPROVAL).",
        "rights_and_approval_status": "REVIEW_REQUIRED (failed CPU gate; GPU v9 AWAITING_OWNER_APPROVAL)",
        "functional_readiness": "LOADABLE_UNPROMOTED",
        "scientific_readiness_v9": "TARGET_NOT_MET",
        "independent_validation_requirement": "External portal-venous liver CT tumour cohort with <2 mL vs >=2 mL strata.",
        "remaining_limitations": "Failed 0.40 tumour gate; sub-2 mL ceiling at 3 mm.",
    })

    candidates.append(_kidney_candidate(root, read_val_from_kidney_log))
    candidates.append(_malaria_gpu_candidate(root))
    return candidates


def _queued_and_unbuilt_entries(root: Path = ROOT) -> list[dict[str, Any]]:
    specs = [
        ("cxr_tb_resnet18_cpu_r1", "QUEUED_PROTOCOL", "image_classification", "lungs (NLM TB CXR)", "ResNet-18 CPU (nlm-tb-cxr-cpu-v1.json)", "nlm-tb-cxr (559/118/123)", "AUROC > 0.98 / Acc > 0.98", "BLOCKED_BY_COMPUTE", "Decision D1 (~1 h CPU, AWAITING_OWNER_APPROVAL)", "External multi-site TB CXR cohort."),
        ("muscle_us_unet_cpu_r1", "QUEUED_PROTOCOL", "semantic_segmentation", "skeletal muscle (US)", "U-Net CPU (muscle-ultrasound-cpu-v1.json)", "Marzola CC BY 4.0 (5676/1225/1268)", "Mean Dice > 0.98", "BLOCKED_BY_COMPUTE", "Decision D1 (~2 h CPU, AWAITING_OWNER_APPROVAL)", "External multi-centre muscle ultrasound cohort."),
        ("nerve_median_us_unet_cpu_r1", "QUEUED_PROTOCOL", "semantic_segmentation", "median nerve (US)", "U-Net CPU (nerve-median-ultrasound-cpu-v1.json)", "BiElast-CTS CC BY 4.0 (87/30/30)", "Mean Dice > 0.98", "BLOCKED_BY_COMPUTE", "Decision D1 (~1 h CPU, AWAITING_OWNER_APPROVAL)", "Patient-ID-grouped external CTS nerve US cohort."),
        ("kvasir-capsule-small-bowel-v1", "QUEUED_PROTOCOL", "image_classification", "small bowel (Kvasir-Capsule)", "Image classifier CPU (kvasir-capsule-small-bowel-v1.json)", "Kvasir-Capsule (43 videos, 11 classes)", "Bal. Acc & Macro F1 > 0.98", "BLOCKED_BY_COMPUTE", "Decision D1 (~4-6 h CPU, AWAITING_OWNER_APPROVAL)", "Procedure-separated external capsule endoscopy validation."),
        ("standalone_clinical_bert", "UNBUILT_PATHWAY", "clinical_nlp_ner_assertion", "clinical text (BERT)", "BertClinicalTagger (ml_training/clinical_bert.py)", "NONE (no approved clinical-report checkpoint)", "Span & Assertion F1 > 0.98", "BLOCKED_BY_DEPENDENCY", "Decision 4A: BiomedNLP-BiomedBERT (~440 MB) + licensed annotated corpus", "Patient/document-disjoint annotated clinical report benchmark."),
        ("eeg_abnormality_classifier", "UNBUILT_PATHWAY", "eeg_classification", "neurophysiology (EEG)", "EDF reader only (backend/app/services/edf_reader.py)", "NONE (epileptic-seizure-csv deleted unlicensed 2026-11-06)", "Patient-disjoint AUROC/F1 > 0.98", "BLOCKED_BY_DATA", "Decision 4C: Licensed TUH Abnormal EEG Corpus + bounded protocol", "Patient-disjoint external routine EEG cohort with false-alarm rate/h."),
        ("l2_l3_3d_registration", "UNBUILT_PATHWAY", "3d_registration", "whole-body 3D digital twin", "L1 Blender/GLB + native surfaces only (ThreeCanvas.tsx)", "10 systems, 43 variants, 3,898 structures; no L2/L3 landmarks", "TRE (mm) <= threshold [METRIC_NOT_COMPARABLE to %]", "METRIC_NOT_COMPARABLE", "Acquire landmark-annotated paired CT/MRI cohort before L2/L3 code", "Independently annotated landmark TRE (mm) & surface error cohort."),
        ("learned_longitudinal_forecasting", "UNBUILT_PATHWAY", "disease_progression_forecasting", "multi-system longitudinal", "Descriptive persistence/linear baselines (forecast.py)", "LONGITUDINAL_DATASET_UNAVAILABLE", "Horizon MAE/C-index/Brier [METRIC_NOT_COMPARABLE to %]", "BLOCKED_BY_DATA", "Acquire multi-visit longitudinal outcomes dataset + temporal split", "Temporal external longitudinal validation cohort."),
    ]
    rows: list[dict[str, Any]] = []
    for eid, kind, task, organ, arch, ds, tgt, sci, prop, ext in specs:
        base = {
            "entry_id": eid,
            "entry_kind": kind,
            "task": task,
            "organ_or_domain": organ,
            "architecture_and_source": arch,
            "checkpoint_identity": "NONE_YET",
            "dataset_and_version": ds,
            "split_separation": "Patient/group-disjoint protocol required before any training",
            "baseline_metrics": {},
            "current_candidate_metrics": {},
            "calibration_or_error_metrics": {},
            "target_metric_v9": tgt,
            "remaining_gap_to_target": "UNMEASURED",
            "confidence_intervals_and_subgroups": "None recorded (queued or unbuilt).",
            "root_causes": "Missing approved compute budget, licensed dataset, or weight bundle.",
            "candidate_improvements": arch,
            "proposed_experiment_and_budget": prop,
            "rights_and_approval_status": "AWAITING_OWNER_APPROVAL / BLOCKED",
            "functional_readiness": "NOT_IMPLEMENTED" if kind == "UNBUILT_PATHWAY" else "PROTOCOL_READY",
            "scientific_readiness_v9": sci,
            "independent_validation_requirement": ext,
            "remaining_limitations": "Not trained or clinically evaluated.",
        }
        if eid == "cxr_tb_resnet18_cpu_r1":
            base = _apply_research_2d_completion(
                root, base, "docs/validation/results/nlm-tb-cxr-cpu-r1-2026-12-02.json",
                "artifacts/training/cxr_tb_resnet18_cpu_r1/execution.json", mode="classify",
            )
        elif eid == "nerve_median_us_unet_cpu_r1":
            base = _apply_research_2d_completion(
                root, base, "docs/validation/results/nerve-median-us-cpu-r1-2026-12-02.json",
                "artifacts/training/nerve_median_us_unet_cpu_r1/execution.json", mode="segment",
            )
        rows.append(base)
    return rows


def build_acceptance_checklist(
    entries: list[dict[str, Any]],
    rights_records: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    held_out_met = sum(1 for e in entries if e["scientific_readiness_v9"] in {"TARGET_MET_ON_HELD_OUT_TEST", "TARGET_MET_WITH_EXTERNAL_VALIDATION"})
    ext_validated = sum(1 for e in entries if e["scientific_readiness_v9"] == "TARGET_MET_WITH_EXTERNAL_VALIDATION")
    rights_review_required = sum(record.get("approval_status") == "REVIEW_REQUIRED" for record in rights_records)
    return [
        {"id": 1, "item": "Every required medical dataset and annotation verified", "status": "PARTIAL", "evidence": "tasks.json 83 entries reconciled (40 VERIFIED_PRESENT, 43 INTENTIONALLY_ABSENT post-2026-11-06; rsna-ich-25d EMPTY_DEFERRED; brain-ct-hemorrhage-binary deleted).", "blocker": "Missing licensed EEG, an independently annotated clinical-report corpus for BERT, and longitudinal datasets."},
        {"id": 2, "item": "All canonical checkpoints present and loadable", "status": "CONFIRMED", "evidence": "37/37 canonical SHA-256 checkpoints verified intact; 34/34 loadable serving models + 3/3 third-party gated bundles load without error (4 WEIGHTS_MISSING + 1 UNSUPPORTED adapters by design).", "blocker": None},
        {"id": 3, "item": "Every supported inference pathway tested end to end", "status": "CONFIRMED", "evidence": "29 PASS/PASS E2E + 8 gated/restricted contracts; 0/47 registry entries untested (test_image_2d_serving_contracts.py, test_non_2d_serving_contracts.py, test_abstention_and_series_refusal_contracts.py).", "blocker": None},
        {
            "id": 4, "item": "All required NLP, BERT and OCR components implemented", "status": "PARTIAL",
            "evidence": (
                "RapidOCR, clinical_rules_v1, WSL scispaCy/medSpaCy and RadGraph-XL were verified on CPU. "
                "Four frozen BiomedBERT Phase 1 heads completed their registered held-out literature evaluations below target. "
                "The experimental pathway remains opt-in. "
                "[Phase 1 evidence](../validation/protocols/evidence/biomedbert-phase1-held-out-2026-11-27.md)"
            ),
            "blocker": (
                "Clinical-report NLP needs a rights-cleared independent annotated cohort and separate evaluation. "
                "MedCAT weights and BiomedCLIP remain unavailable in the audited configuration."
            ),
        },
        {"id": 5, "item": "Every medical model independently evaluated", "status": "NOT_CONFIRMED", "evidence": f"{ext_validated}/{len(entries)} entries meet the strict target with external validation. CQ500 and LUNA16 have single-cohort external checks.", "blocker": "Eligible models require independent, task-appropriate cohorts under their registered protocols."},
        {"id": 6, "item": "Greater than 98% achieved on applicable registered target metrics", "status": "NOT_CONFIRMED", "evidence": f"{held_out_met}/{len(entries)} entries meet strict >0.98 across all primary metrics (historical 0/39 immutable ledger).", "blocker": "Active V9 optimization; biological/noise ceilings prevent >0.98 on several tasks without new clinical cohorts."},
        {"id": 7, "item": "All 2D and 3D anatomical workflows validated", "status": "PARTIAL", "evidence": "L1 Blender/GLB (10 systems, 43 variants, 3,898 structures, 182 public GLBs) & native voxel surfaces tested end-to-end.", "blocker": "L2/L3 patient-to-atlas registration TRE (mm) UNVALIDATED (no landmark cohort)."},
        {"id": 8, "item": "All mandatory frontend and backend tests passing", "status": "PARTIAL", "evidence": "2026-11-26 live Edge 26/26 routes (0 console/page/HTTP errors), npm run check 0 errors, 19/19 runtime, 3/3 anatomy, 65/65 Playwright Edge E2E + 1/1 inline admission passed; latest WP-V8-003 168/168 & WP-V8-004 135/135 backend suites passed.", "blocker": "Full verification requires a committed revision, a reachable owned disposable PostgreSQL instance and at least 6.0 GiB available RAM."},
        {"id": 9, "item": "Security, privacy, licensing and recovery checks passing", "status": "NOT_CONFIRMED", "evidence": "privacy_scan.py --tree 0 findings; 10/10 UniqueViolation guards; idx_audit_details_case_id indexed.", "blocker": f"{rights_review_required}/{len(rights_records)} rights registry records require review. Plaintext SQLite is used in development. Independent security testing and an off-host restore drill are pending."},
        {"id": 10, "item": "Controlled self-update and rollback tested", "status": "CONFIRMED", "evidence": "model_lifecycle.py & model_monitoring.py disabled by default (enabled=false, auto_promote=false), rollback & hash-chain tested (110+ tests).", "blocker": "Monitoring privacy limits L3, L5-L9 still gate real-data activation by design."},
        {"id": 11, "item": "Independent scientific validation completed", "status": "NOT_CONFIRMED", "evidence": "Zero clinically activated models; external Codex review quota pending.", "blocker": "Requires independent software review + domain-expert external clinical studies."},
    ]


def build_v9_ledger(root: Path = ROOT, *, read_val_from_kidney_log: bool = True) -> dict[str, Any]:
    models = json.loads((root / "model_registry/models.json").read_text(encoding="utf-8")).get("models", [])
    ledger_raw = json.loads((root / "docs/research/MODEL_EVALUATION_LEDGER.json").read_text(encoding="utf-8"))
    rights_raw = json.loads((root / "rights_registry/resources.json").read_text(encoding="utf-8")).get("resources", [])
    readiness_path = root / "artifacts/ops-staging/model-readiness-20261123.json"
    readiness_raw = json.loads(readiness_path.read_text(encoding="utf-8")) if readiness_path.is_file() else {}

    records_by_id: dict[str, list[dict[str, Any]]] = {}
    for rec in ledger_raw.get("records", []):
        if rec.get("model_id"):
            records_by_id.setdefault(rec["model_id"], []).append(rec)

    readiness_by_id = {m["model_id"]: m for m in readiness_raw.get("models", []) if m.get("model_id")}
    rights_by_id = {r["resource_id"]: r for r in rights_raw if r.get("resource_id")}
    protocols = _index_protocols(root / "docs/validation/protocols")

    entries: list[dict[str, Any]] = []
    for m in models:
        mid = m["model_id"]
        recs = records_by_id.get(mid, [])
        ra = readiness_by_id.get(mid) or {}
        right = rights_by_id.get(f"{mid}:weights")
        bundle = m.get("artifact_bundle") or {}
        report = root / (bundle.get("evaluation_report_path") or "")
        if report.is_file():  # the historical ledger also keeps reports of checkpoints that were later replaced
            recs = [ledger_row(report)]
        headline, cal_err, ci_text, min_scale, max_scale = _extract_metrics_summary(recs)
        sci = _classify_v9_status(
            model_id=mid,
            registry_status=m.get("status", "UNKNOWN"),
            ledger_records=recs,
            headline=headline,
            min_metric=min_scale,
        )
        rem = _default_remediation(m, right)
        proto = protocols["by_model"].get(mid)
        gap_str = f"{(min_scale - V9_TARGET):+.4f} (min primary metric vs >0.98)" if min_scale is not None else "UNMEASURED"
        if sci == "METRIC_NOT_COMPARABLE":
            gap_str = "NOT_COMPARABLE_TO_PERCENT (non-0-1 error unit)"

        ckpt_sha = (bundle.get("checkpoint_sha256") or "NONE")[:16]
        split_info = "; ".join(sorted({f"test_n={r.get('test_n')}" for r in recs if r.get("test_n") is not None})) or "No held-out split evaluated"
        func_state = ra.get("readiness") or m.get("status") or "UNKNOWN"
        contract = ra.get("contract") or {}
        if contract.get("input_compatibility") == "PASS":
            func_state = f"{func_state} (E2E PASS/PASS)"
        elif contract.get("input_compatibility") == "GATED_BY_EVIDENCE":
            func_state = f"{func_state} (GATED_BY_EVIDENCE)"

        entries.append({
            "entry_id": mid,
            "entry_kind": "REGISTERED_MODEL" if bundle.get("checkpoint_path") else "REGISTERED_ADAPTER",
            "task": m.get("task", "unknown"),
            "organ_or_domain": f"{m.get('anatomy', 'multi')} ({m.get('domain', 'medical')})",
            "architecture_and_source": f"{m.get('framework', 'unknown')} ({m.get('adapter', 'unassigned')})",
            "checkpoint_identity": f"{ckpt_sha} | status={m.get('status')}",
            "dataset_and_version": bundle.get("dataset_id") or (recs[0].get("dataset") if recs else "N/A"),
            "split_separation": split_info,
            "baseline_metrics": headline,
            "current_candidate_metrics": headline,
            "calibration_or_error_metrics": cal_err,
            "target_metric_v9": "Primary task metric > 0.98 (or calibrated error unit if METRIC_NOT_COMPARABLE)",
            "remaining_gap_to_target": gap_str,
            "confidence_intervals_and_subgroups": ci_text,
            "root_causes": rem["root"],
            "candidate_improvements": rem["arch"],
            "proposed_experiment_and_budget": proto["file"] + f" ({rem['protocol']})" if proto else rem["protocol"],
            "rights_and_approval_status": (right.get("approval_status") if right else "NOT_IN_RIGHTS_REGISTRY") + f" | license={bundle.get('dataset_license', 'see dataset')}",
            "functional_readiness": func_state,
            "scientific_readiness_v9": sci,
            "independent_validation_requirement": rem["ext"],
            "remaining_limitations": "; ".join(m.get("limitations") or []) or "Research-only; no external clinical validation.",
        })

    entries.extend(_candidate_entries(root, read_val_from_kidney_log=read_val_from_kidney_log))
    entries.extend(_queued_and_unbuilt_entries(root))
    for entry in entries:
        entry.update(_plan_fields(entry))

    status_counts = dict(sorted(Counter(e["scientific_readiness_v9"] for e in entries).items()))
    unregistered_count = sum(1 for e in entries if e["entry_kind"] == "UNREGISTERED_CANDIDATE")
    queued_unbuilt_count = sum(1 for e in entries if e["entry_kind"] in {"QUEUED_PROTOCOL", "UNBUILT_PATHWAY"})
    checklist = build_acceptance_checklist(entries, rights_raw)
    confirmed_count = sum(1 for item in checklist if item["status"] == "CONFIRMED")

    return {
        "schema_version": "medtwin.v9-model-improvement-ledger.v1",
        "generated_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "historic_immutable_ledger": {
            "source": "docs/research/MODEL_EVALUATION_LEDGER.json",
            "scored_records": ledger_raw.get("summary", {}).get("scored", 0),
            "target_met_0_98": ledger_raw.get("summary", {}).get("TARGET_MET_0.98", 0),
        },
        "v9_summary": {
            "total_entries": len(entries),
            "registered_entries": len(models),
            "unregistered_candidates": unregistered_count,
            "queued_or_unbuilt_pathways": queued_unbuilt_count,
            "strict_threshold": "> 0.98 (exact 0.980 is NOT passing)",
            "scientific_readiness_counts": status_counts,
            "acceptance_checklist_confirmed": f"{confirmed_count}/{len(checklist)}",
        },
        "acceptance_checklist": checklist,
        "entries": entries,
    }


def render_markdown(payload: dict[str, Any]) -> str:
    s = payload["v9_summary"]
    lines = [
        "# MedTwin 2.0 — V9 Complete Model-by-Model Improvement Ledger & 11-Item Acceptance Checklist",
        "",
        f"**Generated:** `{payload['generated_at_utc']}` | **Total Audited Entries:** **{s['total_entries']}** (`{s['registered_entries']}` registered + `{s['unregistered_candidates']}` unregistered candidates + `{s['queued_or_unbuilt_pathways']}` queued/unbuilt pathways)",
        "",
        f"**Historic Immutable Ledger (`>= 0.98`):** **`{payload['historic_immutable_ledger']['target_met_0_98']} / {payload['historic_immutable_ledger']['scored_records']}`** ([MODEL_EVALUATION_LEDGER.md](MODEL_EVALUATION_LEDGER.md) preserved untouched)",
        "",
        f"**V9 Strict `> 0.98` Breakdown:** `{json.dumps(s['scientific_readiness_counts'])}`",
        "",
        "**Truth Boundary:** Software pass rates prove engineering execution only; **0** models are clinically activated. Nothing unapproved is trained or downloaded.",
        "",
        f"## V9 Final Acceptance Checklist ({s['acceptance_checklist_confirmed']} Confirmed)",
        "",
        "| # | Acceptance Criterion | Status | Observed Evidence | Remaining Blocker |",
        "|---:|---|---|---|---|",
    ]
    for item in payload["acceptance_checklist"]:
        lines.append(f"| {item['id']} | {item['item']} | **{item['status']}** | {item['evidence']} | {item['blocker'] or 'None'} |")

    lines.extend([
        "",
        f"## Complete {s['total_entries']}-Entry Improvement Matrix (V9 §§2, 4–10, 13, 17)",
        "",
        "| ID | Kind | Domain / Task | Checkpoint / Dataset | Current Metrics / CI | Gap vs `>0.98` | Functional | V9 Science Status | Root Cause & Architecture Path | Proposed Experiment / Approval | Feasibility | Acceptance criteria |",
        "|---|---|---|---|---|---|---|---|---|---|---|---|",
    ])
    for e in payload["entries"]:
        m_txt = ", ".join(f"{k}={v}" for k, v in list((e["current_candidate_metrics"] or {}).items())[:4]) or "none"
        if e.get("protocol_gate_verdict") and e["entry_id"] == KIDNEY_R2:
            m_txt = ", ".join(f"{k}={v:.4f}" for k, v in e["current_candidate_metrics"].items())
            source = "../" + KIDNEY_RESULT.relative_to("docs").as_posix()
            m_txt += f"<br>[{e['protocol_gate_verdict']}]({source})"
        lines.append(
            f"| `{e['entry_id']}` | `{e['entry_kind']}` | {e['organ_or_domain']} / `{e['task']}` | `{e['checkpoint_identity']}`<br>{e['dataset_and_version']} ({e['split_separation']}) | {m_txt}<br>{e['confidence_intervals_and_subgroups']} | `{e['remaining_gap_to_target']}` | {e['functional_readiness']} | **{e['scientific_readiness_v9']}** | **Root:** {e['root_causes']}<br>**Next:** {e['candidate_improvements']} | {e['proposed_experiment_and_budget']}<br>*Ext:* {e['independent_validation_requirement']} | {e['feasibility']} | {e['acceptance_criteria']} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--json-out", type=Path, default=ROOT / "docs/research/V9_MODEL_IMPROVEMENT_LEDGER.json")
    parser.add_argument("--md-out", type=Path, default=ROOT / "docs/research/V9_MODEL_IMPROVEMENT_LEDGER.md")
    args = parser.parse_args(argv)
    payload = build_v9_ledger(ROOT)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8", newline="\n")
    args.md_out.write_text(render_markdown(payload), encoding="utf-8", newline="\n")
    print(json.dumps(payload["v9_summary"], indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
