# Malaria parasite in a thin-smear red blood cell (NIH/NLM, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "blood_smear_malaria_cell_classifier",
  "display_name": "Malaria parasite in a thin-smear red blood cell (NIH/NLM, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "blood",
  "task": "image_classification",
  "label_ontology": [
    "parasitized",
    "uninfected"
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
    "path": "artifacts/training/blood_smear_malaria_cell_classifier-20261114T071802Z/model.pt",
    "exists": true,
    "sha256": "aa6216e57bc92be33ad3702e06487906c624099e98567937cc02f2f6b874b085",
    "declared_sha256": "aa6216e57bc92be33ad3702e06487906c624099e98567937cc02f2f6b874b085",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/blood_smear_malaria_cell_classifier.json",
    "exists": true,
    "sha256": "109e2206225f9be602995d5d7bf771c0256b06cd60cd890b2e80097c5321e448"
  },
  "historical_evaluation": {
    "task_id": "nih-malaria-cell-classification",
    "dataset_id": "nih-malaria-cell-images",
    "dataset_version": "d217c6dceca42d7dd49b5b4de9ee9dae7f2fcbe6c081de3e656cd82f71173353",
    "split_method": "patients (slide code prefix) split 70/15/15, stratified by each patient's majority label, seed 20261024",
    "split_counts": {
      "train": 19156,
      "val": 4012,
      "test": 4390
    },
    "test_n": 4390,
    "metrics": {
      "accuracy": 0.965375854214123,
      "balanced_accuracy": 0.9639020051638556,
      "macro_f1": 0.9651144675000132,
      "macro_auroc_one_vs_rest": 0.9865143299102783,
      "ece_uncalibrated": 0.01976953291404222,
      "ece_temperature_scaled": 0.013644310214253372,
      "brier_multiclass": 0.06162307657042629
    },
    "confidence_intervals_95": {
      "accuracy": {
        "status": "COMPUTED",
        "low": 0.9482914536292045,
        "high": 0.9818445608083729,
        "resamples": 1000,
        "unit": "patient"
      },
      "macro_f1": {
        "status": "COMPUTED",
        "low": 0.9473512839588486,
        "high": 0.9807061174286692,
        "resamples": 1000,
        "unit": "patient"
      },
      "balanced_accuracy": {
        "status": "COMPUTED",
        "low": 0.9503162017096665,
        "high": 0.9809134830719171,
        "resamples": 1000,
        "unit": "patient"
      }
    },
    "limitations": [
      "Training used inverse-frequency weighted cross-entropy computed from the training split only. Weighting changes optimisation but does not create rare-class evidence or correct evaluation uncertainty.",
      "Pseudonymous patient ids come from the publisher's folders. The publisher's validation split, used as the test set, shares no patient with its training split; training patients were divided into train and validation, and the bootstrap resamples patients.",
      "Internal held-out test from the same source distribution; no external validation.",
      "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "d217c6dceca42d7dd49b5b4de9ee9dae7f2fcbe6c081de3e656cd82f71173353",
  "dataset_licence_declared": "NLM public research release (free public use; cite the dataset paper)",
  "split_manifest": {
    "path": "_derived/datasets/nih-malaria-cell-classification/samples.csv",
    "exists": true,
    "sha256": "0f18f3e0dfb2135cbd3954ae0f31784ceb7bad1c18dccfafcee97ece155ed519"
  },
  "quality_assessment": null,
  "limitations": [
    "Training used inverse-frequency weighted cross-entropy computed from the training split only. Weighting changes optimisation but does not create rare-class evidence or correct evaluation uncertainty.",
    "Pseudonymous patient ids come from the publisher's folders. The publisher's validation split, used as the test set, shares no patient with its training split; training patients were divided into train and validation, and the bootstrap resamples patients.",
    "Internal held-out test from the same source distribution; no external validation.",
    "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": true,
    "readiness": "READY_FOR_TRAINING",
    "run_scope": "STANDARD_INTERNAL_EVALUATION",
    "minimum_samples_per_class": 50,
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
