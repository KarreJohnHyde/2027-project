# Cardiac cine-MRI ventricular segmenter, 3-D (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "acdc_cardiac_mri_3d_unet",
  "display_name": "Cardiac cine-MRI ventricular segmenter, 3-D (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "heart",
  "task": "volumetric_semantic_segmentation",
  "label_ontology": [
    "background",
    "right_ventricular_cavity",
    "myocardium",
    "left_ventricular_cavity"
  ],
  "framework": "MONAI PyTorch 3-D U-Net",
  "adapter": "ml_training.volumetric",
  "modalities": [
    "MRI"
  ],
  "supported_inputs": [
    "application/x-nifti",
    "application/gzip"
  ],
  "input_contract": "volume_nifti",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/acdc_cardiac_mri_3d_unet-20261025T132755Z/best.pt",
    "exists": true,
    "sha256": "b18afcf66effbfd8c8db515958e798cb7b03f322b4a1da354d41edb5edc2d60e",
    "declared_sha256": "b18afcf66effbfd8c8db515958e798cb7b03f322b4a1da354d41edb5edc2d60e",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/acdc_cardiac_mri_3d_unet.json",
    "exists": true,
    "sha256": "4b55322521e67eb3ed0838973cd91541059493b7af0b4cf6d6f0fa910344b989"
  },
  "historical_evaluation": {
    "task_id": "acdc-cardiac-segmentation",
    "dataset_id": "acdc-cardiac-mri",
    "dataset_version": "c0fa24d113128f2d33975747fa82c3d13eea27577c08de895346094544afebcd",
    "split_method": "publisher test patients frozen; development patients split by patient (seed 20261024); development patients whose images duplicate a test patient are excluded",
    "split_counts": {
      "train": 168,
      "val": 30,
      "test": 100
    },
    "test_n": 100,
    "metrics": {
      "mean_case_macro_dice": 0.7500199820545065,
      "mean_case_macro_dice_95ci": {
        "status": "COMPUTED",
        "low": 0.7190453888635197,
        "high": 0.7780722469616891,
        "resamples": 1000,
        "unit": "patient"
      },
      "per_structure": {
        "right_ventricular_cavity": {
          "mean_dice": 0.707276629961771,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.6722135218053962,
            "high": 0.7416295794486124,
            "resamples": 1000,
            "unit": "patient"
          },
          "mean_dice_ed": 0.7840310123936773,
          "mean_dice_es": 0.6305222475298653,
          "mean_hd95_mm": 81.63746183291562,
          "mean_assd_mm": 15.763756980255689,
          "cases_with_surface_distance": 100
        },
        "myocardium": {
          "mean_dice": 0.7307062985157627,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.6979075491031947,
            "high": 0.7583799344514871,
            "resamples": 1000,
            "unit": "patient"
          },
          "mean_dice_ed": 0.7295504920027855,
          "mean_dice_es": 0.7318621050287396,
          "mean_hd95_mm": 58.624116549150905,
          "mean_assd_mm": 9.033145448470933,
          "cases_with_surface_distance": 100
        },
        "left_ventricular_cavity": {
          "mean_dice": 0.8120770176859853,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.7712549358867089,
            "high": 0.848200451335018,
            "resamples": 1000,
            "unit": "patient"
          },
          "mean_dice_ed": 0.8733245113476003,
          "mean_dice_es": 0.7508295240243705,
          "mean_hd95_mm": 53.68089777658064,
          "mean_assd_mm": 10.693498378686854,
          "cases_with_surface_distance": 100
        }
      }
    },
    "limitations": [
      "Internal held-out evaluation on the publisher's test patients from one centre; no external or clinical validation.",
      "Cardiac indices are compared with indices from the publisher's reference masks, not with clinically reported values.",
      "Native acquisition grid without resampling; slice thickness (5-10 mm) limits through-plane accuracy, and HD95 is dominated by it.",
      "No connected-component post-processing was prespecified; predicted regions away from the heart inflate volumes and HD95, so volumes, ejection fractions and myocardial mass carry large biases and wide limits of agreement.",
      "Evaluation and training used float16 autocast on CUDA; CUDA cross-entropy is not deterministic, so a rerun can differ slightly.",
      "Research-only output; there is no upload inference path, and nothing here is a patient measurement."
    ]
  },
  "dataset_version_declared": "c0fa24d113128f2d33975747fa82c3d13eea27577c08de895346094544afebcd",
  "dataset_licence_declared": "CREATIS ACDC public research release; mandatory citation; explicit licence terms not published",
  "split_manifest": {
    "path": "_derived/datasets/acdc-cardiac-segmentation/manifest.json",
    "exists": true,
    "sha256": "107908e566f1da5a467247eb2922a2c9b0bae1325e8d6b54ca9c248dd44ac228"
  },
  "quality_assessment": null,
  "limitations": [
    "Internal held-out evaluation on the publisher's test patients from one centre; no external or clinical validation.",
    "Cardiac indices are compared with indices from the publisher's reference masks, not with clinically reported values.",
    "Native acquisition grid without resampling; slice thickness (5-10 mm) limits through-plane accuracy, and HD95 is dominated by it.",
    "No connected-component post-processing was prespecified; predicted regions away from the heart inflate volumes and HD95, so volumes, ejection fractions and myocardial mass carry large biases and wide limits of agreement.",
    "Evaluation and training used float16 autocast on CUDA; CUDA cross-entropy is not deterministic, so a rerun can differ slightly.",
    "Research-only output; upload inference runs only on single 3-D frames inside the recorded development spacing envelope, and nothing here is a patient measurement."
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
