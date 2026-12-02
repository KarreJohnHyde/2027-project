# QA defects F01–F06: status on 19 November 2026

Source findings: [SUPPLIED_FILES_BROWSER_AUDIT.md](../2026-11-17/SUPPLIED_FILES_BROWSER_AUDIT.md) (17 November). That record is left unchanged. This file gives each defect's current state, the change made and the evidence. Claude Code made the changes and Codex reviews them. Nothing here is a clinical validation.

| ID | Priority | State | Evidence |
| --- | --- | --- | --- |
| F01 | P1 | Fixed before 19 November (working tree); regression added today | Browser assertion: rule-out statement shows its HYPOTHETICAL badge in the synthesis |
| F02 | P1 | Mitigated; under observation | Unit tests for the polling behaviour; 5 consecutive head-CT browser passes under training load; root cause not reproduced |
| F03 | P2 | Fixed before 19 November (working tree) | Existing backend test `test_report_photo_extraction.py` asserts `cholesterol_hdl_ratio` = 3.9 |
| F04 | P2 | Fixed today | Browser assertion on the new wording, and that the old CT/montage wording is absent |
| F05 | P2 | Fixed today | Browser check of a stable page while zooming; shown to fail without the fix |
| F06 | P3 | Fixed today, partly verified | Browser assertion that the title precedes the synthesis in print layout; final-page density not measured |

## F01: hypothetical certainty hidden in the synthesis

- **Found in place:** [EvidenceSynthesisPanel.tsx](../../../src/components/EvidenceSynthesisPanel.tsx) already shows certainty and temporality beside the assertion. `HYPOTHETICAL` uses the warning tone. That change predates today's work.
- **Added:** the synthetic report in [report-export.spec.mjs](../../../tools/browser-qa/e2e/report-export.spec.mjs) now includes "Rule out pulmonary embolism." The test requires that row of the Reports-page synthesis to carry the `HYPOTHETICAL` badge.

## F02: completed head-CT result intermittently not displayed

**Cause addressed.** One failed status poll ended the whole wait in `waitForJob`. A network error then became "server could not be reached", even though the job had SUCCEEDED and its run was stored. This matches the audit trace: no HTTP 5xx, and slow (about 8 s) requests. It was not reproduced on demand.

**Changes:**

- [jobPolling.ts](../../../src/lib/jobPolling.ts) makes polling retry transient failures, with backoff. A transient failure is no response, or HTTP 502, 503 or 504.
- While retrying, the progress text shows "Reconnecting".
- Persistent loss of contact raises `JobContactLostError`, which names the job.
- The stored run is re-read after a transient failure (`retryTransient`).
- [api.ts](../../../src/services/api.ts) routes every job-backed result through this logic. It also adds `reattachResearchJob`.
- [MedicalImagingPage.tsx](../../../src/pages/MedicalImagingPage.tsx) offers "Check job #N again" after lost contact. That loads the stored result and never starts another inference.

**Evidence:**

- `npm run test:runtime`: 14 of 14 pass, including 5 new polling tests.
- The head-CT series browser test passed in 2 full-spec runs and in 3 separate fresh-server runs, with CPU training running in the background.
- A `--repeat-each=3` attempt failed on the upload rate limit (HTTP 429), because 3 series were uploaded within a minute on one server. That is a test-harness limit, not F02.
- The four-configuration contention matrix for this path is recorded separately (see the master directive, section 6a).

## F03: printed cholesterol/HDL ratio omitted

Found already fixed. [terminology.py](../../../backend/app/services/terminology.py) catalogues `cholesterol_hdl_ratio`, dimensionless with LOINC 9830-1. An existing extraction test asserts the reported 3.9; nothing is recalculated.

## F04: photographed radiograph described as CT/montage

A photograph establishes neither CT modality nor a montage layout. The wording is now neutral in four places:

- [ResearchModelPanel.tsx](../../../src/components/ResearchModelPanel.tsx) now says: "appears to be a photographed medical film; its modality and any panel layout are not established".
- The [MedicalImagingPage.tsx](../../../src/pages/MedicalImagingPage.tsx) disclosure now reads "Original photographed film".
- The abstention text in [EvidenceSynthesisPanel.tsx](../../../src/components/EvidenceSynthesisPanel.tsx) is reworded the same way.
- The backend abstention message is reworded in [model_inference.py](../../../backend/app/services/model_inference.py). Runs already stored keep their original text.

[workflow.spec.mjs](../../../tools/browser-qa/e2e/workflow.spec.mjs) asserts the new sentence and that the old wording is absent.

## F05: wheel zoom also scrolled the page

React registers `onWheel` as passive, so the page scrolled along with the zoom.

- **New hook:** [useNonPassiveWheel.ts](../../../src/lib/useNonPassiveWheel.ts) attaches a scoped non-passive listener and cleans it up.
- **Image viewer** (`PanZoomImage`): wheel zooms the image.
- **Slice pane** ([UniversalImagingWorkbench.tsx](../../../src/components/UniversalImagingWorkbench.tsx)): it had the same defect, calling `preventDefault` inside a passive listener. Wheel steps through slices.
- **Policy:** wheel over a viewer acts on the image only; wheel elsewhere scrolls the page.
- **Check:** the browser test requires the page to have room to scroll, zooms with the wheel (100 % to 89 %), and requires the viewer not to move. With `preventDefault` removed, the same test failed: the viewer moved 240 px. The fix was then restored and the suite rerun green.

## F06: print began with the synthesis and left a sparse last page

[ReportsPage.tsx](../../../src/pages/ReportsPage.tsx) changes:

- In print, the report identity and title come first.
- The synthesis follows as a labelled appendix, through CSS order only. The screen order and the DOM are unchanged.
- `orphans` and `widows` are set to 3.
- The final summary grid and the Limitations card avoid splitting across pages.

[report-export.spec.mjs](../../../tools/browser-qa/e2e/report-export.spec.mjs) asserts, under print media, that the title is above the synthesis. Page count and final-page fill were not measured, so the sparse-page part is unverified.

## Checks run on 19 November

- `npm run typecheck`: pass.
- `npm run test:runtime`: 14 of 14.
- `oxlint` on the changed files: no new warnings.
- New files are oxfmt-clean.
- `npm run build:check`: pass.
- Browser specs `workflow` and `report-export`, on the Edge channel and the isolated synthetic QA stack: 5 of 5.
- Backend film tests: 8 pass.

The installed Playwright Chromium build is missing, so the suite ran with `MEDTWIN_E2E_CHANNEL=msedge`.
