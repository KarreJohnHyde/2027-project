# Model comparison and forecasting eligibility

Compare only common eligible held-out subjects with the same target, source identity and time window. Preserve individual modality predictions, missingness and conflicts. Unrelated public datasets are not paired patients. `backend/app/services/paired_evaluation.py` implements supplied-prediction comparisons without training or calibrating a fusion model.

`backend/app/services/temporal_evaluation.py` compares frozen persistence/linear baselines against actual later observations. It enforces subject separation, chronology, source hashes, exact units, quality, history and observed-outcome requirements. Patient-weighted metrics and sample-size-gated cluster intervals are research outputs only.

Live forecasts remain gated in `backend/app/services/forecasting_service.py`. A recorded signal WebSocket is a bounded replay of source data, not future prediction, live hardware, disease progression or validated organ deformation.

See [the chronological protocol](../implementation/playbook/README.md) and [the validation plan](TRAINING_AND_EXTERNAL_VALIDATION_PLAN.md).
