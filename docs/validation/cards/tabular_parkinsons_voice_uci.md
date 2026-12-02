# Parkinson's disease from voice measurements (UCI Parkinsons, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "tabular_parkinsons_voice_uci",
  "display_name": "Parkinson's disease from voice measurements (UCI Parkinsons, research)",
  "state": "UNVALIDATED",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "brain",
  "task": "tabular_classification",
  "label_ontology": [
    "Parkinson's disease (vs healthy) from sustained-vowel voice measurements"
  ],
  "framework": "scikit-learn (logistic)",
  "adapter": "ml_training.tabular",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular features: MDVP:Fo(Hz), MDVP:Fhi(Hz), MDVP:Flo(Hz), MDVP:Jitter(%), MDVP:Jitter(Abs), MDVP:RAP, MDVP:PPQ, Jitter:DDP, MDVP:Shimmer, MDVP:Shimmer(dB), Shimmer:APQ3, Shimmer:APQ5, MDVP:APQ, Shimmer:DDA, NHR, HNR, RPDE, DFA, spread1, spread2, D2, PPE"
  ],
  "input_contract": "tabular_classification",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/tabular_parkinsons_voice_uci-20261114T091312Z/model.joblib",
    "exists": true,
    "sha256": "35b30eae472ff5cf38d71c62098537881cf1f55fa5770d1aa69bf98ae450667e",
    "declared_sha256": "35b30eae472ff5cf38d71c62098537881cf1f55fa5770d1aa69bf98ae450667e",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/tabular_parkinsons_voice_uci.json",
    "exists": true,
    "sha256": "4bc86187b6ec59a7c719c4615b33ab679e275ebd67894b4f546b61ed4c1e0045"
  },
  "historical_evaluation": {
    "task_id": "parkinsons-voice",
    "dataset_id": "uci-parkinsons",
    "dataset_version": "f32af9fed7d8eca702d4a5495592638f788cca04683a36bcd8320f5c610b4c2c",
    "split_method": "StratifiedGroupKFold 70/15/15 by outcome; one person's rows and every exact duplicate record stay in one part",
    "split_counts": {
      "train": 145,
      "val": 25,
      "test": 25
    },
    "test_n": 25,
    "metrics": {
      "auroc": 0.8771929824561404,
      "auprc": 0.9686703601108033,
      "sensitivity": 0.8947368421052632,
      "specificity": 0.0,
      "brier": 0.18907827083152978,
      "brier_prevalence_baseline": 0.18246848989298453,
      "ece_10_bins": 0.25171321767357485,
      "threshold": 0.635218604099783,
      "test_positive_share": 0.76,
      "brier_skill": -0.0362242321532984
    },
    "confidence_intervals_95": {
      "auroc": {
        "status": "NOT_COMPUTED_TOO_MANY_DEGENERATE_RESAMPLES"
      },
      "auprc": {
        "status": "NOT_COMPUTED_TOO_MANY_DEGENERATE_RESAMPLES"
      }
    },
    "limitations": [
      "Population: 31 people (23 with Parkinson's disease), several recordings each; very few people in the test part. Results do not transfer to other populations without external evaluation.",
      "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
      "Small public cohort: confidence intervals are wide.",
      "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "f32af9fed7d8eca702d4a5495592638f788cca04683a36bcd8320f5c610b4c2c",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/tabular_parkinsons_voice_uci.json",
    "exists": true,
    "sha256": "4bc86187b6ec59a7c719c4615b33ab679e275ebd67894b4f546b61ed4c1e0045"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: 31 people (23 with Parkinson's disease), several recordings each; very few people in the test part. Results do not transfer to other populations without external evaluation.",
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
      "auroc": 0.8771929824561404,
      "brier_skill": -0.0362242321532984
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
