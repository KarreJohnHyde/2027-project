# Radiology report observations and anatomy (RadGraph-XL, third-party)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "radgraph_adapter",
  "display_name": "Radiology report observations and anatomy (RadGraph-XL, third-party)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "multi_system",
  "task": "entity_relation_extraction",
  "label_ontology": [
    "Observation::definitely present",
    "Observation::definitely absent",
    "Observation::uncertain",
    "Anatomy::definitely present",
    "located_at",
    "modify",
    "suggestive_of"
  ],
  "framework": "radgraph 0.1.18 (AllenNLP-based DyGIE++; transformers 4.57.6)",
  "adapter": "app.services.radgraph_adapter",
  "modalities": [
    "DOCUMENT"
  ],
  "supported_inputs": [
    "text/plain"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/third_party/radgraph/radgraph-xl",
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
    "Third-party model (Stanford AIMI) trained on radiology reports (chest X-ray, and CT/MRI for the XL model); MedTwin did not train it and has no annotated corpus to evaluate it.",
    "Runs only on sentences of pages typed as imaging reports; each observation is a separate statement (MODEL_RADGRAPH_OBSERVATION) and never replaces a rule statement.",
    "Its own presence label gives negation and certainty, and located_at gives the anatomical site; temporality and experiencer come from the rule extractor.",
    "Relations can be odd (for example 'normal' located at 'size'); every output needs review."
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
