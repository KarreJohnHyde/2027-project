# Dataset sources and preparation contracts

The proposed anatomical baseline is pinned to [TotalSegmentator CT Dataset v2.0.1, publisher record 10047292](https://zenodo.org/records/10047292). The record identifies `Totalsegmentator_dataset_v201.zip` and publisher MD5 `fe250e5718e0a3b5df4c4ea9d58a62fe`. Do not silently substitute v3, a source-code repository, or a mirror.

`dataset_registry/profiles/totalsegmentator-v2.0.1.json` defines compact single-organ tasks. This profile is not a training authorization. The adapter verifies coded 3D millimetre geometry, binary labels, patient-level splits, content leakage, source hashes and, when supplied, the publisher archive. Original CTs and masks are never rewritten.

`ml_training/manifest_tables.py` exports ten stable CSV views from a canonical inspected manifest: dataset inventory, file integrity, cases, labels, splits, preprocessing, training runs, model evaluation, assets and provenance links. The generated `tables.json` records hashes, schema version and null semantics. Without an execution record, processing is `NOT_RECORDED` and no experiment rows are invented. Supply `--execution <execution.json>` to export recorded runs/metrics after exact manifest-file, dataset-version, case, patient and label bindings pass. Undefined scores remain empty with an explicit state. Pipeline declarations do not imply that normalized arrays were serialized or hashed.

Public-minimized export hashes identifiers and removes paths; it remains subject to privacy and rights review because hashes may be linkable. Full canonical manifests and original patient/group mappings stay in approved private research storage.

Existing dataset sources and authorizations remain in `dataset_registry/tasks.json`. No additional dataset was downloaded by this implementation.
