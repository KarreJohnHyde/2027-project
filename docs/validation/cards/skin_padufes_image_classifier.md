# Clinical skin-image classifier (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "skin_padufes_image_classifier",
  "display_name": "Clinical skin-image classifier (research)",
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
    "path": "artifacts/training/skin_padufes_image_classifier-20261109/model.pt",
    "exists": true,
    "sha256": "550aa164889daf8645742cad13c6ae865c179dfc0c6581279beb516a022f7b3c",
    "declared_sha256": "550aa164889daf8645742cad13c6ae865c179dfc0c6581279beb516a022f7b3c",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/skin_padufes_image_classifier.json",
    "exists": true,
    "sha256": "fb652efe3d9f08d65860e1c584b7c2f662bc350aaa800897e9a7bfcaa7c79657"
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
      "accuracy": 0.5592105263157895,
      "macro_f1": 0.5386516301733693,
      "balanced_accuracy": 0.5456855168195375,
      "ece_temperature_scaled": 0.0951481727196982,
      "ece_uncalibrated": 0.09413624221557067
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
