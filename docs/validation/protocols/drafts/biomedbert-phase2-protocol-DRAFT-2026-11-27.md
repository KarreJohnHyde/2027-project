# DRAFT (not registered, not authorised): BiomedBERT Phase 2: encoder fine-tuning and structured decoding

**Status:** `DRAFT_FOR_OWNER_REVIEW`. No Phase 2 run may start without separate owner approval of this protocol, its budget and its evaluation data. Phase 1's unused budget does not carry over.

**Basis:**
- `biomedbert-phase1-development-2026-11-27.md`;
- `biomedbert-phase1-held-out-2026-11-27.md`.

## 1. What Phase 1 established, and where it fell short

| | Held-out (once) | Main error |
|---|---|---|
| NCBI Disease | micro F1 0.777 (0.744 to 0.809) | 92 boundary errors and 128 misses of 960 gold mentions |
| BC5CDR | micro F1 0.817 (0.805 to 0.829); DISEASE 0.737 | DISEASE: 502 boundary errors and 633 misses of 4,424 |
| BioScope cues | micro F1 0.854 (0.821 to 0.886); SPECULATION 0.785 | speculation cues |
| BioScope scope | token F1 0.922; PCS 0.482 (0.435 to 0.531) | whole-scope exactness: under half of the cues |

**Phase 1 design limits that Phase 2 can address:**
- **Frozen encoder.** Only small heads were trained.
- **Patience from a degenerate start.** The rule counted epoch 1's all-"O" F1 of 0 as the best, and killed a slow learner in three tasks.
- **Epoch cap.** Five candidates were still improving at the 30-epoch cap, including the selected scope head.
- **Unconstrained decoding.** Independent per-token BIO decoding has no transition constraints, which feeds the boundary errors.

## 2. Hypotheses (each untested)

- **H1, encoder fine-tuning:** training the encoder raises exact-span F1, most on DISEASE boundaries, compared with the Phase 1 frozen-encoder heads. Two variants:
  - partial: the top 4 of 12 layers;
  - full.
- **H2, structured decoding:** BIO-constrained decoding reduces boundary errors and spurious I-tags at equal recall. The variants are constrained Viterbi over the head's logits, or a CRF layer.
- **H3, scope:** cue-conditioned scope prediction with a fine-tuned encoder and a scope-contiguity constraint raises PCS more than token F1.

**Optional, if budget allows:** LoRA (rank 8 to 16) as a cheaper alternative to full fine-tuning. It must be compared on the same evaluation data, not assumed equivalent.

## 3. Candidates (fixed before any run)

Each task gets the same four candidates, all with a linear warm-up of 10 % of steps then linear decay, and AdamW with weight decay 0.01:

| # | Encoder | Head and decoding | Learning rate |
|---|---|---|---|
| P0 | frozen (Phase 1 recipe) | the Phase 1 selected head type, retrained under the fixed stopping rule (§4) | as Phase 1 |
| P1 | top 4 layers fine-tuned | linear head plus constrained Viterbi BIO decoding | encoder 2e-5, head 1e-3 |
| P2 | full fine-tuning | linear head plus constrained Viterbi BIO decoding | encoder 2e-5, head 1e-3, layer-wise decay 0.9 |
| P3 | full fine-tuning | linear-chain CRF | encoder 2e-5, head and CRF 1e-3 |

**Role of P0:** it is the within-Phase-2 baseline. It separates the effect of the fixed stopping rule from the effect of fine-tuning.

**For bioscope-scope:** P1 to P3 use the cue-conditioned token classifier (features: token, cue, token × cue), with a contiguity post-constraint variant in place of BIO and CRF decoding.

**Seeds:** two, 20261201 and 20261202. Selection uses the mean over the seeds; the spread is reported.

## 4. Training, stopping and selection

- **Stopping rule (fixed):** at least 5 epochs; patience 5, counted only from the first epoch with a non-zero selection score; at most 20 epochs for fine-tuning and 60 for frozen heads; stop on a non-finite loss.
- **Hard limit:** a candidate still improving at its cap is reported as `INCOMPLETE_AT_CAP`. The cap is never raised after seeing results.
- **Selection:** the highest mean selection-split score over the two seeds (micro F1; PCS for scope). Ties go to the earlier candidate. Selection uses the Phase 1 selection splits only.
- **Long documents:** whole-document tokenisation (`biomedbert_phase1.document_tokens`) with 256-token windows and quarter-window flanks. Training windows sample the same windows.
- **Full training state:** saved with `ml_training/training_state.py`. Determinism and its limits are declared per run; GPU kernels without deterministic implementations are listed.

## 5. Evaluation data: the critical constraint

The Phase 1 held-out sets have each been opened once for the Phase 1 candidates. **They are no longer untouched.**

