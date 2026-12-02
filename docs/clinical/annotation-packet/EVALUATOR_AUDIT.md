# Audit of the document-extraction evaluators (2026-11-17)

Two evaluators exist:
- **The independent-report evaluator** (`scripts/evaluate_independent_reports.py`, committed). It runs OCR and the rules on page images and compares them with finalized `medtwin.review-document-annotation.v1` references.
- **The document-field evaluator** (`backend/app/services/document_field_evaluation.py`, `medtwin.document-fields.v1`, uncommitted). It compares two JSON files and serves the Validation Center.

The audit read both, then ran them against the production extractor on generated synthetic reports with known truth (`scripts/document_extraction_stress.py`, run 3). No real report was used.

| ID | Severity | Finding | Evidence | Recommendation |
| --- | --- | --- | --- | --- |
| A1 | High | The independent-report evaluator does not measure the production path. Its predictor (`predict_page`) always OCRs the rendered page and applies a subset of the rules. Production reads the PDF text layer whenever a page has at least 20 embedded characters (`backend/app/services/document_parser.py:154-196`). Production also de-identifies the text first, adds qualitative results, excludes non-clinical ranges and quarantines screenshot packets (`backend/app/services/nlp_processor.py:1921-1956`). | Code reading. In the stress test the text-layer path and the OCR path differed on 3 numeric fields and 2 statements. | Score the production entry point `analyze_clinical_report` per document. Map each measurement to page coordinates: from OCR line boxes, or from pypdfium2 character boxes for text-layer pages. Report results per acquisition path. |
| A2 | High | The document-field evaluator has no adapter from MedTwin output, and it pairs fields by `page + analyte:occurrence` key. Whoever writes the prediction file chooses the keys. One missed early occurrence shifts every later occurrence of that analyte. | Cross-check, plain-text path of the two-page report: the extractor found only the second glucose. v1 then scored a value error plus a miss where region pairing scores one miss. Numeric agreement was 0.980 on the text path versus 1.000 on the born-digital path for the same readings. | Pair by page, analyte and source-box overlap, as the independent-report evaluator does. Alternatively, publish one deterministic adapter and freeze it with the reference. |
| A3 | Medium | Unit comparison differs between evaluators. v1 compares case-sensitively and treats the extractor's unitless placeholder `{ratio}` as a unit; the other evaluator casefolds. | Cross-check: 2 of 49 paired fields (cholesterol/HDL ratio, INR) were scored as unit errors by v1 although the printed result has no unit. | Normalize case and UCUM annotations (`{...}`) the same way in both. Publish the unit-equivalence table with the reference. |
| A4 | Medium | Neither format scores everything the errors live in. v1 has no reference interval, printed flag, specimen, date or qualitative result. The annotation format has no printed-flag attribute. | Stress test: on the text paths, 2 interval errors and 1 lost flag, and 3 whole fields dropped because of a flag or qualifier layout. | Add `flag` to the annotation format. Add interval and flag comparison to v1, or retire v1 for reporting. |
| A5 | Medium (owner decision) | The independent-report evaluator accepts only `LOCAL_COMMERCIAL_DEVELOPMENT_EVALUATION` permission scope. The owner moved research work to the non-commercial research profile on 2026-11-14, so a research-only data-use authorization cannot be evaluated. | `scripts/evaluate_independent_reports.py:79` | Owner to decide how research-profile evaluations are permitted and recorded. The gate was not changed. |
| A6 | Low | Both evaluators report aggregates only. A real evaluation cannot list which fields failed, which is needed to fix the extractor. | Code reading | Add a private per-field output (document pseudonym, page, analyte, error kind; no values) written only to ignored or external paths, as the stress harness does for synthetic data. |
| A7 | Low | Once A1 is fixed, text-layer pages need source boxes. Production attaches boxes only to OCR pages. | `nlp_processor.py:1959-1979` | Derive boxes from pypdfium2 character boxes for embedded-text spans. |
| A8 | Info | The annotation format records one annotator and one reviewer. Double annotation, agreement and adjudication had no tool. | Code reading | Addressed: `scripts/adjudicate_document_annotations.py` and this packet. |
| A9 | Info | Results from the two evaluators are not comparable: different pairing, units and scope. | A2 to A4 | Use one canonical evaluator for any reported number. |

Verified as working in this audit:
- strict refusal of unfinalized, mixed or exposed references;
- hash binding of sources, page images and permissions;
- subject and site leakage checks (v1);
- exact decimal comparison;
- screenshot pages counted as false positives.

The existing unit tests (25 annotation tests and the v1 tests) pass, and both evaluators ran without error in the cross-check.
