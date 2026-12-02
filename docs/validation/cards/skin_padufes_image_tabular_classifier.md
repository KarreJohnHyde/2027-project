# Clinical skin image + documented attributes (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "skin_padufes_image_tabular_classifier",
  "display_name": "Clinical skin image + documented attributes (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "skin",
  "task": "image_classification",
  "label_ontology": [
    "actinic_keratosis",
    "basal_cell_carcinoma",
    "melanoma",
    "nevus",
    "seborrheic_keratosis",
    "squamous_cell_carcinoma"
  ],
  "framework": "torchvision resnet18 frozen + regularized linear head",
  "adapter": "app.services.model_inference",
  "modalities": [
    "DERMATOLOGY"
  ],
  "supported_inputs": [
    "image/png",
    "image/jpeg"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/skin_padufes_image_tabular_classifier-20261109/model.pt",
    "exists": true,
    "sha256": "429070bdee8e65daa4bd34b273f9389209b0b524a0fbef3d0b98e2a87bd68396",
    "declared_sha256": "429070bdee8e65daa4bd34b273f9389209b0b524a0fbef3d0b98e2a87bd68396",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/skin_padufes_image_tabular_classifier.json",
    "exists": true,
    "sha256": "c95e4e64fbb2a8f14ac2b4721656d06b3c5ddbf03456466a147fe156f556b42c"
  },
  "historical_evaluation": {
    "dataset_version": "3e5e8b61d2fc84599fcb28f6c3173ba29c1d28eb7bea47e6aa896296fdd82014",
    "split_counts": {
      "train": 1637,
      "val": 357,
      "test": 304
    },
    "test_n": 304,
    "metrics": {
      "accuracy": 0.6578947368421053,
      "macro_f1": 0.6146354087156798,
      "balanced_accuracy": 0.607626558142022,
      "ece_temperature_scaled": 0.0603087897363462,
      "ece_uncalibrated": 0.14710290357470512
    },
    "limitations": [
      "Internal patient-separated holdout from PAD-UFES-20, not independent external or clinical validation.",
      "Six clinical skin-lesion categories; not all skin diseases, dermoscopy, histopathology or whole-slide interpretation.",
      "Training source has variable diagnostic confirmation; a predicted class is not a confirmed diagnosis.",
      "Only five melanoma images are present in the frozen test split; rare-class estimates are unstable.",
      "Frozen ImageNet ResNet18 features; regularization and temperature selected on validation only.",
      "Source age/gender/region can encode cohort bias; no clinical fairness or safety claim.",
      "Research-only; no treatment, exclusion of malignancy or clinical activation."
    ]
  },
  "dataset_version_declared": "3e5e8b61d2fc84599fcb28f6c3173ba29c1d28eb7bea47e6aa896296fdd82014",
  "dataset_licence_declared": "CC BY 4.0 (PAD-UFES-20); pretrained encoder terms require separate review",
  "split_manifest": {
    "path": "_derived/datasets/pad-clinical-image/samples.csv",
    "exists": true,
    "sha256": "62fd926f9e4edb8d87f6b291e9b66a827ec6b895ee488405065ce589ca009ecc"
  },
  "quality_assessment": null,
  "limitations": [
    "Internal patient-separated holdout from PAD-UFES-20, not independent external or clinical validation.",
    "Six clinical skin-lesion categories; not all skin diseases, dermoscopy, histopathology or whole-slide interpretation.",
    "Training source has variable diagnostic confirmation; a predicted class is not a confirmed diagnosis.",
    "Only five melanoma images are present in the frozen test split; rare-class estimates are unstable.",
    "Frozen ImageNet ResNet18 features; regularization and temperature selected on validation only.",
    "Source age/gender/region can encode cohort bias; no clinical fairness or safety claim.",
    "Research-only; no treatment, exclusion of malignancy or clinical activation."
  ],
  "validation_readiness": null,
  "rights_resources_declared": [],
  "exact_purpose_rights_review": "UNVERIFIED_BY_THIS_AUDIT",
  "clinical_activation": false,
  "public_commercial_eligibility": "NOT_ESTABLISHED",
  "current_task_execution": "NOT_EXECUTED_BY_THIS_AUDIT",
  "independent_external_validation": "NOT_VERIFIED_BY_THIS_AUDIT"
}
```
