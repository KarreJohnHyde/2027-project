# Gastrointestinal endoscopy inference adapter

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "gi_endoscopy_adapter",
  "display_name": "Gastrointestinal endoscopy inference adapter",
  "state": "NOT_CONFIGURED",
  "registry_status": "WEIGHTS_MISSING",
  "processor_only": false,
  "organ": "gastrointestinal_tract",
  "task": "unselected",
  "label_ontology": [],
  "framework": "pytorch_monai",
  "adapter": "planned.imaging.gastrointestinal",
  "modalities": [
    "ENDOSCOPY"
  ],
  "supported_inputs": [
    "image/png",
    "image/jpeg"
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
    "Generic placeholder, superseded: GI endoscopy runs on the three trained task models gi_kvasir_v2_classifier, gi_gastrovision_27class_classifier and gi_kvasir_seg_polyp_segmenter."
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
