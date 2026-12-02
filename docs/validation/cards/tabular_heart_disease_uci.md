# Coronary disease from clinical tests (UCI Heart Disease, 4 sites, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "tabular_heart_disease_uci",
  "display_name": "Coronary disease from clinical tests (UCI Heart Disease, 4 sites, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "heart",
  "task": "tabular_classification",
  "label_ontology": [
    "angiographic coronary disease (>50% narrowing; 'num' > 0)"
  ],
  "framework": "scikit-learn (logistic)",
  "adapter": "ml_training.tabular",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular features: age, sex, cp, trestbps, chol, fbs, restecg, thalach, exang, oldpeak, slope, ca, thal"
  ],
  "input_contract": "tabular_classification",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/tabular_heart_disease_uci-20261114T071519Z/model.joblib",
    "exists": true,
    "sha256": "0bd7617a0da40ff1671b9b821b77b4238d301085706a49f89982051290ee5f52",
    "declared_sha256": "0bd7617a0da40ff1671b9b821b77b4238d301085706a49f89982051290ee5f52",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/tabular_heart_disease_uci.json",
    "exists": true,
    "sha256": "54affe5077828c42d85eb6bbab754b89d195bce56c3f250034fde58e719aabac"
  },
  "historical_evaluation": {
    "task_id": "heart-disease",
    "dataset_id": "uci-heart-disease",
    "dataset_version": "1c1dfde5e192b797bb6e721f13036b3ec502f3abf0028696341c923b48ff6626",
    "split_method": "StratifiedGroupKFold 70/15/15 by outcome; one person's rows and every exact duplicate record stay in one part",
    "split_counts": {
      "train": 656,
      "val": 132,
      "test": 132
    },
    "test_n": 132,
    "metrics": {
      "auroc": 0.8272579521708846,
      "auprc": 0.8462932022042121,
      "sensitivity": 0.7808219178082192,
      "specificity": 0.7457627118644068,
      "brier": 0.17385284279017307,
      "brier_prevalence_baseline": 0.24718789151929765,
      "ece_10_bins": 0.10555670618966925,
      "threshold": 0.47535667994741043,
      "test_positive_share": 0.553030303030303,
      "brier_skill": 0.29667735048987787
    },
    "confidence_intervals_95": {
      "auroc": {
        "status": "COMPUTED",
        "low": 0.7483754167824396,
        "high": 0.8912882749287871,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      },
      "auprc": {
        "status": "COMPUTED",
        "low": 0.7623643487682529,
        "high": 0.92543430965262,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      }
    },
    "limitations": [
      "Population: Patients referred for coronary angiography at Cleveland, Budapest, Zurich/Basel and Long Beach VA (1980s). Results do not transfer to other populations without external evaluation.",
      "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
      "Small public cohort: confidence intervals are wide.",
      "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "1c1dfde5e192b797bb6e721f13036b3ec502f3abf0028696341c923b48ff6626",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/tabular_heart_disease_uci.json",
    "exists": true,
    "sha256": "54affe5077828c42d85eb6bbab754b89d195bce56c3f250034fde58e719aabac"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: Patients referred for coronary angiography at Cleveland, Budapest, Zurich/Basel and Long Beach VA (1980s). Results do not transfer to other populations without external evaluation.",
    "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
    "Small public cohort: confidence intervals are wide.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "INTERNAL_HELD_OUT_ONLY",
    "run_scope": "RESEARCH",
    "evidence": {
      "auroc": 0.8994659856048294,
      "brier_skill": 0.4975444349473862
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
