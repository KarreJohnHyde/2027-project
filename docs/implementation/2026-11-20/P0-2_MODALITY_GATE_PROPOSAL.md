# P0-2 proposal: wrong-modality safety gate, 20 November 2026

**Status:** proposed, not implemented. It needs the owner's go-ahead, then a protocol frozen before training. The gate is a refusal component. Activating it is the owner's decision, like any registry change.

**Revision 1 (21 November 2026).** Codex's independent review (`CODEX_REVIEW_P0-1.md`, section 7) found three defects, D8a–D8c. The section "Revision 1" at the end answers each one, and where it conflicts with the original text, Revision 1 governs. The proposal goes back to Codex before anything is implemented.

## The defect

- **How routing works now.** For PNG and JPEG uploads, routing (`backend/app/services/model_router.py`) trusts the user's declared modality. Each model then applies its own feature-distance applicability reference (`image_ood.py`, `model_inference.check_distribution`).
- **How the references were tested.** `scripts/build_image_ood_references.py` sampled 300 test-split images from one source model per modality family.
- **Results.** Six references refuse too few images from other modalities:
  - MURA refuses 4.7 % of angiograms;
  - GastroVision 14.7 % of angiograms;
  - the two skin models 23.7 % of angiograms and 54–61 % of endoscopy images;
  - the SYNTAX segmenter 67.7 % of endoscopy images;
  - the fracture detector 73.3 % of angiograms.
- **Untested.** The echo model has no cross-modality evaluation. The chest radiograph family has no source yet, because the TB model is still queued.

## Design

1. **Recogniser.** An image-modality classifier: ResNet-18 from cached ImageNet weights, 224 px. It has one class per registered 2-D family: GI endoscopy, coronary angiography, CT slice, head CT, blood-cell microscopy, malaria thin smear, musculoskeletal radiograph, chest radiograph once the TB data is registered, clinical skin photograph, and obstetric ultrasound.
2. **Data.** A derived manifest (`scripts/build_modality_manifest.py`) built from the registered split manifests, keeping each source's train, validation and test split. Only training-eligible tasks are included, and each row carries its source licence.
   - Train on train splits, select thresholds on validation splits, score test splits once.
   - Patient and procedure grouping is inherited from each source's split.
3. **Independent wrong-modality sets.** Three kinds of test data:
   - **(a) Same family, other source.** Test images from registered datasets of each family that the recogniser never trained on. For example, train on Kvasir v2 and test on GastroVision and Kvasir-SEG; train on MURA and test on the fracture dataset; train on fetal planes and test on HC18.
   - **(b) Unseen family.** Leave-one-family-out runs: does an unseen modality come back as "not recognised" rather than as a confident wrong family?
   - **(c) Difficult cases.** Synthetic transforms of test images, reported separately: screenshot framing with interface chrome and text overlays; photographed film (perspective warp, glare gradient, moiré, JPEG compression); low-quality ultrasound (speckle, blur, low contrast). These are labelled synthetic stress tests, not real captures.
4. **Serving behaviour.** The new `backend/app/services/modality_check.py` is called in `model_inference` before `check_distribution`, beside the existing DICOM contradiction checks.
   - It refuses only when the recogniser names a different family from the declared one with probability at least τ. The threshold τ is fitted on validation splits so that each family's in-family validation false-contradiction rate is at most 1 %.
   - Refusal reason: `MODALITY_CONTRADICTION: the image is recognised as <family> (p = …), not the declared <family>; no prediction was made.`
   - When the recogniser is unsure, or the declared family is outside its classes (echo, MRI), it records `NOT_COVERED` or `UNCERTAIN`, and the model's own applicability check still applies.
   - It never routes to another model and never overrides a refusal.
5. **Input quality.** Today only the two skin models check input quality, through a registry `input_quality` block that `model_inference` enforces: `IMAGE_QUALITY_INSUFFICIENT_DIMENSIONS`, `…_CONTRAST` and `…_ACHROMATIC_INPUT`.
   - Extend the same mechanism to every 2-D image model: a minimum size and a near-uniform-contrast floor, plus the colour or greyscale expectation each model was trained on.
   - Fit each floor on that model's training split, as a low percentile, and check it on validation.
   - The low-quality stress set measures how the floors and the recogniser behave together. A refused low-quality input gets its own `IMAGE_QUALITY_*` reason, not a modality reason.
