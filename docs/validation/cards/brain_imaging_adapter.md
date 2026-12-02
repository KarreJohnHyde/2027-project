# Brain MRI/CT inference adapter

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "brain_imaging_adapter",
  "display_name": "Brain MRI/CT inference adapter",
  "state": "NOT_CONFIGURED",
  "registry_status": "WEIGHTS_MISSING",
  "processor_only": false,
  "organ": "brain",
  "task": "unselected",
  "label_ontology": [],
  "framework": "pytorch_monai",
  "adapter": "planned.imaging.brain",
  "modalities": [
    "MRI",
    "CT"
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
    "Generic placeholder. Intracranial haemorrhage on head CT slices is covered by brain_ct_rsna_ich_classifier (RSNA ICH, owner-confirmed licence, 2026-11-04); whole-brain masks on CT by ct_totalsegmentator_v2.",
    "Ischaemic stroke lesions on diffusion MRI are covered by brain_mri_stroke_lesion_segresnet (ISLES 2022) and glioma sub-regions on multi-sequence MRI by brain_mri_glioma_segresnet (Medical Segmentation Decathlon); brain infection has no licensed labelled data."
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
