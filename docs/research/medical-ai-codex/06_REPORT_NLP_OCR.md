# Universal document intelligence: DOCX, CSV, XLSX, PDF and clinical NLP

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Execute
Retain the verified document order, cell provenance, source quotation verification and report routing changes. Add regression fixtures for nested/merged tables, interleaved paragraphs/tables, duplicate quotations, malformed documents, OCR uncertainty, conflicting examination dates, units, negation, laterality and version mismatch. Preserve exact source offsets and confidence semantics; never highlight an unverified span. Use existing rule extraction, RapidOCR, spaCy/scispaCy, medSpaCy and RadGraph adapters with availability checks. Evaluate MedCAT/terminology linking only when licensed resources exist. Treat unsupported handwriting or layout as unavailable rather than silently fabricating extraction.

## Done when
End-to-end upload→report→finding→source reference→review→export works for supported formats. Synthetic checks are separate from annotated real-report performance. A lawful independently annotated clinical benchmark measures entity/relation F1, assertion, laterality, dates, numeric values, units and provenance. Keep uncertain findings withheld.

## Source directive scope (transcript lines 697–781)

### WORK PACKAGE 02 — UNIVERSAL MEDICAL REPORT INTELLIGENCE

Improve the full document ingestion and extraction pipeline for:

- DOCX.

- PDF.

- Scanned medical reports.

- Medical report photographs.

- Handwritten reports where supported and validated.

- CSV and XLSX.

- TXT and Markdown.

- HL7 and FHIR.

- Radiology reports.

- Pathology reports.

- Laboratory reports.

- Discharge summaries.

- Historical clinical records.

Evaluate and integrate appropriate components:

- RapidOCR.

- spaCy.

- scispaCy.

- medSpaCy.

- BiomedBERT.

- BioBERT.

- ClinicalBERT.

- PubMedBERT-family models.

- RadGraph and RadGraph-XL.

- MedCAT.

- Lawfully available medical terminology and ontology resources.

- Document layout and table recognition models.

- Do not install or combine redundant models without benchmarking their contribution.

- Implement BiomedBERT Phase 2 subject to its protocol, resource and data-rights gates.

Develop and evaluate extraction of:

- Organs and anatomical structures.

- Diseases and abnormalities.

- Symptoms and documented diagnoses.

- Anatomical locations and laterality.

- Lesion sizes and measurements.

- Severity and progression.

- Negation, uncertainty and historical context.

- Laboratory values, units and reference intervals.

- Medical dates and examination identities.

- Relationships between findings and anatomical sites.

Preserve source text, document references, table-cell provenance and extraction confidence semantics.

Develop a lawful, independently annotated real medical report benchmark. Do not confuse PubMed literature performance with medical report performance.

## Source directive scope (transcript lines 2176–2208)

### 7. MEDICAL DOCUMENT AND NLP DATASETS

Acquire and prepare lawful datasets for:

- Medical report understanding.

- Clinical named entity recognition.

- Organ and disease recognition.

- Medical concept linking.

- Negation and speculation.

- Clinical temporal extraction.

- Severity and anatomical laterality.

- Medical relationship extraction.

- Laboratory result extraction.

- OCR and document layout recognition.

- DOCX and PDF report analysis.

- Evaluate appropriate biomedical and clinical corpora.

- Complete BiomedBERT Phase 2 under its approved scientific protocol.

Build independent annotated clinical report benchmarks instead of relying solely on biomedical literature.

- Preserve exact character offsets, source evidence and annotation guidelines.