6. **Explicit modality contract.** The existing DICOM checks (the Modality tag and body part against the declaration) stay first. For rasters, the declared input type and the recogniser's family form the contract. Every refusal names which check failed.
7. **Evaluation**, in `scripts/evaluate_modality_gate.py` and `docs/validation/modality-gate-v1.json`:
   - a per-family confusion matrix with sample sizes;
   - per model and per wrong family, the refusal rate with a Wilson 95 % interval;
   - in-distribution false refusals against the frozen baseline: the current `docs/validation/models/*.ood.json`, recorded by hash before training;
   - unknown-family behaviour and the difficult-case sets.

   The combined gate refuses when the recogniser contradicts or the reference refuses. Its wrong-modality refusal is therefore at least the recogniser's own rate, and its added false refusal is at most the recogniser's false-contradiction rate. Both bounds are computed from the recogniser alone, without re-extracting every model's features.

## Acceptance (to be frozen in `docs/validation/protocols/modality-gate-v1.json` before training)

- **Wrong modalities:** for every 2-D image model and every evaluated wrong family, combined refusal of at least 95 %. Also reported: the lower Wilson bound, n, and the sets that miss.
- **Correct inputs:** in-distribution false refusals rise by no more than 2 percentage points per model against the frozen baseline.
- **Thresholds:** from validation splits only; the test sets are scored once.
- **Every refusal** returns an explicit reason. No prediction is shown for a refused input.
- **Scope:** 95 % is a minimum research milestone, not evidence of clinical safety. A 5 % false acceptance can still be unsafe in some workflows, so per-model misses and difficult cases are reported, not averaged away.

## Files

- **New:**
  - `ml_training/modality_recogniser.py`;
  - `scripts/build_modality_manifest.py`;
  - `scripts/evaluate_modality_gate.py`;
  - `backend/app/services/modality_check.py`;
  - the protocol and results JSON;
  - `backend/tests/test_modality_check.py`;
  - `scripts/tests/test_build_modality_manifest.py`;
  - `scripts/tests/test_evaluate_modality_gate.py`.
- **Changed:** `backend/app/services/model_inference.py` (the call site) and the model registry, once the owner decides.

## Tests

- **Unit tests:**
  - a contradiction is refused with its reason;
  - a matching family passes;
  - an uncertain or uncovered family falls through to the model's own check;
  - the gate cannot turn a reference refusal into a pass.
- **Serving parity:** `scripts/check_segmenter_serving_parity.py`-style parity for the recogniser.
- **Browser:** the Playwright flow shows the refusal reason.

## Compute

GPU under `ml_training/gpu_guard.py` after polyp v2 (from about 08:00 on 21 November): about 1–2 hours of training. Evaluation runs on the CPU.

## Revision 1, answering Codex's review (21 November 2026)

**Timing (updated).** Polyp v2 had to restart after the Windows Update restart of 20 November and now ends around 19:00 on 21 November. Recogniser training starts only after Codex re-reviews this revision and the owner gives the go-ahead.

### D8a. Independence is audited, not assumed

1. **Frozen source manifest.** Before any training, `scripts/build_modality_manifest.py` writes one row per image:
   - source dataset and version;
   - modality family;
   - role: recogniser train, recogniser validation, recogniser test, external same-family test, or stress derivative;
   - the grouping key it inherits (patient, procedure or near-duplicate group, whichever the source provides);
   - prior exposure.

   The manifest is hashed into the protocol.
2. **Cross-source duplicate audit.** Exact (SHA-256 of decoded pixels) and near-duplicate (perceptual hash, Hamming distance at most 6 on a 64-bit pHash) checks run across *all* sources and roles, not only within a source. Any group that spans roles is moved wholly to one role, the earliest in the order train, validation, test, and counted. Synthetic stress variants inherit the group of their original image.
3. **Stated limits.** Kvasir v2, GastroVision and Kvasir-SEG have no patient identifiers, so patient or procedure separation across them cannot be established. The protocol says so, and results on these sources are image-level.
4. **Prior exposure.** Images already sampled by the 300-image cross-domain sets of `scripts/build_image_ood_references.py` are marked previously examined. Each family's primary wrong-modality test uses test-split images outside those samples wherever a split has enough of them, and the previously examined images are reported as a separate set.
5. **Two kinds of trial, never mixed:**
   - *Wrong-declaration trials*: the actual family differs from the declared family. The input should be refused, and these are scored against the 95 % criterion.
   - *Correct-family robustness trials*: an external source of the declared family, correctly declared. The input should be allowed, and these are scored as false refusals.
