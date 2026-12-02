# MedTwin 2.0 research code expansion

This is a local implementation packet, not a published release or a clinically validated product. The current execution record is [the expansion report](../implementation/2026-11-16/CODEBASE_EXPANSION.md).

- Anatomy publication validates binary headers, supports retry and has deterministic CI geometry fixtures.
- Stored volumetric predictions can be viewed in verified source-header RAS coordinates and exported as labelled GLB derivatives, with explicit transforms and source/model/mask provenance. Picking a native-frame surface links back to its source slice.
- TotalSegmentator CT Dataset v2.0.1 has a single-organ adapter, exact release profile, explicit patient mapping and original-archive/file-integrity verification. CT U-Net preprocessing records the network-to-native transform and restores categorical predictions to the native grid.
- Native-grid held-out segmentation evaluation includes eligible physical surface distances and patient bootstrap intervals. Empty or unsupported metrics remain undefined.
- Validation Center accepts predeclared paired binary benchmark protocols, preserves missing modalities and disagreement, and compares the same held-out cases.
- Case reports can export stable private annotation snapshots. Independent correction decisions remain separate from original evidence and do not automatically authorize training.
- Rights inventory/schema, CSV manifest views and strict allowlisted release audit/bundle tools are available. Existing privacy, account, checkpoint and commercial-use gates remain enabled.
- The engineering-playbook follow-up adds strict chronological baseline evaluation in Validation Center and offline CLI, source-bound work-order evidence verification, and archive collision/content-verification corrections. See [the playbook implementation contracts](../implementation/playbook/README.md). These changes do not activate patient forecasting or clear research/release gates.

No existing user database, upload, model checkpoint or historical evaluation was replaced. No new real-data training, hosted publication or clinical activation is claimed.
