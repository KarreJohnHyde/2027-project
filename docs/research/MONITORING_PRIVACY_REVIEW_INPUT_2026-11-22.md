# Input for the privacy review of model monitoring (22 November 2026)

**Status:** `ml_training/model_monitoring.py` stays **disabled by default** and **unconnected** to user uploads, serving or any data source. Nothing here is a privacy approval. This is the factual input for the separate review the owner required before monitoring touches real data.

**Evidence:** every statement below is pinned by a test.
- `scripts/tests/test_model_monitoring.py`: 67 cases, the intended behaviour.
- `scripts/tests/test_model_monitoring_limits.py`: 43 cases, the known limitations and opt-in L1/L2/L4 mitigations. A future fix must update this document together with those tests.

## What the module already guarantees

| Property | Mechanism |
|---|---|
| No raw inputs, rows, per-case scores, group keys or input hashes are stored | Records hold aggregates only. A record's size does not grow with the number of rows. |
| No small reference cells | Bins with fewer than 5 members are merged into a neighbour |
| A reference needs support and comes from development data | At least 200 observed values per feature. Training or validation split only; the test split is refused. |
| Malformed inputs are refused before anything is computed | Non-numeric, boolean, NaN or infinite values, and malformed rows |
| No automatic action | Drift gives advice only, with `automatic_action: NONE`. Rollback is a human lifecycle step that restores the previous research pointer byte for byte; serving never reads that pointer. |
| Tampering inside the store is detected | Hash-chained audit log; `record_sha256` checked on every load |

## Known limitations, each pinned by a test

| # | Limitation | Evidence (test) | Consequence | Options for the review |
|---|---|---|---|---|
| L1 | **Default identifier detection is by field name; neutral names require the opt-in allow-list.** Updated 2026-11-23: `pid`, `subject_no`, `nhs_number`, `abha_number`, `case_no`, `encounter`, `record_number`, `visit_no`, `serial`, and `pin` are now refused by default, and `allowed_features` / `allowed_features_for_model(model_id)` enforce per-model declared feature allow-lists when passed. Neutral names (`x1`, `col_a`) are still accepted if `allowed_features` is omitted. | `test_identifier_names_that_are_refused`, `test_known_limitation_neutral_names_require_allowlist_or_numeric_id_guard`, `test_opt_in_allowlist_and_numeric_identifier_guard_block_neutral_name_ids`, `test_allowed_features_for_model_reads_registered_envelope_and_image_summary` | Omitting `allowed_features` could still accept a neutral-named identifier column | Mandate `allowed_features=allowed_features_for_model(model_id)` in any future approved monitoring workflow |
| L2 | **A numeric identifier under a neutral name is accepted unless opt-in guards are enabled.** Updated 2026-11-23: passing `reject_id_like_integers=True` refuses high-cardinality near-unique large integer columns (`NUMERIC_IDENTIFIER_SUSPECTED`); default remains off for backwards compatibility with synthetic tests. | `test_known_limitation_a_numeric_identifier_under_a_neutral_name_is_accepted_without_opt_in_guards`, `test_opt_in_allowlist_and_numeric_identifier_guard_block_neutral_name_ids` | Record-number ranges could be stored if both `allowed_features` and `reject_id_like_integers` are omitted | Mandate both `allowed_features` and `reject_id_like_integers=True` before any real-data approval |
| L3 | **A decile edge can equal one person's exact value.** With 201 values, every edge is an observation; 6 significant digits keep ages and laboratory values exact. | `test_known_limitation_a_decile_edge_can_equal_an_individual_observed_value` | An edge discloses one individual's value, though not who it belongs to | Coarser rounding per feature, or edges snapped to a fixed clinical grid declared with the model |
| L4 | **Window shares can single out one input unless opt-in suppression is enabled.** Updated 2026-11-23: passing `suppress_small_counts=True` masks `0 < count < 5` to `out_of_envelope_share=None` + `out_of_envelope_suppressed="<5"` while preserving `OUT_OF_ENVELOPE_INPUTS`; default remains exact share. | `test_small_cells_are_merged_in_references_and_opt_in_suppression_masks_singling_out_window_shares` | Combined with a window's time span, one unusual event is identifiable when `suppress_small_counts=False` | Mandate `suppress_small_counts=True` or larger minimum windows before any real-data approval |
| L5 | **Quasi-identifiers are allowed by design** (age, sex, rare values). Only small reference cells are protected. | Behaviour of `build_reference` | Rare combinations are not checked, because features are summarised one at a time | Keep reports per feature, never cross-tabulated; record this in the privacy assessment |
| L6 | **Reference provenance is asserted, not verified.** The split and manifest hash are whatever the caller declares. | `test_known_limitation_reference_provenance_is_asserted_by_the_caller_not_verified` | A reference could be mislabelled as training data | Build references only through a script that reads the manifest itself and records its hash |
| L7 | **Duplicated rows are not detected.** 50 people repeated five times pass the 200-value minimum. | `test_known_limitation_duplicated_rows_are_not_detected_in_a_reference` | Effective support can be far below the stated `observed` count | Count distinct sources (case or group ids) through the building script, without storing them |
| L8 | **A wholly replaced store still verifies.** The chain proves internal consistency only. | `test_known_limitation_a_wholly_replaced_store_still_verifies` | Same limit as the lifecycle log | Keep the latest event hash somewhere separate, for example in the execution ledger |
| L9 | **Single writer, no file locking** | By design (documented in the module) | Concurrent writers could interleave appends | One writer process, or an OS file lock, before any scheduled use |

## Out of scope until the review

- Any connection to user uploads, reports or live inputs.
- Any serving-side collector.
- Any shadow runner.
- Turning the policy's `enabled` flag on for a real model.
