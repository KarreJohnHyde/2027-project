# Pulmonary imaging inference adapter

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "lung_imaging_adapter",
  "display_name": "Pulmonary imaging inference adapter",
  "state": "NOT_CONFIGURED",
  "registry_status": "WEIGHTS_MISSING",
  "processor_only": false,
  "organ": "lungs",
  "task": "unselected",
  "label_ontology": [],
  "framework": "pytorch_monai",
  "adapter": "planned.imaging.lung",
  "modalities": [
    "CT",
    "XRAY"
  ],
  "supported_inputs": [
    "image/png",
    "image/jpeg",
    "application/dicom",
    "application/nifti"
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
    "Generic placeholder. Lungs are covered by task models: CT lung lobes by ct_totalsegmentator_v2 (with a local LUNA16 check), chest radiograph findings by cxr_torchxrayvision_densenet121.",
    "No MedTwin-trained lung model is registered; LUNA16 nodule detection would need its own training and evaluation."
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
