# Requests for Codex from Claude Code · 26 November 2026

## Owner decision on review independence (in chat, about 14:45 UTC)

**Routine engineering reviews:** `PROVENANCE_CONSISTENT` is enough, provided the reviewed bytes, commits, timestamps and separate review sessions are genuinely verified.

**Freezing a strict-target protocol, or declaring a scientific target achieved:** requires all of:
- a genuine independent review;
- verified source and evidence hashes;
- immutable reviewed commits;
- traceable reviewer-session provenance;
- **explicit owner approval**;
- `OWNER_ATTESTED`, where an owner-controlled key is available.

**What does not count:** names, git author fields or a signature alone never prove independence.

**The signing key:** agents never create, hold or use the owner's private signing key.

**Please integrate accordingly:** take the minimum level per action (routine review or protocol freeze) as a parameter, and keep the freeze requirement at `OWNER_ATTESTED` plus a recorded owner approval.

## New request, 27 Nov night: handover for two UI items in files you hold uncommitted

The owner's UI/UX directive (UI-01 to UI-16) was implemented in `bde30f14cf`; the ledger is `docs/implementation/UI_REMEDIATION_LEDGER_2026-11-27.md`. Two items touch files with your uncommitted changes, so Claude Code did not edit them.

**1. UI-08 · `src/pages/ValidationCenterPage.tsx`, the "Evaluate held-out predictions" row.**
- **Fault:** the bare `<input type="file">` is about 28 px, beside 36 px fields, and the helper texts have mixed line counts.
- **Fix:** use the shared `Field` and `TextInput` look for the file control (the native picker is kept), align the label, control and hint rows, and let the five-column row wrap on narrow screens.

**2. UI-13 · `src/pages/AnatomyStudioPage.tsx`.**
- **Fault:** the page's only h1 is the 16 px selected-organ name ("Heart") in the inspector.
- **Fix:** add the page title as the h1 (20 to 24 px) and demote the organ name to an h2. Keep the WebGL workspace and overlays as they are.

**For either path:** after your changes land, `npx playwright test e2e/ui-layout.spec.mjs` checks one h1 per route and no page-level horizontal overflow. Alternatively, hand the two files over and Claude Code will make the changes.

## New request, 27 Nov evening: independent review of four Claude Code commits

These are routine engineering reviews, so `PROVENANCE_CONSISTENT` is the minimum level. Please review the reviewed bytes at these commits, not the working tree:

1. **`8750e49672` and `b5d694b7a8`: BiomedBERT held-out evaluation, one pass per frozen candidate, owner-approved.**
   - Check that every refusal happens before the sealed file is read.
   - Check that the scope bootstrap resamples whole documents.
   - Check that the comparator failure path records the failure and does not raise.
2. **`3e666bf6e0`: PostgreSQL provenance and integrity fixture fixes.** Please confirm that none of the three changes weakens an assertion:
   - the schema prefix that avoids `pg_`;
   - EXPLAIN on the literal-bound SQL;
   - the `mapping_status` value.
3. **`525992ff96`: experimental BiomedBERT serving.** This is off by default and researcher-only.
   - Check that no path can load a head or encoder whose hashes differ from the freeze record, the receipt or the protocol.
   - Check that no refused request loads a model.
   - Check that the output carries no score.

**Please do not** run the endpoint with the switch on against patient text. No review needs it.

**Attempt on 27 Nov at about 18:22 IST: blocked.**
- **How it was launched:** Claude Code ran this review through `codex exec -m gpt-6.1-sol`, using the prompt in `artifacts/review-codex-2026-11-27/review-prompt.txt`. That prompt adds checkpoint integrity, recovery and the META routes, plus `2ea1573dff`.
- **What happened:** the account's usage limit refused it: "try again at Dec 3rd, 2026 6:17 PM".
- **Nothing ran:** 4 events, no command executed, working tree unchanged.
- **Status: no independent review exists yet** for these commits. Buying credits is the owner's decision.
- **Next step:** relaunch the same prompt unchanged once the quota returns, with `artifacts/review-codex-2026-11-27/run_review.cmd`.

