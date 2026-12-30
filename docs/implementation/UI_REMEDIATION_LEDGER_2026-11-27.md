# UI/UX remediation ledger · 27 November 2026

## Follow-up · 2 December 2026

Codex owns the two pages deferred in the November audit. Validation Center field labels, controls and hints now align across the responsive evaluation grid. Edge measured 36 px for the file, task and spacing controls and confirmed aligned control rows at desktop and 900 px. Anatomy Studio now keeps one page-level heading available through loading and errors. The selected anatomy system is an inspector heading. The browser regression verifies both heading levels while rendering the synthetic GLB. [Evaluation form regression](../../tools/browser-qa/e2e/ui-layout.spec.mjs) · [Anatomy regression](../../tools/browser-qa/e2e/anatomy-assets.spec.mjs)

## How it was measured

**Browser:** installed Microsoft Edge 158.0.4370.33 (Chromium), driven by Playwright.

**Test stack:** the isolated browser stack in `tools/browser-qa`:
- a temporary SQLCipher database and synthetic cases only;
- the production-mode check build (`vite build --mode check`).

**Measurement method:**
- `e2e/ui-audit.spec.mjs` (opt-in through `MEDTWIN_UI_AUDIT_OUT`) records DOM geometry and full-page screenshots of 26 routes at three sizes: desktop 1440×900, laptop 1280×800 and phone 390×844.
- The baseline is in `artifacts/ui-remediation-2026-11-27/before/`; the result after the fixes is in `.../after/`, as `measurements.json` plus one PNG per route and size.
- After the baseline, prose width changed from paragraph box width to rendered text extent, so that boxed notices are judged by their text.

**Regression tests:** `e2e/ui-layout.spec.mjs` (6 tests). It also covers 320 and 360 px phones, a 768 px tablet, a 1440×640 short desktop, the dark theme and 125 % root text.

**Ownership:**
- UI-08 and UI-13 touch files with Codex's uncommitted changes (`ValidationCenterPage.tsx`, `AnatomyStudioPage.tsx`). Per the directive, they wait for a handover and were not edited.
- Every other file changed here had no uncommitted Codex changes.

## Ledger

