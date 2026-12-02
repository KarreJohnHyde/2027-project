# Heartbeat class on single-lead ECG (MIT-BIH, inter-patient, research)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "ecg_mitbih_beat_classifier",
  "display_name": "Heartbeat class on single-lead ECG (MIT-BIH, inter-patient, research)",
  "state": "UNVALIDATED",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "heart",
  "task": "ecg_beat_classification",
  "label_ontology": [
    "N",
    "S",
    "V",
    "F"
  ],
  "framework": "PyTorch 1-D CNN + RR features",
  "adapter": "ml_training.mitbih",
  "modalities": [
    "ECG_HOLTER"
  ],
  "supported_inputs": [
    "WFDB format 212, lead MLII, 360 Hz, with reference beat positions"
  ],
  "input_contract": "ecg_beat_annotated",
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/training/ecg_mitbih_beat_classifier-20261114T091730Z/model.pt",
    "exists": true,
    "sha256": "767badf89063eb685346cb80c48f8fbb0b3e4d08b847516d8ff30f3ef743a195",
    "declared_sha256": "767badf89063eb685346cb80c48f8fbb0b3e4d08b847516d8ff30f3ef743a195",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": "docs/validation/models/ecg_mitbih_beat_classifier.json",
    "exists": true,
    "sha256": "25688cf76624fd15401e79c740139ebd16f0d1b343e9b59e56292bbff772d50e"
  },
  "historical_evaluation": {
    "task_id": "mitbih-aami-beats",
    "dataset_id": "mitbih-arrhythmia-1.0.0",
    "dataset_version": "47b26926927c11bd9174154d367c811afc1b186f650f8a205931ca8c520f0a87",
    "split_method": "inter-patient DS1/DS2 (de Chazal 2004); 4 DS1 records for validation (seeded); paced records excluded",
    "split_counts": {
      "train": {
        "N": 37534,
        "S": 924,
        "V": 3120,
        "F": 407
      },
      "val": {
        "N": 8290,
        "S": 19,
        "V": 668,
        "F": 7
      },
      "test": {
        "N": 44218,
        "S": 1836,
        "V": 3219,
        "F": 388
      }
    },
    "test_n": 49661,
    "metrics": {
      "per_class": {
        "N": {
          "support": 44218,
          "sensitivity": 0.991338368990004,
          "positive_predictive_value": 0.9518380995809176,
          "f1": 0.97118675986751
        },
        "S": {
          "support": 1836,
          "sensitivity": 0.01252723311546841,
          "positive_predictive_value": 0.26436781609195403,
          "f1": 0.02392095683827353
        },
        "V": {
          "support": 3219,
          "sensitivity": 0.7297297297297297,
          "positive_predictive_value": 0.6671400170406134,
          "f1": 0.6970326409495549
        },
        "F": {
          "support": 388,
          "sensitivity": 0.0,
          "positive_predictive_value": null,
          "f1": 0.0
        }
      },
      "macro_f1": 0.4230350894138346,
      "accuracy": 0.9304484404260889,
      "confusion_matrix": [
        [
          43835,
          60,
          323,
          0
        ],
        [
          966,
          23,
          847,
          0
        ],
        [
          866,
          4,
          2349,
          0
        ],
        [
          386,
          0,
          2,
          0
        ]
      ]
    },
    "confidence_intervals_95": {
      "macro_f1": {
        "status": "COMPUTED",
        "low": 0.3502706968286764,
        "high": 0.4755353956174623,
        "resamples": 1000,
        "unit": "patient record"
      },
      "S_sensitivity": {
        "status": "COMPUTED",
        "low": 0.0006524420200802122,
        "high": 0.06786251003039635,
        "resamples": 1000,
        "unit": "patient record"
      },
      "V_sensitivity": {
        "status": "COMPUTED",
        "low": 0.5729353356971818,
        "high": 0.8880064703967527,
        "resamples": 1000,
        "unit": "patient record"
      }
    },
    "limitations": [
      "Beat positions are the reference annotations; a deployed system needs its own beat detector, whose errors are not part of this evaluation.",
      "MIT-BIH holds 48 half-hour two-lead Holter records from 47 people (Boston, 1975-1979); the test part is 22 people.",
      "Single lead (MLII), 360 Hz only; other leads, sampling rates and devices are outside this model's evidence.",
      "Inter-patient supraventricular (S) beat detection is known to be hard; see the per-class sensitivity and its interval.",
      "Research-only output; not validated for clinical use."
    ]
  },
  "dataset_version_declared": "47b26926927c11bd9174154d367c811afc1b186f650f8a205931ca8c520f0a87",
  "dataset_licence_declared": "Open Data Commons Attribution License v1.0",
  "split_manifest": {
    "path": "docs/validation/models/ecg_mitbih_beat_classifier.json",
    "exists": true,
    "sha256": "25688cf76624fd15401e79c740139ebd16f0d1b343e9b59e56292bbff772d50e"
  },
  "quality_assessment": null,
  "limitations": [
    "Beat positions are the reference annotations; a deployed system needs its own beat detector, whose errors are not part of this evaluation.",
    "MIT-BIH holds 48 half-hour two-lead Holter records from 47 people (Boston, 1975-1979); the test part is 22 people.",
    "Single lead (MLII), 360 Hz only; other leads, sampling rates and devices are outside this model's evidence.",
    "Inter-patient supraventricular (S) beat detection is known to be hard; see the per-class sensitivity and its interval.",
    "Research-only output; not validated for clinical use.",
    "Historical DS1/DS2 evaluation placed records 201 and 202 in opposite partitions although PhysioNet identifies them as the same person. These historical metrics are not strictly patient-independent. Replacement preparation excludes record 201 from development; original weights and results are preserved."
  ],
  "validation_readiness": {
    "validation_ready": false,
    "readiness": "CLASS_NOT_DETECTED_ON_UNSEEN_PATIENTS",
    "run_scope": "EXPLORATORY_ONLY",
    "evidence": {
      "macro_f1": 0.4230350894138346,
      "s_sensitivity": 0.01252723311546841,
      "v_sensitivity": 0.7297297297297297,
      "patient_split_concern": "RECORDS_201_AND_202_SHARE_PERSON_ACROSS_HISTORICAL_DS1_DS2"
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