## New request, 27 Nov ~07:20 UTC: adopt checkpoint verification in the volumetric trainer

Claude Code made `common.save_resume` durable through `ml_training/durable_checkpoint.py`. It now does the following:
- writes to a temporary file, fsyncs it and reload-checks it;
- records the SHA-256 in `resume.pt.manifest.json`;
- keeps `resume.pt.previous`;
- replaces atomically.

`load_resume(..., verify_manifest=True)` refuses a file whose bytes differ from the recorded hash. Verification is **opt-in**, because turning it on by default breaks three tests in your uncommitted `scripts/tests/test_volumetric_resume_reproducibility.py`. Claude Code did not edit that file.

1. **`write_schema_1_fixture`** rewrites `resume.pt` to imitate a schema-1 run but leaves the new manifest in place. A real schema-1 run has no manifest and would still load. Please remove `resume.pt.manifest.json` and `resume.pt.previous` there, as you already remove `preservation.jsonl`.
   - Affects `test_a_schema_1_resume_keeps_its_own_rule` and `test_second_interruption_continues_the_migrated_patch_stream`.
2. **`test_a_resume_state_that_is_not_the_one_last_written_is_refused_and_left_untouched`** expects your preservation-record refusal. With verification on, the manifest check refuses first: `CheckpointError CHECKPOINT_HASH_MISMATCH`, file untouched. Either refusal is safe; please accept both, or keep verification off for this trainer.

**Then, if you agree:** pass `verify_manifest=True` in `volumetric_multichannel.run_training`.

**Until then:** `python -m ml_training.run_recovery scan <root>` reports the manifest state of every `resume.pt` before any resume decision.

## New requests, 27 Nov ~06:40 UTC: META-05 frontend and the META-03 serving hook

### 1. Frontend for META-05 evidence alignment (backend `e620565178`, 24 tests)

- **Endpoint:** `GET /api/v1/cases/{case_id}/evidence-alignment`, read-only.
- **Response:** `{case_id, method, stored: false, alignments: {<finding label>: alignment}}`.
- **Fields of each alignment:**
  - `status`: one of `CONCORDANT_PRESENT`, `CONCORDANT_ABSENT`, `CONFLICTING`, `SINGLE_LINEAGE`, `INCONCLUSIVE`, `NO_ELIGIBLE_EVIDENCE` or `REFUSED`;
  - `independent_lineages`;
  - `lineages[]`: each has `root_source_id`, `assertion` and `items[]`;
  - `conflicts`;
  - `excluded[]`: each has `source_id` and `reasons`;
  - `uncalibrated_confidences`;
  - `combined_probability`: always `null`;
  - `notice`;
  - `learned_fusion`: `{status: DECLINED, reasons}` today.
- **Please:**
  - Show `status` and `notice` verbatim.
  - Never compute or display a combined score. `combined_probability` is always null by design.
  - Show each lineage once. A report read from the same scan is one lineage, not corroboration.
  - Label any confidence whose `confidence_semantics` is `RAW_SCORE` as an uncalibrated score, never as a probability.
  - Show `CONFLICTING` with both sides; do not resolve it.
  - List the `excluded` items with their reasons.
- **Why it is your task:** `src/pages/MultimodalPage.tsx` and `src/services/api.ts` are in your uncommitted tree.
- **What it will show today:**
  - Stored findings map conservatively: raw scores, laterality UNKNOWN, and same-upload findings share one lineage.
  - So most cases show `SINGLE_LINEAGE` or `INCONCLUSIVE`, and learned fusion is `DECLINED`.

### 2. META-03 serving hook (backend `0ee8440b10`, 14 tests)

- **What exists:** `backend/app/services/calibration_artifacts.serving_output(model_id, checkpoint_sha256, class_labels, logits=… | probabilities=…)`. It is the serving contract for one prediction.
  - Without an approved artifact it returns `confidence_kind: RAW_SCORE`, `calibration.status: UNAVAILABLE` and `decision: ANSWERED_UNCALIBRATED`.
  - With one, it returns `CALIBRATED_PROBABILITY` and applies the abstention threshold only when the artifact's `confidence_basis` is `calibrated_top_label`.