| ID | Source | Baseline (measured) | Fix | After (measured) | Status |
|---|---|---|---|---|---|
| UI-01 | `components/AppShell.tsx` | Brand block 64.5 px, header 56 px; the divider stopped at the sidebar | Brand block `h-14` with its own `border-b`; leading fixed | Both 56 px; bottom edges equal (± 0) | **Fixed**; regression test |
| UI-02 | `AppShell.tsx`, `components/ui.tsx` | Header controls 36 / 28 / 32 px; status pill 26.5 px | New `Button size="toolbar"` (32 px), `SelectInput compact`, and a 32 px pill. Below `lg`: 40 px touch targets | Desktop: every control 32 px, pill 32 px. Phone: every control 40 px (39 for the icon-only Add evidence) | **Fixed**; regression test |
| UI-03 | `ui.tsx`, `pages/UniversalWorkspacePage.tsx` | Two badges 34 px with 2 stacked icons, beside 22 px badges | `Badge icon={Component}` contract; icons inside children render inline; call sites use the prop | All badges 22 px with 1 icon | **Fixed**; regression test |
| UI-04 | `ui.tsx` (PageHeader) | `/imaging` actions at y = 246, title at y = 98 | `items-start`; actions offset to the title line when an eyebrow is present | Actions y = 96, title y = 98 | **Fixed**; regression test (± 12 px) |
| UI-05 | `AppShell.tsx`, `index.css` | The nav did scroll (926 px of content in 682 px), but had **no affordance**; footer 153.5 px | `min-h-0` plus a scroll-shadow utility (a shade shows only where more links lie beyond); `overscroll-contain` | The nav ends above the footer; a shade is visible; the last link scrolls into view on keyboard focus | **Fixed**; regression test. The footer keeps the research disclaimer, unchanged |
| UI-06 | `ui.tsx` (Metric) | `font-variant-numeric: normal` | `tabular` utility | `tabular-nums` on every Metric value (7 routes) | **Fixed**; regression test |
| UI-07 | `pages/ReportsPage.tsx` | First h1 at y = 504; **2 h1** once the snapshot loaded | PageHeader first; the snapshot title becomes h2; print order unchanged (identity first, synthesis as appendix) | One h1 at y = 98; the print-order test passes | **Fixed**; regression test plus the existing report-export test |
| UI-08 | `pages/ValidationCenterPage.tsx` | (historical) File input about 28 px against 36 px fields | — | Not re-measured | **Deferred**: Codex-owned file, needs a handover |
| UI-09 | `UniversalWorkspacePage.tsx` | Rail static, 1,019 px tall, 15rem wide; placeholder cut to "synony" | 18rem rail, `xl:sticky` with its own bounded scroll, `aria-label` | `position: sticky`, 812 px with internal scroll; placeholder fits (measured with canvas text width) | **Fixed**; regression test. Nested-border reduction in the right column **not done** (Codex-owned `UniversalStructureBrowser` and shared panels) |
| UI-10 | `pages/OverviewPage.tsx` | Today the void was the "Recent activity" card, stretched to the Workspaces card height; Capability truth has content | `items-start` on both card grids | The card keeps its content height (40 px or more shorter than its row) | **Fixed**; regression test |
| UI-11 | `ResearchAnalyticsPage.tsx`, `RiskExplainabilityPage.tsx`, `AttributionPage.tsx` | The PageHeader was unmounted while loading on two pages; Attribution was already correct | The header is rendered in the loading, error and success states | One h1 during a held API response, and no heading movement (≤ 1 px) when data arrives | **Fixed**; regression test with an intercepted, delayed API |
| UI-12 | `index.css` (base layer), `ReportsPage.tsx` | Prose 1,118 to 1,216 px wide on 11 routes | Base-layer `max-width: 75ch` for unboxed `main` p and li (utilities override); boxed report notices hold their text at 75ch | Prose ≤ 760 px on all 11 routes | **Fixed**; regression test. Tables, images, plots and canvases are unaffected |
| UI-13 | `pages/AnatomyStudioPage.tsx` | h1 "Heart", 16 px, in the inspector | — | Unchanged (16 px) | **Deferred**: Codex-owned file, needs a handover |
| UI-14 | 6 non-Codex files (`UniversalWorkspacePage`, `ResearchReadinessPanel`, `ModelRegistryPage`, `ModelArenaPage`, `ArenaDiagnostics`, `MatchedModelExplorer`) | Text under 11 px: `/universal` 87, `/models` 47, `/arena` 10 | `text-[10px]` → `text-[11px]` (labels, counts, IDs, SHA-256 strings) | 0 elements under 11 px on all 26 routes | **Fixed** on the audited routes; regression test. About 25 further files still use 8 to 10 px classes (several legacy, some Codex-owned) |
| UI-15 | `pages/CaseWorkspacePage.tsx`, `ui.tsx`, `RiskExplainabilityPage.tsx` | `/risk`: 16 truncated blocker badges; `/cases`: filename cell; `/anatomy-studio`: 3 labels | Filenames wrap (`overflow-wrap:anywhere`, title kept); action cell `min-w-44`; new `Badge wrap` used for `/risk` blockers | `/risk` 0 truncated. `/cases`: 1 remaining is an audit-event JSON cell with a full-text title. `/anatomy-studio`: 3, Codex-owned | **Fixed** except `/anatomy-studio` (deferred) |
| UI-16 | `AppShell.tsx` | Phone case picker 68.6 px ("SYN"). **Cause:** `className="hidden sm:inline-flex"` lost to Button's own `inline-flex`, so "New case" still showed on phones | `max-sm:hidden` for New case; the theme toggle moves to Settings on phones; `title` on the picker | Picker 179 px at 390, 109 px at 320; no horizontal overflow | **Fixed**; regression test (≥ 120 px from 360 up, ≥ 100 px at 320) |

**Found by the new tests: page-level horizontal overflow of 184 px at 390 px on `/research/analytics`.**
- **Why it was missed:** the defect appears only once earlier specs have created evaluation runs, so the fresh-database audit missed it.
- **Cause:** a grid with no explicit column template let the 560 px minimum width of the evaluation-runs table widen the page.
- **Fix:** `grid-cols-1` (`minmax(0, 1fr)`) and `min-w-0` in `ResearchAnalyticsPage.tsx`. The table now scrolls inside its card.
- **Verification:** the full suite after the fix passes.

## Global checks after the fixes

- **Full browser suite (Edge):** **81 passed**, 1 skipped (the opt-in audit), 0 failed, in 10.2 min. That is the 75 earlier tests plus the 6 new layout tests.

