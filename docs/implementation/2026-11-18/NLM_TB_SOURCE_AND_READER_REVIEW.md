# NLM TB source integrity and reader reference review

18 November 2026. Completed byte/pixel review of the existing 800-image TB cohort and implemented a source-bound annotation-review pipeline. The source images pass the technical integrity checks. Several annotation representation and agreement findings require review before a new abnormality-segmentation task can use these references. No medical model was trained, evaluated or promoted.

The [current 47-model JSON matrix](../../../artifacts/development-2026-11-18/qualification-matrix-nlm-source-review-current.json) and [CSV](../../../artifacts/development-2026-11-18/qualification-matrix-nlm-source-review-current.csv) preserve every previous model and score. The separate [TB research-readiness record](../../../artifacts/development-2026-11-18/nlm-tb-research-readiness.json) describes this dataset task, its lack of a registered TB model, and its exact remaining conditions. The cohort is not an additional validated model.

## Verified local evidence

| Item | Observed result |
| --- | --- |
| Existing dataset root | `D:/project/MedTwin_Datasets/Tuberculosis/NLM_data_server` |
| Classification manifest | `D:/project/_derived/datasets/nlm-tb-cxr-classification/samples.csv` |
| Original split | 559 training, 118 validation, 123 protected test rows |
| Radiograph bytes hashed | All 800 files; 4,382,711,220 bytes; none missing or deferred |
| Native image decoding | All 800 decoded; no exact RGB duplicate, cross-split RGB copy, conflicting-image label set, blank image or nontrivial orientation flag |
| Delivered image modes | 138 grayscale, 635 palette, 27 RGB; the audit uses the existing first-frame RGB conversion contract |
| Local publisher-mirror listing | All 5,888 entries match their listed size and local MD5/ETag; total 4,417,409,019 bytes |
| Case/label binding | All 800 image names agree with the existing site, case key and binary filename-suffix labels |
| Clinical readings | All 800 corresponding source text files matched; their clinical text was not parsed or used for fitting |
| Annotation rasters | All 3,606 delivered masks decoded at their source-image dimensions, including all masks with unresolved JSON instance linkage |

The mirror-listing result is a check against the already stored local listing, not a new remote publisher attestation. Filename-derived case keys are unique but do not independently establish longitudinal patient identity. A lack of exact duplicate images does not establish generalization or exclude other forms of dependence.

Evidence: [full byte audit](../../../artifacts/development-2026-11-18/nlm-tb-full-byte-integrity.json), [native pixel audit](../../../artifacts/development-2026-11-18/nlm-tb-pixel-review-v1/report.json), and [complete source/annotation review](../../../artifacts/development-2026-11-18/nlm-tb-annotation-review-v2/report.json). The classification development CLI was actually prepared again with the new pixel receipt; its technical pixel-audit blocker is resolved, with zero model constructions or image decodes during preparation. That preparation is not scientific or clinical qualification.

## Existing annotations and unresolved findings

The Montgomery publisher readme describes radiologist-supervised separate left/right lung boundaries for 138 cases. All 276 delivered lung masks are present and use a valid one-bit representation.

Both Shenzhen annotation readmes describe separate radiologists' annotations on the same 336 TB-manifestation images and the same 19-pattern vocabulary. These references share the original images; they are not a new external cohort.

| Reference | Delivered annotation types | Remaining issue |
| --- | --- | --- |
| Shenzhen reader one | 1,153 polygons, 17 polylines, 6 points; 1,153 raster masks | 17 CSV/JSON region-count discrepancies; 23 non-area references have no delivered area mask |
| Shenzhen reader two | 1,161 polygons, 650 points, 320 polylines, 46 circles; 2,177 raster masks | 80 mask filenames do not match the aggregate JSON region order; the audit preserves these as unresolved instance links |
| All delivered masks | 3,606 source rasters checked | Ten empty masks require source/representation review |

The pipeline supports the publisher's singleton-array point coordinates and both native one-bit and 8-bit binary masks. It preserves differences instead of clipping geometry, guessing reordered instances, filling empty masks or converting points/lines into adjudicated lesion areas. The final review supersedes the initial representation checks; both the earlier output and exact earlier review source are retained.

