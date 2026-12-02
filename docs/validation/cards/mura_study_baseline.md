# Upper-limb radiograph abnormality classifier, MURA (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "mura_study_baseline",
  "display_name": "Upper-limb radiograph abnormality classifier, MURA (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "skeletal",
  "task": "image_classification",
  "label_ontology": [
    "abnormal",
    "normal"
  ],
  "framework": "torchvision efficientnet_b0",
  "adapter": "app.services.model_inference",
  "modalities": [
    "XRAY"
  ],
  "supported_inputs": [
    "image/jpeg",
    "image/png"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/mura_study_baseline-20261031T115458Z/model.pt",
    "exists": true,
    "sha256": "e5604f7efe4c480bc58e0a29d159255fb4ba8a08644cfa10de76f665595215be",
    "declared_sha256": "e5604f7efe4c480bc58e0a29d159255fb4ba8a08644cfa10de76f665595215be",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/mura_study_baseline.json",
    "exists": true,
    "sha256": "e4d043cf6e9f361847145edfd6e7dfedbb953f970f95e806d7cc518c06d7ffd8"
  },
  "historical_evaluation": {
    "task_id": "mura-study-abnormality",
    "dataset_id": "mura-v1.1",
    "dataset_version": "873c4587ca667acf4f1e22723195a4c3d77dca45450ad93057334efbfa07323d",
    "split_method": "publisher validation split frozen as test; publisher training patients divided into train/validation, seed 20261024; labels per study from the publisher's CSV; group unit: patient",
    "split_counts": {
      "train": 30370,
      "val": 6438,
      "test": 3197
    },
    "test_n": 3197,
    "metrics": {
      "accuracy": 0.821707851110416,
      "balanced_accuracy": 0.819741541887701,
      "macro_f1": 0.8205299570758642,
      "macro_auroc_one_vs_rest": 0.8868021667003632,
      "ece_uncalibrated": 0.031441843729672445,
      "ece_temperature_scaled": 0.022626754004842677,
      "brier_multiclass": 0.2612587880050232
    },
    "confidence_intervals_95": {
      "accuracy": {
        "status": "COMPUTED",
        "low": 0.8020761076007417,
        "high": 0.840121078860031,
        "resamples": 1000,
        "unit": "patient"
      },
      "macro_f1": {
        "status": "COMPUTED",
        "low": 0.800646915270047,
        "high": 0.8385586191616832,
        "resamples": 1000,
        "unit": "patient"
      },
      "balanced_accuracy": {
        "status": "COMPUTED",
        "low": 0.8000736241687825,
        "high": 0.8380257389159086,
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
  "dataset_version_declared": "873c4587ca667acf4f1e22723195a4c3d77dca45450ad93057334efbfa07323d",
  "dataset_licence_declared": "Stanford AIMI Research Use Agreement: personal, non-commercial research only; no redistribution; each user registers individually",
  "split_manifest": {
    "path": "_derived/datasets/mura-study-abnormality/samples.csv",
    "exists": true,
    "sha256": "f61a8da7e75962838f6782a6c51c9801ae425861cc98cfb5b8462592f4406d3e"
  },
  "quality_assessment": null,
  "limitations": [
    "Training used inverse-frequency weighted cross-entropy computed from the training split only. Weighting changes optimisation but does not create rare-class evidence or correct evaluation uncertainty.",
    "Pseudonymous patient ids come from the publisher's folders. The publisher's validation split, used as the test set, shares no patient with its training split; training patients were divided into train and validation, and the bootstrap resamples patients.",
    "Internal held-out test from the same source distribution; no external validation.",
    "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
    "Research-only output; not validated for clinical use.",
    "MURA labels whole studies; an upload is scored as one image. The held-out study-level result (mean over a study's views) is AUROC 0.898 (95% CI 0.880-0.917), Cohen's kappa 0.677 (0.632-0.718) on 1,199 studies; single views are less reliable.",
    "Applicability gate: refuses GI endoscopy, CT slices and microscopy images, but lets 95% of coronary angiograms through (both are greyscale X-ray projections); the declared input type must be right.",
    "Upper limb only (shoulder, humerus, elbow, forearm, wrist, hand, finger); no lower-limb, spine or chest radiographs."
  ],
  "validation_readiness": {
    "validation_ready": true,
    "readiness": "READY_FOR_TRAINING",
    "run_scope": "STANDARD_INTERNAL_EVALUATION",
    "minimum_samples_per_class": null,
    "classes_below_minimum": [],
    "source_flags": [
      "TASK_SUPPORTED_BY_LABELS",
      "LEAKAGE_RISK_CROSS_SPLIT_NEAR_DUPLICATES"
    ],
    "effective_flags": [
      "TASK_SUPPORTED_BY_LABELS",
      "LEAKAGE_RISK_CROSS_SPLIT_NEAR_DUPLICATES"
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
