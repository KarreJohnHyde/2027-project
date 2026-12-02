# Unused frontend modules: audit and removal · 28 November 2026

The owner authorised removing **confirmed** dead code only, on 28 November. Removed files can be recovered from the parent of the removal commit: `git show <parent>:<path>`.

## Method

- **Reachability:** the import graph was traced from `src/main.tsx`, following static imports, re-exports, dynamic `import()` and the `@/` alias. Of 172 modules, 135 are reachable.
- **Each of the 26 unreachable non-test modules was then checked for:**
  - mentions anywhere in the repository (`git grep -w`), including tests, scripts, e2e specs, build config and docs;
  - uncommitted work by another agent;
  - history (who last changed it);
  - whether it is cited as evidence in a requirements or traceability document.

## Classification

| Module | Class | Decision and reason |
|---|---|---|
| CaseHeader, CaseManagementView, CreateCaseModal, DashboardView, EcgAnalysisView, HumanReviewPanel, IeeeValidationView, LongitudinalComparisonView, ReportNlpView, UserManagementView, AnatomicalViewer, MultimodalFusionPanel, ReportConcordancePanel, TimelineForecastingPanel, Sidebar, Header, ClinicalCatalogPanel, FileUploadModal (components); `lib/twinStore.ts`, `lib/fileParsing.ts` | 5: confirmed dead | **Removed.** See the evidence below. |
| `ThreeCanvas.tsx` | 4: superseded, but cited | **Kept.** `REQUIREMENTS_TRACEABILITY_MATRIX.md` (V7-REQ-007) and `scripts/build_v9_improvement_ledger.py` cite it as the L1 reference-anatomy implementation. The running app does not use it, so **that traceability entry points at code users never reach**. A dated correction naming the live renderer (`src/anatomy/AnatomyViewport.tsx`) is now appended to that matrix; removal can follow once the owner accepts it. |
| `DigitalTwin3D.tsx` | 4: superseded, but cited | **Kept,** for the same reason: `docs/integration/IEEE_TRACEABILITY.md` cites it as the Three.js/Blender viewer. A dated correction is now appended there too. |
| `DeviceSignalPanel.tsx` | 3: possibly an unfinished feature | **Kept.** It was added on 20 Nov (`a8d475e2ff`, Phase II) and hashed in `2026-11-17/EXECUTION.json`. |
| `ModalityViewer.tsx`, `ImageAnalysisView.tsx` | Ownership unclear | **Kept.** They were last changed in "Save Codex's MedTwin Universal work in progress" (`d144212caa`). Codex should decide. |
| `lib/supabase/client.ts` | 2: optional integration | **Kept.** The Supabase deployment path (`supabase/`, README) is a documented option. |

## Evidence for the 20 removed modules

- **Unreachable:** no reachable module imports them, statically or dynamically.
- **Unreferenced:** no test, script, e2e spec or build file names them. The only mentions are the historical `docs/CHANGELOG.md`, `LATEST_HANDOFF.md` (a past fix), and this week's audit and UI ledgers.
- **Unowned:** none has uncommitted changes, and none is listed in the ownership register. Each was last changed by the baseline commit `bfb798878f`, by Claude Code fixes, or by the mechanical token swap `9707359232`.
- **Functionality and safety:** none has functionality missing from the live app. The forecasting panel is superseded by META-10's supervision panel; human review, longitudinal comparison and multimodal evidence each have live pages. Several held legacy outputs the score-semantics rules forbid:
  - `MultimodalFusionPanel` and `ReportConcordancePanel` printed model confidences as percentages;
  - `EcgAnalysisView` drew synthetic ECG waveforms from hard-coded lead amplitudes;
  - `TimelineForecastingPanel` named forecasting models.

## Effect on the build

`npm run build:check` was run with and without the 20 files, and the outputs were compared after normalising content-hashed file names.

- **JavaScript and HTML:** 87 of 88 files are identical, which means every JavaScript chunk and the HTML.
- **CSS:** the stylesheet lost 358 rules. They are for utility classes that only the removed files used (Tailwind scans every source file). The two theme-variable blocks shrank accordingly.
- **False positives checked:** 4 removed class names that a loose search found in remaining source were checked as exact class tokens. `border-amber-500`, `border-cyan-500` and `h-10` have no exact uses. `group` is a marker class with no CSS rule of its own.
- **Conclusion:** live pages get the same JavaScript and the same CSS rules for every class they use.
- **Other checks:** `typecheck` passes; `lint` shows the 5 known warnings; `test:runtime` passes 21/21.