Reader agreement was computed only on the **285 development Shenzhen cases**, excluding all **51 original Shenzhen test cases** before inspecting pattern labels for that comparison. **273 development cases** have at least one pattern-presence disagreement. Across the 19 patterns, raw agreement ranges from 59.65% to 97.89%; positive-presence Dice ranges from 0 to 0.5588. These are symmetric annotation-agreement statistics. They are neither TB classifier accuracy nor an upper bound on achievable model accuracy, and neither reader is declared ground truth.

The [agreement results](../../../artifacts/development-2026-11-18/nlm-tb-annotation-review-v2/development-reader-agreement.json) include case-bootstrap intervals, undefined-resample counts and explicit withholding for unstable intervals. The [source-bound review packet](../../../artifacts/development-2026-11-18/nlm-tb-development-adjudication-v1/packet.json) contains **965 blank pattern-review requests across those 273 development cases**, with image/reader hashes and region indices. No test case, reviewer identity, adjudication or approval was added.

## Rights and scientific qualification

The original CXR readmes retain research-group sharing restrictions and attribution/citation requests. Both separate Shenzhen annotation readmes link CC BY 4.0 for those annotation collections. That annotation licence does not replace the original image terms.

The existing registry research-use declaration remains unchanged. The separate dataset/annotation resource records are still `REVIEW_REQUIRED`, without newly invented evidence, reviewer identities or permission fields. The four original readmes, their extracted text and the two visually inspected Montgomery PDF pages are bound in the [document receipts](../../../artifacts/development-2026-11-18/nlm-tb-source-review-v1/source-document-receipts.json). Independent project approval, patient identity and clinical-reference qualification are not inferred from the publisher documents.

## Proposed next research phases

The [unregistered site-reservation proposal](../../../artifacts/development-2026-11-18/nlm-tb-site-reservation-proposal-v1/proposal.json) preserves the original manifest and every original test row. Its derived view uses 463 Shenzhen training cases and 98 Shenzhen validation cases, reserves all 138 Montgomery cases for possible site evaluation, and additionally protects the 101 original Shenzhen test cases. The 22 Montgomery cases already in the original test split retain their original-test protection flag.

A bounded search of 206 existing training/report/model-registry JSON files found no NLM TB references. This is not proof of complete training history or cohort independence. The reservation remains a proposal until its data-use history and references are qualified; no final-site labels were used for model or threshold selection.

The proposal implements four concrete stages: source/representation review; blinded development-only adjudication; site-separated model development with frozen preprocessing and selection rules; and final external evaluation. The first stage has actual evidence and open findings, the second has blank source-bound requests, and model fitting/final evaluation remain unexecuted. Potential future models can use explicitly qualified lung-area masks and reader disagreement as separate supervision signals while keeping point/line references distinct.

The proposal also records **hypothetical no-error sample-size limits**, not measured model scores. Even perfect predictions on all 138 Montgomery cases would give a two-sided exact 95% accuracy lower bound of about **97.36%**. With all 58 publisher-positive cases correctly predicted and no false positives, the precision lower bound would be about **93.84%**. Under independent Bernoulli assumptions, an all-success lower bound above 98% needs at least 183 observations in the relevant metric denominator; above 99% needs 368. Correlation, clinical reference uncertainty and prevalence still require separate study design. These are per-metric limits, not a simultaneous two-metric guarantee.

## Verification

**45 tests and 10 subtests passed** across the new review module, pixel audit and isolated classifier interfaces. Generated controls verify complete mask coverage despite unresolved instance ordinals, singleton-array points, one-bit masks, changed-source refusal, undefined agreement metrics, deterministic bootstrap, exclusion of test annotation values from agreement, and preservation of original source files. Generated controls are not medical performance evidence.

Byte/pixel evidence now covers 110,515 classifier images across eight cohorts, with dated receipts preserved. The 47 registered model scores and all canonical registries remain unchanged. The overall 98% objective remains unproven; other P0 implementation gaps, rights, adjudicated annotations and independent final evaluation remain open.
