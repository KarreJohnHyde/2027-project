# Transparent clinical-text rules baseline

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "clinical_rules_v1",
  "display_name": "Transparent clinical-text rules baseline",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": true,
  "organ": "multi_system",
  "task": "entity_assertion_temporality_extraction",
  "label_ontology": [
    "clinical_entity",
    "negation",
    "temporality"
  ],
  "framework": "python_rules",
  "adapter": "app.services.nlp_processor",
  "modalities": [
    "DOCUMENT"
  ],
  "supported_inputs": [
    "text/plain",
    "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": null,
    "exists": false,
    "sha256": null,
    "declared_sha256": null,
    "matches_declared": false
  },
  "evaluation_report": {
    "path": null,
    "exists": false,
    "sha256": null
  },
  "historical_evaluation": {},
  "dataset_version_declared": null,
  "dataset_licence_declared": null,
  "split_manifest": {
    "path": null,
    "exists": false,
    "sha256": null
  },
  "quality_assessment": null,
  "limitations": [
    "Transparent rule baseline, not a trained clinical language model.",
    "No licensed annotated-corpus evaluation has been completed.",
    "Pages without embedded text are read by local OCR (RapidOCR); OCR-derived measurements are marked OCR_RULE_BASELINE and OCR accuracy is not validated.",
    "All extracted statements require human review."
  ],
  "validation_readiness": null,
  "rights_resources_declared": [],
  "exact_purpose_rights_review": "UNVERIFIED_BY_THIS_AUDIT",
  "clinical_activation": false,
  "public_commercial_eligibility": "NOT_ESTABLISHED",
  "current_task_execution": "NOT_EXECUTED_BY_THIS_AUDIT",
  "independent_external_validation": "NOT_VERIFIED_BY_THIS_AUDIT"
}
```