6. **Evaluation matrix.** It runs model × declared family × actual family, with n in every cell. A cell with fewer than 100 images is reported as `INSUFFICIENT_SAMPLE` and never as a pass.

### D8b. Measured rates, with bounds used only where they settle the question

- **Three refusal sources.** For a fixed input set, write C for a recogniser contradiction, Q for a new quality-floor refusal and B for the existing reference refusal.
  - The combined gate refuses on C, Q or B.
  - Its added false refusal is bounded by P(C) + P(Q), not by P(C) alone. The earlier text omitted Q.
  - Its wrong-modality refusal is bounded below by P(C).

  Anything stated from these inequalities is labelled a **bound**, never a measured rate.
- **Per-image decisions.**
  - The existing reference decision B is computed once per image, on the same input units and preprocessing as the hashed baseline, and cached with the decisions for C and Q.
  - Combined refusal is then measured per image. The bounds are a shortcut only for cells they settle; a recogniser rate below 95 % is inconclusive, not a failure.
  - Where compatible per-image results are already frozen, features are not re-extracted.
- **Acceptance, per model and per cell:**
  - wrong-declaration cells: measured combined refusal at least 95 %, with the Wilson 95 % interval reported;
  - correctly declared test cohort: measured combined false refusal minus the frozen baseline at most 2 percentage points for each model and each source, not as a family average.
- **Threshold rule.** τ is the smallest value at which every family's in-family validation false-contradiction rate is at most 1 %. A probability exactly equal to τ counts as a contradiction. Quality floors are fixed on training splits (section 5) and only checked on validation.
- **Decision rule, fixed before any test result is seen:**
  - every evaluable cell meets its criterion: **PASS**;
  - any evaluable cell misses: **FAIL**;
  - otherwise **INCONCLUSIVE**, listing the insufficient cells.

### D8c. Refusal semantics and the family map

- **A contradiction-and-quality gate, explicitly.** Its outcomes are:
  - `REFUSE_MODALITY_CONTRADICTION`;
  - `REFUSE_IMAGE_QUALITY_*`;
  - `PASS_TO_MODEL_CHECK`, which covers `UNCERTAIN` and `NOT_COVERED`.

  Only the first two suppress output, and the model's own reference may still refuse. `UNCERTAIN` is logged and is never counted as a refusal.
- **Unknown-family scoring.** In leave-one-family-out trials, success means the *combined* gate refuses. An input that falls through as `UNCERTAIN` and is then accepted by the model's reference counts as a **false acceptance**, and these are reported per model.
- **Family map, frozen in the protocol.** Every registered 2-D image model maps to exactly one recogniser class: the `FAMILIES` table of `scripts/build_image_ood_references.py`, plus chest radiograph once the TB model is registered. Two pairs are close but different tasks:
  - CT slice (kidney stone) and head CT (haemorrhage);
  - blood-cell microscopy (C-NMC) and malaria thin smear.

  Each stays a separate class. A recognised sibling counts as a contradiction only if its probability reaches τ, the same rule as for any other family; no family is silently merged.
- **Scope (unchanged).** 95 % wrong-modality refusal is a minimum research milestone, not clinical safety certification. Per-model misses and difficult cases are reported, not averaged away.

## Revision 2, answering Codex round 2 (21 November 2026)

Codex's round-2 review (`docs/implementation/2026-11-21/CODEX_REVIEW_ROUND2.md`, item 8) accepted D8a and D8c, and accepted D8b apart from two specification gaps. Where this section conflicts with Revision 1, it governs.

### R2-P1. Decision rule, in this order

