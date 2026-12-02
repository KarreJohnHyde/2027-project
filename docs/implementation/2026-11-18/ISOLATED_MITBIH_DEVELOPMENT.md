# MIT-BIH source integrity and isolated development

18 November 2026. The MIT-BIH training entry point now writes isolated research candidates, preserves historical artifacts and protects the shared 201/202 person. Full native source review and two metadata-only preparations completed. The live rights gates correctly refuse actual medical fitting. No new medical score or model promotion is claimed.

The [current 47-model JSON matrix](../../../artifacts/development-2026-11-18/qualification-matrix-mitbih-current.json) and [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-mitbih-current.csv) preserve all previous scores and append the exact source, patient, annotation, rights and remaining implementation conditions for this model.

## Measured historical limitations

The original model's recorded internal accuracy is **93.04%**, macro F1 **42.30%**, supraventricular recall **1.25%**, and fusion-beat recall **0%**. These measurements are unchanged. High majority-class accuracy does not establish acceptable minority-class detection or the requested joint 98% target. New-input execution remains evaluation-only; clinical activation remains blocked.

An earlier review already documented the shared 201/202 person in the registry. [PhysioNet](https://physionet.org/content/mitdb/1.0.0/) confirms the linkage and recommends keeping those records together for subject-independent evaluation. The historical code placed 201 in development and 202 in test. The old model therefore does not provide a strictly patient-independent test estimate. The new pipeline excludes record 201 from development and uses fresh random initialization; fine-tuning exposed weights cannot undo earlier exposure.

## Actual source review

The observed source archive is `C:\MedTwin_Datasets\MIT_BIH\mit-bih-arrhythmia-database-1.0.0.zip`, **77,030,320 bytes**, SHA-256 `47b26926927c11bd9174154d367c811afc1b186f650f8a205931ca8c520f0a87`. Its original receipt, acquisition declaration and licence evidence are preserved.

All **48 recordings**, **144 signal/header/reference-annotation files** and **93,857,066 uncompressed bytes** passed the archive receipt, embedded publisher checksums and native decoding checks. Each recording has two format-212 leads at 360 Hz and 650,000 time points. Both leads' initial samples and checksums were verified. Lead MLII is selected by its name, including record 114 where it is the second lead.

The strict annotation reader reviewed **112,647 annotations**. All 48 annotation sequences exactly matched the legacy reader on the real source. Strict checks also cover odd or truncated input, attached modifiers/AUX fields, signed SKIP intervals, terminators and in-record beat ordering, following the [official annotation format](https://physionet.org/physiotools/wag/annot-5.htm). Native payload lengths, rates, units and gains are enforced; unsupported explicit gain-baseline syntax is refused rather than interpreted using a different baseline.

The unchanged four-class endpoint uses **44 recordings / 100,630 reference-position beats** after its existing paced-record and label exclusions. Exact reference positions and classes match the legacy extraction for every included recording. All 100,630 physical beat windows were hashed: **zero exact duplicate sets and zero constant windows**. These checks do not establish independent clinical correctness or robustness to noise.

The new source-derived view removes all **1,961 development beats from record 201**, preserving the same four original validation records and all **49,661 original test beats**, including their full-row digest. It has 17 training, four validation and 22 test source patient keys. Patient keys derive from source record identities with the documented 201/202 merge; they are not newly verified hospital identities.

| Role | N | S | V | F | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| Training | 35,901 | 796 | 2,922 | 405 | 40,024 |
| Validation | 8,290 | 19 | 668 | 7 | 8,984 |
| Protected original test | Preserved | Preserved | Preserved | Preserved | 49,661 |

Validation S and F each occur in only **three source patient keys**; 19 and seven beats give weak minority-class evidence. Test labels did not choose a new split, model setting or threshold. Test signals were decoded by the separate source integrity/parity review, with no test model predictions or use in new fitting.

The [current full audit](../../../artifacts/development-2026-11-18/mitbih-source-audit-v2/source-audit.json) binds member hashes, annotation counts and beat-window evidence. [Native execution](../../../artifacts/development-2026-11-18/mitbih-native-review-v1/execution.json) records all parity checks, patient exclusions, class support, preparations and the actual fitting refusal.

## Implemented development behavior

`python -m ml_training.mitbih` delegates to `ml_training.mitbih_development`. New runs require `--development-only --output` and a new private artifact directory. There is no automatic registry registration or replacement of fixed reports/cards. The nine legacy public reader/model/metric helper definitions remain AST-identical.

Preparation checks archive/receipt identity, an exact source-bound audit and beat manifest, patient separation, exact window-copy separation, unique beat identities, and all four development classes. Default validation records remain **108, 114, 119 and 215**. Both actual preparations completed without signal decoding for fitting, checkpoint loading or medical model construction; guards would have raised if any occurred. They retain explicit rights blockers.

The ready-to-run CPU pipeline uses fresh BeatNet weights, visits every training beat including the partial final batch, checks finite losses/gradients and selects epochs using validation macro F1. It checks source/archive/receipt/registry/audit/manifest bytes before finalizing a candidate. All eight artifact roles remain local and unpromoted. Epoch states use exclusive private files; controlled interruption followed by a new output directory reproduces uninterrupted weights and history on generated CPU controls. Resume identity binds the source view, code, planned epoch count and relevant optimization/feature settings.

Implemented research comparisons include:

- **Class weighting:** uniform, inverse-frequency or square-root-frequency weights, calculated from training labels only. Accuracy, minority-class recall and precision are all reported so a majority-class gain cannot hide a loss of rare-beat detection.
- **RR context:** the original reference-next-RR mode versus a past-RR mode replacing the next interval with the prior local interval mean. Beat/window membership stays the same. Both still require supplied reference peaks, and the waveform window includes 166 samples after the peak. Neither mode is an end-to-end beat detector or a streaming-causal system.
- **Probability calibration:** fixed identity temperature or a predeclared scalar temperature grid selected by validation log loss. Reports identify validation reuse; global temperature does not change argmax labels.

Reports include accuracy, macro F1/precision/AUROC, per-class sensitivity, specificity, precision, F1, AUROC, AUPRC, Brier/ECE, confusion counts, class support and source patient counts. Undefined precision remains null. Confidence intervals are withheld on validation reused for epoch/calibration selection; independent patient-aware final intervals remain required. No Dice score is applicable to this beat-classification endpoint.

## Rights and qualification blockers

The publisher lists **Open Data Commons Attribution License v1.0** and describes expert review of the source annotations. Those are source facts, not a completed local training approval or independent external evaluation. The original owner acquisition declaration remains preserved. No new reviewer, permission or approval was invented. [Publisher source](https://physionet.org/content/mitdb/1.0.0/)

The current canonical dataset registry has **no `mitbih-arrhythmia-1.0.0` binding**. The resource-rights registry also lacks the hash-bound training components:

- `mitbih-arrhythmia-1.0.0:dataset`
- `mitbih-arrhythmia-1.0.0:annotations`

The live canonical gate returns `NOT_REGISTERED`; the operation gate returns `LICENSE_NOT_VERIFIED` and `RIGHTS_COMPONENTS_MISSING`. Actual fitting was refused **before signal decoding for fitting or medical model construction**, and no fitting output directory was created. New initialization does not reuse the old weights, so it does not silently treat the old `REVIEW_REQUIRED` weights record as permission to train on the data. Both canonical registries and the rights inventory remain unchanged.

The original registered split-manifest field still points at an evaluation-report JSON. A verified metadata correction to an actual historical beat manifest remains outstanding; the new patient-exclusion view must not be bound to the old exposed checkpoint. Independent external cohorts, usage records, references, device/noise/beat-detector studies and endpoint-specific promotion criteria also remain outstanding. Existing source annotations do not constitute an independently acquired final cohort.

## Verification and next phases

All **104 targeted tests passed**. They cover generated native packed signals and annotation controls, genuine neural gradient updates on generated data, all-row visits, test-person exclusion, native contract refusals, rights-first refusal, source changes during fitting, private output finalization, RR-feature wiring, calibration/metrics, matched resume, the older replacement helpers and ECG/backend regressions. Ten training CLI entry points passed fresh-process CPU isolation probes; explicit CUDA/library caller policy remains covered. These are software controls, not medical performance evidence. [JUnit](../../../artifacts/development-2026-11-18/mitbih-isolation-regression.xml)

[Source revisions](../../../artifacts/development-2026-11-18/mitbih-source-revisions.json) retain the first audit/preparation implementations and pre-change files. Earlier evidence is not rebound to current code. The [phase inventory](../../../artifacts/development-2026-11-18/mitbih-isolation-inventory.json) seals current artifacts and resolves earlier evidence against exact preserved source snapshots.

The [current bounded write-site census](../../../artifacts/development-2026-11-18/training-output-write-sites-after-mitbih.json) identifies **six remaining legacy modules and five direct registry callers**: echo EF, kit cross-check reports, two RSNA classifiers, survival, and volumetric reports. This is a static source census, not proof that every possible write path is safe.

Next research work should qualify the exact dataset/annotation binding, predeclare patient-aware development folds with adequate S/F support, and then compare the implemented weighting and RR-context arms from fresh weights. Separate noise/lead-quality and supplied-peak-versus-detected-peak experiments are needed to measure the gap to real input use. Independent external labels must stay reserved for final evaluation; accepted-case scores from a future abstention study must include coverage and rejected-case outcomes.

No medical model was fitted, no test prediction was generated, no original measurement was replaced and no model was promoted. The project's 98% goal remains active and unproven.
