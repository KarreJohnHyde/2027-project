# MRI hippocampus head and body segmenter, 3-D (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "mri_hippocampus_segresnet",
  "display_name": "MRI hippocampus head and body segmenter, 3-D (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "brain",
  "task": "volumetric_semantic_segmentation",
  "label_ontology": [
    "background",
    "anterior",
    "posterior"
  ],
  "framework": "MONAI SegResNet (PyTorch), 3-D",
  "adapter": "ml_training.volumetric_multichannel",
  "modalities": [
    "BRAIN_MRI_HIPPOCAMPUS_CROP"
  ],
  "supported_inputs": [
    "application/x-nifti",
    "application/gzip"
  ],
  "input_contract": "volume_nifti",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/mri_hippocampus_segresnet-run/best.pt",
    "exists": true,
    "sha256": "166d343db00521d194cac06699972a5a171ec71016fd8ba73d24005fff604bbb",
    "declared_sha256": "166d343db00521d194cac06699972a5a171ec71016fd8ba73d24005fff604bbb",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/mri_hippocampus_segresnet.json",
    "exists": true,
    "sha256": "2119440c8d5ceb80682a9aceb51363fc4da160f990a41d0b03a653037912ef72"
  },
  "historical_evaluation": {
    "task_id": "msd-hippocampus-segmentation",
    "dataset_id": "msd-task04-hippocampus",
    "dataset_version": "f7c55f66c67368646b8eeb7885ed8d97c55d4c9d80c1b7c87fae893dcda4af4f",
    "split_method": "patients split by sha256(seed:patient_id) ordering (ml_training.volumetric_manifest)",
    "split_counts": {
      "train": 182,
      "val": 39,
      "test": 39
    },
    "test_n": 39,
    "metrics": {
      "mean_case_macro_dice": 0.8752854709099236,
      "mean_case_macro_dice_95ci": {
        "status": "COMPUTED",
        "low": 0.8641308722691435,
        "high": 0.8859793573860512,
        "resamples": 2000,
        "unit": "patient"
      },
      "per_structure": {
        "anterior": {
          "mean_dice": 0.8834978451072077,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.8718943328796684,
            "high": 0.8944644916528226,
            "resamples": 2000,
            "unit": "patient"
          },
          "mean_iou": 0.7931786180258141,
          "scored_cases": 39,
          "reference_positive_cases": 39,
          "both_empty_cases_excluded": 0
        },
        "posterior": {
          "mean_dice": 0.8670730967126394,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.8547047889104968,
            "high": 0.8790816387084055,
            "resamples": 2000,
            "unit": "patient"
          },
          "mean_iou": 0.7673595363770831,
          "scored_cases": 39,
          "reference_positive_cases": 39,
          "both_empty_cases_excluded": 0
        }
      },
      "regions": {
        "hippocampus": {
          "mean_dice": 0.900766384191833,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.8932710096750623,
            "high": 0.9078477961565093,
            "resamples": 2000,
            "unit": "patient"
          },
          "scored_cases": 39,
          "labels": [
            1,
            2
          ]
        }
      }
    },
    "limitations": [
      "Input is a small T1 MRI crop around one hippocampus as in the Decathlon release; whole-brain scans are outside its envelope.",
      "Cohort of healthy adults and adults with a psychotic disorder; hippocampal volume here is a research measurement, not a dementia or epilepsy diagnosis.",
      "Internal held-out test only; no external or clinical validation.",
      "Research-only output; not clinically validated and not for diagnosis or treatment decisions.",
      "Trained and evaluated on CPU in float32 (GPU training on hold); serving on a CUDA device uses float16 autocast and can differ slightly."
    ]
  },
  "dataset_version_declared": "f7c55f66c67368646b8eeb7885ed8d97c55d4c9d80c1b7c87fae893dcda4af4f",
  "dataset_licence_declared": "CC BY-SA 4.0 (Medical Segmentation Decathlon Task04 Hippocampus)",
  "split_manifest": {
    "path": "_derived/datasets/msd-hippocampus/manifest.json",
    "exists": true,
    "sha256": "697c4063dedb885cfc3984be679b216ed62fa7c1ba2b20fb04adbb2d9a0e754f"
  },
  "quality_assessment": {
    "status": "METRICS_RECORDED_NOT_CLINICALLY_VALIDATED",
    "failed_targets": [],
    "rule": "A declared target with zero mean Dice despite positive held-out references blocks upload use. This is not a clinical acceptance threshold."
  },
  "limitations": [
    "Input is a small T1 MRI crop around one hippocampus as in the Decathlon release; whole-brain scans are outside its envelope.",
    "Cohort of healthy adults and adults with a psychotic disorder; hippocampal volume here is a research measurement, not a dementia or epilepsy diagnosis.",
    "Internal held-out test only; no external or clinical validation.",
    "Research-only output; not clinically validated and not for diagnosis or treatment decisions.",
    "Trained and evaluated on CPU in float32 (GPU training on hold); serving on a CUDA device uses float16 autocast and can differ slightly."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "INTERNAL_HELD_OUT_ONLY",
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
