# GI endoscopy finding classifier, 27 classes (exploratory research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "gi_gastrovision_27class_classifier",
  "display_name": "GI endoscopy finding classifier, 27 classes (exploratory research)",
  "state": "UNVALIDATED",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "intestines",
  "task": "image_classification",
  "label_ontology": [
    "Accessory tools",
    "Angiectasia",
    "Barretts esophagus",
    "Blood in lumen",
    "Cecum",
    "Colon diverticula",
    "Colon polyps",
    "Colorectal cancer",
    "Duodenal bulb",
    "Dyed-lifted-polyps",
    "Dyed-resection-margins",
    "Erythema",
    "Esophageal varices",
    "Esophagitis",
    "Gastric polyps",
    "Gastroesophageal_junction_normal z-line",
    "Ileocecal valve",
    "Mucosal inflammation large bowel",
    "Normal esophagus",
    "Normal mucosa and vascular pattern in the large bowel",
    "Normal stomach",
    "Pylorus",
    "Resected polyps",
    "Resection margins",
    "Retroflex rectum",
    "Small bowel_terminal ileum",
    "Ulcer"
  ],
  "framework": "torchvision efficientnet_b0",
  "adapter": "app.services.model_inference",
  "modalities": [
    "ENDOSCOPY"
  ],
  "supported_inputs": [
    "image/jpeg",
    "image/png"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/gi_gastrovision_27class_classifier-20261024T173442Z/model.pt",
    "exists": true,
    "sha256": "464986a86033a6415af2870ac26a75d06c787e86caf3b9f74b865e4f5ba757f9",
    "declared_sha256": "464986a86033a6415af2870ac26a75d06c787e86caf3b9f74b865e4f5ba757f9",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/gi_gastrovision_27class_classifier.json",
    "exists": true,
    "sha256": "4b924f3bb39bfb942ce7bcde757fba130a976e05ff3a671424e1e754dee8c204"
  },
  "historical_evaluation": {
    "task_id": "gastrovision-27class",
    "dataset_id": "gastrovision",
    "dataset_version": "1f2d40f8aa2a284d1776b8e877d116873533757c1199359a1ab1412c5dc047d5",
    "split_method": "group-aware stratified split, seed 20261024, fractions {'train': 0.7, 'val': 0.15, 'test': 0.15}, dHash threshold 4",
    "split_counts": {
      "train": 5587,
      "val": 1188,
      "test": 1225
    },
    "test_n": 1225,
    "metrics": {
      "accuracy": 0.7371428571428571,
      "balanced_accuracy": 0.6220597404648525,
      "macro_f1": 0.5525663094851778,
      "macro_auroc_one_vs_rest": 0.9790256862287168,
      "ece_uncalibrated": 0.04707785063860366,
      "ece_temperature_scaled": 0.034995380834657336,
      "brier_multiclass": 0.375023126108035
    },
    "confidence_intervals_95": {
      "accuracy": {
        "status": "COMPUTED",
        "low": 0.712869831759146,
        "high": 0.761437908496732,
        "resamples": 1000,
        "unit": "near-duplicate group"
      },
      "macro_f1": {
        "status": "COMPUTED",
        "low": 0.5068968457733688,
        "high": 0.5890464944274322,
        "resamples": 1000,
        "unit": "near-duplicate group"
      },
      "balanced_accuracy": {
        "status": "COMPUTED",
        "low": 0.5736557247066209,
        "high": 0.6927452418430528,
        "resamples": 1000,
        "unit": "near-duplicate group"
      }
    },
    "limitations": [
      "INSUFFICIENT_SAMPLES: classes below the declared minimum of 20: Angiectasia (total=17, train=11, val=2, test=4); Erythema (total=15, train=10, val=2, test=3); Esophageal varices (total=7, train=4, val=1, test=2); Ulcer (total=6, train=4, val=1, test=1). This run was explicitly exploratory; rare-class estimates are unstable and are not validation-ready.",
      "Training used inverse-frequency weighted cross-entropy computed from the training split only. Weighting changes optimisation but does not create rare-class evidence or correct evaluation uncertainty.",
      "The registry found no identifiers in sampled metadata, but the source provides no patient IDs; patient-level separation cannot be verified. Splits keep confirmed near-duplicate groups together.",
      "Internal held-out test from the same source distribution; no external validation.",
      "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "1f2d40f8aa2a284d1776b8e877d116873533757c1199359a1ab1412c5dc047d5",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "_derived/datasets/gastrovision-27class/samples.csv",
    "exists": true,
    "sha256": "12f42f1a51e62dda6b8cbf9c89931c8967574f3820c5f6042f65a1629fe019f4"
  },
  "quality_assessment": null,
  "limitations": [
    "INSUFFICIENT_SAMPLES: classes below the declared minimum of 20: Angiectasia (total=17, train=11, val=2, test=4); Erythema (total=15, train=10, val=2, test=3); Esophageal varices (total=7, train=4, val=1, test=2); Ulcer (total=6, train=4, val=1, test=1). This run was explicitly exploratory; rare-class estimates are unstable and are not validation-ready.",
    "Training used inverse-frequency weighted cross-entropy computed from the training split only. Weighting changes optimisation but does not create rare-class evidence or correct evaluation uncertainty.",
    "The registry found no identifiers in sampled metadata, but the source provides no patient IDs; patient-level separation cannot be verified. Splits keep confirmed near-duplicate groups together.",
    "Internal held-out test from the same source distribution; no external validation.",
    "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "EXPLORATORY_TRAINING_ONLY",
    "run_scope": "EXPLORATORY_ONLY",
    "minimum_samples_per_class": 20,
    "classes_below_minimum": [
      {
        "class": "Angiectasia",
        "total": 17,
        "train": 11,
        "val": 2,
        "test": 4,
        "minimum_required": 20
      },
      {
        "class": "Erythema",
        "total": 15,
        "train": 10,
        "val": 2,
        "test": 3,
        "minimum_required": 20
      },
      {
        "class": "Esophageal varices",
        "total": 7,
        "train": 4,
        "val": 1,
        "test": 2,
        "minimum_required": 20
      },
      {
        "class": "Ulcer",
        "total": 6,
        "train": 4,
        "val": 1,
        "test": 1,
        "minimum_required": 20
      }
    ],
    "source_flags": [
      "TASK_SUPPORTED_BY_LABELS",
      "LEAKAGE_RISK",
      "INSUFFICIENT_SAMPLES"
    ],
    "effective_flags": [
      "TASK_SUPPORTED_BY_LABELS",
      "LEAKAGE_RISK",
      "INSUFFICIENT_SAMPLES"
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
