# SYNTAX A0 versus A3 second-seed replication: protocol for owner review

**State:** `DRAFT_FOR_OWNER_REVIEW`. Preparation was approved by the owner on 27 November 2026; **execution is not approved**.

No run may start until all of these hold:
1. this protocol is reviewed;
2. the owner explicitly approves its budget;
3. BiomedBERT and any competing workload have finished;
4. the laptop is on mains power;
5. the memory and thermal admission checks pass.

Stage 1 stays closed. Its records (`stage1-decision.json`, `stage1-outcome.json`) are not touched, and its unused guard minutes are not used.

## Authorisation summary (the items the owner asked to see before any request; details in the sections cited)

| Item | Value |
|---|---|
| Expected clean-run duration | 21.6 guard minutes per run on mains (measured for A1 and A2); 43.2 for both runs (§6) |
| Conservative estimate | 50.6 minutes with the 1.15 multiplier. Not a maximum: a late interruption plus a replacement could reach 64.8 (§6) |
| Hard budget | at most 60 guard minutes and at most 3 runs, counting every session, aborted ones included (§6) |
| Power | mains only; a run on battery is refused at admission (§6) |
| Runs authorised | 2: A0 and A3, plus at most 1 replacement, and only after a separate owner approval (§6, §7) |
| Interruption accounting | every guard session counts; an interrupted run is recorded and never resumed; a replacement needs approval and must fit the cap (§6, §7) |
| Configurations | identical except the arm: same trainer and imbalance hashes, command, data, partition and guard (§2, §3) |
| Seed | 20261123, declared now; it is unused (§2) |
| Success criterion | A3's floored target-segment primary > A0's at seed 20261123 is recorded as `DIRECTION_REPLICATED_AT_2_SEEDS` (§4) |
| Inconclusive rule | either run excluded (guard stop, non-finite loss, crash, interruption without an approved replacement) gives `INCONCLUSIVE`, and the experiment ends (§4, §7) |
| Limitations | two seeds show direction only: no interval, no statistical robustness and no medical accuracy. The confirmation half stays sealed, and A3 is not promoted (§1, §9) |

## 1. Research question and hypothesis

**Question:** does A3's select-half advantage over A0 at seed 20261122 persist at a second, predeclared seed?

**Hypothesis:** H1 is that A3's floored target-segment primary exceeds A0's at seed 20261123. H0 is that it does not.

**What two seeds can and cannot show:**
- Two seeds can show a consistent direction, or expose that the stage-1 difference does not persist.
- They cannot establish statistically robust reproducibility, an effect size with an interval, or independent medical accuracy.

## 2. Configurations (identical except the arm)

| | Baseline | Intervention |
|---|---|---|
| Arm | A0 (`A0_baseline_retrain`: recipe unchanged) | A3 (`A3_weighted_and_sampled`: per-class CE weights and class-aware sampling, as registered) |
| Seed | 20261123 | 20261123 |
| Trainer | `ml_training/segment.py` SHA-256 `ccdc22f1def70bf77cf1c06793990e3e0550f1ed7f570c1e2132a308bf0381a8` | same |
| Imbalance logic | `ml_training/segment_imbalance.py` SHA-256 `87ac7e8103fc0905375929f943e4000d5414e0b6b8729c18fef0640858b82f14` | same |
| Command | the stage-1 command unchanged: `monai_unet`, 512 px, 40 epochs, lr 1e-3, batch 8, 4 workers, 2 threads, CUDA, baseline augmentation | same |
| Initialisation | from scratch (`monai_unet`, seeded; no checkpoint is loaded) | same |
| Guard | `ml_training.gpu_guard`, 77/70 °C, duty 20/5 s, VRAM fraction 0.75 | same |

- **Seed status:** 20261123 was the planned stage-2 seed. Stage 2 was cancelled, and no run folder with this seed exists, so the seed is unused.
- **Paired stage-1 runs:** A0-s20261122 (`f59c733a…`; ran on the original trainer, see §8) and A3-s20261122 (`ca3f87e2…`).

## 3. Data, split and partition identity

- **Data:** ARCADE SYNTAX (CC0 1.0). Samples manifest SHA-256 `02e870913595492ef2591a249c227e1376a3ae404ef8b477725f870d5fe8602a`, which is also each run's `split-manifest.csv`.
- **Splits:** train 997 images (after 3 cross-split duplicates are excluded) and validation 200, partitioned into select 99 and confirm 101. The 300-row test split is never opened.

