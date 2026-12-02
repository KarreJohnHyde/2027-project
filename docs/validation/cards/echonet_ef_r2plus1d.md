# Ejection fraction from apical-4-chamber echo video (exploratory research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "echonet_ef_r2plus1d",
  "display_name": "Ejection fraction from apical-4-chamber echo video (exploratory research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "heart",
  "task": "video_regression",
  "label_ontology": [
    "ejection_fraction_percent"
  ],
  "framework": "torchvision r2plus1d_18",
  "adapter": "app.services.echo_inference",
  "modalities": [
    "ECHO"
  ],
  "supported_inputs": [
    "video/mp4",
    "video/x-msvideo"
  ],
  "input_contract": "echo_video",
  "input_envelope": {
    "size": [
      112,
      112
    ],
    "fps_range": [
      38.0,
      64.0
    ],
    "min_frames": 63,
    "max_coloured_pixel_fraction": 0.05,
    "development_split": "train"
  },
  "checkpoint": {
    "path": "artifacts/training/echonet_ef_r2plus1d-20261106T110751Z/model.pt",
    "exists": true,
    "sha256": "3e1c66b3146fb65d7bf7d59459a9f3271c5c7821bd12e719bc10c86170180f83",
    "declared_sha256": "3e1c66b3146fb65d7bf7d59459a9f3271c5c7821bd12e719bc10c86170180f83",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/echonet_ef_r2plus1d.json",
    "exists": true,
    "sha256": "0dfdc6791e7bab31a7c57009595c77a8b3730eb71a50f4dc5df8272038a6562e"
  },
  "historical_evaluation": {
    "task_id": "echonet-ef-regression",
    "dataset_id": "echonet-dynamic",
    "dataset_version": "726716534d4811656b6798c796cb821636481d63ce3de94e583070a6ede5b009",
    "split_method": "publisher splits kept (FileList.csv Split; one video per patient)",
    "split_counts": {
      "val": 1288,
      "train": 7465,
      "test": 1277
    },
    "limitations": [
      "Internal test on the publisher's EchoNet-Dynamic split (one centre); no external or clinical validation.",
      "EchoNet-format input only: 112 x 112 apical-4-chamber videos with the sector cropped and masked; other formats are refused, never resized.",
      "One estimate per video from averaged clips; no beat-by-beat segmentation and no end-systolic/end-diastolic frame selection.",
      "Trained from random initialisation (no pretrained video weights); evaluated under float16 autocast on CUDA.",
      "Research-only output; not for diagnosis or treatment decisions."
    ]
  },
  "dataset_version_declared": "726716534d4811656b6798c796cb821636481d63ce3de94e583070a6ede5b009",
  "dataset_licence_declared": "Stanford AIMI Research Use Agreement: personal, non-commercial research only; no redistribution; each user registers individually",
  "split_manifest": {
    "path": "_derived/datasets/echonet-ef-regression/samples.csv",
    "exists": true,
    "sha256": "43a002279869e70f44e1f52d621e24c5e3e96d5db8d355714f771810c9591299"
  },
  "quality_assessment": null,
  "limitations": [
    "Internal test on the publisher's EchoNet-Dynamic split (one centre); no external or clinical validation.",
    "EchoNet-format input only: 112 x 112 apical-4-chamber videos with the sector cropped and masked; other formats are refused, never resized.",
    "One estimate per video from averaged clips; no beat-by-beat segmentation and no end-systolic/end-diastolic frame selection.",
    "Trained from random initialisation (no pretrained video weights); evaluated under float16 autocast on CUDA.",
    "Research-only output; not for diagnosis or treatment decisions.",
    "One-epoch, 16-video development control; negative test R2. Not a reliable EF measurement or clinical model."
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
