# Brain MRI ischaemic stroke lesion segmenter, DWI + ADC, 3-D (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "brain_mri_stroke_lesion_segresnet",
  "display_name": "Brain MRI ischaemic stroke lesion segmenter, DWI + ADC, 3-D (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "brain",
  "task": "volumetric_semantic_segmentation",
  "label_ontology": [
    "background",
    "ischaemic_stroke_lesion"
  ],
  "framework": "MONAI SegResNet (PyTorch), 3-D",
  "adapter": "ml_training.volumetric_multichannel",
  "modalities": [
    "BRAIN_MRI_DIFFUSION"
  ],
  "supported_inputs": [
    "application/x-nifti",
    "application/gzip"
  ],
  "input_contract": "volume_nifti",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/brain_mri_stroke_lesion_segresnet-20261105T092121Z/best.pt",
    "exists": true,
    "sha256": "058be494f9b04b603fa47bfc7425707bb6802408eac37d5ce8daa910a86d14ca",
    "declared_sha256": "058be494f9b04b603fa47bfc7425707bb6802408eac37d5ce8daa910a86d14ca",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/brain_mri_stroke_lesion_segresnet.json",
    "exists": true,
    "sha256": "c8b8fd36ec0e3e1cadb7b6fb42d692758130ce528b36c1c5d7703865fe81be2d"
  },
  "historical_evaluation": {
    "task_id": "isles22-stroke-lesion-segmentation",
    "dataset_id": "isles-2022",
    "dataset_version": "577bbf290a101762a6fa117b31706d6acef0ba8b4f24630e50e9088b91432609",
    "split_method": "patients split by sha256(seed:patient_id) ordering (ml_training.volumetric_manifest)",
    "split_counts": {
      "train": 174,
      "val": 38,
      "test": 38
    },
    "test_n": 38,
    "metrics": {
      "mean_case_macro_dice": 0.7521296853129834,
      "mean_case_macro_dice_95ci": {
        "status": "COMPUTED",
        "low": 0.6662046089778604,
        "high": 0.8222465451974748,
        "resamples": 2000,
        "unit": "patient"
      },
      "per_structure": {
        "ischaemic_stroke_lesion": {
          "mean_dice": 0.7521296853129834,
          "mean_dice_95ci": {
            "status": "COMPUTED",
            "low": 0.6662046089778604,
            "high": 0.8222465451974748,
            "resamples": 2000,
            "unit": "patient"
          },
          "mean_iou": 0.6483469460818612,
          "scored_cases": 38,
          "reference_positive_cases": 38,
          "both_empty_cases_excluded": 0
        }
      },
      "lesion_detection": {
        "definition": "26-connected components; a reference lesion is detected when any predicted voxel overlaps it; a predicted component overlapping no reference voxel is a false positive",
        "reference_lesions": 295,
        "detected_lesions": 161,
        "predicted_components": 197,
        "false_positive_components": 29,
        "lesion_sensitivity": 0.5457627118644067,
        "component_precision": 0.8527918781725888,
        "lesion_f1": 0.6655757471363362,
        "false_positive_components_per_case": 0.7631578947368421
      },
      "dice_by_reference_volume": {
        "structure": "ischaemic_stroke_lesion",
        "bands": {
          "smallest_third": {
            "reference_ml_range": [
              null,
              4.87
            ],
            "cases": 13,
            "mean_dice": 0.64099625865182
          },
          "middle_third": {
            "reference_ml_range": [
              4.87,
              18.09
            ],
            "cases": 12,
            "mean_dice": 0.7957899710430114
          },
          "largest_third": {
            "reference_ml_range": [
              18.09,
              null
            ],
            "cases": 13,
            "mean_dice": 0.8229613097618133
          }
        }
      }
    },
    "limitations": [
      "Internal held-out test on ISLES 2022 patients from the same centres as training; no external or clinical validation.",
      "Input: DWI and ADC on one grid, stacked in one 4-D NIfTI with DWI first, skull-stripped like the development data; FLAIR is not used. One development case was not skull-stripped, so the non-zero-share check cannot refuse a head with skull for this model.",
      "A predicted lesion is a research segmentation of diffusion restriction, not an infarct-core estimate for treatment selection.",
      "Small lesions are segmented less reliably (Dice by reference lesion volume is reported); false-positive components per case are reported.",
      "Trained on ischaemic stroke only: haemorrhage, tumour, infection and other causes of diffusion restriction are out of scope.",
      "Research-only output; not clinically validated and not for diagnosis or treatment decisions.",
      "Evaluation and serving use float16 autocast on CUDA with cuDNN autotuning; a rerun of training can differ slightly."
    ]
  },
  "dataset_version_declared": "577bbf290a101762a6fa117b31706d6acef0ba8b4f24630e50e9088b91432609",
  "dataset_licence_declared": "CC BY 4.0 (ISLES 2022, multi-centre stroke MRI)",
  "split_manifest": {
    "path": "_derived/datasets/isles22-dwi-adc/manifest.json",
    "exists": true,
    "sha256": "6555d7a70f0b9eca1e2a893da112800e3a3b20875a0a4d282230b2b57c06d77b"
  },
  "quality_assessment": null,
  "limitations": [
    "Internal held-out test on ISLES 2022 patients from the same centres as training; no external or clinical validation.",
    "Input: DWI and ADC on one grid, stacked in one 4-D NIfTI with DWI first, skull-stripped like the development data; FLAIR is not used. One development case was not skull-stripped, so the non-zero-share check cannot refuse a head with skull for this model.",
    "A predicted lesion is a research segmentation of diffusion restriction, not an infarct-core estimate for treatment selection.",
    "Small lesions are segmented less reliably (Dice by reference lesion volume is reported); false-positive components per case are reported.",
    "Trained on ischaemic stroke only: haemorrhage, tumour, infection and other causes of diffusion restriction are out of scope.",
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
