# Training and independent validation plan

Freeze the task, target labels, source version, exact rights, authoritative subject grouping, preprocessing, split hashes and compute budget before a real experiment. Select checkpoints on validation only. Reserve patient/site-separated external data that have not been inspected during development.

For spatial tasks, retain native geometry and predictions for independent metric recomputation. Report per-case/class support, missing/corrupt cases, Dice/IoU and eligible physical distances with explicit empty-mask policies. For reports, require independent full-page transcription/field references. For signals, preserve actual rates/leads/units and subject splits. For forecasts, require actual chronological future outcomes and simple-baseline comparisons.

Optimization and software tests must not promote registry activation or imply improved medical accuracy. The supplied report/image regression has no independent gold; its success count measures processing and source integrity only. No tuning or retraining on those inputs was performed.

See [the report reference protocol](../clinical/DOCUMENT_AND_BIOMARKER_EXTRACTION_GOLD_STANDARD.md) and [research reproducibility](../release/REPRODUCIBILITY.md).
