# SYNTAX segmentation: root-cause evidence after stage 1 (27 November 2026)

**Scope:** secondary descriptive analysis of the four finished stage-1 arms.
- Inputs: their saved select-half predictions and the cached reference masks.
- 99 images; confirmation half never read; test split never read; no training.
- Both mask sets are 512 × 512, the native size, so no resampling enters the figures.
- Produced by `python scripts/syntax_rootcause_analysis.py`. These figures inform the next protocol; they change no registered rule.

## 1. The dominant failure for rare segments is missed thin branches, then branch-identity confusion

Each segment's reference pixels are split into three outcomes:
- **correct:** predicted as the segment itself;
- **missed:** predicted as background, a detection error;
- **other segment:** predicted as foreground but with the wrong segment label, a labelling error.

| Arm | Correct | Missed (background) | Other segment |
|---|---|---|---|
| A0 | 0.542 | 0.274 | 0.184 |
| A1 | 0.526 | 0.279 | 0.195 |
| A2 | 0.522 | 0.291 | 0.187 |
| A3 | 0.539 | 0.257 | 0.203 |

These are shares of all foreground reference pixels. Across all segments, about half of the vessel pixels get the right segment label. The rest split roughly 3 : 2 between misses and wrong-segment labels. **None of the interventions changed this balance.**

For the rare segments, A3 compared with A0 gives:

| Segment | Reference pixels (images) | Median pixels per image | Missed A0 → A3 | Other segment A0 → A3 | Correct A0 → A3 | Main confusers (A3) |
|---|---|---|---|---|---|---|
| 10 | 7,787 (11) | 480 | 0.898 → 0.756 | 0.102 → 0.176 | 0.000 → 0.069 | 9a (0.16) |
| 16c | 4,636 (7) | 666 | 0.761 → 0.436 | 0.238 → 0.395 | 0.000 → 0.168 | 16b (0.18), 4 (0.17) |
| 16a | 6,356 (8) | 687 | 0.908 → 0.569 | 0.077 → 0.314 | 0.015 → 0.117 | 4 (0.14), 16c (0.06) |
| 16b | 11,804 (8) | 1,401 | 0.627 → 0.504 | 0.359 → 0.350 | 0.014 → 0.146 | 16a (0.13), 4 (0.08) |
| 12b | 12,991 (8) | 1,609 | 0.467 → 0.399 | 0.533 → 0.386 | 0.000 → 0.215 | 12a (0.26), 9 (0.06) |
| 14a | 9,605 (9) | 759 | 0.658 → 0.491 | 0.342 → 0.485 | 0.000 → 0.024 | 12b (0.15), 14 (0.12) |
| 10a | 2,628 (4) | 704 | 0.779 → 0.574 | 0.221 → 0.426 | 0.000 → 0.000 | 9a (0.28) |
| 9a | 19,519 (15) | 976 | 0.539 → 0.477 | 0.373 → 0.262 | 0.087 → 0.261 | 9 (0.24) |

**Rare-segment pixels go missing.** For segments 10 and 16a, most reference pixels are still predicted as background even in A3. The structures are thin and small: a median of 480 to 1,600 pixels, about 0.2 to 0.6 % of the image.

**The wrong labels are anatomical neighbours.** Under the SYNTAX segment definitions:
- 10 is absorbed by the first diagonal (9a);
- 16a, 16b and 16c by each other and by the posterior descending artery (4);
- 12b by 12a (the obtuse marginals);
- 14a by 12b and 14.

This is branch-identity ambiguity between sibling branches, not random noise.

**The interventions mostly moved pixels from "missed" to "other segment",** with only a modest rise in "correct". Weighting and sampling made the network label rare-segment pixels as foreground more often, but not reliably as the right branch.

**Predictions of rare segments are fragmented:** a median of 2 to 7 connected components per image where the segment is predicted. Part of the false-positive burden is small stray fragments.

## 2. What the evidence does and does not support

| Hypothesis | Evidence | Assessment |
|---|---|---|
| Severe class imbalance | Segment 10 appears in 21 training images, 16c in 31, 10a in 1. Background is 97 % of pixels | Present. Weighting and sampling moved errors but did not resolve them |
| Too few rare-segment examples | As above; 10a cannot be learned from 1 image | Present; not fixable by loss design alone |
| Thin and small structures, spatial resolution | Median of 480 to 1,600 pixels per image; most rare-segment pixels are missed; native resolution is already used | Supported: a detection problem on thin distal vessels |
| Branch-identity (multiclass) confusion | Wrong labels concentrate on sibling branches | Supported: a labelling problem |
| Vessel continuity and topology | Fragmented predictions (2 to 7 components) | Supported descriptively |
| Annotation quality and consistency | Not measured: no second annotator, no inter-rater data | Unknown; it cannot be assessed from these data |
| Model capacity and generalisation | Not separable from the above with one architecture and one seed | Unknown |
| Seed variance | Never measured (stage 2 cancelled) | **Unknown, and critical:** the stage-1 differences of 0.01 to 0.06 may lie within seed variance |

**No method is assumed to help**, including:
- focal or Tversky losses;
- centreline-aware losses (for example a skeleton-recall or clDice term);
- hierarchical vessel-then-branch labelling;
- anatomically constrained post-processing;
- nnU-Net-style or transformer architectures;
- transfer learning.

Each would be an untested hypothesis that needs its own registered comparison.

## 3. The smallest scientifically meaningful next step

Before any new method, establish whether A3's selection-half advantage exceeds seed variance. Stage 1 cannot answer this, because every arm ran once.

The smallest experiment that can answer it is two runs:
- A0 and A3 with a second seed (20261123), on the corrected trainer;
- the identical recipe and stopping rule;
- the selection metric registered for stage 1.

The draft protocol is in `docs/validation/protocols/drafts/syntax-next-experiment-DRAFT-2026-11-27.md`. It is **not registered and not authorised**. No SYNTAX training is authorised by this analysis.
