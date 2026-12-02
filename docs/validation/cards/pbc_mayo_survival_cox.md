# Primary biliary cholangitis mortality Cox model (research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "pbc_mayo_survival_cox",
  "display_name": "Primary biliary cholangitis mortality Cox model (research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "liver",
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
    "tabular covariates: age_years, log_bilirubin, log_albumin, log_prothrombin, edema"
  ],
  "input_contract": "tabular_survival",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/pbc_mayo_survival_cox-20261025T072517Z/model.pt",
    "exists": true,
    "sha256": "3d86d29f24382b8d1cac71361eebbbf66ee90237d8b0261fc95077bfcc281af9",
    "declared_sha256": "3d86d29f24382b8d1cac71361eebbbf66ee90237d8b0261fc95077bfcc281af9",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/pbc_mayo_survival_cox.json",
    "exists": true,
    "sha256": "b907af29ffb01458184637e940f476c054aa4eaf7ff5bdfd7ff543ddb642ae6c"
  },
  "historical_evaluation": {
    "task_id": "pbc-survival",
    "dataset_id": "uci-cirrhosis-mayo-pbc",
    "dataset_version": "24ae2d5bedbc59898e536b98b152da35bbbb0ed70a2afef0adac8b7c5c8c6d54",
    "split_method": "development = randomized trial patients (Drug recorded); hold-out = non-randomized patients (as in Dickson et al. 1989)",
    "split_counts": {
      "train": 312,
      "test": 104
    },
    "test_n": 104,
    "metrics": {
      "harrell_c": 0.7859437751004016,
      "brier": {
        "365": {
          "model": 0.05849857879079013,
          "kaplan_meier_reference": 0.06278763971071681
        },
        "1095": {
          "model": 0.11084957207697207,
          "kaplan_meier_reference": 0.1657069436056324
        },
        "1826": {
          "model": 0.1231829223913916,
          "kaplan_meier_reference": 0.18988716711188003
        }
      },
      "integrated_brier_model": 0.10497801793539387,
      "integrated_brier_kaplan_meier": 0.14592446774557913,
      "integrated_brier_skill": 0.28060030262762947
    },
    "confidence_intervals_95": {
      "harrell_c": {
        "status": "COMPUTED",
        "low": 0.7091928780145406,
        "high": 0.8538615591307922,
        "resamples": 1000,
        "unit": "patient"
      }
    },
    "limitations": [
      "Population: Mayo Clinic primary biliary cirrhosis patients 1974-1984: 312 randomized trial patients (development) and 106 consenting non-randomized patients (hold-out). Predictions do not transfer to other populations without external validation.",
      "Liver transplantation is a competing risk censored at transplant; mortality risk may be underestimated.",
      "Cox proportional-hazards assumption not formally tested; small held-out cohort, so confidence intervals are wide.",
      "Research-only survival estimates; not validated for clinical decision-making."
    ]
  },
  "dataset_version_declared": "24ae2d5bedbc59898e536b98b152da35bbbb0ed70a2afef0adac8b7c5c8c6d54",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/pbc_mayo_survival_cox.json",
    "exists": true,
    "sha256": "b907af29ffb01458184637e940f476c054aa4eaf7ff5bdfd7ff543ddb642ae6c"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: Mayo Clinic primary biliary cirrhosis patients 1974-1984: 312 randomized trial patients (development) and 106 consenting non-randomized patients (hold-out). Predictions do not transfer to other populations without external validation.",
    "Liver transplantation is a competing risk censored at transplant; mortality risk may be underestimated.",
    "Cox proportional-hazards assumption not formally tested; small held-out cohort, so confidence intervals are wide.",
    "Research-only survival estimates; not validated for clinical decision-making."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "INTERNAL_HELD_OUT_ONLY",
    "run_scope": "RESEARCH",
    "evidence": {
      "harrell_c": 0.7859437751004016,
      "integrated_brier_skill": 0.28060030262762947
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
