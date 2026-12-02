# Medical-imaging deep-learning runtime adapter

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "monai_runtime",
  "display_name": "Medical-imaging deep-learning runtime adapter",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": true,
  "organ": "multi_system",
  "task": "training_and_inference_framework",
  "label_ontology": [],
  "framework": "monai",
  "adapter": "ml_training.volumetric",
  "modalities": [],
  "supported_inputs": [],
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
    "MONAI 1.6.1 is pinned in the CPU and local GPU dependency locks and integrated into the 2-D and 3-D segmentation pipelines; runtime availability is checked separately.",
    "This entry is a framework, not a trained or clinically validated medical model; its presence does not validate any model using it."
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