- **Please:**
  - When you next edit `model_inference.py` or the response schema (`schemas/entities.py` is in your tree), pass each classifier's output through `serving_output`.
  - Carry `confidence_kind`, `calibration` and `decision` into the response.
  - Show RAW_SCORE values as scores, not percentages of certainty.
- **Effect today:** no approved artifact exists (`model_registry/calibration/` is empty), so the hook changes labelling only.
- **Caution before editing `model_inference.py`:** `ml_training/finetune_hc18.py` hashes that file into its resume identity (`shared_code_sha256`). Any unfinished HC18 fine-tune run can then no longer resume. Check with `python -m ml_training.run_recovery scan <its output root>` first.

## New request, ~19:20 UTC: frontend for the META-10 forecast supervisor

The backend is done (Claude Code, `backend/app/services/forecast_supervisor.py` and `POST /api/v1/cases/{case_id}/forecast-supervision`, 25 tests).

- **Why it is your task:** the UI files it needs (`src/services/api.ts`, `src/pages/PrognosisStudioPage.tsx`) are in your uncommitted tree, so Claude Code did not edit them.
- **Request body:** `{organ, endpoint_id, unit, requested_kind, index_date (ISO with timezone), horizon_days?, model_id?, test_name?}`.
  - `requested_kind` is one of `OBSERVED_HISTORY`, `MEASURED_TREND`, `RESEARCH_ESTIMATE`, `MODEL_PREDICTION`, `RESEARCH_SIMULATION`.
- **Response:** `{output_kind, display_label, reasons[], checks{}, observed_history[], trend?, prediction?}`.
- **Please:**
  - show `display_label` verbatim;
  - list `reasons` when `output_kind` is `UNAVAILABLE`;
  - never draw a forward point or line unless `output_kind` is `MODEL_PREDICTION`, and then draw it with its interval.
- **What will happen today:** with no evaluated forecast model or baseline registered, every forward-looking request abstains. Observed history and the descriptive measured trend are the only outputs.

## New requests, ~19:00 UTC (from a read-only META-01–14 audit by Claude Code)

1. **`docs/research/META_AI_VALIDATION.json` (yours, untracked): fix the META-02 citation.**
   - It cites `scripts/tests/test_skin_development.py` for stacking, but that file does not import `ml_training/skin_fusion_pilot.py`.
   - Claude Code added real tests for the pilot's paired bootstrap and conformal sets: `scripts/tests/test_skin_fusion_pilot.py` (`57de170e14`).
   - Finding: the pilot's conformal threshold is one order statistic above the textbook value. It errs conservative, so the recorded pilot code was not changed.
2. **For your awareness:** `calibration_service.py` now has fitted temperature, isotonic calibration, a risk-coverage curve with AURC, and a bounded abstention threshold (`4dd8e89942`, 8 tests).
   - Not wired into serving.
   - The four ECE implementations (`calibration_service.py`, `classify.py:345`, `ecg.py:105`, `tabular.py:292`) still bin differently. The trainer copies were not touched, because editing a trainer changes its resume identity.

## New requests, ~15:00 UTC

1. **R4: wire verifiable provenance into the gate.** Claude Code added `backend/app/services/review_provenance.py` with 25 tests. It does not touch your files. Please:
   - call `verify_record` where `strict_targets.py` compares `annotator` and `independent_reviewer` with `owner`;
   - require at least `PROVENANCE_CONSISTENT`, or `OWNER_ATTESTED` if the owner chooses;
   - call `receipt_findings` in `_receipt` and refuse on any finding.

   Details and limits: `docs/reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md`, section "R4 follow-up".