**Critical: the partition is a function of the protocol ID.**
- `half_of(protocol_id, group_id)` = sha256(`protocol_id:group_id`) mod 2.
- A replication registered under a new protocol ID would silently re-partition the validation images, moving some of the sealed confirmation images into the select half.
- The replication must therefore run under protocol ID **`arcade-syntax-class-imbalance-v1`**.

**Registration route (recommended):** a separately approved **amendment 7** to the same protocol file.
- It is labelled as a new experiment ("seed replication").
- It has its own ledger folder: `artifacts/development/syntax-seed-replication-v1/`.
- It has its own budget and its own decision records.
- It leaves every stage-1 record unchanged.

**Why not a new protocol file:** it would need an explicit, hashed copy of the select-half membership, and a check that its partition equals stage 1's.

## 4. Endpoints

**Primary:** the floored target-segment primary per run, exactly as registered. That is the mean select-half Dice of segments 10 and 16c, floored to 0.01, at the selected epoch, with selection by the stage-1 key (floored primary, then mean foreground Dice per image).

**Secondary (descriptive, reported for both seeds and both arms):**
- the unfloored primary;
- vessel Dice and mean foreground Dice per image;
- the root-cause shares for segments 10, 16c, 16a, 16b and 12b (correct, missed as background, labelled as another segment), from `scripts/syntax_rootcause_analysis.py`;
- image-level true-positive, false-positive and false-negative counts and false-positive shares for 10 and 16c;
- per-segment Dice.

**Interpretation, fixed before the runs:**

| Outcome at seed 20261123 | Recorded as |
|---|---|
| A3's floored primary > A0's | `DIRECTION_REPLICATED_AT_2_SEEDS`: consistent at two seeds, not statistically established |
| Equal, or A3 lower | `NOT_REPLICATED`: the stage-1 advantage is within or below seed variation |
| Either run excluded (§6) | `INCONCLUSIVE` |

- **Seed variation:** each recipe's two values are reported as the observed range of two seeds, never as a confidence interval.

## 5. Stopping rules (unchanged from stage 1)

A run stops at:
- epoch 40, which is the maximum;
- a non-finite loss;
- a guard stop;
- 10 epochs without improvement of the floored select primary (patience 10).

Nothing is extended or shortened after seeing results.

## 6. Compute budget and accounting

### Measured runtimes (guard wall minutes, including initialisation, validation and duty pauses)

| Run | Trainer | Power | Epochs | Guard minutes |
|---|---|---|---|---|
| A1-s20261122 | corrected | mains | 40 | 21.6 |
| A2-s20261122 | corrected | mains | 40 | 21.6 |
| A3-s20261122 | corrected | **battery**, GPU power-limited | 40 | 32.2 |
| A0-s20261122 | **original**: validation workers respawned each epoch; resumed once | mains | 30 (early stop) | 65.2 |

- **Not yet measured:** A0's recipe on the corrected trainer and on mains power. Its per-epoch cost should match A1 and A2, since only the loss weighting and sampler differ. That is an assumption, stated as such.

### Estimate behind the earlier "51 minutes"

- Arithmetic: 2 runs × 22 min × 1.15 (the stage-1 admission multiplier) = 50.6 min. Here 22 is 21.6 rounded up.
- The 1.15 multiplier covers routine variation only. It does not cover heat pauses, an interruption, or a run on battery: A3 on battery took 49 % longer.

**Review answer (owner question, 27 Nov): is 51 minutes conservative? No. It is a central estimate for two clean mains runs.**

| Scenario | Guard minutes | Within the 60-minute cap? |
|---|---|---|
| Two clean mains runs, as measured for A1 and A2 (2 × 21.6) | 43.2 | yes, with 39 % headroom |
| The same, with the 1.15 multiplier (the "51 minutes") | 50.6 | yes |
| One run interrupted before its first epoch checkpoint (about 2 minutes lost), then a replacement | about 45 to 52 | yes |
| One run interrupted late (up to 21.6 lost), then a replacement | up to 64.8 | **no**: admission would refuse the replacement, and the outcome would be `INCONCLUSIVE` |
| Both runs on battery at A3's measured rate (2 × 32.2) | 64.4 | **no**, and battery runs are refused by the mains-power admission anyway |

