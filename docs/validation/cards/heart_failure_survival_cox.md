# Heart-failure mortality Cox model (exploratory research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "heart_failure_survival_cox",
  "display_name": "Heart-failure mortality Cox model (exploratory research)",
  "state": "UNVALIDATED",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "heart",
  "task": "survival_prediction",
  "label_ontology": [
    "time_to_death"
  ],
  "framework": "numpy (ml_training/survival.py)",
  "adapter": "ml_training.survival",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular covariates: age, anaemia, log_creatinine_phosphokinase, diabetes, ejection_fraction, high_blood_pressure, log_platelets, log_serum_creatinine, serum_sodium, sex, smoking"
  ],
  "input_contract": "tabular_survival",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/heart_failure_survival_cox-20261025T072515Z/model.pt",
    "exists": true,
    "sha256": "0073a7eba793269e70640a4b52f469ad3e61235b21b1c2a895a81b5b26b162ed",
    "declared_sha256": "0073a7eba793269e70640a4b52f469ad3e61235b21b1c2a895a81b5b26b162ed",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/heart_failure_survival_cox.json",
    "exists": true,
    "sha256": "87c13e7ec42777a0dfbad5a55c3f2c23dced9b868a0426b80dca37723493cf1f"
  },
  "historical_evaluation": {
    "task_id": "heart-failure-survival",
    "dataset_id": "uci-heart-failure-clinical-records",
    "dataset_version": "9c73cea7468ff5d517801ec050fe9993da5912fce4b56f296f8df3b38dd75912",
    "split_method": "stratified by death event, 70/30, seed 20261024",
    "split_counts": {
      "train": 209,
      "test": 90
    },
    "test_n": 90,
    "metrics": {
      "harrell_c": 0.6708791208791208,
      "brier": {
        "90": {
          "model": 0.1738469924072928,
          "kaplan_meier_reference": 0.18100356519345806
        },
        "180": {
          "model": 0.2648182820385849,
          "kaplan_meier_reference": 0.24078619166986573
        }
      },
      "integrated_brier_model": 0.16815082103719606,
      "integrated_brier_kaplan_meier": 0.1578490642736095,
      "integrated_brier_skill": -0.06526333754966007
    },
    "confidence_intervals_95": {
      "harrell_c": {
        "status": "COMPUTED",
        "low": 0.5688369298400173,
        "high": 0.7736113497962022,
        "resamples": 1000,
        "unit": "patient"
      }
    },
    "limitations": [
      "Population: 299 heart-failure patients with LVEF <= 45% (NYHA III-IV), Faisalabad Institute of Cardiology and Allied Hospital, Pakistan, April-December 2015 (Ahmad et al., PLoS ONE 2017). Predictions do not transfer to other populations without external validation.",
      "Cox proportional-hazards assumption not formally tested; small held-out cohort, so confidence intervals are wide.",
      "Research-only survival estimates; not validated for clinical decision-making."
    ]
  },
  "dataset_version_declared": "9c73cea7468ff5d517801ec050fe9993da5912fce4b56f296f8df3b38dd75912",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/heart_failure_survival_cox.json",
    "exists": true,
    "sha256": "87c13e7ec42777a0dfbad5a55c3f2c23dced9b868a0426b80dca37723493cf1f"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: 299 heart-failure patients with LVEF <= 45% (NYHA III-IV), Faisalabad Institute of Cardiology and Allied Hospital, Pakistan, April-December 2015 (Ahmad et al., PLoS ONE 2017). Predictions do not transfer to other populations without external validation.",
    "Cox proportional-hazards assumption not formally tested; small held-out cohort, so confidence intervals are wide.",
    "Research-only survival estimates; not validated for clinical decision-making."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "NO_HELD_OUT_BRIER_SKILL_OVER_KAPLAN_MEIER",
    "run_scope": "EXPLORATORY_ONLY",
    "evidence": {
      "harrell_c": 0.6708791208791208,
      "integrated_brier_skill": -0.06526333754966007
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
