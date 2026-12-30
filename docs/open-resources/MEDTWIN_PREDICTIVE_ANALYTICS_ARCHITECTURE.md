# MedTwin predictive research architecture

Case-scoped evidence feeds observed history and descriptive trends after endpoint, source, date, unit and identity checks. Exact scan-space geometry and generic reference anatomy are shown under their existing evidence contracts. Forward outputs require their own registered cohort and a validated model.

| Output | Required observations | Evaluation before activation |
| --- | --- | --- |
| Clinical risk | Dated index examinations, independently adjudicated outcomes, censoring and relevant covariates | Endpoint-specific calibration, error and discrimination with time, patient and site separation |
| Quantitative trajectory | Repeated comparable, unit-bound measurements and documented intervening care | Persistence and simple trajectory comparators at each preregistered horizon, with absolute errors, calibration and coverage |
| Future image | Same-patient pre-index and observed follow-up images, acquisition protocol and stable registration references | Evaluate anatomy and disease-specific endpoint preservation against observed images and report failures and refusals |
| Future 3D anatomy | Observed follow-up volumes, reviewed masks or landmarks, source affines and reference uncertainty | Volume error, surface distance, landmark error, plausible geometry and consistent laterality |
| Multimodal prediction | Authorized same-patient, time-aligned modalities and an independent outcome | Compare paired patients against unimodal baselines and report missing modality performance, calibrated uncertainty and abstention |

Choose eligible 30, 90, 180 and 365 day horizons before training. Each horizon needs enough comparable follow-up data. Separate immutable selection, calibration and outcome partitions. Record the exact dataset and model hashes, uncertainty and task-specific acceptance criteria. The strict target remains greater than 0.98 where a higher-is-better primary metric is registered.

RIDER Lung CT provides same-day repeat scans under CC BY 4.0. Its repeat acquisitions can support measurement repeatability research. Month-scale progression needs independently observed follow-up. [TCIA dataset](https://www.cancerimagingarchive.net/collection/rider-lung-ct/)

[Candidate cohort registry](../../dataset_registry/longitudinal_candidates.json) · [Forecasting protocol](../validation/LONGITUDINAL_FORECASTING_PROTOCOL.md) · [Registration protocol](../validation/ANATOMICAL_REGISTRATION_PROTOCOL.md) · [Multimodal protocol](../validation/MULTIMODAL_PAIRING_PROTOCOL.md)