**Options for the owner:**
- **(a) Re-use the official test sets** (NCBI test, BC5CDR test, BioScope bucket 0). Results would be reported as "evaluated on a previously opened benchmark split". That is comparable to the literature, but it is **not new independent evidence**.
- **(b) Fresh independent evaluation**, which requires acquiring and registering new data. Examples to be checked for rights and licence before any download:
  - another disease or chemical NER corpus with compatible guidelines;
  - a negation and speculation corpus with compatible cue and scope definitions.
- **Neither option measures hospital report accuracy.** That needs rights-cleared, independently annotated clinical report data, and a separate approval for any restricted data access.

**Recommendation:** (b) for independent claims, with (a) reported alongside as a labelled benchmark comparison.

## 6. Resources (estimates to be replaced by a measured pilot)

- **CPU is unsuitable for fine-tuning here.** Phase 1 encoding of 500 abstracts took about 83 s, forward pass only. Fine-tuning needs forward plus backward passes over the training windows every epoch:
  - full fine-tuning on CPU: roughly 4 to 5 minutes per epoch per task;
  - 4 tasks × 3 fine-tuning candidates × 2 seeds × up to 20 epochs: well beyond a 4-hour budget.
- **GPU** (RTX 5060 Laptop, 8 GB, under `ml_training.gpu_guard` with its unchanged limits):
  - BERT-base at 256 tokens, batch 16, fits in about 4 to 6 GB with mixed precision;
  - expected 1 to 3 minutes per epoch per task. **This is unmeasured.**
- **Proposed pilot first (separate small approval):**
  - one BC5CDR P2 epoch on GPU, to measure minutes per epoch and peak VRAM;
  - at most 15 guard minutes;
  - no selection and no evaluation.
- **The full Phase 2 budget is proposed only after the pilot.** It will use the measured epoch time × candidates × seeds × the epoch cap × a 1.15 safety factor, plus GPU-only and mains-power admission and the 6 GiB memory floor.

## 7. Independence and governance

- **No model selection on Phase 1 held-out results.** No candidate, hyperparameter or decoding choice above was derived from them; they were fixed from Phase 1 development evidence and general practice.
- **Freeze before evaluation:** one evaluation per frozen candidate, behind the existing approval gate (`record-approval`).
- **Comparators:**
  - scispaCy `en_ner_bc5cdr_md` and medSpaCy ConText, with exposure recorded;
  - the NegEx-style lexicon comparator listed in Phase 1 but never implemented. It is implemented and frozen **before** any Phase 2 evaluation.
- **No promotion,** and no change to the default serving registry, without a separate decision.
- **The > 98 % research target remains a target.** It is not expected from these corpora.

## 7a. Additions after the owner's 27 Nov review (still draft)

**Comparison set.** Each item answers a Phase 1 failure; no new item came from held-out results.

| Phase 1 failure or limit | Phase 2 arm or rule |
|---|---|
| Frozen encoder | P1 (top 4 layers) and P2 (full fine-tuning) |
| Cost of full fine-tuning | **P4, parameter-efficient:** LoRA rank 16 on the query, key, value and output projections of all 12 layers, lr 3e-4, compared on the same data as P2 |
| Degenerate start killed slow learners | warm-up; patience counted only from the first non-zero score; at least 5 epochs (§4) |
| Still improving at the cap | a fixed cap, with `INCOMPLETE_AT_CAP` reported, never raised after results (§4) |
| Boundary errors (DISEASE: 502 boundary errors of 4,424 gold mentions) | constrained BIO decoding (P1, P2) and CRF (P3); **P5, span-boundary recognition** (span classification over start and end token pairs, spans up to 10 tokens, at most one label per span), for NCBI and BC5CDR only |
| Scope evaluated with gold cues only | cue-conditioned scope **and an end-to-end evaluation on predicted cues** (below) |

**End-to-end scope (required).** The scope candidate is evaluated twice on the same documents:
- with gold cues, comparable to Phase 1;
- with the cues predicted by the frozen Phase 2 cue candidate.

The second score includes upstream cue errors: a missed cue counts as a missed scope, and a spurious cue's scope counts as false positives. Only the predicted-cue result can support serving a scope model.

**Fresh independent evaluation (required).** Phase 2 is designed after Phase 1's held-out results were seen. Any Phase 2 claim of independent performance therefore needs option (b), fresh and rights-checked evaluation data registered before any Phase 2 run. Option (a), the reused official test sets, may be reported only as a labelled benchmark comparison. §5's recommendation is tightened accordingly.

**Budget.** Adding P4 and P5 raises the candidate count. The measured pilot (§6) sets the per-epoch cost. If the total exceeds the approved budget, P5 and then P4 are dropped before seeds are reduced.

## 8. Open decisions for the owner

1. Approve or decline GPU use for Phase 2, starting with the ≤ 15-minute pilot.
2. Choose the evaluation data: option (a), option (b), or both.
3. Approve the candidate set (P0 to P3), or reduce it to fit a budget.