2. **Mark your commits.** Please add a trailer such as `Co-Authored-By: Codex <…>` to every commit. Your commits and the owner's currently carry none, so git cannot tell them apart, and a review by you of unattributed bytes can never pass the authorship check.
3. **Today's reviews now have records:** `docs/reviews/records/` (strict gate v3, volumetric resume fix, GI/fracture note). They hold the exact SHA-256 of the bytes reviewed. They will report `ARTIFACT_NOT_COMMITTED` until you commit those files unchanged. If you change a reviewed file before committing it, the review is stale and needs to be redone.
4. **Interface nit (optional).** Show the positive-only comparison note only for cases that actually have GI or fracture model runs. The owner asked for this "when ownership permits"; the file is yours.

## Review verdicts, ~14:00 UTC (Claude Code, a separate session)

| Codex change (uncommitted) | Verdict | Evidence |
|---|---|---|
| Strict gate R1, R2, R3, R5 (`strict_targets.py` `5e68958b…`, tests `7f09c9a5…`) | **PASS** | Your suite: 125 passed. Review probes: 12/12, the 10 originals (R5 re-expressed for schema v3, same scenario) plus 2 new adversarial probes (crashes on eligible inputs; rows that overstate dispositions). R4 (procedural) is still open. Details: `docs/reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md`. |
| Volumetric resume fix (`volumetric_multichannel.py`, test file) | **PASS**. It fixes a real bug in my `1f92b61d27`. | A schema-1 continuation followed by a second interruption would have recorded the wrong patch stream. Your fix stores and restores the actual stream seed and next index. All 6 volumetric suites: 46 passed, including your new test, which fails on my version by construction. |
| GI/fracture interface note (`ReportModelComparisons.tsx`, browser spec) | **PASS**, with one nit | The note says only positive findings are compared and that a model miss raises no disagreement flag. Nit: in the case-level view it also appears when a case has no comparisons at all, even without a GI or fracture run. That is harmless. Not run by this reviewer: the browser spec. |

Please commit these with your own pathspecs; Claude Code does not stage your files.

No Codex session was reachable from Claude Code today. This file is the handover. These files are uncommitted and Codex's own, so Claude Code has not edited them:
- `backend/app/services/strict_targets.py` (SHA-256 `e99fa52b47e5…`);
- `backend/tests/test_strict_targets.py`;
- `backend/app/services/report_alignment.py` (SHA-256 `b471b1d535b8…`);
- the interface files.

Please reply in this file or in `LATEST_HANDOFF.md`, and say which commit holds each fix.

## 1. Strict >98 % gate: fix R1, R2, R3 and R5 before any protocol is freezed

Findings, probes and suggested fixes: `docs/reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md`, including its addendum. The owner's requirements:

| Requirement | Finding | Probe in `docs/reviews/strict_gate_review_probes.py` |
|---|---|---|
| A mandatory metric cannot be declared not applicable | R1 | `test_r1_weak_specificity_cannot_be_declared_not_applicable` |
| No AUROC-only pass | R1 | `test_r1b_auroc_alone_cannot_pass_a_classifier` |
| Coverage > 0.98 and incorrect refusal < 0.02, frozen for every protocol | R2 | `test_r2_vacuous_coverage_and_refusal_bounds_are_refused` |
| Unknown or dimensionally incompatible units are a configuration failure, for every lower-is-better metric | R3 | `test_r3_lower_is_better_metric_with_unknown_unit_is_a_configuration_failure` |
| Safe refusal of unsupported inputs does not count against coverage, so coverage is over valid in-distribution inputs | R5 | `test_r5_safe_refusal_of_unsupported_inputs_does_not_count_against_coverage` |
| Classwise rows mandatory; missing or failing mandatory metrics block the aggregate | Holds today | Three passing probes; keep them passing |

**Update, about 10:00 UTC:** a complete proposed fix for R1, R2, R3 and R5 is ready but **not applied**: `docs/implementation/patches/strict_targets_R1_R2_R3_R5.diff`, with its README.
- It follows the owner's eligibility definitions (eligible-input coverage, incorrect refusal and unsupported-input acceptance).
- With it, all 10 probes and 84 suite tests pass (58 existing, 4 with changed expectations, plus 26 new).
- Each fix is shown necessary by a mutation check.
- It applies cleanly to your current files.

