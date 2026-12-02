# BioScope reader: held-out isolation fix (27 November 2026, before any BiomedBERT Phase 1 training)

## Finding

`ml_training/biomed_corpora.read_bioscope_split` handled held-out documents (the registered bucket 0) in three steps:

1. it parsed every document, held-out ones included, into `Document` objects with text, cues and scopes;
2. it added their cue counts and unknown-cue-type counts to the returned integrity `totals`;
3. it then dropped the held-out documents from the returned splits.

The development pipeline discarded `totals` (`splits, _ = ...` in `scripts/run_biomedbert_phase1.py`), so no development operation used those counts. Any other caller, however, could have derived held-out cue counts by subtraction. This is an evaluation-integrity defect.

## Fix (logical separation, stated as such)

- `read_bioscope(xml, keep=...)` asks `keep(DocID)` before a document's sentences are walked. A rejected document produces no text, no cue, no scope and no integrity count.
- `read_bioscope_split` rejects bucket 0 unless the guarded held-out evaluation asks for it.
  - It reports only the number of held-out documents, a count of IDs.
  - Its `totals` now describe only the returned documents.

**Logical, not physical:** the archive member is still decompressed and XML-parsed as a whole. BioScope's held-out documents sit in the same archive as the development documents. Their protection is document-level filtering in code, enforced by tests, not physical sealing. The NCBI and BC5CDR held-out sets, by contrast, are physically separate files under `sealed/`.

## Compatibility with the registered experiment

**Protocol:** `docs/validation/protocols/biomedbert-phase1-v1.json` is unchanged (SHA-256 `773522f1…`). It does not pin the reader's source. The split rule it registers is unchanged: "document-level, fixed before any annotation is read". The fix makes the implementation match that wording, which the old reader did not.

**Development documents byte-for-byte identical:** a fingerprint was taken before and after the change. It is a SHA-256 over every returned train and selection document's ID, text hash, spans, cue scopes and sentences. It was computed on the development path only; no held-out document was returned or printed, and the old totals were not printed.

| Split | Documents | Fingerprint before = after |
|---|---|---|
| train | 1,037 | `e916a5793df20bc124df2182f08df8cf8fd0be420dea2decfc7004524bd73918` |
| selection | 113 | `80ef3e130c59a4d32adcdf3927e3a920f414ab6fee28aa0cf1bc901e56291f0b` |
| held-out | 132 (count of IDs only) | not returned |

**Timing:** BiomedBERT Phase 1 had not started. The waiting queue was stopped while idle and relaunched after the fix; no feature cache existed yet.

## Regression tests (synthetic archives only)

The tests are in `scripts/tests/test_bioscope_held_out_isolation.py`. They check that held-out documents contribute nothing to:
- the returned splits;
- document, mention or unknown-type totals;
- printed output;
- the scope examples used for development.

They also check:
- a rejected document is never built;
- only the approval-gated functions can request held-out or sealed data (an AST guard over `ml_training/` and `scripts/`);
- the development summary script reads the selection split only.

**Not applicable to Phase 1:** vocabulary construction (the tokenizer is pretrained and fixed), class or sampling weights, and normalisation statistics. Phase 1 computes none of these from documents.
