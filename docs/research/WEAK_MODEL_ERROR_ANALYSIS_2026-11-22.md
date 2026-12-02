# Weakest held-out results: recorded facts and competing hypotheses (22 November 2026)

**Scope.** V4.5 asks for hypotheses before any retraining. This note uses only:
- numbers already recorded in `docs/validation/models/*.json`;
- train and validation **metadata** from dataset manifests.

No held-out image, mask, prediction or test payload was opened. A result that informed model development would make that test split exposed, so test-level error review waits for a protocol that declares it. Values are as recorded; see `docs/research/MODEL_EVALUATION_LEDGER.md`.

## 1. KiTS19 renal tumour: Dice 0.000 on 32/32 tumour-positive test patients

**Recorded:**
- `ct_kidney_tumour_segresnet.json`: kidney mean Dice 0.833 and renal-tumour Dice 0.000, both over 32 scored cases, all 32 reference-positive.
- The checkpoint was selected on the validation **macro** mean of the two structures: best epoch 20, score 0.412.

**Training and validation metadata** (`_derived/datasets/kits19-segmentation/manifest.json`):
- the label map is `0 background, 1 kidney, 2 renal_tumour`;
- all 146 training and 32 validation cases contain tumour voxels: training median 18,036 native voxels, minimum 562; validation median 39,506, minimum 1,181.

| Hypothesis | Evidence for | Evidence against | Discriminating check |
|---|---|---|---|
| H1: the tumour label never reaches the trainer (wrong label ID or dropped in preprocessing) | | Manifest label 2 is present in every training case. Checked again inside the trainer's 3 mm cache (`_derived/cache/kits19-3mm`, key `0ce196391598`), which holds exactly the 146 training cases; each file was mapped to its split through the manifest hashes, and only training files were opened. All 146 contain label 2: minimum 41, 10th percentile 150, median 1,125 voxels at 3 mm, where 1 voxel = 27 mm³. **Rejected.** | Done 2026-11-22 |
| H2: selection on the macro mean let a kidney-only model win | 0.412 ≈ (0.82 + 0.00) / 2 suggests validation tumour Dice was near 0 when selected | | Already addressed: protocol `kits19-tumour-replacement-cpu-v1` selects by `minimum_structure` |
| H3: too little tumour signal: 2,400 steps, tumour about 0.01 % of voxels, 3 mm resampling shrinking small tumours to tens of voxels | Imbalance from the manifest counts; the old budget | | The r2 protocol has 4× the steps, class weights `[0.5, 1, 3]` and 67 % foreground sampling. 3 mm spacing is **unchanged**, so small-tumour loss remains a risk. Report tumour Dice by size stratum. |

**Status:** replacement run `ct_kidney_tumour_segresnet_cpu_r2` is queued after pancreas, under predeclared criteria:
- tumour Dice ≥ 0.5, with the bootstrap lower bound ≥ 0.4;
- kidney Dice ≥ 0.8;
- at most 3 tumour-positive patients with zero predicted tumour;
- volume bias ≤ 50 ml.

Rights: CC BY-NC-SA 4.0, local non-commercial research, approved 2026-11-19.

## 2. Coronary SYNTAX segment `10`: Dice 0.000 on 14 test images

**Recorded (`angiography_syntax_segmenter.json`):**
- 25 segment classes; test per-image foreground Dice 0.307; validation 0.358 (best epoch 18).
- Segment `10` has Dice 0.000 over 14 images, and segment `16c` has Dice 0.000 over 25 images.
- 12 of the 24 scored segments are below 0.05: `9a`, `10`, `12`, `12a`, `12b`, `14`, `14a`, `14b`, `15`, `16a`, `16b` and `16c`. Segment `10a` has no test images.

`10` is the literal SYNTAX segment label, not a count.

| Hypothesis | Discriminating check (training and validation only) |
|---|---|
| H1: a thin, rare branch that is rarely or never predicted (class imbalance) | Training pixel and image support for segment 10; validation per-segment Dice |
| H2: confusion with neighbouring branches of the same artery (the predicted mask lands on another label) | Validation confusion between segment labels |
| H3: too few or inconsistent annotations of segment 10 in training | Count training images containing segment 10; review annotation consistency on training samples |

