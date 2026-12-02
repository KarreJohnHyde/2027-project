# BiomedBERT Phase 1: development evidence for the owner's held-out decision (27 November 2026)

**Protocol:** `docs/validation/protocols/biomedbert-phase1-v1.json` (SHA-256 `773522f1…`, unchanged).

**Status:**
- Development complete for all four registered tasks.
- One candidate frozen per task.
- **No held-out data opened.** There is no held-out marker for any task.
- Nothing promoted.

**For the owner:** the separate held-out evaluation decision.

## Headline (selection split, which chose each candidate and its epoch, so optimistic)

| Task | Selected head | Selection score | Comparator on the same split |
|---|---|---|---|
| NCBI Disease NER | MLP-256, lr 1e-3, epoch 24 | micro F1 **0.759** (95 % document bootstrap 0.721 to 0.797) | scispaCy `en_ner_bc5cdr_md` 0.628 (cross-corpus) |
| BC5CDR NER | MLP-256, lr 1e-3, epoch 17 | micro F1 **0.836** (0.825 to 0.846); CHEMICAL 0.902, DISEASE 0.751 | scispaCy `en_ner_bc5cdr_md` 0.760 |
| BioScope cues | MLP-256, lr 1e-3, epoch 21 | micro F1 **0.831** (0.799 to 0.873); negation 0.899, speculation 0.788 | medSpaCy ConText 0.309 |
| BioScope scope | MLP-256, lr 1e-3, epoch 29 | PCS **0.382** (whole scope exactly right); scope-token F1 0.886 | medSpaCy ConText scope window: PCS 0.009, token F1 0.383 |

**Recomputation check:** every selected head's score was recomputed from its frozen weights and the cached selection features. Each equals the score the trainer recorded (`scripts/biomedbert_phase1_summary.py` stops on any difference).

## Budget and runtime

**Total:** 1,996.3 of 14,400 CPU-seconds (13.9 %). Encoding dominates; head training took seconds per epoch.

