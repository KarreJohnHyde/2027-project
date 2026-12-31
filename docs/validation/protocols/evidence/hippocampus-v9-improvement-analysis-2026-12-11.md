# Hippocampus V9: why the first run stopped at 0.879, and a proposed next run (11 December 2026)

**Status:** analysis and proposal only. Nothing was trained, no protocol was changed, and the test split was not
opened. A run needs the owner's approval of a protocol amendment and a place in the replacement GPU queue.

Source: `artifacts/development/v9-hippocampus-segresnetds-20261210/run/execution.json` (ignored, local) and
`docs/validation/protocols/msd-hippocampus-gpu-v9.json`.

## What the run did

| Item | Value |
| --- | --- |
| Data | MSD Task04 hippocampus, T1w MRI, 182 train / 39 validation / 39 test cases (test not evaluated) |
| Model | SegResNetDS, 16 initial filters, random initialization, deep supervision |
| Schedule | 60 epochs × 50 iterations, batch 4, patch 32×48×32 at 1 mm, AdamW 3e-4, cosine to 0, AMP |
| Compute | about 2 s of training per epoch, roughly 2 minutes in all; the protocol estimated 2.5 GPU hours |
| Selection | validation mean case macro foreground Dice, every 5 epochs |
| Result | best epoch 60 (the last): macro 0.8788, anterior 0.8883, posterior 0.8694 |
| Registered model for comparison | macro 0.8753, posterior 0.8671 (checkpoint `166d343db005`) |
| Protocol gates | interim: macro ≥ 0.905 and posterior ≥ 0.895; strict V9: both structures > 0.98 |

Validation macro Dice by epoch: 0.809 (5), 0.824 (10), 0.856 (15), 0.845 (20), 0.865 (25), 0.872 (30), 0.864 (35),
0.875 (40), 0.877 (45), 0.878 (50), 0.879 (55), 0.879 (60).

## Findings

1. **Under-trained.** The best epoch is the last one, the curve was still rising when the learning rate reached
   zero, and the run used about 1 % of its compute estimate. More iterations is the first thing to test; it costs
   little.
2. **The posterior structure is the bottleneck.** It trails anterior by about 0.019 at every checkpoint after
   epoch 25. The anterior/posterior split is a manual tracing convention inside one connected structure, so the
   shared boundary is where errors concentrate. The protocol already names a boundary-weighted or clDice term for
   this.
3. **Not the cause, as far as the record shows:** spacing (MSD Task04 is already 1 mm isotropic; target spacing
   1 mm), patch coverage (32×48×32 covers most of each cropped volume), and class weighting (not used, and both
   structures have similar size). Orientation and label consistency were checked by the manifest validation the run
   records; they were not re-audited here.
4. **Leakage:** the split is by case. MSD Task04 publishes one scan per case; whether any subject contributes
   two cases is not documented by the publisher and was not checked here.
5. **Noise level unknown:** one seed only. Differences of about 0.003 (0.8788 against the registered 0.8753) are not
   distinguishable from seed variation without more seeds.
6. **The strict target.** Published results for this task (for example nnU-Net, Isensee et al. 2021) are reported
   near 0.9 mean Dice; check the exact figures in the paper before citing them. A Dice above 0.98 on a structure this
   small would exceed what manual T1w tracing is generally considered reproducible to, so the protocol's note about
   documenting a tracing ceiling applies. The target stays as registered; this run is not qualified.

## Proposed amendment (for owner approval)

| Change | Reason | Cost |
| --- | --- | --- |
| 300 epochs × 250 iterations, same cosine schedule | Finding 1 | about 50 min of training plus validation |
| Add a boundary term (the protocol's boundary/clDice option) on the anterior/posterior interface | Finding 2 | negligible |
| Three seeds of the final configuration; report mean and spread | Finding 5 | three times the run |
| Keep: architecture, patch, spacing, validation-only selection, sealed test | Findings 3 and 4 | none |

Estimated total: about 3 GPU hours, against the protocol's 2.5-hour allocation. The excess would come from the
70-hour ceiling, which is the owner's decision. The trainer hash receipt must be refreshed first (see
[the reconciliation record](v9-trainer-hash-reconciliation-2026-12-11.md)), and the queue's out-of-memory mitigations
apply.
