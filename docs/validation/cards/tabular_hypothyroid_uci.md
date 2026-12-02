# Hypothyroidism from thyroid tests (UCI Thyroid, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "tabular_hypothyroid_uci",
  "display_name": "Hypothyroidism from thyroid tests (UCI Thyroid, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "endocrine",
  "task": "tabular_classification",
  "label_ontology": [
    "hypothyroidism (Garvan Institute referrals; the source's 'hypothyroid' class)"
  ],
  "framework": "scikit-learn (gradient)",
  "adapter": "ml_training.tabular",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular features: age, sex, on_thyroxine, query_on_thyroxine, on_antithyroid_medication, thyroid_surgery, query_hypothyroid, query_hyperthyroid, pregnant, sick, tumor, lithium, goitre, TSH, T3, TT4, T4U, FTI, TBG"
  ],
  "input_contract": "tabular_classification",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/tabular_hypothyroid_uci-20261114T071535Z/model.joblib",
    "exists": true,
    "sha256": "3307517d37747acafc8cbcb40071b501f1ad4cdde98dbf9bcda9eb8f390bdf54",
    "declared_sha256": "3307517d37747acafc8cbcb40071b501f1ad4cdde98dbf9bcda9eb8f390bdf54",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/tabular_hypothyroid_uci.json",
    "exists": true,
    "sha256": "fb65650f2bde6c5a213517e3b9b1acf268752ddc60db5ce1980b5afc03a305d5"
  },
  "historical_evaluation": {
    "task_id": "hypothyroidism",
    "dataset_id": "uci-thyroid-hypothyroid",
    "dataset_version": "f040f2ae73b4515ba31378d0539a814ed0da9aec4f5cc4d6af69605448905b1d",
    "split_method": "StratifiedGroupKFold 70/15/15 by outcome; one person's rows and every exact duplicate record stay in one part",
    "split_counts": {
      "train": 2259,
      "val": 452,
      "test": 452
    },
    "test_n": 452,
    "metrics": {
      "auroc": 0.9689217758985201,
      "auprc": 0.8577712244848206,
      "sensitivity": 0.8181818181818182,
      "specificity": 0.9906976744186047,
      "brier": 0.01552474003740042,
      "brier_prevalence_baseline": 0.046305254531873945,
      "ece_10_bins": 0.017184985464212876,
      "threshold": 0.7380964274075161,
      "test_positive_share": 0.048672566371681415,
      "brier_skill": 0.6647304891345742
    },
    "confidence_intervals_95": {
      "auroc": {
        "status": "COMPUTED",
        "low": 0.913402339482947,
        "high": 0.9986548684281032,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      },
      "auprc": {
        "status": "COMPUTED",
        "low": 0.7222192948814202,
        "high": 0.9699859116373823,
        "resamples": 1000,
        "unit": "person or duplicate-record group"
      }
    },
    "limitations": [
      "Population: Thyroid referrals to the Garvan Institute, Sydney (1980s). Results do not transfer to other populations without external evaluation.",
      "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
      "Single public cohort; no external test set.",
      "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
      "Near-definitional task: the source label was assigned from these thyroid tests (FTI alone reaches development AUROC 0.984), so the high score reflects re-learning that rule, not independent diagnostic discovery.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "f040f2ae73b4515ba31378d0539a814ed0da9aec4f5cc4d6af69605448905b1d",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/tabular_hypothyroid_uci.json",
    "exists": true,
    "sha256": "fb65650f2bde6c5a213517e3b9b1acf268752ddc60db5ce1980b5afc03a305d5"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: Thyroid referrals to the Garvan Institute, Sydney (1980s). Results do not transfer to other populations without external evaluation.",
    "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
    "Single public cohort; no external test set.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "INTERNAL_HELD_OUT_ONLY",
    "run_scope": "RESEARCH",
    "evidence": {
      "auroc": 0.9966173361522199,
      "brier_skill": 0.8570158549687839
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