**Points behind the answer:**
- **Unmeasured cost:** A0 on the corrected trainer has never been measured. Its per-epoch cost is assumed to equal A1's and A2's.
- **What favours the estimate:**
  - A0 may stop early under patience 10, which would shorten its run.
  - The 20/5 s duty pauses are already inside the measured times.
- **What it does not cover:** heat pauses above 77 °C are included only as often as they happened in stage 1. A warmer room could add more.
- **What the 60-minute cap is:** a reasonable hard stop for mains runs, but not a guarantee that a replacement fits. That limit is deliberate: a late interruption ends the experiment as `INCONCLUSIVE` rather than extending the budget.

### Proposed hard budget

- **Cap:** at most 60 guard minutes and at most 3 runs.
- **What the cap covers:**
  - the 2 planned runs;
  - **one** replacement, used only if a run is interrupted before its first epoch checkpoint. The owner must approve that replacement before it runs, as for amendment 6.
- **Admission before each run:** remaining minutes ≥ 1.15 × runs not finished × the projection.
  - The projection is 21.6 minutes until a replication run finishes; after that, the largest measured replication run.
  - A refusal stops the experiment and is reported.
- **Accounting, as in stage 1:**
  - every guard session of every run folder counts, aborted ones included;
  - duty pauses, heat pauses, mask caching, building the validation batches and per-epoch validation all count as guard wall time;
  - each session is rounded up to 0.1 minute.
- **Power:** a run is admitted only on mains power; the BiomedBERT queue gate's check is reused.

## 7. Failure handling

- **Guard stop, non-finite loss or crash:** the run is recorded and excluded, and the outcome becomes `INCONCLUSIVE`. It is never retried silently.
- **Interruption (power-off, sign-out, restart):**
  - `ml_training.run_recovery` classifies the folder;
  - an interruption record is written;
  - a replacement needs the owner's approval, within the hard cap;
  - the trainer's own `resume.pt` path is not used for a replication run. A resumed run's data order differs (see the resume-equivalence experiment), which would break comparability between the arms.
- **Admission refusal:** nothing starts, and the exact shortfall is reported.

## 8. Comparability notes

- **Original trainer:** A0-s20261122 ran on the original trainer, which rebuilt the validation batches with worker start-up each epoch, and was resumed once. The replication A0 runs on the corrected trainer. The validation batches were shown to be bit-identical on 13 of 13 select-half batches, but the data order after A0's resume differed.
- **Not bit-reproducible:** the trainer does not enforce deterministic CUDA algorithms. `nll_loss2d` has no deterministic CUDA kernel. Runs with the same seed are therefore not expected to be bit-identical, on battery or on mains.
- **No other changes:** no architecture, preprocessing, loss or sampler changes. If a trainer change were ever needed, the result would be a different experiment, not this replication.

## 9. Protection of the confirmation cohort

The confirmation half (101 images) is not read by any step of this replication:
- the trainer predicts only the select half under the protocol;
- the secondary scripts read only `validation-masks` (select half) and the `val_` reference masks.

Its one-time use remains reserved for a future candidate under a separately approved evaluation. No promotion. Not clinical evidence.

## 10. Records

**Before the first run, a freeze record containing:**
- the SHA-256 of this protocol, as merged;
- the trainer and imbalance-module hashes;
- the samples manifest;
- the select-half image IDs, by hash.

**After each run:** the guard session, the checkpoint SHA-256, the epochs and stopping reason.

**At the end:** a write-once replication outcome with the paired table:

| | Seed 20261122 | Seed 20261123 |
|---|---|---|
| A0 | (0.00, 0.364) | — |
| A3 | (0.06, 0.332) | — |

## 11. Not part of this experiment

The following stay hypotheses for later, separately registered work:
- centreline, topology or hierarchical methods;
- focal or Tversky losses;
- other architectures;
- transfer learning;
- anatomically constrained post-processing.

See `syntax-rootcause-2026-11-27.md`.

## Open point for the owner

The stage-1 protocol file still carries `state: RUNS_APPROVED`, which is what the trainer checks.
- **What protects stage 1 today:** its closure is enforced by the write-once records and by the admission ledger (6 of 6 runs), not by the protocol state.
- **Options:**
  - record a `CLOSED` stage marker in amendment 7;
  - add a closure check to the stage-1 admission code (not to the protected trainer).
- **Either way:** this is the owner's choice when amendment 7 is registered.
