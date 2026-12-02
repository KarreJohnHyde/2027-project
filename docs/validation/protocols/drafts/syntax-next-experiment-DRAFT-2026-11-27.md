# DRAFT (not registered, not authorised): SYNTAX seed-variance replication, then one method comparison

- **Status:** draft for owner review. No run is authorised.
- **Confirmation half:** stays sealed. It is preserved by the owner's decision of 27 November 2026, and its one-time use is reserved for a candidate that passes this draft's pre-confirmation conditions under a registered protocol.
- **Basis:** `docs/validation/protocols/evidence/syntax-rootcause-2026-11-27.md`.

## Part A: seed-variance replication (two runs)

**Question:** is A3's select-half advantage over A0 larger than the seed-to-seed variation of the same recipe?

- **Runs:**
  - A0 recipe, seed 20261123;
  - A3 recipe, seed 20261123.
- **Unchanged:** trainer (`ml_training/segment.py` SHA-256 `ccdc22f1…`), partition, select half, arms, stopping rule (40 epochs, patience 10), the 0.01 floor and the guard limits.
- **Paired with:** the stage-1 runs of the same recipes (seed 20261122).
- **Primary measure:** floored target-segment primary (mean Dice of segments 10 and 16c) on the select half, as in stage 1.
- **Secondary measures (descriptive):**
  - missed-as-background share and wrong-segment share for 10, 16c, 16a, 16b and 12b;
  - mean foreground Dice per image;
  - false-positive image shares.
- **Decision rule, fixed before the runs:**
  - A3's advantage counts as replicated only if A3 exceeds A0 in floored primary at **both** seeds.
  - The reported seed-to-seed range of each recipe is the measured variance, two values per recipe, stated as such. It is not a confidence interval.
  - If A3 does not exceed A0 at seed 20261123, record `NOT_REPLICATED`, and Part B starts from the A0 recipe.
- **Resources:**
  - about 22 guard minutes per run on mains power (A1 and A2 measured 21.6). A3 on battery took 32.2.
  - Admission at 1.15 × 2 × 22 ≈ 51 minutes; a proposed cap of 60 guard minutes, 2 runs, GPU only under `gpu_guard` with its unchanged limits, on mains power only.
- **Never opened:** the confirm half and the test split.

## Part B: one method comparison (only after Part A; a separate registration)

**Hypothesis (untested):** most rare-segment error is missed thin distal vessels. A centreline-aware term on the binary vessel channel should therefore raise rare-segment recall without changing labelling. The term is a soft skeleton-recall or clDice-style loss, added to the Part A winner's recipe.

- **One variable:** the added term with a fixed weight, chosen before the runs. No tuning on the select half beyond what the registered protocol states.
- **Seeds:** two (20261122, 20261123), against the Part A runs of the same recipe as baseline.
- **Primary:** floored target-segment primary.
- **Pre-declared mechanism check:** the missed-as-background share for segments 10 and 16c must fall at both seeds. If the primary rises without it, the result is reported as unexplained.
- **Guards (unchanged from stage 1):**
  - false-positive image share;
  - foreground Dice per image within −0.01 of baseline;
  - top-10 segment drop of at most 0.05.
- **Resources:** about 4 runs × 22 minutes, with a cap of 110 guard minutes, all to be registered separately.
- **Conditions before any confirmation proposal:** the select-half analogue of every registered confirm criterion must be met at both seeds. Only then would Claude Code ask the owner to authorise the one-time confirm evaluation.

## Independent evaluation requirements (both parts)

- A protocol freeze with hashes of the protocol, trainer, manifest and partition before any run.
- An independent review of the protocol before registration, under the owner's review-independence decision of 26 November.
- All runs, including failures and interruptions, kept and counted. Write-once decision records.
- No promotion. Not clinical evidence. The task-specific 0.20 Dice gate is not comparable to the > 98 % objective, which stays unmet.

## Not proposed now, and why

- **Focal or Tversky losses:** these reweight the same imbalance that A1 and A2 already addressed; the evidence shows a shift between error kinds, not a gain.
- **Hierarchical vessel-then-branch labelling:** plausible for the confusion between sibling branches, but a larger change. It belongs after Part A shows how large the noise is.
- **nnU-Net or transformer architectures, and transfer learning:** larger compute and new code paths; no evidence yet that capacity is the limit.
- **Anatomically constrained post-processing:** can be prototyped offline on stored predictions without training, as a separate descriptive study. It cannot select a candidate on the same select half without a registered rule.
- **Segment 10a:** 1 training image; not learnable from these data whatever the method.
