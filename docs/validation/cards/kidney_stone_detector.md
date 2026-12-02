# Renal calculus detector on CT slices (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "kidney_stone_detector",
  "display_name": "Renal calculus detector on CT slices (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "kidneys",
  "task": "object_detection",
  "label_ontology": [
    "kidney_stone"
  ],
  "framework": "torchvision fasterrcnn_resnet50_fpn_v2",
  "adapter": "app.services.model_inference",
  "modalities": [
    "CT"
  ],
  "supported_inputs": [
    "image/png",
    "image/jpeg"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/kidney_stone_detector-20261024T161540Z/model.pt",
    "exists": true,
    "sha256": "e9267f9a6e9fb36cc08fd27a888096209febf023ce2f140c5f7d38f6839b9fcb",
    "declared_sha256": "e9267f9a6e9fb36cc08fd27a888096209febf023ce2f140c5f7d38f6839b9fcb",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/kidney_stone_detector.json",
    "exists": true,
    "sha256": "3e2c9f7870cf32bac48647e48b73641d3453c1da72a6faf2d92b5fe8577292b2"
  },
  "historical_evaluation": {
    "task_id": "tez-kidney-stone-detection",
    "dataset_id": "tez-roi-aug-kidney-stone",
    "dataset_version": "5085472ca7ecf856a18fb95240da90e16f81462283b0317295ca9cdedd38a7f6",
    "split_method": "re-split by acquisition session joined with pixel near-duplicate groups; stratified by stone present, seed 20261024, fractions {'train': 0.7, 'val': 0.15, 'test': 0.15} (publisher split kept as publisher_split)",
    "split_counts": {
      "train": 909,
      "val": 195,
      "test": 196
    },
    "limitations": [
      "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
      "Internal test split from the same source; no external validation.",
      "Detection scores are not probabilities and are not calibrated.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "5085472ca7ecf856a18fb95240da90e16f81462283b0317295ca9cdedd38a7f6",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "_derived/datasets/tez-kidney-stone-detection/samples.csv",
    "exists": true,
    "sha256": "f82392b0898e9d49d4681b85c5397c6d95181d0f4ce9aa7a786b29eaf04de5fb"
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
