# Supplied-file browser and full-stack audit

Audit date: 2026-11-17 (Asia/Calcutta). Outcome: **viewing and export work; defects and capability gaps remain**. This was an execution and documentation pass. Application code was not changed, and findings below remain open.

## Scope and data handling

The two owner-supplied originals were tested in an isolated, encrypted QA database and upload store, in separate cases. The PDF contains five pages and five embedded images; the JPEG is 900 x 1600 pixels. These are photographed reports and a photographed radiograph, respectively. Report photographs are not native CT slices or a volumetric imaging series. No assumption was made that the two assets belong to the same patient or examination.

The originals contain identifiers. They were loaded through the authorized private operator path using the application's upload storage, database records and durable analysis worker. The normal public upload path correctly returned HTTP 400 when deidentification was not attested. **This does not demonstrate that identified originals are accepted through the public upload UI.** No false deidentification attestation was submitted.

Source files were visually inspected, and original-file hashes were checked privately. Screenshots, clinical exports, original hashes, traces containing clinical content and the printed report are retained outside the checkout in a private evidence folder. Its `EVIDENCE_INDEX.md` identifies reviewable evidence without listing credentials. Nothing from the supplied clinical records is included in this repository report beyond nonclinical aggregate observations. Existing users, cases, uploads and original files were preserved.

The isolated stack used FastAPI on port 8017, a real durable worker and a production-check browser preview on port 4317. The existing development server on port 8443 was not restarted. Optional WSL secondary NLP and RadGraph were disabled for this exact-file run; results therefore do not validate every NLP backend. The QA servers stopped after execution.

## Fresh verification results

| Check | Result and limits |
| --- | --- |
| PDF ingestion and analysis | Worker SUCCEEDED; analysis COMPLETED. All five source pages rendered and were visually inspected. Source inspector linked back to the correct upload. |
| PDF extraction spot check | Eleven extracted laboratory values matched a same-agent manual transcription; their eleven units also matched after micro-unit normalization. One additional printed ratio was omitted (F03). This is not an independent clinical benchmark or an accuracy estimate. |
| Source uncertainty | Export retained HYPOTHETICAL certainty for rule-out statements. The synthesis UI hides that qualifier (F01). |
| Demographic safeguards | Conflicting ages were surfaced; age-dependent eGFR calculation remained INSUFFICIENT_EVIDENCE. Age-banded reference text was retained when it could not be applied. |
| JPEG original | Authenticated browser download was byte-identical to the original. Original image and viewing crops rendered; zoom changed the transform, and reset restored it. Wheel zoom also moved the document (F05). |
| JPEG model handling | Analysis job completed with model status MODEL_UNAVAILABLE / NOT_RUN for photographed film. No fabricated diagnosis, lesion mask or patient-space overlay was generated. Native-slice inference was not demonstrated on this photograph. |
| Mobile image page | No horizontal document overflow observed in the tested viewport. This is not a complete device/accessibility matrix. |
| JSON export | Downloaded export had the expected schema and case/upload binding. Clinical content remains private. |
| Browser print | Actual Chromium A4 PDF produced eight pages; all eight were visually inspected. No text extended beyond the page width. Ordering and sparse final-page problems remain (F06). |
| Authorization | Five resource checks denied anonymous access with 401 and a different verified clinician with 403. Checks covered both originals, findings and a PDF page image; this is not a complete penetration test. |
| Route sweep | 24 routes visited; no uncaught page errors, broken images, desktop horizontal overflow or HTTP failures were recorded during that sweep. Loading a route does not verify every control or capability. |
| Frontend checks | Fresh `npm run check` passed type checking, lint and production-check build, with 24 lint warnings and no errors. |
| Public/synthetic browser regression | **52 passed, 1 failed, 0 skipped.** The failed CT result-display test remains a finding (F02). |
| Isolated CT recheck | **1 passed** on unchanged source. The intermittent failure is retained; this rerun does not turn the earlier full suite green. |

