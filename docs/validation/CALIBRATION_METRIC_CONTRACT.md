# Calibration metric contract (ECE)

Written 26 November 2026 after the META-01–14 audit. Pinned by `scripts/tests/test_calibration_metric_contract.py`.

## The four existing implementations

They are not interchangeable. A historical ECE keeps the definition it was computed with and must never be relabelled as another one's equivalent.

| Implementation | What is binned | Compared against | Bins (default) | Bin rule | Empty bins | Weight |
|---|---|---|---|---|---|---|
| `backend/app/services/calibration_service.py` `compute_expected_calibration_error` | top-label confidence | correctness (0/1) | 10 | right-closed; the first bin is `[0, 1/B]` | skipped | share of samples |
| `ml_training/classify.py` `expected_calibration_error` | top-label confidence (`max` of the class probabilities) | correctness | **15** | right-closed `(low, high]`; exactly 0 is dropped (impossible for a top label) | skipped | share of samples |
| `ml_training/ecg.py` `ece` | positive-class probability (per label) | outcome rate | 10 | **left-closed** `[low, high)`; the last bin includes 1 | skipped | share of samples |
| `ml_training/tabular.py` `ece` | positive-class probability | outcome rate | 10 | right-closed (`digitize(right=True)`); 0 in the first bin, 1 in the last | skipped | share of samples |

## Pinned differences (known inputs)

- **Definition:** for binary predictions `p = [0.3, 0.7]`, `y = [1, 1]`:
  - positive-class ECE = 0.5;
  - top-label ECE = 0.2.
- **Boundary:** `p = [0.1, 0.15]`, `y = [0, 1]`, 10 bins: right-closed gives 0.475, left-closed gives 0.375.
- **Bin count:**
  - top-label confidences 0.62 (correct) and 0.68 (wrong) give 0.15 at 10 bins and 0.53 at 15 bins;
  - random data can hide this, because ECE equals mean confidence minus accuracy whenever every bin is overconfident.
- **Agreement:** top-label implementations agree when the bin counts match, and binary implementations agree when no value lies exactly on an interior edge.

## Contract for new code and new reports

1. **Name the variant.** Every reported ECE carries:
   - `definition`: `top_label` or `positive_class`, and for multilabel the label;
   - `bins`;
   - `bin_rule`: `right_closed` or `left_closed`;
   - `weighting`: `sample_share`;
   - `empty_bins`: `skipped`.
2. **Reference implementation:** use `calibration_service.compute_expected_calibration_error` (top-label, right-closed, 10 bins).
   - For positive-class reliability, pass the class probability as confidence and the outcome as correctness, and record `definition: positive_class`.
3. **Comparability:** two ECE values are comparable only if all the fields in point 1 match.
4. **Context:** report ECE together with Brier score and negative log-likelihood. ECE alone depends on binning.
5. **No retrofitting:**
   - trainer files are not edited to change their ECE (that would change their resume identity and their recorded results);
   - a future migration is coordinated with Codex and recomputes values under the new definition alongside the old ones, never replacing them.