The **required evaluation matrix** is frozen in the protocol before any training or evaluation. It lists every (model, declared family, actual family) cell that the acceptance depends on, each with its minimum sample of 100 images.

1. **FAIL** if any required cell with at least 100 images misses its criterion.
2. Otherwise **INCONCLUSIVE** if any required cell has fewer than 100 images or no data, or if the required matrix is empty. A vacuous pass is impossible.
3. Otherwise **PASS**.

Cells outside the frozen matrix are reported but cannot change the verdict.

### R2-P2. Threshold selection, operationally defined

- **Candidate grid, frozen in advance:** τ ∈ {0.50, 0.55, 0.60, 0.65, 0.70, 0.75, 0.80, 0.85, 0.90, 0.95, 0.96, 0.97, 0.98, 0.99, 0.995, 0.999}.
- **Rule:** τ is the *smallest grid value* at which every family's in-family validation false-contradiction rate is at most 1 %. A probability exactly equal to τ counts as a contradiction, so the comparison is p ≥ τ.
- **No feasible value:** if no grid value meets the rule, the outcome is `NO_FEASIBLE_THRESHOLD`. The recogniser is not used as a gate, the protocol records FAIL for P0-2, and no test data is opened for it.
- **Leave-one-family-out fits** each select their own τ by the same rule, on their own validation data, which excludes the held-out family. The main gate's τ is not reused. Each fit's τ is recorded.
- **Quality floors** follow the same pattern: a fixed low-percentile grid on training splits, checked on validation, frozen before test access.

### Frozen before training or evaluation

These go into the protocol, `docs/validation/protocols/modality-gate-v1.json`, by hash:

- the source, role and exposure manifest;
- the required matrix and its count policy;
- the family map;
- the threshold grid and its rule;
- the quality-floor rules;
- the per-image baseline reference decisions, on the same input units as the hashed `*.ood.json` baselines.

Implementation, training and any activation still need the owner's separate approval after the protocol has been reviewed.


## Revision 3, responding to Codex round 3 (21 November 2026)

This revision governs where earlier sections conflict. The manifest, matrix and numerical rules are prerequisites for protocol freeze. The proposal contains no measured gate performance.

### Roles and independence

- Before reading image payloads, register every source and version, assign its roles, and match the archive digest to verified rights for each planned audit, training, evaluation and derivative operation. Require explicit owner authorization to open sealed evaluation data. Missing rights or access make the affected required cell unavailable.
- Preserve original train, validation, held-out and external roles. Across eligible sources, group by known patient/procedure links, exact canonical pixels and connected components of perceptual matches. For exact matches hash dimensions followed by orientation-normalized RGB bytes. Freeze the decoder and the 64-bit pHash implementation, version and fixtures, using a Hamming distance of six. Exclude development rows linked to protected rows before fitting and exclude validation rows linked to training. If a cross-role conflict is discovered after fitting, mark the affected required cell INCONCLUSIVE and report the original and remaining eligible group counts without replacement. Descriptive rows may report the remaining groups. The external source stays out of fitting and calibration. Stress derivatives inherit their parent's group, role, authorization and exposure.
- A custodian independent of fitting may run the duplicate audit on sealed data with separate authorization. Otherwise use lawful group metadata or trusted fingerprints before fitting, and check protected pixels only at authorized test opening. Any required independence claim that lacks evidence makes its cell unavailable. When patient/procedure membership cannot be established, report image-level independence only.
- Record prior recogniser and baseline training, calibration, selection and evaluation exposure by cohort and checkpoint. Include historical calibration described in IMAGE_APPLICABILITY_GATE.md and the repeated 120-image Kvasir-SEG comparison. Keep known or unresolved exposure outside fresh acceptance and report those cohorts separately.

### Required matrix and decision

