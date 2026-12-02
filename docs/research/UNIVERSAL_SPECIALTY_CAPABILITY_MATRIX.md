# Specialty capability and evidence matrix

| Area | Canonical implementation | Remaining scientific scope |
| --- | --- | --- |
| Raster classification/detection/segmentation | `backend/app/services/model_inference.py` and model registry | Task/rights/checkpoint/envelope-specific; no universal diagnosis. |
| Native 3-D segmentation | `backend/app/services/volume_inference.py`, CT preprocessing and native mesh service | Source-frame geometry only; independent evaluation and registration are separate. |
| Documents and laboratories | Document parser, OCR, NLP rules and private reviewer workflow | Extracted assertions require review; screenshots and images are not primary text reports. |
| Digital ECG/EEG | Existing ECG/EDF readers and recorded telemetry | Actual units/timebase; no waveform reconstruction from photographs or validated deformation. |
| Paired multimodal evidence | Paired evaluator and existing case fusion gates | Genuine paired held-out cohort required for predictive claims. |
| History/forecasting | Measurement identity, temporal comparison and baseline evaluator | Compatible evidence/chronological outcomes required; live clinical prognosis remains gated. |

Detailed declared target coverage is [the existing coverage export](../data/CAPABILITY_COVERAGE.csv). A declaration is not activation or clinical approval. Current measured optimization behavior is in [the execution report](../implementation/2026-11-16/ADVANCED_UPGRADE.md).
