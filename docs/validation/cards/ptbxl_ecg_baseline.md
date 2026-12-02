# 12-lead ECG diagnostic-superclass classifier (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "ptbxl_ecg_baseline",
  "display_name": "12-lead ECG diagnostic-superclass classifier (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "heart",
  "task": "multilabel_ecg_classification",
  "label_ontology": [
    "NORM",
    "MI",
    "STTC",
    "CD",
    "HYP"
  ],
  "framework": "pytorch",
  "adapter": "ml_training.ecg",
  "modalities": [
    "ECG"
  ],
  "supported_inputs": [
    "application/wfdb (format 16 header + signal file; 100 Hz, 12-lead, 10 s)",
    "text/csv (time column in seconds, 12 lead columns, amplitude unit declared by the user; 100 Hz, 10 s)"
  ],
  "input_contract": "ecg_12lead",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/ptbxl_ecg_baseline-20261025T072058Z/model.pt",
    "exists": true,
    "sha256": "687f69a2ff1cb50dcd0c5a26759f2d2154090c71746518db150c7638d9efb067",
    "declared_sha256": "687f69a2ff1cb50dcd0c5a26759f2d2154090c71746518db150c7638d9efb067",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/ptbxl_ecg_baseline.json",
    "exists": true,
    "sha256": "7c0c145f76841eeffcccc8534fd83b2786ebf8c80365aadf03a6ea9ebebadd6b"
  },
  "historical_evaluation": {
    "task_id": "ptbxl-diagnostic-superclass",
    "dataset_id": "ptb-xl-1.0.1",
    "dataset_version": "a1f01931077bf242b541169497def6401e190b30a1408c371fef8eb15a44e104",
    "split_method": "publisher stratified folds: 1-8 train, 9 validation, 10 test (patient-disjoint, asserted)",
    "split_counts": {
      "train": 17111,
      "val": 2156,
      "test": 2163
    },
    "test_n": 2163,
    "metrics": {
      "macro_auroc": 0.9173997640609741,
      "macro_auprc": 0.8045339619956817,
      "macro_f1_at_validation_thresholds": 0.7339670552127411,
      "mean_ece_raw": 0.026949838794495733,
      "mean_ece_platt": 0.015222582658490153
    },
    "confidence_intervals_95": {
      "macro_auroc": {
        "status": "COMPUTED",
        "low": 0.9093794965744019,
        "high": 0.9247173911333084,
        "resamples": 1000,
        "unit": "patient"
      },
      "macro_f1_at_validation_thresholds": {
        "status": "COMPUTED",
        "low": 0.7172298851277826,
        "high": 0.7495153198000575,
        "resamples": 1000,
        "unit": "patient"
      }
    },
    "limitations": [
      "Single-source internal evaluation (PTB-XL, Physikalisch-Technische Bundesanstalt, recordings 1989-1996); no external validation.",
      "Superclass labels aggregate cardiologist SCP statements; they are not adjudicated clinical diagnoses.",
      "Only 100 Hz, 10-second, 12-lead resting ECGs in the PTB-XL lead order are in scope; other devices, sampling rates or lead sets are out of distribution.",
      "Platt calibration was fitted on the validation fold of the same source; probabilities are not calibrated for any clinical population.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "a1f01931077bf242b541169497def6401e190b30a1408c371fef8eb15a44e104",
  "dataset_licence_declared": "CC BY 4.0 (Creative Commons Attribution 4.0 International)",
  "split_manifest": {
    "path": "docs/validation/models/ptbxl_ecg_baseline.json",
    "exists": true,
    "sha256": "7c0c145f76841eeffcccc8534fd83b2786ebf8c80365aadf03a6ea9ebebadd6b"
  },
  "quality_assessment": null,
  "limitations": [
    "Single-source internal evaluation (PTB-XL, Physikalisch-Technische Bundesanstalt, recordings 1989-1996); no external validation.",
    "Superclass labels aggregate cardiologist SCP statements; they are not adjudicated clinical diagnoses.",
    "Only 100 Hz, 10-second, 12-lead resting ECGs in the PTB-XL lead order are in scope; other devices, sampling rates or lead sets are out of distribution.",
    "Platt calibration was fitted on the validation fold of the same source; probabilities are not calibrated for any clinical population.",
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
