# Intracranial haemorrhage on head CT slices, 5 subtypes (RSNA ICH, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "brain_ct_rsna_ich_classifier",
  "display_name": "Intracranial haemorrhage on head CT slices, 5 subtypes (RSNA ICH, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "brain",
  "task": "multilabel_image_classification",
  "label_ontology": [
    "epidural",
    "subdural",
    "intraparenchymal",
    "intraventricular",
    "subarachnoid",
    "any intracranial haemorrhage"
  ],
  "framework": "torchvision efficientnet_b0",
  "adapter": "app.services.model_inference",
  "modalities": [
    "HEAD_CT"
  ],
  "supported_inputs": [
    "image/png",
    "image/jpeg"
  ],
  "input_contract": "image_2d",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/brain_ct_rsna_ich_classifier-20261104T133551Z/model.pt",
    "exists": true,
    "sha256": "39b8068ea6c9337224db124897d9f1adf14ca6c0ad88bbc9268a59ec7a664a08",
    "declared_sha256": "39b8068ea6c9337224db124897d9f1adf14ca6c0ad88bbc9268a59ec7a664a08",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/brain_ct_rsna_ich_classifier.json",
    "exists": true,
    "sha256": "811e4a2eb0c14e52c1b9afbcd54c577b3408439eb86a3158b98af141d9e4a443"
  },
  "historical_evaluation": {
    "task_id": "rsna-ich-slice-multilabel",
    "dataset_version": "a1f6865986d5ada5b57ac86913d4411f5c60b9dea9d607d291d73df44dc39c68",
    "split_method": "whole patients 80/10/10, seed 20261104",
    "split_counts": {
      "train": 604258,
      "val": 73946,
      "test": 74811
    },
    "test_n": 74811,
    "limitations": [
      "Haemorrhage subtypes only (RSNA labels); no ischaemic stroke, tumour, infection or other pathology.",
      "Slice-level model on single-window PNGs; it does not see neighbouring slices or other CT windows.",
      "Internal held-out test on unseen patients of the same RSNA collection; no external validation.",
      "Operating thresholds come from the validation patients (Youden's J); probabilities are not calibrated for any clinical population.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "a1f6865986d5ada5b57ac86913d4411f5c60b9dea9d607d291d73df44dc39c68",
  "dataset_licence_declared": "RSNA Intracranial Hemorrhage Detection dataset terms (non-commercial research use)",
  "split_manifest": {
    "path": "_derived/datasets/rsna-ich/samples.csv",
    "exists": true,
    "sha256": "acc82e7fbce9c3d719f78d7c0ac8b725487b2eb4b729aa91e961082d6d65583a"
  },
  "quality_assessment": null,
  "limitations": [
    "Haemorrhage subtypes only (RSNA labels); no ischaemic stroke, tumour, infection or other pathology.",
    "Slice-level model on single-window PNGs; it does not see neighbouring slices or other CT windows.",
    "Internal held-out test on unseen patients of the same RSNA collection; no external validation.",
    "Operating thresholds come from the validation patients (maximum F1); probabilities are not calibrated for any clinical population.",
    "Research-only output; not validated for clinical use."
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
