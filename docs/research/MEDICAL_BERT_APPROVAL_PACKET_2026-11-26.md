# Approval request: one medical BERT encoder and its training data (26 November 2026)

**Status, about 14:55 UTC:**
- The owner **approved** Phase 1 in chat: the pinned model; NCBI Disease, BC5CDR and BioScope subject to confirmed rights; local conversion; at most 4 CPU hours; one registered held-out evaluation per frozen candidate.
- Acquisition and conversion are done. **No training has started.**
- Training waits until the SYNTAX GPU runs finish. Its data loaders use the CPU, and free memory is about 3–5 GiB while it runs.

## Acquisition record

**Model** (`scripts/biomedbert_bundle.py`; receipt copied to `docs/research/biomedbert-phase1-acquisition-2026-11-26.json`):
- The five pinned files were downloaded with no Hugging Face token.
- `pytorch_model.bin` matches the publisher's SHA-256 `ad7bbb66…c193`. The four small files match their listed sizes; the publisher lists no hash for them.
- Conversion used `torch.load(weights_only=True)` in `python -I`: 208 tensors (133.6 M parameters, including the unused masked-language-model head), each equal to the original.
- Result: `model.safetensors`, 534,335,672 bytes, SHA-256 `4f8693eb…5c95`.
- The original `.bin` stays in `publisher/` and is never read by the application.
- Acceptance checks (`scripts/tests/test_biomedbert_bundle.py`, 4 passed, plus 3 existing harness tests):
  - `load_local_backbone` accepts the encoder with no missing keys;
  - the tokenizer lower-cases;
  - character offsets round-trip;
  - CPU inference is deterministic.
- A matching hash shows the repository's published bytes at that revision. It is not a cryptographic signature by the publisher.

**Corpora** (`scripts/acquire_nlp_corpora.py`; terms read at the publishers before download):

| Corpus | Source and terms | Files | Note |
|---|---|---|---|
| NCBI Disease | NCBI, "Public Domain Notice": "freely available to the public for use", no restriction on use or reproduction | train, development, plus the notice; **test sealed** | BigBio's "CC0" label is not stated by NCBI. The public domain notice is the governing text. |
| BC5CDR | NCBI FTP (`/pub/lu/BC5CDR/`), README "Public Domain Notice"; four citations requested | train, development PubTator files, plus the README; **test sealed** | The BioCreative page returned HTTP 403. The NCBI copy is the one used. |
| BioScope | University of Szeged: "publicly available for research purposes"; no licence named on the page | `bioscope.zip` (abstracts and full papers), plus the homepage | Python could not verify the host's certificate chain; it was fetched with the Windows certificate store, verification on. |

**BioScope correction to this packet:** the download contains **no clinical report text**. Its `clinical_merger/` folder holds an anonymised annotation file and a Java merge tool. The texts themselves come separately from the hospital, "due to licencing issues". The tool (`.jar`, `.bat`) will not be run and that folder will not be used. BioScope therefore gives **literature** negation and speculation data only, so this phase has no clinical negation training or evaluation data.

**Sealed files** (`sealed/`): hashed on arrival and not opened. They stay unread until the one registered held-out evaluation of a frozen candidate.

---

*Original request text follows, unchanged.*

Prepared by Claude Code. The facts about models and datasets come from the publishers' Hugging Face pages, read on 26 November 2026: the model and dataset JSON API and the model cards. Values are quoted exactly. Where a page gave nothing, the packet says so.

## Recommendation

Approve **Microsoft BiomedBERT** (formerly "PubMedBERT, abstracts + full text") at one pinned revision. Train only small task heads, on CPU, with the encoder frozen. Use three public corpora whose licences are stated as open.

| Candidate | Licence stated | Pretraining text | Decision |
|---|---|---|---|
| `microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext` | MIT (card and `LICENSE.md` in the repository) | PubMed abstracts and PubMed Central full-text articles | **Recommended.** Organisation publisher, explicit licence file, no patient-derived training text. |
| `emilyalsentzer/Bio_ClinicalBERT` | MIT (card and `LICENSE`) | All MIMIC-III clinical notes (about 880 M words), initialised from BioBERT | **Second candidate, later.** Closer to clinical reports, but trained on credentialed patient notes. Using weights derived from them is a separate owner decision. |
| `dmis-lab/biobert-base-cased-v1.2` | **None stated.** The API has no licence field and the README returns HTTP 404. | Not stated on the page | **Not eligible** until a licence is found at the publisher. |

## Exact files requested (BiomedBERT)

- **Repository:** https://huggingface.co/microsoft/BiomedNLP-BiomedBERT-base-uncased-abstract-fulltext
- **Revision:** `e1354b7a3a09615f6aba48dfad4b7a613eef7062`, the `main` branch, last modified 2023-11-06. Not gated.
- **Paper:** "Domain-Specific Language Model Pretraining for Biomedical Natural Language Processing" (arXiv:2007.15779).

| File | Bytes | Integrity check |
|---|---:|---|
| `pytorch_model.bin` | 440,474,434 | SHA-256 must equal the publisher's LFS hash `ad7bbb66376cfd6b2db3447192b034efe016337cbef135c35c411fd61b13c193` |
| `config.json` | 385 | Recorded on arrival |
| `vocab.txt` | 226,150 | Recorded on arrival |
| `tokenizer_config.json` | 28 | Recorded on arrival |
| `LICENSE.md` | 1,072 | Kept with the weights |

