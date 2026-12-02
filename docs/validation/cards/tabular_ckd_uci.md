# Chronic kidney disease from routine tests (UCI CKD, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "tabular_ckd_uci",
  "display_name": "Chronic kidney disease from routine tests (UCI CKD, research)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "kidneys",
  "task": "tabular_classification",
  "label_ontology": [
    "chronic kidney disease (the source's 'ckd' class)"
  ],
  "framework": "scikit-learn (logistic)",
  "adapter": "ml_training.tabular",
  "modalities": [
    "CLINICAL_TABULAR"
  ],
  "supported_inputs": [
    "tabular features: age, bp, sg, al, su, rbc, pc, pcc, ba, bgr, bu, sc, sod, pot, hemo, pcv, wbcc, rbcc, htn, dm, cad, appet, pe, ane"
  ],
  "input_contract": "tabular_classification",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/tabular_ckd_uci-20261114T071348Z/model.joblib",
    "exists": true,
    "sha256": "d9b81584c5cddb88a6ba006a9a8fbd33eeb26a11d756dabbf92e4c4d249be760",
    "declared_sha256": "d9b81584c5cddb88a6ba006a9a8fbd33eeb26a11d756dabbf92e4c4d249be760",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/tabular_ckd_uci.json",
    "exists": true,
    "sha256": "d22fe3fbb25a1852431cdebd56aef03bdff3223022fb250c7fcefa646a110dc7"
  },
  "historical_evaluation": {
    "task_id": "chronic-kidney-disease",
    "dataset_id": "uci-chronic-kidney-disease",
    "dataset_version": "95470017b260f54a913e752f200220ddd5796ddaa74c16fa8e96a0a82b0f39a9",
    "split_method": "StratifiedKFold-equivalent 70/15/15 by outcome (one row per person, no duplicate records)",
    "split_counts": {
      "train": 285,
      "val": 58,
      "test": 57
    },
    "test_n": 57,
    "metrics": {
      "auroc": 0.9973544973544973,
      "auprc": 0.9984776443109776,
      "sensitivity": 1.0,
      "specificity": 0.9523809523809523,
      "brier": 0.032975460227630975,
      "brier_prevalence_baseline": 0.2327362265312404,
      "ece_10_bins": 0.034032849709886175,
      "threshold": 0.9920429741803832,
      "test_positive_share": 0.631578947368421,
      "brier_skill": 0.8583140204724224
    },
    "confidence_intervals_95": {
      "auroc": {
        "status": "COMPUTED",
        "low": 0.9872114564889501,
        "high": 1.0,
        "resamples": 1000,
        "unit": "row"
      },
      "auprc": {
        "status": "COMPUTED",
        "low": 0.992530766017608,
        "high": 1.0,
        "resamples": 1000,
        "unit": "row"
      }
    },
    "limitations": [
      "Population: 400 hospital patients in India (2015), small and with a high disease share. Results do not transfer to other populations without external evaluation.",
      "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
      "Small public cohort: confidence intervals are wide.",
      "Re-evaluated after test exposure (2026-11-14 duplicate audit): this split's test part overlaps the first run's inspected test part, so it is not an independent final test.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "95470017b260f54a913e752f200220ddd5796ddaa74c16fa8e96a0a82b0f39a9",
  "dataset_licence_declared": "CC BY 4.0",
  "split_manifest": {
    "path": "docs/validation/models/tabular_ckd_uci.json",
    "exists": true,
    "sha256": "d22fe3fbb25a1852431cdebd56aef03bdff3223022fb250c7fcefa646a110dc7"
  },
  "quality_assessment": null,
  "limitations": [
    "Population: 400 hospital patients in India (2015), small and with a high disease share. Results do not transfer to other populations without external evaluation.",
    "Probabilities are Platt-calibrated on the validation part of this cohort only; they are not calibrated for any clinical population.",
    "Small public cohort: confidence intervals are wide.",
    "Research-only output; not validated for clinical use."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "INTERNAL_HELD_OUT_ONLY",
    "run_scope": "RESEARCH",
    "evidence": {
      "auroc": 0.9973544973544973,
      "brier_skill": 0.8583140204724224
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
