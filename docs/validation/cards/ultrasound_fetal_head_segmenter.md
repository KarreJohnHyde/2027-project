# Fetal head segmenter and circumference, 2-D ultrasound (HC18, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "ultrasound_fetal_head_segmenter",
  "display_name": "Fetal head segmenter and circumference, 2-D ultrasound (HC18, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "pregnancy",
  "task": "semantic_segmentation",
  "label_ontology": [
    "fetal_head"
  ],
  "framework": "MONAI UNet 2D",
  "adapter": "app.services.model_inference",
  "modalities": [
    "OBSTETRIC_ULTRASOUND"
  ],
  "supported_inputs": [
    "image/png",
    "image/jpeg"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/ultrasound_fetal_head_segmenter-20261115T153811Z/model.pt",
    "exists": true,
    "sha256": "5f529e387444d8c384727f74cc80565013e323c662d85953ef4279fff293d060",
    "declared_sha256": "5f529e387444d8c384727f74cc80565013e323c662d85953ef4279fff293d060",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/ultrasound_fetal_head_segmenter.json",
    "exists": true,
    "sha256": "e1f168b0a0526d6fc8dae8eaa738018a121df66dcb2fcb1c20f7aa783eed34de"
  },
  "historical_evaluation": {
    "task_id": "hc18-fetal-head-segmentation",
    "dataset_id": "hc18-fetal-head",
    "dataset_version": "72af20128b506949329d6cb91204420b2ed4a85f17fcc7fd63a0c1eba53e60bc",
    "split_method": "subject groups (image-name number) 70/15/15, seed 20261024",
    "split_counts": {
      "train": 694,
      "val": 150,
      "test": 155
    },
    "limitations": [
      "Evaluated at the model's 256x256 working resolution; distances are in those pixels, not millimetres.",
      "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
      "Internal test split from the same source; no external validation.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "72af20128b506949329d6cb91204420b2ed4a85f17fcc7fd63a0c1eba53e60bc",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "_derived/datasets/hc18-fetal-head-segmentation/samples.csv",
    "exists": true,
    "sha256": "7b8113096fd336e5f686ccd5511e573b416aad29e56986ef6dc2e25441f1d2a7"
  },
  "quality_assessment": null,
  "limitations": [
    "Evaluated at the model's 256x256 working resolution; distances are in those pixels, not millimetres.",
    "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
    "Internal test split from the same source; no external validation.",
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