| Task | Seconds |
|---|---|
| NCBI | 252.3 |
| BC5CDR | 387.4 |
| BioScope cues | 1,235.2 (includes the 344 s charged for the failed first attempt) |
| BioScope scope | 121.4 (it reuses the cues task's features) |

**Machine:** CPU only, 6 threads, on mains power. Memory admission was at least 6 GiB before each task.

## Failed and incomplete candidates (all kept in the record)

**The linear head with lr 3e-4 failed in three tasks:**
- NCBI F1 0, BC5CDR F1 0.004, BioScope cues F1 0.
- **Mechanism (NCBI):**
  - its training loss fell every epoch (0.744 → 0.323), on correct labels;
  - 89.6 % of training tokens are "O", so every head starts by predicting no entity (F1 0);
  - the registered rule counts epoch 1's F1 as the best and stops after 5 epochs without improvement, so it stopped at epoch 6;
  - the other heads produced their first entity at epochs 2 to 4.
- **This is a protocol-design lesson, not a defect:** for a future protocol, count patience only from the first non-zero score, or set a minimum number of epochs.
- **Not rerun:** a rerun with changed settings would be outside the registered protocol.

**Five candidates were still improving at the registered 30-epoch cap** (best epoch 29 or 30):
- NCBI linear lr 1e-3;
- BC5CDR linear lr 1e-3;
- BioScope cues linear lr 1e-3;
- BioScope cues MLP lr 3e-4;
- **the selected BioScope scope head.** Its 0.382 PCS is limited by the registered epoch cap as well as by the method.

**BioScope's first attempt failed before training:**
- a 32,768-character input cap in a shared clinical tokeniser helper;
- fixed (`3232dedcbe`, token-identical for every shorter document) and retried with the owner's approval;
- the record is in `biomedbert-phase1-bioscope-failure-2026-11-27.md`.
- **A queue admission refusal** of bioscope-scope (memory 5.51 GiB, before any work) was a wait, not a failure (`fb3ccb8f14`).

## Limitations

1. **Optimism.** The selection split chose both the head and its epoch. These are development figures, not estimates on unseen text. Only the sealed held-out sets can give that.
2. **Comparators:**
   - **scispaCy `en_ner_bc5cdr_md`** was trained on BC5CDR `train.tsv` with `devel.tsv` as its development set, which is the split scored here. On BC5CDR both systems are therefore scored on data they were tuned on.
   - **NCBI is cross-corpus for scispaCy:** it was never trained on NCBI, and its disease definitions differ.
   - **medSpaCy ConText** is a rule system for clinical negation and uncertainty. It was not built for BioScope's speculation-cue guidelines, so its very low speculation recall (0.059) reflects a definition mismatch as much as quality.
   - **Scoring convention:** scispaCy's published BC5CDR figure (84.28 F1, test set, token-level IOB scoring) is not comparable to the exact character-span scores here.
3. **Method scope.** The encoder is frozen; only small heads were trained (linear or a 256-unit MLP) on its features. This is not full BiomedBERT fine-tuning.
4. **Single run per candidate.** No seed variation was measured.
5. **Text domain.** These are biomedical literature corpora: PubMed abstracts and BioScope abstracts and papers. **They are not hospital reports.** Nothing here measures performance on clinical or hospital text, and no such claim is made.
6. **BioScope held-out protection is logical, not physical.** It is document-level filtering by hash bucket inside one archive, enforced by tests. NCBI and BC5CDR held-out sets are separate sealed files.
7. **The > 98 % research objective is not met.** The best selection F1 is 0.836.

## The held-out decision (for the owner)

The protocol allows **one** held-out evaluation per frozen candidate, and only after the owner approves it. The approval is recorded with `python scripts/run_biomedbert_phase1.py record-approval <task> --source "<where you approved>"`, which binds the task, protocol, frozen head and this development report.

**What each evaluation would read:**
- NCBI: `ncbi-disease/sealed/NCBItestset_corpus.zip`.
- BC5CDR: `bc5cdr/sealed/CDR_TestSet.PubTator.txt`.
- BioScope: bucket 0, 132 documents, through the guarded path; cues and scope.

Nothing runs until then.

## Generated tables

These come from `_derived/experiments/biomedbert-phase1-v1/development-summary.md` and are reproduced below unchanged.

### Development summary (selection split only)

Every figure is on the selection split that chose the candidate and its epoch: optimistic development evidence, not performance on unseen text. Held-out data was not opened.

### ncbi-disease-ner

CPU seconds charged to the ledger: 252.3. Counts: train documents 593, selection documents 100, selection gold spans 787.

| # | Head | LR | Best epoch | Epochs run | Stopping | Outcome | Selection score | Chosen |
|---|---|---|---|---|---|---|---|---|
| 0 | linear | 0.001 | 30 | 30 | max epochs | INCOMPLETE_STILL_IMPROVING_AT_MAX_EPOCHS | 0.587 (selection_micro_f1) |  |
| 1 | linear | 0.0003 | 1 | 6 | early stop (patience 5) | FAILED_ZERO_SCORE | 0.000 (selection_micro_f1) |  |
| 2 | mlp-256-dropout-0.1 | 0.001 | 24 | 29 | early stop (patience 5) | COMPLETED | 0.759 (selection_micro_f1) | yes |
| 3 | mlp-256-dropout-0.1 | 0.0003 | 28 | 30 | max epochs | COMPLETED | 0.695 (selection_micro_f1) |  |

Frozen head: `frozen-head.pt` SHA-256 `943124de55defaf7c40334b8b04d47f81d8e93975c1d8486159b9636ece03ad0`; state SHA-256 `ca219dd357194e186e74ab9da9dd42e89427b1c46d2132be4edecea7144854c2`; protocol `773522f18fe5eddb7b67ee45412bdffc8a2d126631d37a556a6d5b882d25ae35`.

| Label | Precision | Recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| DISEASE | 0.773 | 0.746 | 0.759 | 587 | 172 | 200 |
| micro | 0.773 | 0.746 | 0.759 | 587 | 172 | 200 |

Micro F1 95 % interval (document bootstrap): 0.721 to 0.797

| Label | Gold spans | Exact | Boundary error | Type error | Missed | Spurious predictions |
|---|---|---|---|---|---|---|
| DISEASE | 787 | 587 | 85 | 0 | 115 | 63 |
| all | 787 | 587 | 85 | 0 | 115 | 63 |

Span confusion (rows: gold label, or NONE for predictions overlapping no gold span; columns: label of the most-overlapping prediction, or MISSED):

| Gold \ predicted | DISEASE | MISSED |
|---|---|---|
| DISEASE | 672 | 115 |
| NONE | 63 | 0 |

Comparator on the same split: scispaCy en_ner_bc5cdr_md ({'name': 'en_ner_bc5cdr_md', 'version': '0.5.4', 'spacy': '3.7.5'}).

```json
{
 "DISEASE": {
  "tp": 459,
  "fp": 215,
  "fn": 328,
  "precision": 0.6810089020771514,
  "recall": 0.5832274459974587,
  "f1": 0.6283367556468172
 },
 "micro": {
  "tp": 459,
  "fp": 215,
  "fn": 328,
  "precision": 0.6810089020771514,
  "recall": 0.5832274459974587,
  "f1": 0.6283367556468172
 }
}
```

### bc5cdr-ner

CPU seconds charged to the ledger: 387.4. Counts: train documents 500, selection documents 500, selection gold spans 9591.

| # | Head | LR | Best epoch | Epochs run | Stopping | Outcome | Selection score | Chosen |
|---|---|---|---|---|---|---|---|---|
| 0 | linear | 0.001 | 30 | 30 | max epochs | INCOMPLETE_STILL_IMPROVING_AT_MAX_EPOCHS | 0.776 (selection_micro_f1) |  |
| 1 | linear | 0.0003 | 1 | 6 | early stop (patience 5) | FAILED_EARLY_STOP_FROM_DEGENERATE_START | 0.004 (selection_micro_f1) |  |
| 2 | mlp-256-dropout-0.1 | 0.001 | 17 | 22 | early stop (patience 5) | COMPLETED | 0.836 (selection_micro_f1) | yes |
| 3 | mlp-256-dropout-0.1 | 0.0003 | 28 | 30 | max epochs | COMPLETED | 0.821 (selection_micro_f1) |  |

Frozen head: `frozen-head.pt` SHA-256 `83ef9fa1b1f8f573db179b138f67f1e11686922db68ec86a6eb30d11b1875068`; state SHA-256 `cb956cf3f0d005b6a229e22bdd5e741db0a9ca346fe03e11ba4fe4ce765f29c2`; protocol `773522f18fe5eddb7b67ee45412bdffc8a2d126631d37a556a6d5b882d25ae35`.

| Label | Precision | Recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| CHEMICAL | 0.897 | 0.907 | 0.902 | 4852 | 557 | 495 |
| DISEASE | 0.755 | 0.748 | 0.751 | 3174 | 1032 | 1070 |
| micro | 0.835 | 0.837 | 0.836 | 8026 | 1589 | 1565 |

Micro F1 95 % interval (document bootstrap): 0.825 to 0.846

| Label | Gold spans | Exact | Boundary error | Type error | Missed | Spurious predictions |
|---|---|---|---|---|---|---|
| CHEMICAL | 5347 | 4852 | 188 | 16 | 291 | 314 |
| DISEASE | 4244 | 3174 | 472 | 29 | 569 | 444 |
| all | 9591 | 8026 | 660 | 45 | 860 | 758 |

Span confusion (rows: gold label, or NONE for predictions overlapping no gold span; columns: label of the most-overlapping prediction, or MISSED):

| Gold \ predicted | CHEMICAL | DISEASE | MISSED |
|---|---|---|---|
| CHEMICAL | 5040 | 16 | 291 |
| DISEASE | 31 | 3644 | 569 |
| NONE | 314 | 444 | 0 |

Comparator on the same split: scispaCy en_ner_bc5cdr_md ({'name': 'en_ner_bc5cdr_md', 'version': '0.5.4', 'spacy': '3.7.5'}).

```json
{
 "CHEMICAL": {
  "tp": 3869,
  "fp": 690,
  "fn": 1478,
  "precision": 0.8486510199605176,
  "recall": 0.72358331774827,
  "f1": 0.7811427417726631
 },
 "DISEASE": {
  "tp": 2991,
  "fp": 921,
  "fn": 1253,
  "precision": 0.7645705521472392,
  "recall": 0.7047596606974552,
  "f1": 0.7334477685139774
 },
 "micro": {
  "tp": 6860,
  "fp": 1611,
  "fn": 2731,
  "precision": 0.8098217447762956,
  "recall": 0.7152538838494422,
  "f1": 0.7596058022367401
 }
}
```

### bioscope-cues

CPU seconds charged to the ledger: 1235.2. Counts: train documents 1037, selection documents 113, selection gold spans 908.

| # | Head | LR | Best epoch | Epochs run | Stopping | Outcome | Selection score | Chosen |
|---|---|---|---|---|---|---|---|---|
| 0 | linear | 0.001 | 29 | 30 | max epochs | INCOMPLETE_STILL_IMPROVING_AT_MAX_EPOCHS | 0.770 (selection_micro_f1) |  |
| 1 | linear | 0.0003 | 1 | 6 | early stop (patience 5) | FAILED_ZERO_SCORE | 0.000 (selection_micro_f1) |  |
| 2 | mlp-256-dropout-0.1 | 0.001 | 21 | 26 | early stop (patience 5) | COMPLETED | 0.831 (selection_micro_f1) | yes |
| 3 | mlp-256-dropout-0.1 | 0.0003 | 29 | 30 | max epochs | INCOMPLETE_STILL_IMPROVING_AT_MAX_EPOCHS | 0.808 (selection_micro_f1) |  |

Frozen head: `frozen-head.pt` SHA-256 `42daf1e81ee53faaa2ca4fd95be9995522f3c1a727e6c183a34d7b12d5321a72`; state SHA-256 `04b945cff055416d4b945960103c6fbc57a47ee3e482efffea929c7fc29e6b04`; protocol `773522f18fe5eddb7b67ee45412bdffc8a2d126631d37a556a6d5b882d25ae35`.

| Label | Precision | Recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| NEGATION_CUE | 0.871 | 0.928 | 0.899 | 310 | 46 | 24 |
| SPECULATION_CUE | 0.840 | 0.742 | 0.788 | 426 | 81 | 148 |
| micro | 0.853 | 0.811 | 0.831 | 736 | 127 | 172 |

Micro F1 95 % interval (document bootstrap): 0.799 to 0.873

| Label | Gold spans | Exact | Boundary error | Type error | Missed | Spurious predictions |
|---|---|---|---|---|---|---|
| NEGATION_CUE | 334 | 310 | 7 | 0 | 17 | 28 |
| SPECULATION_CUE | 574 | 426 | 56 | 8 | 84 | 24 |
| all | 908 | 736 | 63 | 8 | 101 | 52 |

Span confusion (rows: gold label, or NONE for predictions overlapping no gold span; columns: label of the most-overlapping prediction, or MISSED):

| Gold \ predicted | NEGATION_CUE | SPECULATION_CUE | MISSED |
|---|---|---|---|
| NEGATION_CUE | 317 | 0 | 17 |
| SPECULATION_CUE | 8 | 482 | 84 |
| NONE | 28 | 24 | 0 |

Comparator on the same split: medSpaCy ConText cues ({'name': 'medspacy', 'version': '1.3.1', 'pipes': ['medspacy_pyrush', 'medspacy_context']}).

```json
{
 "NEGATION_CUE": {
  "tp": 215,
  "fp": 404,
  "fn": 119,
  "precision": 0.3473344103392569,
  "recall": 0.6437125748502994,
  "f1": 0.45120671563483733
 },
 "SPECULATION_CUE": {
  "tp": 34,
  "fp": 49,
  "fn": 540,
  "precision": 0.40963855421686746,
  "recall": 0.059233449477351915,
  "f1": 0.1035007610350076
 },
 "micro": {
  "tp": 249,
  "fp": 453,
  "fn": 659,
  "precision": 0.3547008547008547,
  "recall": 0.27422907488986786,
  "f1": 0.3093167701863354
 }
}
```

### bioscope-scope

CPU seconds charged to the ledger: 121.4. Counts: train documents 1037, selection documents 113, selection cues 908.

| # | Head | LR | Best epoch | Epochs run | Stopping | Outcome | Selection score | Chosen |
|---|---|---|---|---|---|---|---|---|
| 0 | linear | 0.001 | 17 | 22 | early stop (patience 5) | COMPLETED | 0.162 (selection_pcs) |  |
| 1 | linear | 0.0003 | 14 | 19 | early stop (patience 5) | COMPLETED | 0.145 (selection_pcs) |  |
| 2 | mlp-256-dropout-0.1 | 0.001 | 29 | 30 | max epochs | INCOMPLETE_STILL_IMPROVING_AT_MAX_EPOCHS | 0.382 (selection_pcs) | yes |
| 3 | mlp-256-dropout-0.1 | 0.0003 | 27 | 30 | max epochs | COMPLETED | 0.250 (selection_pcs) |  |

Frozen head: `frozen-head.pt` SHA-256 `1255b46dd8d43488a350fcde3d504816496d48cb865b866cd1086ae01f6ab513`; state SHA-256 `a112bdb30b23235033c8b34c503a6b617af5d3fc10943219f74870eaa204bffb`; protocol `773522f18fe5eddb7b67ee45412bdffc8a2d126631d37a556a6d5b882d25ae35`.

Scope tokens: precision 0.872, recall 0.901, F1 0.886; PCS (whole scope exactly right) 0.382 over 908 cues.

Comparator on the same split: medSpaCy ConText scope window ({'name': 'medspacy', 'version': '1.3.1', 'pipes': ['medspacy_pyrush', 'medspacy_context']}).

```json
{
 "tp": 3975,
 "fp": 2266,
 "fn": 10544,
 "precision": 0.6369171607114245,
 "recall": 0.27377918589434536,
 "f1": 0.3829479768786127,
 "pcs": 0.00881057268722467,
 "cues": 908
}
```

