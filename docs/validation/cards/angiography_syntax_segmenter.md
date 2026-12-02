# Coronary artery segment segmenter, SYNTAX segments (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "angiography_syntax_segmenter",
  "display_name": "Coronary artery segment segmenter, SYNTAX segments (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "heart",
  "task": "semantic_segmentation",
  "label_ontology": [
    "1",
    "2",
    "3",
    "4",
    "5",
    "6",
    "7",
    "8",
    "9",
    "9a",
    "10",
    "10a",
    "11",
    "12",
    "12a",
    "13",
    "14",
    "14a",
    "15",
    "16",
    "16a",
    "16b",
    "16c",
    "12b",
    "14b"
  ],
  "framework": "MONAI UNet 2D",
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
    "path": "artifacts/training/angiography_syntax_segmenter-20261024T170738Z/model.pt",
    "exists": true,
    "sha256": "3a3882071f72192edaec39a3cfd2449faf6d93f367d11dccf3455ba8824ab0a0",
    "declared_sha256": "3a3882071f72192edaec39a3cfd2449faf6d93f367d11dccf3455ba8824ab0a0",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/angiography_syntax_segmenter.json",
    "exists": true,
    "sha256": "bea890781e6e604e7d5f4b663f836701dc2b9511a33ac189107b55330e7b0315"
  },
  "historical_evaluation": {
    "task_id": "arcade-syntax-segmentation",
    "dataset_id": "arcade",
    "dataset_version": "c21bee6dc5bd0a4ef91711802b7a606cec4d6c08b686ed0af0db7f9c959486ba",
    "split_method": "publisher splits kept",
    "split_counts": {
      "train": 1000,
      "val": 200,
      "test": 300
    },
    "limitations": [
      "Evaluated at the model's 512x512 working resolution; distances are in those pixels, not millimetres.",
      "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
      "Internal test split from the same source; no external validation.",
      "Research-only output; not validated for clinical use.",
      "The conservative duplicate sensitivity analysis excludes every test image in a transitive near-duplicate component spanning publisher splits; it is a post-hoc subset analysis, while the official publisher test result remains unchanged.",
      "No held-out reference mask exists for segment(s) 10a; their per-segment Dice is undefined.",
      "Held-out support is below 20 images for segment(s) 10; their per-segment estimates are unstable."
    ]
  },
  "dataset_version_declared": "c21bee6dc5bd0a4ef91711802b7a606cec4d6c08b686ed0af0db7f9c959486ba",
  "dataset_licence_declared": "CC0 1.0",
  "split_manifest": {
    "path": "_derived/datasets/arcade-syntax-segmentation/samples.csv",
    "exists": true,
    "sha256": "02e870913595492ef2591a249c227e1376a3ae404ef8b477725f870d5fe8602a"
  },
  "quality_assessment": null,
  "limitations": [
    "Evaluated at the model's 512x512 working resolution; distances are in those pixels, not millimetres.",
    "The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.",
    "Internal test split from the same source; no external validation.",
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