- **Horizontal overflow:** page-level overflow is 0 on all 26 routes at 1440, 1280, 390 and 320 px, and on 5 routes at 768 px, at 1440×640, in dark theme and at 125 % text.
- **Headings:** exactly one h1 on every route at every size checked.
- **Console:** one console error at baseline and after: a 401 on the first load of `/`, from the session-cookie probe before the bearer token applies. It is unchanged by this work and is a separate item.
- **Preserved:** semantic tokens, Tailwind v4 layers, focus-visible, reduced motion, research disclaimers, Unavailable and hatched states, the 3D viewport.

## Not done, and why

- **UI-08 and UI-13:** files Codex owns (handover required).
- **UI-09:** nested-border reduction in the `/universal` right column. *Done 28 Nov (below).*
- **UI-14:** the remaining 8 to 10 px classes outside the audited routes. *Done 28 Nov for live editable files (below).*

## Update on 28 November: shared text-size token, fewer nested boxes on /universal

**Shared token.**

- `index.css` defines `--text-2xs: 0.6875rem` (11 px), so `text-2xs` is the workspace's smallest size. It sets size only, like the `text-[11px]` it replaces. The built CSS rule is `.text-2xs{font-size:.6875rem}`; being rem, it also scales with the reader's browser text size, which `11px` did not.
- 298 uses of `text-[11px]` were replaced in 64 files. The 99 that remain are in 9 files with Codex's uncommitted work (ResearchModelPanel, UniversalStructureBrowser, ChestRadiographPanel, charts, AnatomyStudioPage, DatasetRegistryPage, MultimodalPage, PrognosisStudioPage, ValidationCenterPage). Those need a handover.

**Raised to 11 px.** The 8–10 px text in 8 live components was raised:

- LandmarkManifestPanel, CompletionResearchPanel, ProcessingDiagnostics, TemporalImageComparison, TrustEvidencePanel, UniversalImagingWorkbench and VideoFramePanel.
- SignalRecordingPanel's SVG channel labels. These went to 11 user units; the unit line moved 1 unit down so the two lines don't touch.

**Not raised.** These unused legacy components (zero imports) keep their small text pending a removal decision: AnatomicalViewer, Header, MultimodalFusionPanel, ReportConcordancePanel, TimelineForecastingPanel, CaseHeader, CaseManagementView, DashboardView, EcgAnalysisView, HumanReviewPanel, IeeeValidationView, LongitudinalComparisonView, ReportNlpView, Sidebar and UserManagementView.

**`/universal` boxes (UI-09).**

- The case-panel tab bar is a row with a bottom rule instead of a bordered box.
- The ICD-10-CM reference notice has a single left rule instead of a box, with its text unchanged.
- The selection status inside "One case, synchronized evidence" and the model tiles inside the capability card are tinted instead of bordered boxes inside bordered cards.
- Kept: the warning-bordered conflict boxes, every badge and notice, and the export action. Phone page height went from 5,575 to 5,520 px.

**Evidence.** Screenshots are synthetic, local and git-ignored: 26 routes × 3 viewports in `artifacts/ui-remediation-2026-11-27/before-typography-2026-11-28` and `after-typography-2026-11-28`, with crops in `typography-2026-11-28-diff-crops`.

- **Pixel comparison, header masked (it shows each run's random synthetic case ID):** 54 of 78 screenshots are identical.
- **The other 24:** `/universal` changed as intended. On `/cases`, `/`, `/reports`, `/research/analytics`, `/research/organ-coverage`, `/settings` and `/upload` the differences are run-specific values only (synthetic case name, timestamps, encryption key id), checked visually.
- **Follow-up fix:** a `max-w-prose` first added to the notice made its heading wrap and was removed. The final source passes `ui-layout.spec`.

**Tests.** `ui-layout.spec.mjs`: 7/7 pass, including the new "universal workspace: fewer nested boxes, every notice kept (UI-09)". It asserts the tab bar and notice are not boxed, the model tiles are not bordered, and the safety badges and export action are visible. `typecheck` passes, `lint` shows the 5 known warnings, `test:runtime` passes 21/21 and the build passes.

**Not done.**

- The state-dependent components raised to 11 px (for example the signal traces and the video frame panel) appear in none of the 26 route screenshots, so they have no before/after image.
- UI-08, UI-13 and the Codex-owned 11 px classes still wait for a handover.
- **Accessibility:** no automated audit beyond these geometry checks; an axe-core run would need a new dependency, which was not requested.
- **Mobile:** tested by emulation only, with no physical device.
