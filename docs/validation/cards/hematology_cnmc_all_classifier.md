# Leukaemic blast vs normal cell classifier, microscopy (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "hematology_cnmc_all_classifier",
  "display_name": "Leukaemic blast vs normal cell classifier, microscopy (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "blood",
  "task": "image_classification",
  "label_ontology": [
    "all",
    "hem"
  ],
  "framework": "torchvision efficientnet_b0",
  "adapter": "app.services.model_inference",
  "modalities": [
    "MICROSCOPY"
  ],
  "supported_inputs": [
    "image/jpeg",
    "image/png"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/hematology_cnmc_all_classifier-20261025T082713Z/model.pt",
    "exists": true,
    "sha256": "f5ea1fafc826ae524c8d335a5e32019243c58dcd0bda19ef0e9722823ca82736",
    "declared_sha256": "f5ea1fafc826ae524c8d335a5e32019243c58dcd0bda19ef0e9722823ca82736",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/hematology_cnmc_all_classifier.json",
    "exists": true,
    "sha256": "a853d0261644524d66f5bee41eef68dd645f2470d679bd578d9b2ce34a73466b"
  },
  "historical_evaluation": {
    "task_id": "cnmc-all-vs-normal",
    "dataset_id": "c-nmc-2019",
    "dataset_version": "6d29f9139eccdb722b2b625f87c8d81360923eef0fb91e6ce7246055e8c1ba16",
    "split_method": "subject clusters (subject id from the file name; subjects sharing a pixel-confirmed near-duplicate image joined) split train/validation 85/15 per class, seed 20261024; the publisher's labelled preliminary-phase test images are the frozen test set, and training subjects sharing an image with it are removed; bootstrap unit = subject cluster",
    "split_counts": {
      "train": 8157,
      "val": 1430,
      "test": 1867
    },
    "test_n": 1867,
    "metrics": {
      "accuracy": 0.807177289769684,
      "balanced_accuracy": 0.793785890073831,
      "macro_f1": 0.7899273128248981,
      "macro_auroc_one_vs_rest": 0.8668212294578552,
      "ece_uncalibrated": 0.13781586910354046,
      "ece_temperature_scaled": 0.020010658522372462,
      "brier_multiclass": 0.2817659069925066
    },
    "confidence_intervals_95": {
      "accuracy": {
        "status": "COMPUTED",
        "low": 0.659279762534959,
        "high": 0.8935828706708719,
        "resamples": 1000,
        "unit": "near-duplicate group"
      },
      "macro_f1": {
        "status": "COMPUTED",
        "low": 0.6259381804591816,
        "high": 0.8769561310913734,
        "resamples": 1000,
        "unit": "near-duplicate group"
      },
      "balanced_accuracy": {
        "status": "COMPUTED",
        "low": 0.6568772970924799,
        "high": 0.8711348673831603,
        "resamples": 1000,
        "unit": "near-duplicate group"
      }
    },
    "limitations": [
      "Training used inverse-frequency weighted cross-entropy computed from the training split only. Weighting changes optimisation but does not create rare-class evidence or correct evaluation uncertainty.",
      "Subject ids come from the publisher's file names. Identical images occur under different subject ids, so subjects sharing an image were joined into clusters, training subjects linked to the test set were removed, and the bootstrap resamples clusters; whether an id denotes one patient cannot be verified.",
      "Internal held-out test from the same source distribution; no external validation.",
      "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "6d29f9139eccdb722b2b625f87c8d81360923eef0fb91e6ce7246055e8c1ba16",
  "dataset_licence_declared": "CC BY 3.0 (TCIA Data Usage Policy; citation required)",
  "split_manifest": {
    "path": "_derived/datasets/cnmc-all-vs-normal/samples.csv",
    "exists": true,
    "sha256": "a4ae650728406d6bccb86ab842c5fa76930bdd3a7e3da063754ac978666af878"
  },
  "quality_assessment": null,
  "limitations": [
    "Training used inverse-frequency weighted cross-entropy computed from the training split only. Weighting changes optimisation but does not create rare-class evidence or correct evaluation uncertainty.",
    "Subject ids come from the publisher's file names. Identical images occur under different subject ids, so subjects sharing an image were joined into clusters, training subjects linked to the test set were removed, and the bootstrap resamples clusters; whether an id denotes one patient cannot be verified.",
    "Internal held-out test from the same source distribution; no external validation.",
    "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": true,
    "readiness": "READY_FOR_TRAINING",
    "run_scope": "STANDARD_INTERNAL_EVALUATION",
    "minimum_samples_per_class": null,
    "classes_below_minimum": [],
    "source_flags": [
      "TASK_SUPPORTED_BY_LABELS"
    ],
    "effective_flags": [
      "TASK_SUPPORTED_BY_LABELS"
    ]
  },
  "rights_resources_declared": [],
  "exact_purpose_rights_review": "UNVERIFIED_BY_THIS_AUDIT",
  "clinical_activation": false,
  "public_commercial_eligibility": "NOT_ESTABLISHED",
  "current_task_execution": "NOT_EXECUTED_BY_THIS_AUDIT",
  "independent_external_validation": "NOT_VERIFIED_BY_THIS_AUDIT"
}
```
