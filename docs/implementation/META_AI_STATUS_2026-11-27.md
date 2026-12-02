# META-01–14 status matrix · 27 November 2026, 00:50 IST (19:20 UTC on 26 Nov)

## Basis and legend

**Basis:**
- a read-only code audit on 26 Nov (Claude Code subagent; every status rests on code it read);
- Claude Code commits since then: `4dd8e89942`, `57de170e14`, `028200962b`, `b5b85fa833`, `2326db85a3`, `e620565178` (META-05 contracts and alignment API), `0ee8440b10` (META-03 fixed threshold grid and serving contract).

**Not checked:** "nv" means not verified. The frontend column was not inspected in this pass; several frontend files are in Codex's uncommitted tree.

**Legend:**
- **Y**: present and exercised by tests.
- **P**: partial.
- **N**: absent.
- **n/a**: does not apply.
- **Offline**: script or trainer code under `ml_training/` that the backend never imports.

**Rule:** a component is complete only when every column that applies is Y. Neither independent evaluation nor strict-target achievement exists for any component yet.

| ID | Architecture | Source | Offline | Runtime | API | Frontend | Deterministic tests | Learned model | Independent evaluation | Strict target | Main dependency |
|---|---|---|---|---|---|---|---|---|---|---|---|
| META-01 router | Y | Y | n/a | Y (`model_router.plan_upload`; OOD gate at execution) | Y | nv | Y | P (OOD references for some models) | N (no labelled routing/refusal benchmark) | not measured | Labelled routing and refusal benchmark |
| META-02 ensemble/stacking | P | P | Y (`skin_fusion_pilot`) | N | N | N | P (bootstrap and conformal tests `57de170e14`; stacking itself untested) | P (pilot only; gain CI includes zero) | N | not measured | Paired cohort; serving design |
| META-03 calibration/abstention | Y | Y (`calibration_service`, `calibration_artifacts`) | Y (trainers fit temperature/Platt) | **Y** for semantics: every stored inference output carries a `confidence_contract` (score kind per output type, raw logits for classification, validation-chosen thresholds, uncertainty NOT_QUANTIFIED, values_changed false); an approved matching artifact is reported beside the stored score, never replacing it (`85ce917c4f`). **P** for calibrated serving: no approved artifact exists, so every contract reads UNAVAILABLE | P | **Y** (`ConfidenceSemantics` in finding cards and alignment, `14adfffed9`; the research-model panel is Codex-owned) | Y (10 threshold/calibration + 14 lifecycle/serving + 6 ECE contract + boundary tests) | N (no evaluated artifact) | N | n/a | Per-model calibration and threshold splits, evaluation, owner approval; serving hook (Codex queue) |
| META-04 evidence graph | Y | Y | n/a | Y (rebuilt per request) | Y | nv | Y | n/a | N | n/a | Persistence, per-node versions, mask/ROI nodes (file is in Codex's tree) |
| META-05 fusion | Y (`fusion_layer`, `fusion_contracts`) | Y (typed `EvidenceItem`/`FusionQuery`, exclusion reasons, lineage) | Y | **Y** for deterministic alignment (`case_evidence_alignment`: concordant/conflicting/single-lineage, never a combined probability); learned fusion declines (`LEARNED_FUSION_MODELS` empty) | **Y** (`/cases/{id}/evidence-alignment`, read-only) | **Y** (`EvidenceAlignmentPanel` on /cases, `14adfffed9`; browser test) | Y (24) | P (ECG demographic fusion offline; gain CI crosses zero; none registered for serving) | N | not measured | Matched multimodal cohort with independent outcomes |
| META-06 copilot | Y | Y | n/a | Y | Y | nv | Y | n/a (local LLM optional, off by default) | N (no retrieval/citation benchmark) | not measured | Claim-level grounding check; guards that survive paraphrase |
| META-07 AutoML | P | P | Y (tabular grid) | N (research lab records receipts only) | P | nv | Y | P (tabular) | N | not measured | Bounded search loop for image models |
| META-08 transfer learning | P | Y (`clinical_bert`, `biomedbert_phase1`, `biomedbert_experimental`) | Y | P (opt-in experimental serving of the three frozen span candidates, `525992ff96`: off unless `MEDTWIN_BIOMEDBERT_EXPERIMENTAL=on`, hash-bound to the freeze records, spans without scores, replaces nothing; scope not served) | P (`GET /research/biomedbert/status`; researcher-only `POST /research/biomedbert/{task}/extract`) | N | Y (19 + Phase 1 suites) | P: Phase 1 development complete on 27 Nov (frozen-encoder probe heads, 4 tasks frozen; selection-split micro F1 0.759 NCBI, 0.836 BC5CDR, 0.831 BioScope cues; scope PCS 0.382; `6a353a4c85`) | P: held-out evaluated once per frozen candidate, owner-approved 27 Nov (`biomedbert-phase1-held-out-2026-11-27.md`): NCBI 0.777, BC5CDR 0.817, BioScope cues 0.854, scope token F1 0.922 and PCS 0.482. Literature corpora only, not clinical reports | not met (all four FAIL > 0.98) | Phase 2 protocol; clinical report data |
| META-09 drift/lifecycle | P | Y (`model_monitoring`, `model_lifecycle`, `model_governance_report`, backend `model_governance`) | Y | P (read-only status served from an offline snapshot written by `python -m ml_training.model_governance_report snapshot`; the backend never imports or reads the stores, restoring the rule that `e74a7a27b5` had broken; monitoring and lifecycle stay disabled by design, no store exists yet) | Y (`GET /models/{id}/governance`, read-only, reports snapshot age or NO_SNAPSHOT) | N | Y (4 + lifecycle/monitoring suites) | n/a | N | n/a | Live drift feed from served inference, enabled only on approval |
| META-10 forecast supervision | Y | Y (`forecast_supervisor`) | n/a | **Y** (`028200962b`) | **Y** (`/cases/{id}/forecast-supervision`) | **Y** (`ForecastSupervisionPanel` on /biomarkers, `7ed07592f7`; browser workflow test) | Y (25) | N (none registered; every forward request abstains) | N | n/a | Evaluated longitudinal model or baseline on real chronological data |
| META-11 simulation governance | Y | Y (+ `covariate_balance`, 28 Nov) | n/a | Y | Y | **Y** (balance table in Research Lab trial analyses; browser test at 1280/390/320 and dark) | Y (+14 balance, +1 route) | n/a | n/a | n/a | Propensity-model validation and an unmeasured-confounding assessment. Balance is a diagnostic only; the result stays an exploratory association |
| META-12 meta-evaluator | P | P (`universal_arena`, `strict_targets`) | n/a | Y | Y | nv | Y | n/a | N | n/a | Code-version comparison, leakage audit, reproducibility reruns |
| META-13 anatomical intelligence | P | P | n/a | Y (L1 only) | Y | nv | Y | n/a | N (synthetic registration only) | not measured | Real imaging with independent landmarks |
| META-14 explainability | P | P (Grad-CAM on one CXR model; mask overlay) | n/a | Y (those two) | Y | nv | Y | n/a | P (Grad-CAM peak inside NIH boxes 26 %, chance-adjusted figure shown) | not measured | Further methods only for compatible validated models; stability tests |

## Count

- **Complete** (all applicable columns Y apart from independent evaluation, which none has): META-01, META-06, META-11.
- **Runtime-connected since the audit:** META-10 (service, API and frontend), META-05 (deterministic alignment service, API and frontend; learned fusion declines).
- **Runtime semantics wired:** META-03 (confidence contract on every stored output, checked by 37 real-checkpoint tests; no approved calibration artifact exists, so nothing is calibrated). Frontend display of the contract is pending (`ResearchModelPanel` is Codex-owned).
- **Read-only runtime status added:** META-09 (governance status endpoint served from an offline snapshot; nothing enabled; the backend never reads the stores).
- **Experimental opt-in runtime:** META-08 (BiomedBERT Phase 1 span candidates; off by default, not validated, not promoted).
- **Still offline only:** META-02, META-07.
