# Maternal-fetal ultrasound plane, 6 classes (FETAL_PLANES_DB, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "ultrasound_fetal_plane_classifier",
  "display_name": "Maternal-fetal ultrasound plane, 6 classes (FETAL_PLANES_DB, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "pregnancy",
  "task": "image_classification",
  "label_ontology": [
    "fetal_abdomen",
    "fetal_brain",
    "fetal_femur",
    "fetal_thorax",
    "maternal_cervix",
    "other"
  ],
  "framework": "torchvision efficientnet_b0",
  "adapter": "app.services.model_inference",
  "modalities": [
    "OBSTETRIC_ULTRASOUND"
  ],
  "supported_inputs": [
    "image/jpeg",
    "image/png"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/ultrasound_fetal_plane_classifier-20261114T085532Z/model.pt",
    "exists": true,
    "sha256": "0f1e7ef110927c0dadd26319b74bc4d76f1aa844f44c16250a4e79fa482244f7",
    "declared_sha256": "0f1e7ef110927c0dadd26319b74bc4d76f1aa844f44c16250a4e79fa482244f7",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/ultrasound_fetal_plane_classifier.json",
    "exists": true,
    "sha256": "d9dab0b673485004a2f107f45d8559a19abab8c1bce64700225fd996eda72a4a"
  },
  "historical_evaluation": {
    "task_id": "fetal-planes-classification",
    "dataset_id": "fetal-planes-db",
    "dataset_version": "a533cf8ea9436f096b94affa3d7cd22776f4f53688fe9366bd43f45c4d49047b",
    "split_method": "publisher patient split kept for test; 15% of the publisher's training patients for validation (seed 20261024, stratified by plane)",
    "split_counts": {
      "train": 5973,
      "val": 1156,
      "test": 5271
    },
    "test_n": 5271,
    "metrics": {
      "accuracy": 0.9353063934737241,
      "balanced_accuracy": 0.9554002570516454,
      "macro_f1": 0.9314911071927652,
      "macro_auroc_one_vs_rest": 0.9950614869594574,
      "ece_uncalibrated": 0.031265784640892094,
      "ece_temperature_scaled": 0.016384553092861725,
      "brier_multiclass": 0.09967219462455688
    },
    "confidence_intervals_95": {
      "accuracy": {
        "status": "COMPUTED",
        "low": 0.9287951501599406,
        "high": 0.9417515515469288,
        "resamples": 1000,
        "unit": "patient"
      },
      "macro_f1": {
        "status": "COMPUTED",
        "low": 0.9241411895268155,
        "high": 0.9380759212438693,
        "resamples": 1000,
        "unit": "patient"
      },
      "balanced_accuracy": {
        "status": "COMPUTED",
        "low": 0.9491148029718502,
        "high": 0.961017254661578,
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
  "dataset_version_declared": "a533cf8ea9436f096b94affa3d7cd22776f4f53688fe9366bd43f45c4d49047b",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "_derived/datasets/fetal-planes-classification/samples.csv",
    "exists": true,
    "sha256": "5255e7357e31ddfaf148f883be455c1de9e1a36efec2c33792f55fab37050136"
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
