# CT kidney and renal-tumour segmenter, 3-D (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "ct_kidney_tumour_segresnet",
  "display_name": "CT kidney and renal-tumour segmenter, 3-D (research)",
  "state": "UNVALIDATED",
  "registry_status": "FAILED",
  "processor_only": false,
  "organ": "kidneys",
  "task": "volumetric_semantic_segmentation",
  "label_ontology": [
    "background",
    "kidney",
    "renal_tumour"
  ],
  "framework": "MONAI SegResNet (PyTorch), 3-D",
  "adapter": "ml_training.volumetric_multichannel",
  "modalities": [
    "CT_ABDOMEN_VOLUME"
  ],
  "supported_inputs": [
    "application/x-nifti",
    "application/gzip"
  ],
  "input_contract": "volume_nifti",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/ct_kidney_tumour_segresnet-20261109/best.pt",
    "exists": true,
    "sha256": "9acfa4f810ff7eb7be0e35c9ff465f1dee9385f7dc4ce9141ee54ae6e58651a2",
    "declared_sha256": "9acfa4f810ff7eb7be0e35c9ff465f1dee9385f7dc4ce9141ee54ae6e58651a2",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/ct_kidney_tumour_segresnet.json",
    "exists": true,
    "sha256": "35ecc1dfc18b0fe91f9611b87a70c0c7383cee89cf40404c5af4fa37e6682578"
  },
  "historical_evaluation": {
    "task_id": "kits19-kidney-tumour-segmentation",
    "dataset_id": "kits19-labels",
    "dataset_version": "455cfd7c06b0a16e608b510704e19226da325a82729425b8c1a696c05ff575dd",
    "split_method": "patients split by sha256(seed:patient_id) ordering (ml_training.volumetric_manifest)",
    "split_counts": {
      "train": 146,
      "val": 32,
      "test": 32
    },
    "test_n": 32,
    "metrics": {
      "mean_case_macro_dice": 0.4164542417174584,
      "mean_case_macro_dice_95ci": {
        "status": "COMPUTED",
        "low": 0.4019337681558315,
        "high": 0.42892280657168036,
        "resamples": 2000,
        "unit": "patient"
      },
      "per_structure": {
        "kidney": {
          "mean_dice": 0.8329084834349167,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.803867536311663,
            "high": 0.8578456131433607,
            "resamples": 2000,
            "unit": "patient"
          },
          "mean_iou": 0.7210898430128234,
          "scored_cases": 32,
          "reference_positive_cases": 32,
          "both_empty_cases_excluded": 0
        },
        "renal_tumour": {
          "mean_dice": 0.0,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.0,
            "high": 0.0,
            "resamples": 2000,
            "unit": "patient"
          },
          "mean_iou": 0.0,
          "scored_cases": 32,
          "reference_positive_cases": 32,
          "both_empty_cases_excluded": 0
        }
      }
    },
    "limitations": [
      "Internal held-out patients only; no independent external or clinical validation.",
      "Renal-surgery cohort; healthy kidneys and incidental lesions in general populations are not established use cases.",
      "Tumour masks do not determine histology, malignancy, stage or treatment.",
      "One contrast abdominal CT volume in Hounsfield units within the recorded development geometry and intensity envelope.",
      "Initial bounded training experiment; measured results must be assessed before proposing further research use.",
      "FAILED TARGET: zero held-out Dice for renal_tumour. Upload inference is blocked; a zero mask must not imply absence of disease.",
      "Research-only output; not clinically validated and not for diagnosis or treatment decisions.",
      "Evaluation and serving use float16 autocast on CUDA with cuDNN autotuning; a rerun of training can differ slightly."
    ]
  },
  "dataset_version_declared": "455cfd7c06b0a16e608b510704e19226da325a82729425b8c1a696c05ff575dd",
  "dataset_licence_declared": "CC BY-NC-SA 4.0 (KiTS19 data); local non-commercial research only",
  "split_manifest": {
    "path": "_derived/datasets/kits19-segmentation/manifest.json",
    "exists": true,
    "sha256": "25bc4e50d83e8e292ea7aa13c14f9199c80216f44a279578ae616beb0fa1ebaf"
  },
  "quality_assessment": {
    "status": "FAILED_DECLARED_TARGET",
    "failed_targets": [
      "renal_tumour"
    ],
    "rule": "A declared target with zero mean Dice despite positive held-out references blocks upload use. This is not a clinical acceptance threshold."
  },
  "limitations": [
    "Internal held-out patients only; no independent external or clinical validation.",
    "Renal-surgery cohort; healthy kidneys and incidental lesions in general populations are not established use cases.",
    "Tumour masks do not determine histology, malignancy, stage or treatment.",
    "One contrast abdominal CT volume in Hounsfield units within the recorded development geometry and intensity envelope.",
    "Initial bounded training experiment; measured results must be assessed before proposing further research use.",
    "FAILED TARGET: zero held-out Dice for renal_tumour. Upload inference is blocked; a zero mask must not imply absence of disease.",
    "Research-only output; not clinically validated and not for diagnosis or treatment decisions.",
    "Evaluation and serving use float16 autocast on CUDA with cuDNN autotuning; a rerun of training can differ slightly."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "FAILED_DECLARED_TARGET",
    "run_scope": "RESEARCH"
  },
  "rights_resources_declared": [],
  "exact_purpose_rights_review": "UNVERIFIED_BY_THIS_AUDIT",
  "clinical_activation": false,
  "public_commercial_eligibility": "NOT_ESTABLISHED",
  "current_task_execution": "NOT_EXECUTED_BY_THIS_AUDIT",
  "independent_external_validation": "NOT_VERIFIED_BY_THIS_AUDIT"
}
```
