# Dataset and checkpoint availability boundaries

Canonical declarations are `dataset_registry/tasks.json` and `model_registry/models.json`; exact operation permissions and evidence live in `rights_registry/resources.json`. These are independent concepts: declared model, present artifact, checksum match, allowed research operation, task-matched evaluation and clinical approval.

`scripts/verify_project_readiness.py` can perform an operator-scoped resource audit. It must not recursively inspect private cohorts, auto-download replacements, clear rights from a display name or treat stale reports as current installation measurements.

The optimization pass creates no medical weights and activates no model. Missing ClinicalBERT/other NLP, detector, volume, paired or forecast artifacts remain unavailable through existing gates. Owner-supplied documents are development regression inputs, not authorized training labels or independent benchmark truth.

See [acquisition gaps](../data/VERIFIED_DOWNLOAD_AND_TRAINING_GAPS.md), [model cards](../release/MODEL_CARDS.md) and [release blockers](../release/RELEASE_BLOCKERS.md).
