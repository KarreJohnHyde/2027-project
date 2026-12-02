# medSpaCy ConText and section check (second opinion on assertion context)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "medspacy_context_adapter",
  "display_name": "medSpaCy ConText and section check (second opinion on assertion context)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": true,
  "organ": "multi_system",
  "task": "context_assertion_comparison",
  "label_ontology": [
    "is_negated",
    "is_uncertain",
    "is_hypothetical",
    "is_historical",
    "is_family"
  ],
  "framework": "medspacy 1.3.1 (PyRuSH sentences, ConText, sectionizer)",
  "adapter": "app.services.clinical_nlp_adapter",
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
    "Rule-based (ConText algorithm with medSpaCy's default rules), not a trained model.",
    "Re-assesses the span of every rule statement; agreement and each disagreement are recorded in the report's provenance. It never changes rule statements or the report label.",
    "No annotated clinical corpus evaluation; agreement between two rule systems is not accuracy."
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