- Freeze the full matrix before fitting. A row identifies trial kind, recogniser fit, model, declared and actual families, dataset/version, cohort, input unit, criterion and whether it is required. Include required correct-declaration rows per in-scope model and source, wrong-declaration rows per actual family and cohort, and separate unknown-family rows for required leave-one-family-out fits. Name the required external sources. In the first protocol, report synthetic stress trials as descriptive.
- Use one image per audit group and cohort for primary scoring. Select the representative by the lowest SHA-256 of a fixed selection seed and the stable image ID. Report eligible groups, complete pairs and exclusions per row. Report image-level uncertainty where patient or procedure independence is unknown. Report extra frames and stress derivatives separately.
- A required cell needs at least 100 eligible primary units and valid paired decisions for the entire frozen eligible cohort. Missing cells, incomplete or invalid measurements, incompatible preprocessing or missing independence evidence make a cell **INCONCLUSIVE**. A complete wrong-declaration or unknown-family cell passes at measured combined refusal of at least 95%. Report the Wilson 95% interval at the unit level. In each complete correct-declaration cell the paired increase in false refusal must be at most two percentage points. Use unrounded counts and report both directions of change.
- Apply **FAIL** if any complete required cell fails or any required calibration has no feasible setting. Otherwise apply **INCONCLUSIVE** if any required cell or calibration is unavailable, including an empty required matrix. Otherwise apply **PASS**. Descriptive rows have no effect on the verdict. Report operational errors separately and keep all measured refusal reasons.

### Calibration

- Keep the finite grid in revision 2. Freeze decoder, preprocessing, class ordering, float32 representation and softmax implementation. Choose the first class in frozen order for an exact top-score tie. Compare p inclusively with each grid value in the same precision. Each required fitted family needs at least 100 valid correctly declared validation units from its frozen cohort. Compare the exact contradiction fraction with 1% and take the smallest feasible grid value. Missing or invalid calibration evidence is **INCONCLUSIVE**. A complete required fit with no feasible threshold is **FAIL**. The equivalent descriptive result is DESCRIPTIVE_NO_FEASIBLE_THRESHOLD. Keep test data sealed whenever the fit lacks a feasible threshold. Each leave-one-family-out fit chooses independently with no data from its left-out family.
- Fix the training-only quality grid to percentiles {0, 0.1, 0.25, 0.5, 1.0}. Use nearest rank and the minimum at the zeroth percentile. Features are original decoded short side, population grayscale standard deviation after a 128×128 resize, and, only for declared colour-required models, mean absolute adjacent RGB-channel difference divided by two on the resized RGB image. Pin decoder, orientation, grayscale conversion, Pillow and bilinear resize versions. Use a strict less-than comparison for floor refusal. A nonfinite feature is an operational input error. Keep existing skin checks and settings as part of the baseline.
- For each candidate percentile use its floors for all enabled features. Validate on at least 100 eligible correct-declaration units per source with complete baseline and candidate decisions. Select the highest candidate with at most 1% added quality refusals in each source. No feasible candidate is **FAIL** for a required model. Missing data or invalid measurements give **INCONCLUSIVE**. Both outcomes keep test data sealed. Record feature values, denominators, selection and exact settings.

### Measurement and refusal semantics

- Before fitting, hash baseline serving code, checkpoint, reference, existing quality settings, preprocessing, scoring code and cohort definitions. Baseline B includes existing quality and OOD refusals. At authorized evaluation measure B, new quality Q and contradiction C on the same units, or use provenance-matched per-image decisions sealed by the independent custodian. Report measured B ∨ Q ∨ C and the paired baseline difference per row. Historical aggregate counts and bounds are descriptive.
- Keep request, DICOM and existing document-photo checks in their existing order where applicable, then evaluate new quality, modality contradiction and the preserved baseline. Generic precheck refusals and operational errors give no credit toward the combined B, Q or C refusal rate. If both new checks would refuse, return the first applicable quality reason in dimension, contrast, chroma order. Record the contradiction independently for evaluation. If a required check encounters an operational error, return the error without a prediction. For an uncertain or uncovered input, record UNCERTAIN or NOT_COVERED and continue to the existing checks. A wrong declaration that receives a prediction is a false acceptance.
- Freeze the mapping from model ID and validated declaration to expected recogniser class. The two MICROSCOPY models map to blood-cell microscopy and malaria separately. Initial coverage is approved 2-D PNG, JPEG and BMP, and single DICOM frames only on paths with conversion and serving parity. Echo, MRI, multiframe, assembled series, volumes and other uncovered pairs continue through existing checks. Verify reasons and prediction suppression for inline and worker paths. Never reroute an input to another model.
