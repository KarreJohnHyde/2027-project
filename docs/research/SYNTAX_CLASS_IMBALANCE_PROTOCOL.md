# SYNTAX class-imbalance experiment: design (22 November 2026)

**Protocol:** `docs/validation/protocols/arcade-syntax-class-imbalance-v1.json`.

**State:** `DESIGN_APPROVED_RUN_NOT_APPROVED`. The owner approved the design. GPU runs need a separate approval of the budget, and they start only after the polyp v2 run finishes. Nothing in this protocol registers or promotes a model.

## What the investigation found

All findings use training and validation data only. The held-out test split was not opened.

| Question | Finding | Evidence |
|---|---|---|
| Class and pixel frequency | Background is 96.95 % of training pixels. Segment `"10"`: 21 of 1,000 images, 0.26 % of foreground pixels. `"16c"`: 31 images, 0.41 %. The most frequent segment, `"6"`, has 536 images and 9.8 %. `"10a"` has one image, so it cannot be learned from this data. | `artifacts/ops-staging/syntax-train-class-frequency-20261122.json` |
| False negatives | Every validation image with `"10"` (21) or `"16c"` (16) is a false negative: the segment is never predicted | `docs/research/SYNTAX_SEGMENT_SUPPORT_2026-11-22.md` |
| False positives | None for either segment, because it is never predicted at all | same |
| Neighbour confusion | `"10"` reference pixels: background 78 %, segment `9` 11 % (the neighbouring branch). `"16c"`: background 69 %, segment `4` 21 %. | same |
| Ontology, preprocessing, output channels | 26 output channels (25 segments plus background). Checkpoint class order matches the record. 512 × 512 greyscale, with the same standardisation at training and serving. | consistency checks in the protocol |
| What the trainer can do now | An unweighted `DiceCELoss` with uniform sampling. There is no class weighting and no sampler option yet. | `ml_training/segment.py` |

## Design in brief

- **Test split:** the 300-image test split is **test-exposed**, because the baseline was already evaluated on it. It decides nothing.
- **Validation split:** validation is split deterministically by near-duplicate group:
  - `select` (99 images): selection;
  - `confirm` (101 images): one acceptance evaluation per frozen candidate.

  Supports in confirm are small: 10 images for `"10"` and 9 for `"16c"`.
- **Arms:**
  - A0: retrain with the baseline recipe;
  - A1: cross-entropy weighted per class, with weights fixed in advance, such as 3.77 for `"10"` and 3.02 for `"16c"`;
  - A2: class-aware oversampling, with factors 2.48 and 2.04;
  - A3: A1 and A2 together.
- **Runs:** stage 1 is one seed per arm. Stage 2 is two more seeds for the winner and for A0. At most 8 runs, about 2.6 GPU hours, up to about 4 hours with heat pauses. Every run uses the current guard limits.
- **Acceptance on confirm, fixed before any run:**
  - each segment predicted on at least 5 of its confirm images;
  - mean per-image Dice of at least 0.20, with a positive lower bound of the paired, group-bootstrap 95 % interval against the baseline.

  Guards:
  - false positives on at most 10 % of images without the segment;
  - overall foreground Dice not more than 0.01 below the baseline;
  - no drop of more than 0.05 on any of the 10 most frequent segments.

  A failure is recorded as `FAILED_DECLARED_TARGET`, and nothing is retuned afterwards.
- **Target:** 0.98 is not a meaningful target here, with 9 or 10 images and a baseline of 0.000, so the protocol states `NOT_COMPARABLE_TO_98_PERCENT` and uses the gate above.

## Before any run

1. Add trainer options to `ml_training/segment.py`, each with unit tests: per-class cross-entropy weights, class-aware sampling and the validation partition.
2. Write an evaluation script that applies the protocol's selection and acceptance rules to stored validation predictions.
3. Get the owner's approval of the run budget.
