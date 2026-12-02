# Biomedical named-entity recognition adapter

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "scispacy_adapter",
  "display_name": "Biomedical named-entity recognition adapter",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "multi_system",
  "task": "biomedical_entity_recognition",
  "label_ontology": [
    "DISEASE",
    "CHEMICAL"
  ],
  "framework": "spacy_scispacy",
  "adapter": "app.services.scispacy_adapter",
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
    "Runs in WSL because Windows Smart App Control blocks spaCy's native extensions on this host; on by default wherever its WSL environment is installed (MEDTWIN_SCISPACY=auto; off in tests and on Vercel), about 13-17 s per report.",
    "Secondary statements only: each entity gets the rule extractor's negation/certainty/temporality context and its own extractor_version; the report label and rule statements are unchanged.",
    "Pretrained publisher pipeline (BC5CDR diseases/chemicals); MedTwin has no annotated clinical corpus, so no task-specific evaluation exists."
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