The first exact-file harness completed 13 of 14 targeted steps; its JPEG locator step failed. Subsequent harness corrections selected the actual nested image and stopped resetting the selected case on every navigation. The corrected focused JPEG/print run passed. Earlier traces remain available privately; these harness failures are not counted as application defects.

The PDF worker recorded approximately 30.888 seconds for its handler, including 29.605 seconds in OCR. Timings are nested and must not be summed. These are one-run observations, not service-level guarantees. The synthetic CT run recorded 6.584 seconds server time and 6.855 seconds client wait within a 72-second budget, despite its subsequent UI failure.

## Open defects

### F01 - P1: synthesis hides hypothetical certainty

**Layer:** frontend and printed summary. **Verified:** yes.

Reproduction: analyse a report with a rule-out phrase, open the evidence synthesis and print the report. For the supplied PDF, two relevant statements retained `certainty: HYPOTHETICAL` in both the detailed statements and synthesis API data. Their negation/assertion dimension was AFFIRMED. The synthesis displayed a green Affirmed badge without the separate hypothetical qualifier, making an uncertain mention look confirmed.

The backend retained uncertainty correctly. This is a presentation defect, not evidence that NLP classified the statement as a confirmed diagnosis.

Source: [EvidenceSynthesisPanel.tsx](../../../src/components/EvidenceSynthesisPanel.tsx), particularly the assertion/review badge cell near line 42. Recommended repair: show certainty and temporality alongside assertion; use a distinct hypothetical presentation in screen and print. Add a synthetic rule-out rendering regression.

### F02 - P1: intermittent completed CT result is not displayed

**Layer:** full-stack result retrieval/recovery. **Verified:** failure observed once, isolated recheck passed; root cause unresolved.

In the fresh 53-test suite, the native head CT series test failed while waiting 15 seconds for the completed per-slice model result. The UI displayed a generic server-unreachable message. The durable job had SUCCEEDED and its persisted API run was COMPLETED: 36 slices, 33 analysed, three refused, one attempt. Results were not lost in the database.

An isolated rerun on unchanged source passed. The retained network trace showed an expected initial session 401, no captured HTTP 5xx, and successful registry/capability requests taking about eight seconds. This evidence does not establish a server outage or a specific race condition.

Relevant locations: [workflow.spec.mjs](../../../tools/browser-qa/e2e/workflow.spec.mjs) near line 269, [MedicalImagingPage.tsx](../../../src/pages/MedicalImagingPage.tsx), and [api.ts](../../../src/services/api.ts) around `runSeriesResearchModel`.

Recommended repair investigation: correlate polling and final fetches with job/run IDs; recover persisted results after a transient failure; provide a specific retrieval error and retry path without requiring another inference. Retain this as an intermittent failure until repeated regression evidence and a verified fix explain it.

### F03 - P2: printed cholesterol/HDL ratio is omitted

**Layer:** backend extraction and exported structured data. **Verified:** yes.

The first PDF page contains twelve named laboratory results. Eleven expected fields were extracted with matching values and units, but the printed total cholesterol/HDL ratio was absent from structured biomarkers and the JSON export. The source page remains accessible, so the information is visible to a reviewer but unavailable to structured downstream consumers.

Relevant parsing/catalogue locations: [terminology.py](../../../backend/app/services/terminology.py) and [nlp_processor.py](../../../backend/app/services/nlp_processor.py). Recommended repair: add an explicit dimensionless-ratio alias and retain source-page/provenance links; verify with a synthetic ratio fixture. Do not silently substitute a newly calculated ratio for the reported result.

### F04 - P2: photographed radiograph is described as CT/montage

**Layer:** frontend wording and modality presentation. **Verified:** yes.

The supplied single photographed radiograph can be viewed, but the research panel calls it a suspected photographed CT film or montage and the source disclosure says Original film montage. The conservative refusal of native-slice inference is appropriate; the CT-specific label is not supported by this input.

