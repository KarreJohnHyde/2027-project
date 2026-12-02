# BiomedBERT Phase 1: held-out evaluation of the four frozen candidates (27 November 2026)

**Authorisation:**
- The owner, in chat on 27 November 2026, separately authorised one registered held-out evaluation for each of NCBI Disease, BC5CDR, BioScope cues and BioScope scope.
- The authorisation covers the frozen candidates in `biomedbert-phase1-development-2026-11-27.md`.
- It is for scientific evaluation only: no promotion, no clinical use, no further training.

**Protocol:** `docs/validation/protocols/biomedbert-phase1-v1.json`, SHA-256 `773522f18fe5eddb7b67ee45412bdffc8a2d126631d37a556a6d5b882d25ae35`, unchanged.

## How it was done

1. **Evaluation completed to the protocol before anything was frozen** (`8750e49672`).
   - **BioScope scope:** it lacked the registered document-bootstrap intervals and raw predictions; both were added.
   - **Span tasks:** a separately labelled descriptive block was added (support, macro, boundary breakdown, span confusion), computed in the same pass.
   - **Comparators:** the registered comparator runs on the same in-memory held-out documents and writes to a separate file.
   - **Registered fields:** unchanged.
2. **Packet freeze**, written once to `_derived/experiments/biomedbert-phase1-v1/held-out-packet-freeze.json` (SHA-256 `a134c24e54061faa723e7820dde049293bcbe6cb90d0484a8ba03e8d4025c36d`), before any held-out access. It records:
   - the protocol;
   - all four frozen heads (file and state hashes) and development report hashes;
   - the pinned sealed-file hashes;
   - the evaluation code hashes at `8750e49672`.
   - **Shared documents:** both BioScope candidates were frozen together here, because they share held-out bucket 0.
3. **Approvals:** four records, one per task (`<task>/held-out-approval.json`). Each binds the task, protocol, frozen head state and the exact development report.
4. **Evaluations:** each ran once, through `run_biomedbert_phase1.py held-out <task>`. It refuses before any sealed read without a matching approval, and writes `held-out-started.json` before reading.
   - **One admission refusal:** bioscope-scope's first start was refused by the memory floor (5.82 GiB, just after the cues run) before preflight. No marker was written and nothing was opened, so the evaluation was not consumed. It was rerun once admitted.
   - **Order and interference:** NCBI, BC5CDR, BioScope cues, BioScope scope. No result was used to change anything.

## Results

| Task | Held-out | 95 % document-bootstrap interval | Development (selection split) | Comparator on the same held-out documents |
|---|---|---|---|---|
| NCBI Disease (100 abstracts) | micro F1 **0.777** (P 0.784, R 0.771) | 0.744 to 0.809 | 0.759 | scispaCy `en_ner_bc5cdr_md` 0.577 (0.529 to 0.627) |
| BC5CDR (500 abstracts) | micro F1 **0.817** (P 0.814, R 0.821); CHEMICAL 0.883, DISEASE 0.737 | 0.805 to 0.829 | 0.836 | scispaCy 0.751 (0.738 to 0.764); CHEMICAL 0.768, DISEASE 0.731 |
| BioScope cues (132 documents) | micro F1 **0.854**; NEGATION 0.945, SPECULATION 0.785 | 0.821 to 0.886 | 0.831 | medSpaCy ConText 0.351 (0.300 to 0.396) |
| BioScope scope (436 cues in 122 documents) | token F1 **0.922**; PCS **0.482** | token F1 0.908 to 0.935; PCS 0.435 to 0.531 | token F1 0.886; PCS 0.382 | ConText window: token F1 0.399, PCS 0.009 |

**Registered research target** (strict > 0.98 on every required precision, recall and F1, micro and per label; and PCS for scope): **FAIL for all four tasks**. This holds on point estimates and on interval upper bounds alike: no upper bound reaches 0.98.

## Interpretation, and what it does not establish

