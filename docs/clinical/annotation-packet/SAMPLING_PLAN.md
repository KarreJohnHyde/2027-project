# Sampling plan

## Eligible sources

- **Eligible:** de-identified laboratory and clinical reports for which a data-use authority has granted local evaluation, recorded per source PDF in a permission record.
- **Not eligible:** documents previously opened, processed or inspected during MedTwin development, including the owner-supplied reports (originals, copies and redacted versions) and any report used to tune rules. They stay development inputs.
- **Not eligible:** documents scored by any earlier MedTwin evaluation.

## Strata

Select documents before anyone sees MedTwin output, stratified so each stratum is reported separately:

| Stratum | Why it matters (synthetic stress test, 2026-11-17) |
| --- | --- |
| Born-digital PDF with a text layer | Production reads the text layer; the evaluator currently OCRs instead (audit finding A1) |
| Scanned PDF (image only) | OCR dropped inter-word spaces and misread units in the stress test |
| Photographed paper report | Not covered by the stress test |
| Table layout with flags in the result column | Flags between value and unit dropped whole fields |
| Inline narrative with measurements | Prose measurements were read correctly in the stress test; still needs real data |

Use at least three laboratories or sites. Hold one site out entirely as `external_test`. Keep every document of one patient in one split; the patient is the subject group.

## Size

Planning assumptions:
- field recall around 0.9;
- about 15 fields per document;
- intra-document correlation around 0.2, giving a design effect of about 3.8.

These are assumptions to be checked against the first annotated batch, not measurements.

| Target precision (95% interval half-width on field recall) | Fields | Documents (about 15 fields each) |
| --- | --- | --- |
| ±5 percentage points | about 525 | about 35 |
| ±3 percentage points | about 1,460 | about 100 |

Split the documents across strata, with at least 10 documents per reported stratum. Estimate intervals with a cluster bootstrap over subject groups, not over fields.

## Exposure control

Record every document's SHA-256, its split and every person or process that viewed it in the exposure log, before and after annotation. A document becomes exposed when it is scored, or when its MedTwin output is viewed. It cannot return to `test`.
