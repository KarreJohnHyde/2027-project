# 12-lead ECG + age and sex fusion classifier (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "ptbxl_ecg_demographic_fusion",
  "display_name": "12-lead ECG + age and sex fusion classifier (research)",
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
  "adapter": "ml_training.ecg_fusion",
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
    "path": "artifacts/training/ptbxl_ecg_demographic_fusion-20261105T093352Z/model.pt",
    "exists": true,
    "sha256": "21a7e9f044f898f99ee21fd93075ec1f4d1de5dc3bd24b2e10b645026b883200",
    "declared_sha256": "21a7e9f044f898f99ee21fd93075ec1f4d1de5dc3bd24b2e10b645026b883200",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/ptbxl_ecg_demographic_fusion.json",
    "exists": true,
    "sha256": "d10656f4374a58f047eec54af54aef27d5c0de8b5dbe07a4accf90a4d61b90b2"
  },
  "historical_evaluation": {
    "dataset_version": "a1f01931077bf242b541169497def6401e190b30a1408c371fef8eb15a44e104",
    "split_method": "publisher stratified folds: 1-8 train, 9 validation, 10 test (patient-disjoint, asserted)",
    "split_counts": {
      "train": 17111,
      "val": 2156,
      "test": 2163
    },
    "test_n": 2163,
    "metrics": {
      "macro_auroc": 0.9196368336677552,
      "macro_auprc": 0.8076345720018949,
      "macro_f1_at_validation_thresholds": 0.7247600610747172
    },
    "confidence_intervals_95": {
      "macro_auroc": {
        "status": "COMPUTED",
        "low": 0.9118195351958275,
        "high": 0.926806902885437,
        "resamples": 1000,
        "unit": "patient"
      }
    },
    "limitations": [
      "One public source (PTB-XL, Germany, 1989-1996); no external or clinical validation.",
      "Superclasses are ECG annotation groups, not confirmed clinical diagnoses.",
      "Age and sex are the only non-ECG inputs; the served model needs both from the case's reviewed demographics or the request."
    ]
  },
  "dataset_version_declared": "a1f01931077bf242b541169497def6401e190b30a1408c371fef8eb15a44e104",
  "dataset_licence_declared": "CC BY 4.0 (Creative Commons Attribution 4.0 International)",
  "split_manifest": {
    "path": "docs/validation/models/ptbxl_ecg_demographic_fusion.json",
    "exists": true,
    "sha256": "d10656f4374a58f047eec54af54aef27d5c0de8b5dbe07a4accf90a4d61b90b2"
  },
  "quality_assessment": null,
  "limitations": [
    "Single-source internal evaluation (PTB-XL, recordings 1989-1996); no external or clinical validation.",
    "On the same held-out records, adding age and sex did not measurably change macro AUROC over the ECG-only network (paired difference in the report).",
    "Age and sex come from the request or the case's reviewed demographics, never from extracted text; without both the run is refused.",
    "Superclass labels aggregate cardiologist SCP statements; they are not adjudicated clinical diagnoses.",
    "Only 100 Hz, 10-second, 12-lead resting ECGs in the PTB-XL lead order are in scope.",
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