- **NCBI and BC5CDR:** the held-out scores are close to development: NCBI 0.759 → 0.777, BC5CDR 0.836 → 0.817. The frozen candidates generalise to the official test sets of these literature corpora at about these levels.
- **BC5CDR's weakness is DISEASE:** F1 0.737. Of its 4,424 gold spans, 502 have boundary errors and 633 are missed. CHEMICAL has 217 and 359 of 5,385.
- **BioScope scores higher on held-out than on development.** This is not evidence of better-than-expected performance.
  - The held-out bucket has about 3.6 cues per document (436 in 122), against 8.0 in the selection split (908 in 113).
  - In the selection split, three long full papers hold 46 % of the cues.
  - Held-out is therefore likely to be mostly abstracts, which are easier. This is inferred from counts in the written reports; no held-out text was reopened to check it.
- **Exact scope recognition is the weakest capability.** Even with token F1 0.922, under half of the cues (48 %) get their whole scope exactly right.
- **Literature only.** These corpora are PubMed abstracts and BioScope abstracts and papers. **Nothing here measures hospital or clinical report accuracy.**
- **Frozen encoder.** Only small heads were trained; this is not full BiomedBERT fine-tuning.

## Comparator provenance and exposure

**scispaCy `en_ner_bc5cdr_md` 0.5.4 (spaCy 3.7.5):**
- Trained on BC5CDR `train.tsv`, with `devel.tsv` for model selection, per scispaCy's `project.yml`.
- `test.tsv`, which is this held-out set, is used there only for its published evaluation. **No training exposure to this held-out set is recorded,** but its developers have reported results on it.
- For NCBI it is cross-corpus: never trained on NCBI, and its disease definitions differ.
- The comparisons are fair in method (same documents, same exact-span scorer). They are not a like-for-like model comparison.

**medSpaCy ConText 1.3.1:**
- A rule system with no training data.
- Its lexicon targets clinical negation and uncertainty, not BioScope's speculation-cue or scope guidelines. Its very low speculation and exact-scope scores mostly reflect that definition mismatch.

**Not implemented:** the protocol also lists a "rule-based NegEx-style cue lexicon" comparator for BioScope cues. It was implemented neither in development nor in the held-out evaluation, and is recorded as a protocol deviation. Adding it now, after seeing the held-out results, would not be an independent comparison.

## Independence and limitations

- **Single opening:** each frozen candidate was opened once. These results are not to be used to tune, select or replace candidates. Any model changed after seeing them needs fresh independent data before new performance claims.
- **BioScope protection:** BioScope's held-out separation is logical (a document-level hash bucket inside one archive, enforced by code and tests), not physical. NCBI and BC5CDR held-out sets are separate sealed files, verified against their pinned hashes before reading.
- **Single run** per candidate; no seed variation.
- **Bootstrap intervals** resample documents and describe sampling uncertainty over these documents only.

## Resources

- **Held-out encoding:** 146.9 s, charged to the Phase 1 ledger. The ledger total is 2,143.2 of 14,400 s.
- **Evaluation:** under 25 s in total.
- **Peak working set:** at most 1,448 MiB. CPU only, on mains power.

## Status

| | |
|---|---|
| Development | complete |
| Held-out evaluation | complete; each candidate's single evaluation consumed |
| Promotion | none; the serving registry is unchanged |
| Clinical use | none |

## Reconciliation (27 Nov, evening; read-only, nothing re-evaluated)

**What the owner asked for:** confirmation, after the 27 Nov continuation, that the four authorised evaluations exist.

**Records checked for every task:** the approval record, the `held-out-started.json` marker (with the approval hash it binds), the run record, the report and the comparator file. All are present.

**No evaluation was repeated.** `biomedbert_experimental.status()` re-hashed each frozen head file against its freeze record and the protocol. Result: `VERIFIED` for all four.