Sources: [ResearchModelPanel.tsx](../../../src/components/ResearchModelPanel.tsx) near line 1026 and [MedicalImagingPage.tsx](../../../src/pages/MedicalImagingPage.tsx) near line 131. Recommended repair: use neutral photographed-medical-film wording unless modality and montage structure are actually established.

### F05 - P2: wheel zoom also scrolls the page

**Layer:** image-viewer interaction. **Verified:** yes.

A wheel gesture over the original viewer changed image zoom and moved the document by -180 pixels in the tested run. Reset worked. This makes focused image inspection difficult.

Source: [MedicalImagingPage.tsx](../../../src/pages/MedicalImagingPage.tsx), wheel handler near line 27. Recommended repair: define a deliberate gesture policy and consume handled wheel events with an appropriately scoped nonpassive listener, including cleanup; add a browser check for stable document position while zooming.

### F06 - P3: print starts with synthesis and leaves a sparse final page

**Layer:** report print layout. **Verified:** yes.

The eight-page print placed synthesis before the main report identity/title, which first appeared on page three. Page eight contained only 178 text characters, comprising the final limitation bullets. No horizontal clipping was observed, and content was retained.

Source: [ReportsPage.tsx](../../../src/pages/ReportsPage.tsx), synthesis placement near line 108. Recommended repair: print report identity/title first, move optional synthesis to a deliberate section or appendix, and improve page-break/widow control.

## Route-level coverage

All routes below loaded in the owner-clinician QA session. The observations describe the tested pages, not universal feature completion.

| Route | Observation / remaining limit |
| --- | --- |
| `/` | Workspace loaded with selected private case. |
| `/cases` | Separate source cases selected; demographic conflict notice surfaced. |
| `/upload` | Page loaded; public identified-file submission correctly gated. Exact originals used private operator ingestion. |
| `/documents` | Extracted evidence and source navigation loaded; MODEL_NOT_VALIDATED notice visible. F01/F03 apply to downstream evidence presentation/extraction. |
| `/documents/verify` | All five report page images decoded; source inspector/deep link verified. |
| `/processing` | Job page loaded; durable processing was verified through worker/API. |
| `/imaging` | JPEG original/crops/zoom/reset rendered; F04/F05 remain. Photograph inference abstained. |
| `/biomarkers` | Structured values loaded; INSUFFICIENT_EVIDENCE surfaced for unavailable derivation. F03 remains. |
| `/history` | Loaded with INSUFFICIENT_EVIDENCE and REGISTRATION_UNAVAILABLE. No validated longitudinal registration established. |
| `/anatomy-studio` | Reference-anatomy canvas rendered; no patient-specific geometry reconstructed from these inputs. |
| `/prognosis-studio` | Page loaded; no validated patient outcome or treatment-effect prediction established. |
| `/multimodal` | Evidence workspace loaded for separately selected inputs; no claim of a validated joint clinical prediction. |
| `/risk` | Page loaded; case-specific clinical calibration was not validated. |
| `/arena` | Page loaded; route availability does not establish every catalogue model is executable. |
| `/research/analytics` | Loaded with NOT_AVAILABLE, UNSUPPORTED and FAILED capability states visible. These are not a successful all-model evaluation. |
| `/models` | Registry page loaded; unavailable and unvalidated entries still require explicit treatment. |
| `/datasets` | Page loaded; no training, dataset acquisition or independent benchmark performed in this audit. |
| `/validation` | Page loaded; displayed validation framework is not independent clinical approval. |
| `/reports` | JSON download and actual eight-page browser print verified. F01/F06 remain. |
| `/settings` | Page loaded; every administrative setting was not exercised. |
| `/portal` | Page loaded in clinician session; all patient/caregiver role flows were not revalidated with exact files. |
| `/private-references` | Page loaded; no external reference acquisition performed. |
| `/universal` | Page loaded; coverage constrained by model contracts and evidence gates. |
| `/attribution` | Page loaded; software/asset rights still require review before release. |

