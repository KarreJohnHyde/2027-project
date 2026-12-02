# Score semantics in the UI, reports and exports: audit and decisions · 28 November 2026

## Why finding cards used to say "Withheld"

- **Where it came from:** the text "Withheld — no calibrated model" was introduced in the first MedTwin 2.0 frontend commit, `3aee888d86` (24 Oct 2026). It showed a confidence only when a finding carried a calibrated value, and nothing otherwise.
- **No rule required it.** Git history and the directives contain no authorization, privacy or governance rule requiring raw scores to be hidden.
- **The directives ask for the opposite:** `docs/directives/MASTER_DIRECTIVE_2026-11-17.md`, line 69: "Display source ID, model ID, hash, confidence *calibration* …". Line 39 forbids fabricated confidence.
- **Raw scores were already visible:** the API returns `raw_confidence` to authorized users, and `TrustEvidencePanel` already showed a labelled "Raw model score".
- **Decision:** the stored score is shown with its meaning, as a plain decimal labelled by kind, never as a percentage and never as "confidence". No score that the API withholds is exposed.

## Historical records

- **What counts as score semantics:** a finding's META-03 `confidence_contract` (stored since `85ce917c4f`) is the only source.
- **Older findings:** a finding stored before that, with a score, is shown and exported as **"Score meaning not recorded"** (`score_kind: UNKNOWN`, `score_semantics_recorded: false`). It is never given an inferred meaning.
- **Calibrated values:** a calibrated value is shown only when the contract says calibration was applied. Every backend producer stores `calibrated_confidence = None` today.

## Where it now appears

| Surface | How |
|---|---|
| Finding cards (/cases) | `ConfidenceSemantics` |
| Evidence alignment (/cases) | `ConfidenceSemantics`, per lineage item |
| Printed report (/reports) | the original-finding line gives each finding's score meaning in words |
| JSON export | new `finding_score_semantics` section, schema `medtwin-evidence-export-4.1.0`, an additive change: one record per finding with the stored score (copied unchanged), kind, whether semantics were recorded, meaning, basis, calibration status, reason and artifact version, calibrated probability (only if applied), abstention, model id and checkpoint |

## Not yet covered

- **Research model panel** (`ResearchModelPanel`): Codex-owned; a handover is needed.
- **Model Arena and Validation Center:** these show evaluation metrics, not per-finding scores; no change was needed.
- **CSV exports:** none carry per-finding scores today.
- **Dead code: removed on 28 November with the owner's approval.** See below.

## Removal of `src/lib/analysis.ts`

**Why it was removed.** `analyzeReport` and `compareReports` produced an artificial "extractionConfidence" of `Math.min(96, 62 + …)`. That is a heuristic presented as a confidence, which the binding rule forbids ("never create artificial … confidence values").

**Checks before deleting it:**

- **Unused.** Nothing imports it: no static or dynamic import, re-export, test, build configuration or document. The only mention was the bullet above.
- **Not owned by anyone else.** It was unchanged since the baseline commit `bfb798878f`, and Codex has no uncommitted work on it.

**After deleting it:** `npm run typecheck` passes, `npm run lint` passes (the same 5 known warnings), `npm run build:check` passes and `npm run test:runtime` passes 21 of 21.

## Audit for other fabricated outputs (28 November)

Searched `src/` and `backend/app/` for random confidence values, hard-coded accuracy, artificial risk, unsupported probabilities, placeholder predictions, invented forecasts and simulated findings. **`analysis.ts` was the only fabricated output.**

| Finding | Verdict |
| --- | --- |
| `Math.random` in `CreateCaseModal` | A pseudonymous case-ID suffix, not a clinical value. The component is imported nowhere. |
| `Math.random` in `ThreeCanvas` | Decorative background particles. The component is imported nowhere. |
| "95%" strings | Confidence-interval labels on computed bootstrap intervals. |
| Backend random number generators | Fixed-seed bootstrap resampling for intervals, which is reproducible. |
| Labelled synthetic fixtures (demo documents, e2e fixtures) | Valid labelled synthetic test material. Kept. |

**Unused legacy components (0 references, kept and not deleted):** ThreeCanvas, CreateCaseModal, DashboardView, CaseHeader, CaseManagementView, UserManagementView, ReportNlpView, LongitudinalComparisonView, IeeeValidationView, EcgAnalysisView and HumanReviewPanel. Removing them needs a separate decision.
