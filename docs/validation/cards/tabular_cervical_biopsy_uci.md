# Positive cervical biopsy from risk factors (UCI Cervical Cancer, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "tabular_cervical_biopsy_uci",
  "display_name": "Positive cervical biopsy from risk factors (UCI Cervical Cancer, research)",
  "state": "UNVALIDATED",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "reproductive",
  "task": "tabular_classification",
  "label_ontology": [
    "positive cervical biopsy from questionnaire risk factors"
  ],
  "framework": "scikit-learn (logistic)",
  "adapter": "ml_training.tabular",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular features: Age, Number of sexual partners, First sexual intercourse, Num of pregnancies, Smokes, Smokes (years), Smokes (packs/year), Hormonal Contraceptives, Hormonal Contraceptives (years), IUD, IUD (years), STDs, STDs (number), STDs:condylomatosis, STDs:cervical condylomatosis, STDs:vaginal condylomatosis, STDs:vulvo-perineal condylomatosis, STDs:syphilis, STDs:pelvic inflammatory disease, STDs:genital herpes, STDs:molluscum contagiosum, STDs:AIDS, STDs:HIV, STDs:Hepatitis B, STDs:HPV, STDs: Number of diagnosis, STDs: Time since first diagnosis, STDs: Time since last diagnosis"
  ],
  "input_contract": "tabular_classification",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/tabular_cervical_biopsy_uci-20261114T091254Z/model.joblib",
    "exists": true,
    "sha256": "6f0cb2f124c97bbe2571540282ebf49b187342d88c39b8100661f7fb079e1b7a",
    "declared_sha256": "6f0cb2f124c97bbe2571540282ebf49b187342d88c39b8100661f7fb079e1b7a",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/tabular_cervical_biopsy_uci.json",
    "exists": true,
    "sha256": "2d1cf8e9fa367abb951bfe8948d44d186c6c2107e050b814e4d0d26818e15e22"
  },
  "historical_evaluation": {
    "task_id": "cervical-biopsy",
    "dataset_id": "uci-cervical-cancer-risk-factors",
    "dataset_version": "ff46cce0121de03eddae755349e2af38c4bd126db29ca03daa3194e57cf35781",
    "split_method": "StratifiedGroupKFold 70/15/15 by outcome; one person's rows and every exact duplicate record stay in one part",
    "split_counts": {
      "train": 612,
      "val": 123,
      "test": 123
    },
    "test_n": 123,
    "metrics": {
      "auroc": 0.6869565217391304,
      "auprc": 0.16850402661064426,
      "sensitivity": 0.5,
      "specificity": 0.7478260869565218,
      "brier": 0.060982795930019464,
      "brier_prevalence_baseline": 0.06081209384758207,
      "ece_10_bins": 0.039623729298141945,
      "threshold": 0.06697660604247203,
      "test_positive_share": 0.06504065040650407,
      "brier_skill": -0.0028070416859060643
    },
    "confidence_intervals_95": {
      "auroc": {
        "status": "COMPUTED",
        "low": 0.4760584415584415,
        "high": 0.8911637352309346,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      },
      "auprc": {
        "status": "COMPUTED",
        "low": 0.06321082028009273,
        "high": 0.4576582146654164,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      }
    },
    "limitations": [
      "Population: 858 patients at Hospital Universitario de Caracas, Venezuela; few positive biopsies. Results do not transfer to other populations without external evaluation.",
      "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
      "Small public cohort: confidence intervals are wide.",
      "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "ff46cce0121de03eddae755349e2af38c4bd126db29ca03daa3194e57cf35781",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/tabular_cervical_biopsy_uci.json",
    "exists": true,
    "sha256": "2d1cf8e9fa367abb951bfe8948d44d186c6c2107e050b814e4d0d26818e15e22"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: 858 patients at Hospital Universitario de Caracas, Venezuela; few positive biopsies. Results do not transfer to other populations without external evaluation.",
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
      "auroc": 0.6869565217391304,
      "brier_skill": -0.0028070416859060643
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
