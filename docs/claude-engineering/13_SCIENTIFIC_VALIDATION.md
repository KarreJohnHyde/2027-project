# Strict scientific evaluation and >98% target

**Paths:** `backend/app/services/strict_targets.py`, `backend/tests/test_strict_targets.py`, `backend/tests/test_strict_gate_review_compat.py`, `docs/research/V9_MODEL_IMPROVEMENT_LEDGER.md`, `docs/validation/INDEPENDENT_EVALUATION_PROTOCOL.md`, `CALIBRATION_METRIC_CONTRACT.md`, `CALIBRATION_AND_ABSTENTION_PROTOCOL.md`, `ANATOMICAL_REGISTRATION_PROTOCOL.md`, `MULTIMODAL_PAIRING_PROTOCOL.md`, `LONGITUDINAL_FORECASTING_PROTOCOL.md`, `docs/reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md`. Read current policy and review receipts; historical review defects are regression candidates, not proof they remain open.

## Freeze before results
Register eligible task, dataset/version/hash, permitted use, independent patient/group IDs and counts (secure local), immutable split and prior exposure history, baseline, preprocessing, code commit, checkpoint, metric formula/unit/direction, required class and subgroup rows, coverage and refusal denominators, minimum sample sizes/power and CI method, thresholds, selection/calibration, independent reviewer and evidence hash. Never move test subjects into development or select threshold using test results. No repeated evaluation of a sealed one-time cohort without explicit authorization. Test-exposed cohorts are historical; new independent cohort needed for new claim.

## Target semantics
- Strict `>0.98` on eligible registered higher-is-better required normalized primary metrics, not >=. Exactly .98 fails. A point estimate above .98 with lower CI <=.98 is not strong evidence of robust target achievement; follow frozen protocol for formal pass and uncertainty status.
- Coverage `>0.98` of valid in-distribution inputs; incorrect refusal `<0.02` on that same valid denominator; unsupported/corrupt/OOD rejection measured separately. Require predeclared unsupported refusal bound (at least .98 where approved protocol specifies) and exact labelled counts/consistency. No accepting unsupported input to game coverage. No empty/vacuous denominator pass.
- For lower-is-better (TRE mm, HD95, volume error, ECE, Brier, false-positive rate, false alarms/hour, latency), freeze scientifically defensible direction, units, strict threshold and sample requirements. Do not demand >.98 of an error metric or invent a percentage equivalent. Non-comparable/not applicable/not evaluated does not count toward a universal target pass.
- Mandatory metrics cannot be marked inapplicable to hide poor performance. Require task core, supported classes, subgroups and all applicable mandatory metrics, no AUROC-only classifier pass, no rounded comparison, unknown units, duplicate evidence identities or re-freeze after outcome. A failing/missing mandatory row blocks aggregate; approval and rights independently required.

| Task | Required metrics to specify in protocol |
|---|---|
| Classification / multilabel | accuracy as appropriate, macro F1, precision, recall/sensitivity, specificity, AUROC/AUPRC, class/subgroup, confusion matrix and thresholds |
| Detection | AP50/mAP by IoU, sensitivity, FP and FN, small/rare class recall, localization error |
| Segmentation | Dice/IoU per organ/lesion/class, HD95 and boundary units, empty-mask outcomes, volume bias/MAE, small lesions |
| ECG/video/EF | macro F1/AUROC/class sensitivity, false alarms, EF MAE/limits as applicable |
| Clinical NLP/OCR | span/entity P/R/F1, field exact match, negation/temporality, OCR character/word error and source evidence |
| Tabular/survival | appropriate discrimination, calibration, Harrell C, integrated Brier vs baseline, censoring and subgroup |
| Calibration/OOD | ECE, Brier, NLL, reliability, selective risk, valid coverage, unsupported rejection |
| Registration | independently referenced landmark TRE mm, surface/shape metrics, laterality and uncertainty |
| Multimodal | paired comparison, incremental gain CI, missingness and subgroup, calibration |
| Longitudinal | horizon-specific error/calibration, temporal holdout, baseline, uncertainty and censoring |
| Software | correctness/contract tests, latency/throughput/resource constraints, security and recovery; NOT clinical accuracy |

## Regression tests of gate itself
Reproduce historic R1–R5 probes on current source before claiming fixed: mandatory metric omitted/inapplicable, AUROC-only pass, weak class metric, vacuous coverage/refusal, wrong denominator, unknown units, missing metric, duplicate JSON/evidence, test exposure, rights and freeze ordering. Add exact decimal boundary .98/.9800001, CI crossing, zero vs null, denominator zero, invalid counts, corrupted inputs, subgroup minimum N, reviewer independence. Validate against current `strict_targets.py` and approved protocol. Do not loosen standards to obtain green.

## Model ledger outputs
Per 60-entry baseline and new entries: current checkpoint/source, all task metrics and CIs, historical vs current cohort, sample count, status and gap, exact code commit, evidence URI, failed cases, remediation plan and reviewer. Preserve immutable `0/39` historical >=.98 ledger; current source 2026-12-04 says 0/60 all >.98. Reconcile future changes as new dated evidence. Avoid claiming >98% in every metric is guaranteed; report scientific limits and blocked requirements honestly. No clinical promotion from software tests alone; external and independent assessment, rights and owner approval required.
