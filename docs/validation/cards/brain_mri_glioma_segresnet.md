# Brain MRI glioma sub-region segmenter, FLAIR/T1/T1c/T2, 3-D (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "brain_mri_glioma_segresnet",
  "display_name": "Brain MRI glioma sub-region segmenter, FLAIR/T1/T1c/T2, 3-D (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "brain",
  "task": "volumetric_semantic_segmentation",
  "label_ontology": [
    "background",
    "peritumoural_oedema",
    "necrotic_or_non_enhancing_tumour_core",
    "enhancing_tumour"
  ],
  "framework": "MONAI SegResNet (PyTorch), 3-D",
  "adapter": "ml_training.volumetric_multichannel",
  "modalities": [
    "BRAIN_MRI_MULTISEQUENCE"
  ],
  "supported_inputs": [
    "application/x-nifti",
    "application/gzip"
  ],
  "input_contract": "volume_nifti",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/brain_mri_glioma_segresnet-20261105T182742Z/best.pt",
    "exists": true,
    "sha256": "2f2836466ff27cdb06f0807dcd2dc97cb6b8498bcf25692ff23cf8e0481c7c42",
    "declared_sha256": "2f2836466ff27cdb06f0807dcd2dc97cb6b8498bcf25692ff23cf8e0481c7c42",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/brain_mri_glioma_segresnet.json",
    "exists": true,
    "sha256": "bfd2b88864ad80fea68d41bb47c27782934e6919a21c70a202c9f965c8bee1b1"
  },
  "historical_evaluation": {
    "task_id": "msd-brain-tumour-segmentation",
    "dataset_id": "msd-task01-brain-tumour",
    "dataset_version": "d3b2c312fdb061078d241b43627a187111d78864e660cad57ba12b11e8ab548a",
    "split_method": "patients split by sha256(seed:patient_id) ordering (ml_training.volumetric_manifest)",
    "split_counts": {
      "train": 338,
      "val": 73,
      "test": 73
    },
    "test_n": 73,
    "metrics": {
      "mean_case_macro_dice": 0.7516052276173116,
      "mean_case_macro_dice_95ci": {
        "status": "COMPUTED",
        "low": 0.7282661744316359,
        "high": 0.7753254191948344,
        "resamples": 2000,
        "unit": "patient"
      },
      "per_structure": {
        "peritumoural_oedema": {
          "mean_dice": 0.8092591212653976,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.7760213817735535,
            "high": 0.8377078438438652,
            "resamples": 2000,
            "unit": "patient"
          },
          "mean_iou": 0.6973073189254626,
          "scored_cases": 73,
          "reference_positive_cases": 73,
          "both_empty_cases_excluded": 0
        },
        "necrotic_or_non_enhancing_tumour_core": {
          "mean_dice": 0.6435822346446309,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.5983166916745237,
            "high": 0.6892326610588868,
            "resamples": 2000,
            "unit": "patient"
          },
          "mean_iou": 0.5050484202071457,
          "scored_cases": 73,
          "reference_positive_cases": 73,
          "both_empty_cases_excluded": 0
        },
        "enhancing_tumour": {
          "mean_dice": 0.801974326941906,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.7585886204511301,
            "high": 0.8382373057729362,
            "resamples": 2000,
            "unit": "patient"
          },
          "mean_iou": 0.6968691051611441,
          "scored_cases": 73,
          "reference_positive_cases": 72,
          "both_empty_cases_excluded": 0
        }
      },
      "regions": {
        "whole_tumour": {
          "mean_dice": 0.9079231792897922,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.8899947398130861,
            "high": 0.9232831749600205,
            "resamples": 2000,
            "unit": "patient"
          },
          "scored_cases": 73,
          "labels": [
            1,
            2,
            3
          ]
        },
        "tumour_core": {
          "mean_dice": 0.8557776097768195,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.8314703650769684,
            "high": 0.8787503873991406,
            "resamples": 2000,
            "unit": "patient"
          },
          "scored_cases": 73,
          "labels": [
            2,
            3
          ]
        },
        "enhancing_tumour": {
          "mean_dice": 0.801974326941906,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.7585886204511301,
            "high": 0.8382373057729362,
            "resamples": 2000,
            "unit": "patient"
          },
          "scored_cases": 73,
          "labels": [
            3
          ]
        }
      }
    },
    "limitations": [
      "Internal held-out test on Medical Segmentation Decathlon cases; no external or clinical validation.",
      "Gliomas only (BraTS): metastases, meningiomas, abscesses, stroke and other lesions are out of scope.",
      "Input must be skull-stripped FLAIR, T1, post-contrast T1 and T2, co-registered on a 1 mm grid like the SRI24 atlas, stacked in that order in one 4-D NIfTI.",
      "BraTS 2016 and 2017 cases are combined; a subject present in both releases cannot be excluded from the case numbers, so split leakage is possible.",
      "Label 2 combines necrosis and non-enhancing tumour (MSD convention); volumes are research estimates, not RANO measurements.",
      "Research-only output; not clinically validated and not for diagnosis or treatment decisions.",
      "Evaluation and serving use float16 autocast on CUDA with cuDNN autotuning; a rerun of training can differ slightly."
    ]
  },
  "dataset_version_declared": "d3b2c312fdb061078d241b43627a187111d78864e660cad57ba12b11e8ab548a",
  "dataset_licence_declared": "CC BY-SA 4.0 (Medical Segmentation Decathlon Task01, BraTS 2016/2017)",
  "split_manifest": {
    "path": "_derived/datasets/msd-brain-tumour/manifest.json",
    "exists": true,
    "sha256": "dea01f0e20df7dd3f733f39d4eb324cf71665bf592290103eaabd28c34f3571d"
  },
  "quality_assessment": null,
  "limitations": [
    "Internal held-out test on Medical Segmentation Decathlon cases; no external or clinical validation.",
    "Gliomas only (BraTS): metastases, meningiomas, abscesses, stroke and other lesions are out of scope.",
    "Input must be skull-stripped FLAIR, T1, post-contrast T1 and T2, co-registered on a 1 mm grid like the SRI24 atlas, stacked in that order in one 4-D NIfTI.",
    "BraTS 2016 and 2017 cases are combined; a subject present in both releases cannot be excluded from the case numbers, so split leakage is possible.",
    "Label 2 combines necrosis and non-enhancing tumour (MSD convention); volumes are research estimates, not RANO measurements.",
    "Research-only output; not clinically validated and not for diagnosis or treatment decisions.",
    "Evaluation and serving use float16 autocast on CUDA with cuDNN autotuning; a rerun of training can differ slightly."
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
