# Liver patient from liver function tests (UCI ILPD, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "tabular_liver_patient_uci",
  "display_name": "Liver patient from liver function tests (UCI ILPD, research)",
  "state": "UNVALIDATED",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "liver",
  "task": "tabular_classification",
  "label_ontology": [
    "liver patient (the source's selector = 1) from liver function tests"
  ],
  "framework": "scikit-learn (logistic)",
  "adapter": "ml_training.tabular",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular features: age, gender, total_bilirubin, direct_bilirubin, alkaline_phosphatase, alt, ast, total_protein, albumin, ag_ratio"
  ],
  "input_contract": "tabular_classification",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/tabular_liver_patient_uci-20261114T091238Z/model.joblib",
    "exists": true,
    "sha256": "a00edd71be141945dcf07d6232155952b98f6bd9e89bf43db040d99b4f49b7b6",
    "declared_sha256": "a00edd71be141945dcf07d6232155952b98f6bd9e89bf43db040d99b4f49b7b6",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/tabular_liver_patient_uci.json",
    "exists": true,
    "sha256": "be4385246380f4856dcc4850d0e00f4d4108a85ef9ac18ef7d3e8382fe7a5c27"
  },
  "historical_evaluation": {
    "task_id": "liver-patient",
    "dataset_id": "uci-indian-liver-patient",
    "dataset_version": "4be6a726d443a4e35bedab0f309947962a47aeffd199022d7b604ab1bc0fd446",
    "split_method": "StratifiedGroupKFold 70/15/15 by outcome; one person's rows and every exact duplicate record stay in one part",
    "split_counts": {
      "train": 416,
      "val": 84,
      "test": 83
    },
    "test_n": 83,
    "metrics": {
      "auroc": 0.7478813559322034,
      "auprc": 0.8793282699661256,
      "sensitivity": 0.4406779661016949,
      "specificity": 0.9583333333333334,
      "brier": 0.17307033401936245,
      "brier_prevalence_baseline": 0.20555467524684534,
      "ece_10_bins": 0.047865546760539175,
      "threshold": 0.780610915914379,
      "test_positive_share": 0.7108433734939759,
      "brier_skill": 0.15803260708360578
    },
    "confidence_intervals_95": {
      "auroc": {
        "status": "COMPUTED",
        "low": 0.6284137302933234,
        "high": 0.8579904622667781,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      },
      "auprc": {
        "status": "COMPUTED",
        "low": 0.7823401263052233,
        "high": 0.9506080188035235,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      }
    },
    "limitations": [
      "Population: 583 patients from north-east Andhra Pradesh, India. Results do not transfer to other populations without external evaluation.",
      "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
      "Small public cohort: confidence intervals are wide.",
      "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "4be6a726d443a4e35bedab0f309947962a47aeffd199022d7b604ab1bc0fd446",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/tabular_liver_patient_uci.json",
    "exists": true,
    "sha256": "be4385246380f4856dcc4850d0e00f4d4108a85ef9ac18ef7d3e8382fe7a5c27"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: 583 patients from north-east Andhra Pradesh, India. Results do not transfer to other populations without external evaluation.",
    "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
    "Small public cohort: confidence intervals are wide.",
    "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
    "Kept exploratory: the first evaluation (2026-11-14) showed no skill over the prevalence baseline; a re-split after that test was inspected cannot promote it. An independent final test is required.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "NO_HELD_OUT_BRIER_SKILL_OVER_PREVALENCE",
    "run_scope": "EXPLORATORY_ONLY",
    "evidence": {
      "auroc": 0.7478813559322034,
      "brier_skill": 0.15803260708360578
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
