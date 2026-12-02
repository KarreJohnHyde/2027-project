# Anatomical registration evidence protocol

Current status: **UNVALIDATED**. Preserve generic L1 visualization and eligible masks/surfaces in native source coordinates. `PREDICTIVE_ANATOMY_UNVALIDATED` remains the future-geometry state.

L2 requires immutable source/target frame identities, source hashes, spacing/orientation/affine, organ/protocol compatibility, target atlas version/rights, transform convention/units and independently reviewed real landmark or segmentation references. For repeat-patient comparisons require verified same-patient identity and examination dates. An arbitrary coordinate-frame string and two-account manifest approval are insufficient.

Preregister transform family and anatomical plausibility limits. Separate fitting and held-out references by identity and coordinates; reject duplicate/reused/nonfinite/degenerate points, insufficient spatial support, unknown spacing, invalid orientation, reflections/scaling/shear where rigid registration is required, and unsupported extrapolation. Store the exact immutable transform, inverse and source/target geometry with every evaluation.

On real held-out labelled data report mean, median, p95 and RMS TRE in millimetres, reference uncertainty, per-landmark/outlier results, unacceptable outlier fraction, surface metrics where appropriate, inverse consistency and failure/refusal rate with denominators and uncertainty. Assess laterality, organ plausibility and scan/atlas coverage independently. A low mean alone cannot conceal severe local failures.

Synthetic phantoms test arithmetic and refusal paths only. They must retain L1 and may expose `registration_quality_passed` as a mathematical result while real registration eligibility remains false. No patient marker or exported L2/L3 claim may be inferred from synthetic near-zero TRE. Source-native surfaces remain available independently.

Retain every prior mapping evaluation and its original evidence identity. The verified repair reuses the mapping row and appends case-scoped evaluation history; its first reevaluation snapshots every legacy finding field and any mapping row without inventing missing manifests/actors. Previously deleted history cannot be reconstructed. Concurrent evaluation and additive SQLite/PostgreSQL migration are covered by synthetic tests. The encrypted local rehearsal and post-activation comparison preserve every original column and all 821 rows; this does not prove off-host recovery. The local development runtime is active on the repair after complete combined-source checks; clinical registration remains UNVALIDATED.

The coordinate evaluator reports declared-unit mean/median/p95 error, outlier fraction and numerical round-trip error. The last measure checks arithmetic with the same fitted transform/inverse; it is not independent inverse-registration validation. These mathematical results never clear the real-reference gate or change `PREDICTIVE_ANATOMY_UNVALIDATED`.
