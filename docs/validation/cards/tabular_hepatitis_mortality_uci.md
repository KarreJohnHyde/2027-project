# Death among hepatitis patients (UCI Hepatitis, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "tabular_hepatitis_mortality_uci",
  "display_name": "Death among hepatitis patients (UCI Hepatitis, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "liver",
  "task": "tabular_classification",
  "label_ontology": [
    "death (vs survival) of patients with hepatitis"
  ],
  "framework": "scikit-learn (logistic)",
  "adapter": "ml_training.tabular",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular features: age, sex, steroid, antivirals, fatigue, malaise, anorexia, liver_big, liver_firm, spleen_palpable, spiders, ascites, varices, bilirubin, alk_phosphate, sgot, albumin, protime, histology"
  ],
  "input_contract": "tabular_classification",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/tabular_hepatitis_mortality_uci-20261114T071528Z/model.joblib",
    "exists": true,
    "sha256": "f1afcc4368592a005b6ca45d37838d9c77639ae9c66ad3318f53a1d7a7c8317e",
    "declared_sha256": "f1afcc4368592a005b6ca45d37838d9c77639ae9c66ad3318f53a1d7a7c8317e",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/tabular_hepatitis_mortality_uci.json",
    "exists": true,
    "sha256": "b0207bcb7a8e4908d507013a7f38dccbc3263ba1be6a5859d66ca50a9e9f74ec"
  },
  "historical_evaluation": {
    "task_id": "hepatitis-mortality",
    "dataset_id": "uci-hepatitis",
    "dataset_version": "aa0373c15a0c2297ee2bae9c564cda24441c1c65cac54f971de9a5d505b02f79",
    "split_method": "StratifiedKFold-equivalent 70/15/15 by outcome (one row per person, no duplicate records)",
    "split_counts": {
      "train": 111,
      "val": 22,
      "test": 22
    },
    "test_n": 22,
    "metrics": {
      "auroc": 0.9411764705882353,
      "auprc": 0.8711111111111112,
      "sensitivity": 0.8,
      "specificity": 0.8235294117647058,
      "brier": 0.0897611705189049,
      "brier_prevalence_baseline": 0.1760224598062436,
      "ece_10_bins": 0.09483985309584349,
      "threshold": 0.19146062628917943,
      "test_positive_share": 0.22727272727272727,
      "brier_skill": 0.490058424261828
    },
    "confidence_intervals_95": {
      "auroc": {
        "status": "COMPUTED",
        "low": 0.7894736842105263,
        "high": 1.0,
        "resamples": 993,
        "unit": "row"
      },
      "auprc": {
        "status": "COMPUTED",
        "low": 0.45,
        "high": 1.0,
        "resamples": 993,
        "unit": "row"
      }
    },
    "limitations": [
      "Population: 155 hepatitis patients (1980s); very small, so estimates are uncertain. Results do not transfer to other populations without external evaluation.",
      "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
      "Small public cohort: confidence intervals are wide.",
      "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "aa0373c15a0c2297ee2bae9c564cda24441c1c65cac54f971de9a5d505b02f79",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/tabular_hepatitis_mortality_uci.json",
    "exists": true,
    "sha256": "b0207bcb7a8e4908d507013a7f38dccbc3263ba1be6a5859d66ca50a9e9f74ec"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: 155 hepatitis patients (1980s); very small, so estimates are uncertain. Results do not transfer to other populations without external evaluation.",
    "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
    "Small public cohort: confidence intervals are wide.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "INTERNAL_HELD_OUT_ONLY",
    "run_scope": "RESEARCH",
    "evidence": {
      "auroc": 0.9411764705882353,
      "brier_skill": 0.490058424261828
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