| Task | Head state SHA-256 | Approved (UTC) | Started (UTC) | Documents |
|---|---|---|---|---|
| ncbi-disease-ner | `ca219dd357194e18…` | 12:16:40 | 12:17:32 | 100 |
| bc5cdr-ner | `cb956cf3f0d005b6…` | 12:16:46 | 12:19:34 | 500 |
| bioscope-cues | `04b945cff055416d…` | 12:16:52 | 12:20:44 | 132 |
| bioscope-scope | `a112bdb30b232350…` | 12:16:59 | 12:21:49 | 132 (122 with cues) |

**Development (selection split, recomputed) versus held-out, per label.** Support is the number of gold spans or cues.

| Task, label | Development P / R / F1 (support) | Held-out P / R / F1 (support) |
|---|---|---|
| NCBI DISEASE (= micro) | 0.773 / 0.746 / 0.759 (787) | 0.784 / 0.771 / 0.777 (960) |
| BC5CDR CHEMICAL | 0.897 / 0.907 / 0.902 (5,347) | 0.879 / 0.888 / 0.883 (5,385) |
| BC5CDR DISEASE | 0.755 / 0.748 / 0.751 (4,244) | 0.735 / 0.740 / 0.737 (4,424) |
| BC5CDR micro | 0.835 / 0.837 / 0.836 (9,591) | 0.814 / 0.821 / 0.817 (9,809) |
| BioScope NEGATION_CUE | 0.871 / 0.928 / 0.899 (334) | 0.918 / 0.973 / 0.945 (184) |
| BioScope SPECULATION_CUE | 0.840 / 0.742 / 0.788 (574) | 0.804 / 0.766 / 0.785 (252) |
| BioScope cues micro | 0.853 / 0.811 / 0.831 (908) | 0.855 / 0.853 / 0.854 (436) |
| BioScope scope, tokens (gold cues) | 0.872 / 0.901 / 0.886; PCS 0.382 (908 cues) | 0.913 / 0.930 / 0.922; PCS 0.482 (436 cues) |

**Development 95 % interval:** NCBI micro F1 0.721 to 0.797. The other development intervals are in `development-summary.json`.

**Unmet scientific requirements:**
- the strict > 0.98 target, in every task;
- the NegEx-style comparator, never implemented;
- any evaluation on clinical reports;
- seed variation;
- an end-to-end scope evaluation on predicted cues.

## Per-task held-out detail (generated from the written reports)

### ncbi-disease-ner

- **Frozen head:** mlp-256-dropout-0.1, lr 0.001, best epoch 24.
  - `frozen-head.pt` SHA-256 `943124de55defaf7c40334b8b04d47f81d8e93975c1d8486159b9636ece03ad0`.
  - Head state SHA-256 `ca219dd357194e186e74ab9da9dd42e89427b1c46d2132be4edecea7144854c2`.
- **Approval:** `held-out-approval.json` SHA-256 `46f1e96239ff8716c33c658b208284f48f5603bc2edf7366e8f99fabe39c53e4`. It binds development report `a9f43b563b74ced29c4d8bf942fb0b9abdf5c0076a20accff7a81e9cbbeba84f`.
- **Opened:** 2026-11-27T12:17:32+00:00, once.
- **Run:** 100 documents; encode 17.7 s, evaluate 0.5 s.
  - CPU, 6 threads; peak working set 1191.2 MiB.

| Label | Support | Precision | Recall | F1 | TP | FP | FN | Development F1 | Comparator F1 (held-out) |
|---|---|---|---|---|---|---|---|---|---|
| DISEASE | 960 | 0.784 | 0.771 | 0.777 | 740 | 204 | 220 | 0.759 | 0.577 |
| micro | 960 | 0.784 | 0.771 | 0.777 | 740 | 204 | 220 | 0.759 | 0.577 |

- **Micro F1, 95 % document-bootstrap interval (registered):** 0.744 to 0.809.
- **Comparator micro F1 interval:** 0.529 to 0.627.
- **Macro F1 over labels (descriptive):** 0.777.

