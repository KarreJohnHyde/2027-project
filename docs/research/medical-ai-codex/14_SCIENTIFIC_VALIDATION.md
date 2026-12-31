# Strict >98% targets, external evaluation and error analysis

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Execute
Read and update the canonical V9 ledger without rewriting historical negative results. For each designated metric record definition, split, denominator, point estimate, interval, baseline, target and gap; strict >0.98 means 0.98 itself fails. Preserve per-class recall, precision, F1, Dice/IoU/AP and rejection performance; never average unrelated tasks as overall accuracy. For TRE, regression, survival and calibration set scientifically meaningful protocol-specific criteria. Distinguish independent cohort validation from local held-out or synthetic contract checks. Freeze code/data/model/thresholds before authorized held-out reads; log exposure once. New variants require fresh evidence if prior test influenced development.

## Done when
All entries have evidence or specific reason blocked; failed candidates retain receipts. Promotion requires matched artifacts, acceptance criteria, rights, independent review and explicit approval. Do not claim the aspiration is already achieved.

## Source directive scope (transcript lines 999–1035)

### WORK PACKAGE 08 — STRICT GREATER-THAN-98% OBJECTIVE

Maintain the owner's strict greater-than-98% target for every applicable primary medical performance metric.

Do not substitute overall accuracy for sensitivity, recall, F1, Dice, IoU or other required metrics.

- Do not apply a percentage-accuracy threshold to metrics for which it has no scientific meaning.

Complete all 15 existing training protocols under their applicable approval, compute and rights gates.

For every experiment:

- Freeze datasets and evaluation splits.

- Prevent data leakage.

- Record model and code hashes.

- Use reproducible seeds.

- Preserve original checkpoints.

- Implement atomic recovery.

- Record training curves.

- Perform independent evaluation.

- Report confidence intervals.

- Compare against baseline models.

- Preserve failed experiments.

- Record the exact remaining gap to the target.

Where greater than 98% is not scientifically feasible with the current evidence, document the cause and required data or methodology improvements. Never fabricate results or relax the target silently.

## Source directive scope (transcript lines 2326–2362)

### 11. STRICT SCIENTIFIC PERFORMANCE TARGET

Maintain the strict greater-than-98% objective for applicable primary performance metrics.

Measure:

- Accuracy.

- Balanced accuracy.

- Precision.

- Recall.

- Sensitivity.

- Specificity.

- F1.

- AUROC and AUPRC.

- Dice.

- IoU.

- Average precision.

- Unsupported-input rejection.

For regression, forecasting, registration and survival analysis, use scientifically appropriate error, calibration, discrimination and uncertainty metrics.

- Do not claim every metric is equivalent to accuracy.

Report per-class and per-organ results, confidence intervals, failure cases and independent validation outcomes.

Never fabricate results, weaken test criteria, exclude difficult cases without justification or report training-set performance as independent test accuracy.

## Source directive scope (transcript lines 3729–3751)

### 11. Strict performance programme

Maintain the strict greater-than-98% target for applicable primary medical performance metrics.

- Report actual results, not desired outcomes.

- Investigate every unmet metric using controlled experiments.

Do not:

- Contaminate held-out test data.

- Hide unsuccessful runs.

- Remove difficult examples without scientific justification.

- Substitute training accuracy for independent validation.

- Promote unqualified models.

- Apply percentage accuracy to incompatible regression or registration metrics.

- Maintain independent evaluation and clinically meaningful performance criteria.
