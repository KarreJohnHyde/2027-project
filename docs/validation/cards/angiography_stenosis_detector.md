# Coronary angiography stenosis detector (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "angiography_stenosis_detector",
  "display_name": "Coronary angiography stenosis detector (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "heart",
  "task": "object_detection",
  "label_ontology": [
    "stenosis"
  ],
  "framework": "torchvision fasterrcnn_resnet50_fpn_v2",
  "adapter": "app.services.model_inference",
  "modalities": [
    "ANGIOGRAPHY"
  ],
  "supported_inputs": [
    "image/png",
    "image/jpeg"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/angiography_stenosis_detector-20261024T152607Z/model.pt",
    "exists": true,
    "sha256": "d06224b406d7e9104f25c03921fcbe78c2aedae0752ce74e9bcbfefae49c05b8",
    "declared_sha256": "d06224b406d7e9104f25c03921fcbe78c2aedae0752ce74e9bcbfefae49c05b8",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/angiography_stenosis_detector.json",
    "exists": true,
    "sha256": "406802f388272e81ebcb7ceb319af66bad7c33f27cfab35e27bf654ed3b0adbf"
  },
  "historical_evaluation": {
    "task_id": "arcade-stenosis-detection",
    "dataset_id": "arcade",
    "dataset_version": "2b1fbdaf7fe5431febcddff60f00b542b2ae4def1605941e532ee195d1229a93",
    "split_method": "publisher splits kept",
    "split_counts": {
      "train": 1000,
      "val": 200,
      "test": 300
    },
    "limitations": [
      "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
      "Internal test split from the same source; no external validation.",
      "Detection scores are not probabilities and are not calibrated.",
      "Research-only output; not validated for clinical use.",
      "The conservative duplicate sensitivity analysis excludes every test image in a transitive near-duplicate component spanning publisher splits; it is a post-hoc subset analysis, while the official publisher test result remains unchanged."
    ]
  },
  "dataset_version_declared": "2b1fbdaf7fe5431febcddff60f00b542b2ae4def1605941e532ee195d1229a93",
  "dataset_licence_declared": "CC0 1.0",
  "split_manifest": {
    "path": "_derived/datasets/arcade-stenosis-detection/samples.csv",
    "exists": true,
    "sha256": "a5a69415513ed24b11cabb3f8625fb9025899e6142a9d1ea94c795acd9533642"
  },
  "quality_assessment": null,
  "limitations": [
    "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
    "Internal test split from the same source; no external validation.",
    "Detection scores are not probabilities and are not calibrated.",
    "Research-only output; not validated for clinical use.",
    "The conservative duplicate sensitivity analysis excludes every test image in a transitive near-duplicate component spanning publisher splits; it is a post-hoc subset analysis, while the official publisher test result remains unchanged."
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
