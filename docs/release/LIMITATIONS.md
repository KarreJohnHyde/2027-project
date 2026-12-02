# Research limitations

The software has no clinical-release authorization. Internal saved research evaluations, synthetic tests and a source-header coordinate transform establish different things; none substitutes for independent clinical validation.

- A mask-derived mesh is a predicted surface on its own source grid. `SOURCE_FRAME_VERIFIED` checks coded geometry and source binding, not independently measured anatomical accuracy. It does not establish registration to a separate atlas.
- Reference anatomy remains generic L1 anatomy. Unreviewed source-label mappings do not become clinician-confirmed localization.
- GLB export uses the existing mesher's bounded sampling and 0.01 mm spacing-grid rounding; small structures may have no extracted surface.
- Paired comparisons check declared patients, source hashes, time windows, leakage and missing-input masks. Real identities, independent labels, endpoint validity and scientific suitability still require review. Predictions and disagreements are preserved; no new encoder/fusion model is fitted.
- Existing persistence/linear forecasts remain research baselines with chronological backtests and explicit refusals. No validated prognosis, calibrated prospective interval or new EEG disease capability is asserted.
- Unknown rights, missing checkpoints, unsupported inputs and insufficient histories stay blocked. A legal code licence, permitted dataset, reproducible experiment and clinical approval are separate requirements.