| Label | Gold | Exact | Boundary error | Type error | Missed | Spurious |
|---|---|---|---|---|---|---|
| DISEASE | 960 | 740 | 92 | 0 | 128 | 91 |
| all | 960 | 740 | 92 | 0 | 128 | 91 |

| Gold \ predicted | DISEASE | MISSED |
|---|---|---|
| DISEASE | 832 | 128 |
| NONE | 91 | 0 |

**Comparator exposure:** scispaCy en_ner_bc5cdr_md was trained on BC5CDR (train; devel for model selection), never on NCBI Disease: no exposure to this held-out set; cross-corpus, so disease definitions differ.

**Strict > 0.98 research target (point estimates):** FAIL.

### bc5cdr-ner

- **Frozen head:** mlp-256-dropout-0.1, lr 0.001, best epoch 17.
  - `frozen-head.pt` SHA-256 `83ef9fa1b1f8f573db179b138f67f1e11686922db68ec86a6eb30d11b1875068`.
  - Head state SHA-256 `cb956cf3f0d005b6a229e22bdd5e741db0a9ca346fe03e11ba4fe4ce765f29c2`.
- **Approval:** `held-out-approval.json` SHA-256 `c06d2e831dbb18359b97d2b45f6555ddc7a05a06f86da21ab4b8856d71630d88`. It binds development report `d2e2494678b233191d2021783fa0123b536495a6a0a3b84926a93bba950c9dd7`.
- **Opened:** 2026-11-27T12:19:34+00:00, once.
- **Run:** 500 documents; encode 83.1 s, evaluate 6.5 s.
  - CPU, 6 threads; peak working set 1447.8 MiB.

| Label | Support | Precision | Recall | F1 | TP | FP | FN | Development F1 | Comparator F1 (held-out) |
|---|---|---|---|---|---|---|---|---|---|
| CHEMICAL | 5385 | 0.879 | 0.887 | 0.883 | 4779 | 659 | 606 | 0.902 | 0.768 |
| DISEASE | 4424 | 0.735 | 0.740 | 0.737 | 3272 | 1179 | 1152 | 0.751 | 0.731 |
| micro | 9809 | 0.814 | 0.821 | 0.817 | 8051 | 1838 | 1758 | 0.836 | 0.751 |

- **Micro F1, 95 % document-bootstrap interval (registered):** 0.805 to 0.829.
- **Comparator micro F1 interval:** 0.738 to 0.764.
- **Macro F1 over labels (descriptive):** 0.810.

| Label | Gold | Exact | Boundary error | Type error | Missed | Spurious |
|---|---|---|---|---|---|---|
| CHEMICAL | 5385 | 4779 | 217 | 30 | 359 | 363 |
| DISEASE | 4424 | 3272 | 502 | 17 | 633 | 521 |
| all | 9809 | 8051 | 719 | 47 | 992 | 884 |

| Gold \ predicted | CHEMICAL | DISEASE | MISSED |
|---|---|---|---|
| CHEMICAL | 4996 | 30 | 359 |
| DISEASE | 19 | 3772 | 633 |
| NONE | 363 | 521 | 0 |

**Comparator exposure:** scispaCy en_ner_bc5cdr_md was trained on BC5CDR train.tsv with devel.tsv for model selection; its project.yml uses test.tsv for its published evaluation only, not for training. No training exposure to this held-out set is recorded, but its developers have reported results on it.

**Strict > 0.98 research target (point estimates):** FAIL.

### bioscope-cues

- **Frozen head:** mlp-256-dropout-0.1, lr 0.001, best epoch 21.
  - `frozen-head.pt` SHA-256 `42daf1e81ee53faaa2ca4fd95be9995522f3c1a727e6c183a34d7b12d5321a72`.
  - Head state SHA-256 `04b945cff055416d4b945960103c6fbc57a47ee3e482efffea929c7fc29e6b04`.
