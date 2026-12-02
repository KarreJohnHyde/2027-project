# 30-day readmission of diabetic inpatients (UCI Diabetes 130-US hospitals, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "tabular_diabetes_readmission_uci",
  "display_name": "30-day readmission of diabetic inpatients (UCI Diabetes 130-US hospitals, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "endocrine",
  "task": "tabular_classification",
  "label_ontology": [
    "readmission within 30 days of discharge (diabetic inpatient encounters, 130 US hospitals)"
  ],
  "framework": "scikit-learn (gradient)",
  "adapter": "ml_training.tabular",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular features: race, gender, age, admission_type_id, discharge_disposition_id, admission_source_id, time_in_hospital, num_lab_procedures, num_procedures, num_medications, number_outpatient, number_emergency, number_inpatient, number_diagnoses, max_glu_serum, A1Cresult, insulin, metformin, change, diabetesMed"
  ],
  "input_contract": "tabular_classification",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/tabular_diabetes_readmission_uci-20261114T071443Z/model.joblib",
    "exists": true,
    "sha256": "19bd081a0bbb6dd963d9e3fd423a3e54d56e8c255d0507ff73090bde5f94cdbb",
    "declared_sha256": "19bd081a0bbb6dd963d9e3fd423a3e54d56e8c255d0507ff73090bde5f94cdbb",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/tabular_diabetes_readmission_uci.json",
    "exists": true,
    "sha256": "e4a01942ba20978b9e485a28f8e533af1ad2bdbc3e5da9bd068bb6922bc4f803"
  },
  "historical_evaluation": {
    "task_id": "diabetes-readmission",
    "dataset_id": "uci-diabetes-130-hospitals",
    "dataset_version": "5f71909d6917b28e1fd993cdc52e7c791d68f243f4f1db16af6d8afc19bdaae3",
    "split_method": "StratifiedGroupKFold 70/15/15 by outcome; one person's rows and every exact duplicate record stay in one part",
    "split_counts": {
      "train": 70961,
      "val": 14190,
      "test": 14192
    },
    "test_n": 14192,
    "metrics": {
      "auroc": 0.658618840026894,
      "auprc": 0.2140625243326848,
      "sensitivity": 0.6293316831683168,
      "specificity": 0.6030534351145038,
      "brier": 0.09686714114882382,
      "brier_prevalence_baseline": 0.10090128121810721,
      "ece_10_bins": 0.002421893009770489,
      "threshold": 0.1076098199738802,
      "test_positive_share": 0.11386696730552424,
      "brier_skill": 0.03998105891800552
    },
    "confidence_intervals_95": {
      "auroc": {
        "status": "COMPUTED",
        "low": 0.6419548439475069,
        "high": 0.6754770390731246,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      },
      "auprc": {
        "status": "COMPUTED",
        "low": 0.18755066827369768,
        "high": 0.244299715809322,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      }
    },
    "limitations": [
      "Population: Diabetic inpatient encounters in 130 US hospitals, 1999-2008. Results do not transfer to other populations without external evaluation.",
      "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
      "Single public cohort; no external test set.",
      "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "5f71909d6917b28e1fd993cdc52e7c791d68f243f4f1db16af6d8afc19bdaae3",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/tabular_diabetes_readmission_uci.json",
    "exists": true,
    "sha256": "e4a01942ba20978b9e485a28f8e533af1ad2bdbc3e5da9bd068bb6922bc4f803"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: Diabetic inpatient encounters in 130 US hospitals, 1999-2008. Results do not transfer to other populations without external evaluation.",
    "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
    "Single public cohort; no external test set.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "INTERNAL_HELD_OUT_ONLY",
    "run_scope": "RESEARCH",
    "evidence": {
      "auroc": 0.6680119284294235,
      "brier_skill": 0.04942740863380135
    }
  },
  "rights_resources_declared": [],
  "exact_purpose_rights_review": "UNVERIFIED_BY_THIS_AUDIT",
  "clinical_activation": false,
  "public_commercial_eligibility": "NOT_ESTABLISHED",
  "current_task_execution": "NOT_EXECUTED_BY_THIS_AUDIT",
  "independent_external_validation": "NOT_VERIFIED_BY_THIS_AUDIT"
}
```
