# Adjudication protocol

## Agreement check before adjudication

`compare` reports annotator agreement without values. Proceed to adjudication only when all of these hold:

| Measure | Proceed when |
| --- | --- |
| Field presence F1 between annotators | at least 0.95 |
| Value agreement on paired fields | at least 0.98 |
| Unit and comparator agreement | at least 0.97 each |
| Transcription character disagreement rate | at most 0.02 on readable pages |
| Cohen's kappa for negation, assertion and temporality (entities and fields) | at least 0.8 where defined |

These thresholds are a protocol choice, fixed before any annotation. Below them, find the systematic cause (guide misunderstood, unreadable source, one annotator skipping a section). Fix it with training or a guide clarification, then re-annotate the affected documents. Record the change and its date in the exposure log.

## Decisions (`medtwin.annotation-adjudication-decisions.v1`)

Every worksheet item needs exactly one decision and a written rationale citing what the page image shows.

| Item kind | Allowed choices |
| --- | --- |
| `FIELD_ATTRIBUTE`: paired field, one attribute differs | `A`, `B`, or `EDIT` with the adjudicated value (for example both annotators misread a digit) |
| `FIELD_ONLY_A` / `FIELD_ONLY_B`: field annotated by one annotator only | `KEEP` (it is a printed result) or `DROP` (not a result, duplicate or out of scope) |
| `PAGE_READABILITY` | `A` or `B` |
| `PAGE_TEXT`: transcriptions differ | `A`, `B`, or `EDIT` with the adjudicated transcription. Entities then need re-annotation on the edited text. |
| `PAGE_ENTITIES` | `FOLLOW_TEXT`: entities come from the transcription chosen for the page |

Rules:

- **Image only.** Decide from the page image alone. Never look at MedTwin output, earlier evaluations or the synthetic stress results.
- **No guessing.** When the image cannot settle a value, choose `EDIT` and make the field `UNREADABLE` with a reason.
- **Merged draft.** The adjudicator signs the decisions file. `merge` produces a DRAFT that records the two annotation hashes, the worksheet hash and the decisions hash.
- **Finalization.** The final reviewer, who is not the adjudicator, checks every critical field (values, units, comparators, intervals) against the images before running `--finalize`. A changed page after finalization requires re-review; the tools refuse a stale review digest.

## Reporting

With the evaluation, report the annotator agreement, the number of adjudicated items by kind, and the share of `EDIT` decisions. Report agreement before any MedTwin score, so the reference quality is visible first.
