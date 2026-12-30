# MedTwin Codex execution pack

**Start:** [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md) and [21_CODEX_PROMPTS.md](21_CODEX_PROMPTS.md).

Installed location: `docs/research/medical-ai-codex/` relative to the selected Git worktree. This pack consolidates the supplied conversation and latest reported baseline. It does not implement models, acquire datasets, run training, approve protocols, or modify the existing 12 audit deliverables.

## Read order

- [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md)
- [01_BASELINE.md](01_BASELINE.md)
- [02_DATASET_INTEGRITY.md](02_DATASET_INTEGRITY.md)
- [03_KAGGLE_GITHUB_ACQUISITION.md](03_KAGGLE_GITHUB_ACQUISITION.md)
- [04_CSV_TABULAR_AND_SPLITS.md](04_CSV_TABULAR_AND_SPLITS.md)
- [05_IMAGING_DATA_PREPARATION.md](05_IMAGING_DATA_PREPARATION.md)
- [06_REPORT_NLP_OCR.md](06_REPORT_NLP_OCR.md)
- [07_BIOMEDBERT_PHASE2.md](07_BIOMEDBERT_PHASE2.md)
- [08_ORGAN_MODELS_AND_TRAINING.md](08_ORGAN_MODELS_AND_TRAINING.md)
- [09_2D_SCAN_LOCALIZATION.md](09_2D_SCAN_LOCALIZATION.md)
- [10_3D_BLENDER_REGISTRATION.md](10_3D_BLENDER_REGISTRATION.md)
- [11_MULTIMODAL_META_AI.md](11_MULTIMODAL_META_AI.md)
- [12_HISTORICAL_COMPARISON.md](12_HISTORICAL_COMPARISON.md)
- [13_PREDICTIVE_FORECASTING.md](13_PREDICTIVE_FORECASTING.md)
- [14_SCIENTIFIC_VALIDATION.md](14_SCIENTIFIC_VALIDATION.md)
- [15_APPLICATION_INTEGRATION.md](15_APPLICATION_INTEGRATION.md)
- [16_LIVE01_DEPLOYMENT.md](16_LIVE01_DEPLOYMENT.md)
- [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md)
- [18_VERIFICATION_AND_COMMITS.md](18_VERIFICATION_AND_COMMITS.md)
- [19_EXECUTION_QUEUE.md](19_EXECUTION_QUEUE.md)
- [20_REPORT_TEMPLATE.md](20_REPORT_TEMPLATE.md)
- [21_CODEX_PROMPTS.md](21_CODEX_PROMPTS.md)
- [22_AGENTS_ADDENDUM.md](22_AGENTS_ADDENDUM.md)
- [archive/SOURCE_TRANSCRIPT.md](archive/SOURCE_TRANSCRIPT.md)

## Use
Open the actual medical AI worktree in Codex. Start with MASTER in the prompts file; use a focused workstream prompt when needed. Reconcile local evidence and respect all gates. Do not replace root AGENTS.md or duplicate canonical registries. The archived source is reference only.

## Installation
Use the accompanying standalone installer or copy this directory into the intended checkout. The installer verifies Git root and refuses conflicting existing files, skips byte-identical files, does not switch branches or commit/push. For the reported medical-AI worktree, pass its actual root instead of the default `D:\project` after checking Git worktree ownership.