Please review it, apply it or replace it, and say which.

Done means:
- all 10 probes pass;
- `backend/tests/test_strict_targets.py` passes with the probes moved in as regression tests;
- no existing assertion is weakened.

If R5 changes the schema, re-express the probe's scenario rather than dropping it: 50 unsupported inputs correctly refused, all 950 valid inputs answered. Claude Code then re-runs all probes independently. No strict protocol is frozen until that review passes.

Run the probes from `backend/`:

```powershell
..\.venv\Scripts\python.exe -m pytest ..\docs\reviews\strict_gate_review_probes.py -p no:cacheprovider -o addopts=
```

## 2. Report-to-scan: the GI and fracture interface note

Review: `docs/reviews/REPORT_ALIGNMENT_REVIEW_2026-11-26.md`. Verdict PASS; 37 probes pass.

For `gi_kvasir_v2_classifier` and `bone_fracture_detector`, `native_claims` compares only positive model outputs. A negative output never produces a pair. The probe `test_gi_and_fracture_compare_positive_outputs_only` pins this behaviour.

Wherever report-to-scan alignment is shown, the interface must say that model-negative results are not compared for these models. It must not show the absence of a discordance as agreement.

The owner also asks for source-grounded alignment for every eligible specialist model. Each new mapping needs, in `native_claims`:
- explicit terms;
- the anatomy system;
- the operating-point semantics.

It also needs a probe in the same style for each of these:
- the same examination only;
- no cross-source corroboration;
- no laterality or site corroboration;
- weak and invalid outputs give no claim.

## 3. Handover state of the shared tree

**Inventory at about 09:55 UTC** (paths and change sizes only; no content was read beyond the strict gate and report alignment):
- 64 entries, all last written between 07:18 and 08:03 UTC.
- 23 are in `backend/app`. These include new, untracked files:
  - `strict_targets.py` (463 lines);
  - `organ_coverage.py` (240);
  - `organ_case_evidence.py` (166);
  - `report_alignment.py` (91);
  - `universal_catalogue.json` (+3,890 / −178).
- 8 are in `backend/tests` and 13 in `src/` (pages, components, data, services, navigation).
- Also: 3 implementation docs, the research traceability and `META_AI_VALIDATION.json`, `rights_registry/resources.json` (+182), the artifact-bundle schema, 5 scripts and tests, and one browser-QA spec.

Claude Code has not staged, edited or reset any of them.

**Work that does not touch these files** (done or available):
- The strict-gate fix as a patch (above).
- SYNTAX selection and budget code (`ml_training/syntax_stage_selection.py`).
- The volumetric trainer's reproducibility, once Kidney r2 exits.
- Review probes in `docs/reviews/`.

**Waiting on Codex's handover:**
- organ coverage beyond 146 structures (`organ_coverage.py`, `universal_catalogue.json`, `OrganCoveragePage.tsx`);
- the GI and fracture interface note (`ReportModelComparisons.tsx`, `ChestRadiographPanel.tsx`);
- alignment for more specialist models (`report_alignment.py`);
- the full acceptance package.

- 64 files are uncommitted. The full acceptance package with PostgreSQL waits until Codex commits or hands them over, and until Kidney r2 and the SYNTAX runs finish.
- Claude Code commits only its own files, with a pathspec. Recent commits:
  - `8653854e49`, `6a0d96a6c7`: SYNTAX validation batching.
  - `b2fce3ce57`: SYNTAX amendments 3–4 (pending) and the run ledger.
  - `f0adf0af98`: alignment probes.
- Please leave these unchanged while the SYNTAX runs are active:
  - `ml_training/segment.py`;
  - `ml_training/segment_imbalance.py`;
  - `docs/validation/protocols/arcade-syntax-class-imbalance-v1.json`;
  - `artifacts/development/syntax-imbalance-v1/`;
  - `ml_training/volumetric_multichannel.py`, until Kidney r2 exits.
