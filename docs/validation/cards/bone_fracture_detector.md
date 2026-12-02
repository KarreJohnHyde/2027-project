# Upper-limb radiograph fracture detector (Roboflow v4, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "bone_fracture_detector",
  "display_name": "Upper-limb radiograph fracture detector (Roboflow v4, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "skeletal",
  "task": "object_detection",
  "label_ontology": [
    "fracture"
  ],
  "framework": "torchvision fasterrcnn_resnet50_fpn_v2",
  "adapter": "app.services.model_inference",
  "modalities": [
    "XRAY"
  ],
  "supported_inputs": [
    "image/png",
    "image/jpeg"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/bone_fracture_detector-20261110T020213Z/model.pt",
    "exists": true,
    "sha256": "902e43ba2d7f0cf38dc2f56def3c2fa4dfef85bb5dccc8e4d61c01b20c213ff1",
    "declared_sha256": "902e43ba2d7f0cf38dc2f56def3c2fa4dfef85bb5dccc8e4d61c01b20c213ff1",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/bone_fracture_detector.json",
    "exists": true,
    "sha256": "fe079628c24796da1b76b20ca6bf7c0a182683d89cbe42b015e1c308f89840cb"
  },
  "historical_evaluation": {
    "task_id": "bone-fracture-detection",
    "dataset_id": "bone-fracture-roboflow-v4",
    "dataset_version": "7ea36477f94704c930bb256fd327adf3ee2bb01af916a176bd7e37a6bcc6f028",
    "split_method": "publisher splits kept",
    "split_counts": {
      "test": 169,
      "train": 3631,
      "val": 348
    },
    "limitations": [
      "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
      "Internal test split from the same source; no external validation.",
      "Detection scores are not probabilities and are not calibrated.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "7ea36477f94704c930bb256fd327adf3ee2bb01af916a176bd7e37a6bcc6f028",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "_derived/datasets/bone-fracture-detection/samples.csv",
    "exists": true,
    "sha256": "f55d74c6cda379db420035b0ddd6001109cc3d1036184c61bb7aa372403c00ab"
  },
  "quality_assessment": null,
  "limitations": [
    "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
    "Internal test split from the same source; no external validation.",
    "Detection scores are not probabilities and are not calibrated.",
    "Research-only output; not validated for clinical use."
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
