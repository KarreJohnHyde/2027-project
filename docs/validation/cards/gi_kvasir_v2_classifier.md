# GI endoscopy finding classifier, 8 classes (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "gi_kvasir_v2_classifier",
  "display_name": "GI endoscopy finding classifier, 8 classes (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "intestines",
  "task": "image_classification",
  "label_ontology": [
    "dyed-lifted-polyps",
    "dyed-resection-margins",
    "esophagitis",
    "normal-cecum",
    "normal-pylorus",
    "normal-z-line",
    "polyps",
    "ulcerative-colitis"
  ],
  "framework": "torchvision resnet18",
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
    "path": "artifacts/training/gi_kvasir_v2_classifier-20261024T151359Z/model.pt",
    "exists": true,
    "sha256": "6d7494d19e52c0b5462f90637e35f474d9db1950217e5a40e95cda4bec27a8e4",
    "declared_sha256": "6d7494d19e52c0b5462f90637e35f474d9db1950217e5a40e95cda4bec27a8e4",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/gi_kvasir_v2_classifier.json",
    "exists": true,
    "sha256": "0d8e7e31c9e64dc313bafef92764eecbda39703731158e6316164eb81c961471"
  },
  "historical_evaluation": {
    "task_id": "kvasir-v2-8class",
    "dataset_id": "kvasir-v2",
    "dataset_version": "f3eedd730fe4a33d30048a69e1cfe9af3aeae4804b5c20f552bda11450c22cf5",
    "split_method": "group-aware stratified split, seed 20261024, fractions {'train': 0.7, 'val': 0.15, 'test': 0.15}, dHash threshold 4",
    "split_counts": {
      "train": 5599,
      "val": 1199,
      "test": 1202
    },
    "test_n": 1202,
    "metrics": {
      "accuracy": 0.9259567387687188,
      "balanced_accuracy": 0.9258995584988963,
      "macro_f1": 0.9259733239987497,
      "macro_auroc_one_vs_rest": 0.9950438588857651,
      "ece_uncalibrated": 0.01961193547371814,
      "ece_temperature_scaled": 0.01909106776440602,
      "brier_multiclass": 0.11040380774475604
    },
    "confidence_intervals_95": {
      "accuracy": {
        "status": "COMPUTED",
        "low": 0.9109798441675753,
        "high": 0.9403601042529688,
        "resamples": 1000,
        "unit": "near-duplicate group"
      },
      "macro_f1": {
        "status": "COMPUTED",
        "low": 0.9110076912348976,
        "high": 0.9398747407885755,
        "resamples": 1000,
        "unit": "near-duplicate group"
      },
      "balanced_accuracy": {
        "status": "COMPUTED",
        "low": 0.9115003776516857,
        "high": 0.9400041277775978,
        "resamples": 1000,
        "unit": "near-duplicate group"
      }
    },
    "limitations": [
      "The registry found no identifiers in sampled metadata, but the source provides no patient IDs; patient-level separation cannot be verified. Splits keep confirmed near-duplicate groups together.",
      "Internal held-out test from the same source distribution; no external validation.",
      "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "f3eedd730fe4a33d30048a69e1cfe9af3aeae4804b5c20f552bda11450c22cf5",
  "dataset_licence_declared": "Kvasir terms of use: research and educational purposes only; commercial use requires written permission; cite the dataset paper",
  "split_manifest": {
    "path": "_derived/datasets/kvasir-v2-8class/samples.csv",
    "exists": true,
    "sha256": "fbbeacd0b46d0b11a16cbbf26e639090318302f1d9ec558660c620781d45f44d"
  },
  "quality_assessment": null,
  "limitations": [
    "The registry found no identifiers in sampled metadata, but the source provides no patient IDs; patient-level separation cannot be verified. Splits keep confirmed near-duplicate groups together.",
    "Internal held-out test from the same source distribution; no external validation.",
    "Temperature scaling was fitted on the internal validation split; probabilities are not calibrated for any clinical population.",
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
