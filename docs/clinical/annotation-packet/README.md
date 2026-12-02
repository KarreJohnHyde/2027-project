# Independent document-extraction reference: annotation and adjudication packet

Prepared 2026-11-17. This packet makes an independent evaluation of MedTwin's report extraction possible. It does not contain, create or certify any reference data. Nothing in it may be filled in from MedTwin output.

## What exists and what is missing

| Item | State |
| --- | --- |
| Reference format: page transcription, fields, entities, review | Exists: `medtwin.review-document-annotation.v1`, validated by `scripts/review_document_annotations.py` |
| Evaluation against independent references (OCR, fields, NLP) | Exists: `scripts/evaluate_independent_reports.py`. See [EVALUATOR_AUDIT.md](EVALUATOR_AUDIT.md) for its known limits before use. |
| Double annotation and adjudication | Added 2026-11-17: `scripts/adjudicate_document_annotations.py` |
| Permitted source documents | **Missing.** Needs a data-use authority and permission records (template below). |
| Two independent annotators, an adjudicator and a final reviewer | **Missing.** Four distinct people; templates below. |
| Owner-supplied reports already inspected during development | Classified as **development inputs**. They must never enter a `test` or `external_test` split, including as copies or redacted versions. Record their hashes in the exposure log. |

## Roles (four distinct people)

1. **Annotator A** and **annotator B** each transcribe and label every page independently. Neither sees MedTwin output, the other's work, or any earlier MedTwin result for the document.
2. The **adjudicator** resolves every disagreement in the worksheet, with a written rationale. The adjudicator is not A or B.
3. The **final reviewer** is a clinician who checks the merged reference's critical fields and finalizes it. The final reviewer is not the adjudicator.

The prediction producer, meaning whoever runs MedTwin for the evaluation, is none of these four.

## Workflow and commands

Keep every file except this packet outside the repository, or under the git-ignored `artifacts/` or `.cache/` directories. Worksheets and merged bundles hold transcribed values.

1. **Select and freeze sources.** Follow [SAMPLING_PLAN.md](SAMPLING_PLAN.md).
   - Render every page of every permitted PDF with pypdfium2 at 300 dpi, full page, no rotation.
   - Write a `medtwin.review-page-inventory.v1` inventory (template below) and a `medtwin.independent-full-report-inventory.v1` inventory.
   - Record the SHA-256 of each PDF and page image. From this point, sources never change.
2. **Initialize blank drafts**, one per annotator, from the same inventory:
   `python scripts/review_document_annotations.py --init PRIVATE/page-inventory.json --out PRIVATE/annotator-a.json` (repeat for B).
3. **Annotate independently.** Follow [ANNOTATION_GUIDE.md](ANNOTATION_GUIDE.md). Validate drafts while working:
   `python scripts/review_document_annotations.py --validate PRIVATE/annotator-a.json`
4. **Compare.** This writes aggregate agreement (no values) and a private worksheet:
   `python scripts/adjudicate_document_annotations.py compare --a PRIVATE/annotator-a.json --b PRIVATE/annotator-b.json --annotator-a A-ID --annotator-b B-ID --out PRIVATE/compare`
   - Check the agreement thresholds in [ADJUDICATION_PROTOCOL.md](ADJUDICATION_PROTOCOL.md).
   - If agreement falls below them, retrain the annotators on the guide and re-annotate. Do not adjudicate around a systematic misunderstanding.
5. **Adjudicate.** The adjudicator writes a `medtwin.annotation-adjudication-decisions.v1` file covering every worksheet item ([template](templates/adjudication-decisions.template.json)), then runs:
   `python scripts/adjudicate_document_annotations.py merge --a PRIVATE/annotator-a.json --b PRIVATE/annotator-b.json --worksheet PRIVATE/compare/worksheet.json --decisions PRIVATE/decisions.json --out PRIVATE/merged.json`
6. **Finalize.** The final reviewer checks critical fields against the page images, then runs:
   `python scripts/review_document_annotations.py --finalize PRIVATE/merged.json --annotator ADJUDICATOR-ID --reviewer FINAL-REVIEWER-ID --attest-manual-transcription --attest-independent-critical-review --out PRIVATE/reference.json`
7. **Bind permissions.** Write one permission record per source PDF, bound to the SHA-256 of the finalized `reference.json` ([template](templates/permission-record.template.json)).
8. **Evaluate once.** Run MedTwin only now, after the reference is frozen:
   `python scripts/evaluate_independent_reports.py --inventory PRIVATE/full-report-inventory.json --annotations PRIVATE/reference.json --permissions PRIVATE/permissions.json --out PRIVATE/evaluation.json`
   - Record the run in the exposure log.
   - Any document scored here becomes exposed. A re-run after an extractor change is a new development measurement, not a fresh test.

## Templates

- [templates/page-inventory.template.json](templates/page-inventory.template.json): rendered page inventory.
- [templates/full-report-inventory.template.json](templates/full-report-inventory.template.json): full-report inventory with reference provenance.
- [templates/permission-record.template.json](templates/permission-record.template.json): one permission record per source PDF.
- [templates/adjudication-decisions.template.json](templates/adjudication-decisions.template.json): the adjudicator's decisions.
- [templates/role-attestation.md](templates/role-attestation.md): independence and confidentiality attestation for each role.
- [templates/exposure-log.template.csv](templates/exposure-log.template.csv): which document was seen by whom, and when.

## Field-level errors already known (synthetic stress test, 2026-11-17)

The production extractor was run on generated synthetic reports with known truth. The errors and their root causes are in `docs/implementation/2026-11-17/RECONCILIATION_AND_RESULTS.md`. Annotators must not be shown those findings or the stress documents. The independent reference must measure the extractor as it is, not a format checklist.
