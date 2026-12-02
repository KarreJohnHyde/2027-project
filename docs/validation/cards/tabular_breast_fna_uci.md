# Malignant breast mass from aspirate image features (UCI Wisconsin Diagnostic, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "tabular_breast_fna_uci",
  "display_name": "Malignant breast mass from aspirate image features (UCI Wisconsin Diagnostic, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "breast",
  "task": "tabular_classification",
  "label_ontology": [
    "malignant (vs benign) breast mass from fine-needle aspirate image features"
  ],
  "framework": "scikit-learn (logistic)",
  "adapter": "ml_training.tabular",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular features: mean_radius, mean_texture, mean_perimeter, mean_area, mean_smoothness, mean_compactness, mean_concavity, mean_concave_points, mean_symmetry, mean_fractal_dimension, se_radius, se_texture, se_perimeter, se_area, se_smoothness, se_compactness, se_concavity, se_concave_points, se_symmetry, se_fractal_dimension, worst_radius, worst_texture, worst_perimeter, worst_area, worst_smoothness, worst_compactness, worst_concavity, worst_concave_points, worst_symmetry, worst_fractal_dimension"
  ],
  "input_contract": "tabular_classification",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/tabular_breast_fna_uci-20261114T071339Z/model.joblib",
    "exists": true,
    "sha256": "49fdb2adbfa5b076e176b8d6ea4a4ff298d4ad37584b9263121002964d6edd3a",
    "declared_sha256": "49fdb2adbfa5b076e176b8d6ea4a4ff298d4ad37584b9263121002964d6edd3a",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/tabular_breast_fna_uci.json",
    "exists": true,
    "sha256": "2023bcaa58e3498ff93396656e83eecf140bd9f3c1b003e79a5f020bc43476dd"
  },
  "historical_evaluation": {
    "task_id": "breast-cancer",
    "dataset_id": "uci-breast-cancer-wisconsin-diagnostic",
    "dataset_version": "698f9064cb3927973dd96ee9f3950e3103f64ff87b0e84898a09b567e792fd02",
    "split_method": "StratifiedKFold-equivalent 70/15/15 by outcome (one row per person, no duplicate records)",
    "split_counts": {
      "train": 406,
      "val": 82,
      "test": 81
    },
    "test_n": 81,
    "metrics": {
      "auroc": 0.9856209150326797,
      "auprc": 0.9793448444023156,
      "sensitivity": 0.9333333333333333,
      "specificity": 0.9607843137254902,
      "brier": 0.05629291034885548,
      "brier_prevalence_baseline": 0.23319856413962073,
      "ece_10_bins": 0.05861459779539192,
      "threshold": 0.9803591068907878,
      "test_positive_share": 0.37037037037037035,
      "brier_skill": 0.7586052446054009
    },
    "confidence_intervals_95": {
      "auroc": {
        "status": "COMPUTED",
        "low": 0.9636438704786657,
        "high": 0.9993149358508836,
        "resamples": 1000,
        "unit": "row"
      },
      "auprc": {
        "status": "COMPUTED",
        "low": 0.9455922882413758,
        "high": 0.9986834357398873,
        "resamples": 1000,
        "unit": "row"
      }
    },
    "limitations": [
      "Population: 569 breast masses sampled by fine-needle aspiration at the University of Wisconsin (1990s). Results do not transfer to other populations without external evaluation.",
      "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
      "Small public cohort: confidence intervals are wide.",
      "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "698f9064cb3927973dd96ee9f3950e3103f64ff87b0e84898a09b567e792fd02",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/tabular_breast_fna_uci.json",
    "exists": true,
    "sha256": "2023bcaa58e3498ff93396656e83eecf140bd9f3c1b003e79a5f020bc43476dd"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: 569 breast masses sampled by fine-needle aspiration at the University of Wisconsin (1990s). Results do not transfer to other populations without external evaluation.",
    "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
    "Small public cohort: confidence intervals are wide.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "INTERNAL_HELD_OUT_ONLY",
    "run_scope": "RESEARCH",
    "evidence": {
      "auroc": 0.9856209150326797,
      "brier_skill": 0.7586052446054009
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
