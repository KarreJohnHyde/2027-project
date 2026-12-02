# Colorectal polyp segmenter, endoscopy (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "gi_kvasir_seg_polyp_segmenter",
  "display_name": "Colorectal polyp segmenter, endoscopy (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "intestines",
  "task": "semantic_segmentation",
  "label_ontology": [
    "polyp"
  ],
  "framework": "MONAI UNet 2D",
  "adapter": "app.services.model_inference",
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
    "path": "artifacts/training/gi_kvasir_seg_polyp_segmenter-20261025T080312Z/model.pt",
    "exists": true,
    "sha256": "a5a2c88dc5af67a8993210ca8a3d40ea79b9cd5e0a7cd5f422c1356828115c36",
    "declared_sha256": "a5a2c88dc5af67a8993210ca8a3d40ea79b9cd5e0a7cd5f422c1356828115c36",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/gi_kvasir_seg_polyp_segmenter.json",
    "exists": true,
    "sha256": "2b7ffbac0a7885a048e4a866bcedf35de0877f86e4aba7cffdb7041a19fc3e3a"
  },
  "historical_evaluation": {
    "task_id": "kvasir-seg-polyp-segmentation",
    "dataset_id": "kvasir-seg",
    "dataset_version": "4c97d0496ca08a60e9de783bf16eb8eb576393e16a4c70953ca5b8f3a2c36abb",
    "split_method": "publisher lists: train.txt split group-aware into train/validation (85/15, seed 20261024); val.txt is the frozen test set",
    "split_counts": {
      "train": 748,
      "test": 120,
      "val": 132
    },
    "limitations": [
      "Evaluated at the model's 352x352 working resolution; distances are in those pixels, not millimetres.",
      "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
      "Internal test split from the same source; no external validation.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "4c97d0496ca08a60e9de783bf16eb8eb576393e16a4c70953ca5b8f3a2c36abb",
  "dataset_licence_declared": "Kvasir-SEG terms of use: research and educational purposes only; commercial use forbidden without prior written permission; cite the dataset paper",
  "split_manifest": {
    "path": "_derived/datasets/kvasir-seg-polyp-segmentation/samples.csv",
    "exists": true,
    "sha256": "ff954b037a27ffde3e409616bd74d00f7973aa402f2deed2dba79c62eeaf27d7"
  },
  "quality_assessment": null,
  "limitations": [
    "Evaluated at the model's 352x352 working resolution; distances are in those pixels, not millimetres.",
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