**Validation-level check, run 2026-11-22** (`scripts/syntax_segment_support_report.py`; `docs/research/SYNTAX_SEGMENT_SUPPORT_2026-11-22.md`).

The registered checkpoint ran through the serving loader on the 200 validation images. Only training and validation files were opened.

| Segment | Training support | Validation images with the segment | Images where the model predicts it | Validation Dice | Where its reference pixels went |
|---|---|---|---|---|---|
| `"10"` | 21 of 1,000 images, 21,131 pixels | 21 | 0 | 0.000 | background 78.4 %, segment `9` 11.3 % |
| `"16c"` | 31 images, 32,845 pixels | 16 | 0 | 0.000 | background 68.9 %, segment `4` 20.8 % |

**Findings:**
- **H1 is supported as the main mechanism.** Both segments are never predicted, on validation as on test.
- **H2 is a secondary effect.** 11–21 % of the reference pixels go to the neighbouring branch.
- **The failure is not specific to the test split.** It is present on validation as well.

**Status:** the next step is a class-imbalance experiment on train and validation only, under a new predeclared protocol, for example class-weighted or focal loss, or rare-segment oversampling. The current checkpoint and its records stay unchanged. A per-segment 0.98 target is not realistic with 21–31 training images, so a task-specific gate is needed.

## 3. Parkinson's voice: specificity 0.000 (25 test recordings)

**Recorded (`tabular_parkinsons_voice_uci.json`):**
- 31 people, 23 with Parkinson's disease, several recordings each; split 145 train / 25 validation / 25 test recordings.
- Positive share in test 0.76, so 6 negative recordings.
- Sensitivity 0.895, AUROC 0.877, threshold 0.635, Platt-calibrated on validation.
- The record states that this test part overlaps an earlier inspected test, so it is **not** an independent final test.

| Hypothesis | Evidence |
|---|---|
| H1: label inversion | **Unlikely**: AUROC 0.877 > 0.5 shows the ranking is in the right direction |
| H2: an unstable threshold. The validation part has very few healthy people, so the 0.635 threshold sits above too little negative evidence. | Re-derive the threshold under subject-grouped cross-validation on the training and validation parts |
| H3: speaker identity rather than disease. Recordings per person are correlated, and 6 test negatives probably come from 1–2 people. | Report the number of people per split. The record does not give it. |

**Status: blocked by data.** Specificity cannot be estimated from one or two healthy people, at 0.98 or at any level. It needs an external, licensed, subject-labelled voice cohort. No retraining on this cohort can show the target.

## 4. Fracture detection: mAP@[.50:.95] 0.047, recall 0.222

**Recorded (`bone_fracture_detector.json`):**
- Roboflow "Bone fracture detection v4": 3,631 train / 348 validation / 169 test images.
- Test AP50 0.155; AP for small objects 0.004; AR@100 0.123.
- Operating point chosen on validation (maximum F1 at IoU 0.5, threshold 0.55). Validation: precision 0.41, recall 0.27, AP50 0.217. Test: precision 0.40, recall 0.22, with 18 TP, 27 FP and 63 FN.
- No patient IDs, so patient-level independence cannot be verified.

| Hypothesis | Discriminating check |
|---|---|
| H1: most fractures are small objects at the training input resolution | AP by size on validation; retrain at a higher input size on train and validation |
| H2: box-convention or label noise in the source annotations | Audit a sample of training boxes; check for duplicate images across splits (an audit exists in the record) |
| H3: too little training: best epoch 10 | Validation AP curve; longer schedule on train and validation |

**Status:** a better-licensed dataset with patient-level splits is likely the main lever. GPU training waits for the polyp run to finish.

## Order of next experiments, by evidence gain per compute

1. **Kidney:** let the queued r2 run proceed. It is CPU only, already approved and already predeclared; H1 is now rejected. The 10 % of training tumours at or below 150 voxels (about 4 ml) are where 3 mm spacing is most likely to fail, so report tumour Dice by size stratum.
2. **SYNTAX:** validation-level per-segment support and confusion (minutes, no training).
3. **Fracture:** validation AP by size, then decide on data or resolution. Needs GPU, so it waits for polyp.
4. **Parkinson's:** acquire an external cohort. No compute is useful until then.