- **Approval:** `held-out-approval.json` SHA-256 `2f00fce24d376e478f8a2a373be5db69ec3d1e24f10e431cfc50ee27953745c9`. It binds development report `bc7ac2ebe4d9db47e8ff1d17640b76f44653084b476c6df42ae1bddf55c8d822`.
- **Opened:** 2026-11-27T12:20:44+00:00, once.
- **Run:** 132 documents; encode 22.8 s, evaluate 0.4 s.
  - CPU, 6 threads; peak working set 1230.2 MiB.

| Label | Support | Precision | Recall | F1 | TP | FP | FN | Development F1 | Comparator F1 (held-out) |
|---|---|---|---|---|---|---|---|---|---|
| NEGATION_CUE | 184 | 0.918 | 0.973 | 0.945 | 179 | 16 | 5 | 0.899 | 0.491 |
| SPECULATION_CUE | 252 | 0.804 | 0.766 | 0.785 | 193 | 47 | 59 | 0.788 | 0.100 |
| micro | 436 | 0.855 | 0.853 | 0.854 | 372 | 63 | 64 | 0.831 | 0.351 |

- **Micro F1, 95 % document-bootstrap interval (registered):** 0.821 to 0.886.
- **Comparator micro F1 interval:** 0.300 to 0.396.
- **Macro F1 over labels (descriptive):** 0.865.

| Label | Gold | Exact | Boundary error | Type error | Missed | Spurious |
|---|---|---|---|---|---|---|
| NEGATION_CUE | 184 | 179 | 2 | 0 | 3 | 12 |
| SPECULATION_CUE | 252 | 193 | 27 | 1 | 31 | 17 |
| all | 436 | 372 | 29 | 1 | 34 | 29 |

| Gold \ predicted | NEGATION_CUE | SPECULATION_CUE | MISSED |
|---|---|---|---|
| NEGATION_CUE | 181 | 0 | 3 |
| SPECULATION_CUE | 1 | 220 | 31 |
| NONE | 12 | 17 | 0 |

**Comparator exposure:** medSpaCy ConText is a rule system with no training data; its lexicon targets clinical negation and uncertainty, not BioScope's speculation-cue guidelines (definition mismatch).

**Strict > 0.98 research target (point estimates):** FAIL.

### bioscope-scope

- **Frozen head:** mlp-256-dropout-0.1, lr 0.001, best epoch 29.
  - `frozen-head.pt` SHA-256 `1255b46dd8d43488a350fcde3d504816496d48cb865b866cd1086ae01f6ab513`.
  - Head state SHA-256 `a112bdb30b23235033c8b34c503a6b617af5d3fc10943219f74870eaa204bffb`.
- **Approval:** `held-out-approval.json` SHA-256 `762b7c34775588d1c5d0824a19318045ab3aa7a14eb5babf8c58b5ec1e839294`. It binds development report `1f352579a8fe63f429e4ec9e5c6f53c97cb7b8cce0db901832d0083eea6b3e61`.
- **Opened:** 2026-11-27T12:21:49+00:00, once.
- **Run:** 132 documents; encode 23.3 s, evaluate 15.8 s.
  - CPU, 6 threads; peak working set 1275.8 MiB.

| | Token precision | Token recall | Token F1 | PCS |
|---|---|---|---|---|
| Held-out | 0.913 | 0.930 | 0.922 (0.908 to 0.935) | 0.482 (0.435 to 0.531) |
| Development (selection split) | 0.872 | 0.901 | 0.886 | 0.382 |
| Comparator (medSpaCy ConText scope window), held-out | 0.627 | 0.292 | 0.399 | 0.009 |

Counts:
- 436 cues with a scope in 122 held-out documents;
- in-scope tokens: TP 6049, FP 574, FN 454;
- cues skipped: {'cues_without_scope': 0, 'cue_outside_sentence': 0}.

**Comparator exposure:** medSpaCy ConText scope window: rule-based, no training data; window heuristic, not BioScope's syntactic scope definition.

**Strict > 0.98 research target (point estimates):** FAIL.

