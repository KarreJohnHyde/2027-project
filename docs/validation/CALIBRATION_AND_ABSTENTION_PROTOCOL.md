# Calibration and abstention protocol

Written 4 December 2026. It applies together with the [calibration metric contract](CALIBRATION_METRIC_CONTRACT.md).

**State**
- No model has an approved calibration artifact, so every served score is shown as uncalibrated.
- No calibrator was fitted for this protocol.
- Fitting starts only after the owner approves the cohorts in section 3.

Calibration makes a score match an observed frequency. It never counts as improved accuracy or towards the > 0.98 target. Platt or isotonic scaling can make the other of two classes the more likely one. The application then keeps the model's stored finding and shows the calibrated probability with the class it belongs to.

## 1. Audit of the 47 registry entries

Source: `artifacts/acceptance-2026-12-03/codex-calibration-bundle-inventory.csv` (kept locally).

| Registry calibration field | Entries | What is served today |
|---|---|---|
| Temperature scaling | 8 image classifiers | The fitted temperature is applied |
| Platt scaling | 2 ECG and 9 tabular models | The fitted parameters are applied |
| Breslow baseline hazard | 2 survival models | Survival estimates; the hazard is not a calibration check |
| Null, with a model | 16 | Scores or masks without calibration |
| Null, no model checkpoint | 10 adapters and rule systems | Nothing to calibrate |

The scaling parameters in the first two rows were fitted on internal validation splits that also selected the model. The application therefore labels those outputs "uncalibrated probability". They become calibrated probabilities only through an approved artifact.

## 2. Rule for each type of output

Every method below needs a yes/no outcome per case. The same tools then apply to each type: Brier score, negative log-likelihood, expected calibration error, reliability bins, the risk–coverage curve and an abstention threshold with an exact error bound. The functions are in `backend/app/services/calibration_service.py`.

| Output | Models | Outcome to calibrate against | Method | Missing before it can be served |
|---|---|---|---|---|
| Single-label class | 8 image classifiers, MIT-BIH beats | Top class is correct; with two classes, the positive class is present | Temperature; Platt or isotonic for two classes | Cohorts |
| Independent labels | 2 ECG models, chest X-ray, brain CT bleed | Each label is present, one label at a time | Platt or isotonic per label | Cohorts. Artifacts support single-label classifiers only |
| Tabular risk | 9 models | The recorded outcome | Platt or isotonic | Cohorts. The service does not read artifacts yet |
| Detected box | Stenosis, kidney stone, fracture | The box overlaps a reference at IoU ≥ 0.5 | Platt or isotonic on the box score | Cohorts. Report recall beside it, because a missed lesion has no score |
| Mask | 3 image and 6 volume segmenters | Dice reaches the structure's registered limit | Platt or isotonic on an image-level confidence | Cohorts. The models do not output an image-level confidence yet |
| Measured value | EchoNet ejection fraction | Error within a limit set in advance | Prediction interval from held-aside errors | Cohorts and the interval method |
| Survival | 2 Cox models | Event by a fixed time | Observed against predicted risk at that time | Cohorts with follow-up |

## 3. Cohorts

1. Each model needs three separate cohorts: one to fit the calibrator, one to choose the abstention threshold and one to evaluate both, once.
2. Patients, and groups of near-duplicate images, never cross cohorts.
3. These data are excluded:
   - sealed or already evaluated test splits;
   - validation splits that chose a checkpoint, epoch or threshold;
   - training data.
4. Each cohort needs a rights review and a recorded manifest hash before use.
5. The target error rate is fixed before the threshold cohort is opened. The default procedure tests 100 thresholds together at 95 % confidence. Even with no errors, it then needs this many accepted cases:

| Highest accepted error rate | Accepted cases needed |
|---|---|
| 10 % | 73 |
| 5 % | 149 |
| 2 % | 377 |

If no threshold qualifies, the model abstains on every input. That is a safe result and it is reported as zero coverage.

## 4. Unsupported inputs

Calibration holds only for inputs like those in the calibration cohort, so these checks run first and their limits are never raised to accept more inputs:
- **2-D images, echo video and head CT:** a check that the model's internal features resemble its reference data, plus content checks.
- **Tabular values:** the registered ranges and categories.
- **ECG signals and other volumes:** content checks only. They have no out-of-distribution detector, which is an open gap.

## 5. Path into the application

1. A fitted artifact moves through DEVELOPMENT, FROZEN, EVALUATED and APPROVED (`calibration_artifacts.py`). Only the owner can approve it, and the approval names the artifact's hash.
2. The application uses an artifact only if the checkpoint hash, class labels and artifact hash all match.
3. Each stored result then shows the calibrated confidence beside the original score, and whether the model answered or abstained. The result page and the evidence alignment view read that record.
4. The audit event for each run records the kind of score, the calibration status, the artifact hash and the abstention decision.

## 6. Acceptance criteria for one model

All of these must hold on the evaluation cohort:
- the negative log-likelihood and Brier score are no worse than without calibration;
- the expected calibration error is lower, with every field the metric contract requires;
- the error rate among answered cases stays within the target, with its confidence interval;
- coverage is reported overall and for each subgroup;
- an independent reviewer has checked the record before owner approval.