- **Total:** about 441 MB (0.41 GiB).
- **Not downloaded:** the Flax copy, 438 MB.
- **Free disk now:** D: 39.2 GiB.

## Safe loading: why a conversion step is needed

None of the three candidates publishes a `model.safetensors` file on its main branch. The two "Adding safetensors variant" pull requests on the BiomedBERT repository (numbers 1 and 3) are unmerged and were opened by a conversion bot, not the publisher. They are not used.

The project's loader `ml_training/clinical_bert.py` (`load_local_backbone`) accepts only safetensors, with `local_files_only=True` and `trust_remote_code=False`. The proposed path:

1. Download the five files above, and nothing else, at the pinned revision.
2. Check `pytorch_model.bin` against the publisher's SHA-256. Stop on any mismatch.
3. Convert it in an isolated interpreter (`python -I`). The conversion uses `torch.load(..., map_location="cpu", weights_only=True)`, which refuses arbitrary pickled objects, then `safetensors.torch.save_file`. Record the new file's SHA-256.
4. Load only the converted folder through `load_local_backbone`.
5. Keep the original `.bin` in a separate quarantine folder that the application never reads.

Installed versions: transformers 5.22.2, torch 2.14.1, safetensors 0.8.0. No new dependency is needed.

## Acceptance checks before any training

- The encoder loads with no missing or mismatched keys. The masked-language-model head and pooler keys are expected to be unused.
- The tokenizer lower-cases text (the model is uncased).
- Character offsets round-trip on synthetic text.
- The existing `scripts/tests/test_clinical_bert_development.py` passes with the real encoder.

## Training data requested

The licences below come from the BigBio dataset metadata on Hugging Face. **Before download, I will confirm each one against the original publisher.** I will download the original data files, not BigBio's loader scripts, because those scripts execute code.

| Corpus | Licence stated (BigBio revision) | Content | Use |
|---|---|---|---|
| NCBI Disease | CC0 1.0 (`b96b632b1c1c245b5cb21faaeec8bdac3b67553e`) | PubMed abstracts with disease mentions; official train, development and test splits | Disease span tagging |
| BC5CDR | Public Domain Mark 1.0 (`6ba1463320d003e8232dfa0c3ee9aaa2559998ec`) | PubMed abstracts with chemical and disease mentions; official splits | Chemical and disease span tagging |
| BioScope | CC BY 2.0 (`43ba162359f01d6436590ba2a014421b6ad09621`); attribution required | Negation and speculation cues and scopes, including a radiology-report subcorpus | Negation and uncertainty heads |

## Evaluation

**Held out, used once per frozen model:**
- the official test splits of NCBI Disease and BC5CDR;
- a document-level held-out part of BioScope, fixed before training.

None of these is used for model selection; the development splits are.

**Gate on the held-out pass (added 26 Nov, `84768e2cf7`; not run):**

- `held-out <task>` refuses before any sealed file is read unless the task's `held-out-approval.json` matches four things:
  - the task;
  - the protocol hash;
  - the frozen head's hash;
  - the SHA-256 of the exact `development-report.json` the owner reviewed.
- That file is written by `record-approval <task> --source "chat <date>"`, only after the owner approves in chat.
- A changed report, a different head or a second attempt is refused. The once-only marker is written immediately before scoring.

**Baselines on the same data:**
- the current rules;
- scispaCy `en_ner_bc5cdr_md`, which was trained on BC5CDR's training split, so its BC5CDR test score is a fair held-out comparison;
- medSpaCy ConText for negation.

**Metrics:**
- exact-span precision, recall and F1, per entity type;
- negation and uncertainty precision, recall and F1, and accuracy;
- 95 % bootstrap intervals over documents.

**What this does not establish.** These are literature corpora plus one radiology subcorpus. **No rights-cleared, independently annotated corpus of MedTwin's own report types exists.** No result here is evidence of accuracy on uploaded reports. The strict >98 % target is not expected to be met on these tasks, and the gate will report it as unmet rather than hide it.

## Resources and budget

- **Phase 1 (requested now):** CPU only, encoder frozen, task heads only.
  - At most **4 CPU hours** in total, at below-normal priority.
  - It starts only when no other trainer is running and the memory admission check passes.
  - Expected memory: about 1.5 GiB. No GPU.
- **Phase 2 (not requested):** fine-tuning the full encoder on the GPU needs a separate approval, with its own budget, under the GPU guard.

## Integration and rollback

**Integration:**
- A research-only adapter behind a feature flag that is off by default.
- Registered as a candidate whose status moves from `MISSING_WEIGHTS` to `IMPLEMENTED_UNVERIFIED`, then to `RESEARCH_EVALUATED` after the held-out run.
- No serving-path change, promotion or clinical use.

**Rollback:** turn the flag off. The model folder, quarantine folder and candidate registry entry stay separate from everything existing, so nothing else changes. No files are deleted without your separate approval.

## Decisions requested

1. Download the five BiomedBERT files above (about 441 MB) at revision `e1354b7…7062`.
2. Convert them locally to safetensors as described.
3. After I confirm each licence with its original publisher, download the NCBI Disease, BC5CDR and BioScope data files.
4. Phase 1 training: CPU only, frozen encoder, at most 4 CPU hours.

**Not covered by this request:**
- the Bio_ClinicalBERT weights, derived from MIMIC-III;
- the MedCAT clinical vocabulary pack, which needs your UMLS or SNOMED licence;
- any GPU use.