The public examples route was covered separately by the fresh synthetic regression suite.

## Warnings, undeveloped areas and validation limits

The exact-file browser console contained one expected unauthenticated session HTTP 401 and six warnings: two Three.js Clock deprecation messages, one shader precision warning, and three browser-internal `edge://downloads-hub` preload warnings. The latter are browser UI messages, not application resource failures. No uncaught page exceptions were recorded in the route sweep. Graphics warnings warrant maintenance but did not prevent the tested anatomy canvas from rendering. The 24 lint warnings remain technical debt.

Existing catalogue/source review still identifies these unavailable or blocked capabilities:

| Capability | Current limitation |
| --- | --- |
| `medcat_adapter` | Full licensed clinical vocabulary pack unavailable; the small example is not a complete clinical terminology deployment. |
| `brain_imaging_adapter` | Legacy placeholder; not a completed general brain-imaging model. |
| `lung_imaging_adapter` | Legacy placeholder; not a completed general lung-imaging model. |
| `gi_endoscopy_adapter` | Legacy placeholder; not a completed endoscopy pipeline. |
| `deepsa_angiography_adapter` | External implementation/weights unavailable. |
| `ct_kidney_tumour_segresnet` | Remains blocked by prior held-out tumour Dice of zero; not cleared by browser execution. |

Reference 3D rendering works in the tested view. Patient-specific anatomical reconstruction, validated image-to-patient registration, clinical forecasting and causal treatment simulation were not established. No claim is made that every algorithm, model, button, API endpoint, telemetry transport, browser/GPU, database deployment or malformed-input path has been independently validated by this run.

The report header's abbreviated demographic formatting was not completely captured as structured age evidence. Conflicting-age and unapplied-reference safeguards remained visible. This is an extraction-coverage limit requiring manual source review, not a reason to guess demographic values. The supplied files are unsuitable as an independent model-accuracy benchmark.

The earlier 1,457-pass backend milestone was not rerun for this browser audit. Existing licensing, independent clinical validation and historical repository privacy/rights gates remain open. Local and remote Git histories were previously found unrelated; this audit performs no merge or remote mutation.

## Evidence and next work

Fresh public/synthetic evidence:

- [Full regression record](../../../artifacts/browser-verification-2026-11-17/synthetic-regression/record.json) and [JUnit](../../../artifacts/browser-verification-2026-11-17/synthetic-regression/junit.xml).
- [Isolated CT recheck record](../../../artifacts/browser-verification-2026-11-17/ct-series-recheck/record.json) and [JUnit](../../../artifacts/browser-verification-2026-11-17/ct-series-recheck/junit.xml).
- [CT network observations](../../../artifacts/browser-verification-2026-11-17/series-network-findings.json).
- [Sanitized exact-file functional summary](../../../artifacts/browser-verification-2026-11-17/private-functional-summary.json).
- [Execution receipt](EXECUTION.json).

The final documentation audit checked 218 Markdown files with zero missing local links and zero unresolved source references; 229 gap markers still require contextual review. The current-tree privacy scan checked 1,339 files and found no unallowlisted findings. This scan does not clear previously identified Git-history privacy gates. `git diff --check` passed, with existing CRLF normalization warnings. A separate critical-review pass reconciled the written findings against the retained exports, browser observations and JUnit results; no application fixes were attempted.

Prioritize F01 and F02, then F03-F05, then print polish and warning cleanup. Fixes should be followed by a separate critical review and affected synthetic plus exact-file private regressions. No model gate should be cleared using this inspection alone.

Application source snapshot before/after: `d8efbf28a94b476be709dff8b3e3cfdc7e2501f041bac6f17bd0ad34fe9d0aa7`. Original inputs were hash-verified unchanged privately. No app fixes, data deletion, commits, pushes or merges were performed in this audit.
