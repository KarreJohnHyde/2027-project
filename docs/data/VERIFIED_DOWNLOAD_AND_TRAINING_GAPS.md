# Acquisition and training gap reconciliation

No dataset was downloaded or real model retrained by the November 2026 optimization pass. A publisher's stated sample count is not a measured local inventory, and a present file is not legal authorization.

`dataset_registry/tasks.json`, `model_registry/models.json` and `rights_registry/resources.json` retain their existing states. The exact TotalSegmentator adapter is `ml_training/totalseg.py`; its publisher archive, extracted-file integrity, authoritative patient mapping and independent registry rights gates remain mandatory.

`scripts/archive_audit_and_extract.py` rejects unsafe archive paths/collisions and verifies extracted/duplicate content. Its read-only audit is separate from extraction. Existing private originals must never be passed to a move-based storage API; private test ingestion first makes an owned disposable copy.

Missing/unsupported cohorts, genuine paired/longitudinal labels, external holdouts, reviewed weights and adequate compute remain research gates. Synthetic tests do not close them. See [dataset acquisition instructions](../release/DATASET_SOURCES.md) and [release blockers](../release/RELEASE_BLOCKERS.md).
