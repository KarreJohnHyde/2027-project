# BiomedBERT Phase 1: the first bioscope-cues attempt failed before training (27 November 2026)

## What happened

| | |
|---|---|
| Attempt | started 07:54:47 UTC, ended 08:00:31 UTC (task record `queue-state/bioscope-cues.json`, status FAILED) |
| Where | while encoding the BioScope training documents, before any candidate head was trained |
| Error | `ValueError: A nonempty source page of at most 32768 characters is required.` from `ml_training/clinical_bert._tokens` |
| Written | no feature cache, no frozen candidate, no development report |
| Queue | stopped as designed; bioscope-scope was not started |
| Held-out data | not opened |

## Cause

`clinical_bert._tokens` caps input at 32,768 characters. The cap is an input guard written for clinical report pages, and it is not part of the Phase 1 protocol.

The protocol registers whole-document WordPiece tokenisation:
- fast tokenizer;
- code-point offsets;
- no truncation;
- 256-token windows with a quarter-window flank each side.

BioScope full papers are longer than the cap. 7 development documents exceed it:
- **train:** 4 of 1,037 documents (34,917 to 70,133 characters), holding 488 of 4,167 cues (11.7 %);
- **selection:** 3 of 113 documents (44,362 to 63,298 characters), holding 419 of 908 cues (46 %).

Excluding them would change the registered data. It is not proposed.

## Fix (prepared; no retry has run)

`ml_training/biomedbert_phase1.document_tokens`:
- **Documents of at most 32,768 characters** call `clinical_bert._tokens` unchanged.
- **Longer documents** get the identical tokenizer call (`add_special_tokens=False`, `return_offsets_mapping=True`, `truncation=False`) without the cap.

It is used by `encode` and by the scope comparator's `biomedbert_baselines.offsets_only`. `clinical_bert` keeps its cap for clinical pages.

## Evidence (development documents only; tokenizer only, no encoder run)

**Completed tasks unaffected:**
- NCBI Disease: 693 of 693 documents tokenise identically to before.
- BC5CDR: 1,000 of 1,000 identical.
- Their caches, frozen heads and reports stand.

**BioScope:**
- 1,143 of 1,143 short documents are identical.
- All 7 long documents tokenise, with 6,757 to 14,672 tokens.
- Their offsets are ordered and inside the text.
- All 907 of their gold cues align with token boundaries, and all 907 scope examples build.

**Unit tests:** `scripts/tests/test_biomedbert_long_documents.py` (3) checks delegation below the cap, the same call above it, and the refusal of empty text and slow tokenizers. 32 BiomedBERT tests pass.

## Accounting and holds

**Ledger:** the failed attempt crashed before it recorded its encoding time. Its 344 s wall time, from the task record, was charged to the Phase 1 ledger explicitly: 639.7 → 983.7 of 14,400 s.

**Queue gate:** a FAILED attempt is now held (`PREVIOUS_ATTEMPT_FAILED_NEEDS_OWNER_REVIEW`).
- It is released only by `queue-state/bioscope-cues.review.json` recording the owner's `RETRY_APPROVED` for that exact attempt, matched by its start time.
- An approved retry archives the failed attempt's record before writing a new one.
- Live check: the gate returns HOLD for bioscope-cues.

## Decision requested

Retrying bioscope-cues and then bioscope-scope under the registered protocol, with this tokenisation fix, needs the owner's approval.
- Same candidates, splits, comparators, stopping rule and 4-hour ledger.
- About 13,400 s of budget remain.
