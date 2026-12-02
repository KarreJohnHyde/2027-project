# Independent review of MedTwin 2.0 P0-1

Reviewed on 21 November 2026, attempt 3, under owner decision 6. **Overall: CHANGES_REQUIRED. P0-2 proposal: CHANGES_REQUIRED before implementation.** The frozen results are largely corroborated, but the GPU guard and source verifier have reproducible defects. This review does not promote a model or gate.

I read `CODEX_REVIEW_BRIEF_P0-1.md` first, followed by `P0-1_EXECUTION_REPORT.md`. Attempt 2 supplied three readable JavaScript audit scripts; I copied them into `artifacts/review-codex-2026-11-21/attempt3/`, inspected them, adjusted their output paths and test selection, and reran them. No result from attempt 2 is treated as fresh evidence.

## Scope, environment and command record

Fresh evidence is under `artifacts/review-codex-2026-11-21/attempt3/`, abbreviated **R** below. Every Python invocation used `D:\project\.cache\codex-python312\python.exe` (**PY**), Python 3.12.10. Commands ran from `D:\project` with `CUDA_VISIBLE_DEVICES=-1`. Test subprocesses also had `ENVIRONMENT=test`, `SECRET_KEY=ci-only-secret-key-not-for-deployment`, `DEV_SEED_ENABLED=false`, bytecode disabled, temporary storage under R, and `-p no:cacheprovider --basetemp <directory under R>`. CPU thread counts were bounded. The command harness and each `*-command.json` contain the expanded subprocess arguments and actual exit code.

I did not access private folders, read the development database or uploads, change protected artifacts or attributes, install/download anything, mutate Git history, or start an app/server. One native suspension check used a harmless CPU heartbeat child created by this review; it was resumed, terminated and reaped by its parent. No existing process was signalled. The remainder of the GPU control checks used mocks.

| ID | Command executed | Exit code / fresh result |
| --- | --- | --- |
| C1 | PowerShell `Get-Content` of the brief, report, runner, reconciliation, scorer, proposal and specified implementation files; targeted `rg` and `git diff a8d475e2ff^ a8d475e2ff -- <reviewed paths>` | Successful reads/diffs: 0. Some exploratory searches named nonexistent files; those were corrected and supply no review evidence. |
| C2 | PowerShell index iteration with `Get-FileHash -Algorithm SHA256`; later `& PY -B R/recheck_hashes.py` | 0 both times; 43/43 hashes and sizes match. |
| C3 | `git rev-parse HEAD`; `git status --short`; `git diff --name-only a8d475e2ff HEAD`; `git diff --stat a8d475e2ff HEAD` | 0; HEAD `c5f7c3111ab63592d21d791eabe6f69c519c2243`; six committed documentation paths. Git emitted denied-access warnings for its configured global ignore file. |
| C4 | `node R/independent-checks.cjs` | 0; step/checksum, source inventory and JUnit audits. |
| C5 | `& PY -B R/commit_equivalence.py` | 0; all 1,725 manifest files correspond to the recorded commit. |
| C6 | `& PY -B R/run_checks.py packages` | Harness 0; individual verifier exits below are authoritative. |
| C6a | `PY -B scripts/evidence_packages.py verify-current --package artifacts/evidence/p0-1-2026-11-20/package --output R/verify-current.json` | **1**, `CURRENT_SOURCE_MISMATCH`; two finding types, three listed source mismatches. |
| C6b | `PY -B scripts/evidence_packages.py verify-historical --package artifacts/universal-2026-11-13 --output R/verify-historical-universal.json` | **2**, `HISTORICAL_REPRODUCTION_UNAVAILABLE`. |
| C6c | Same command for `artifacts/completion-2026-11-13`, output `R/verify-historical-completion.json` | **1**, `HISTORICAL_EVIDENCE_MODIFIED`. |
| C6d | Same command for `artifacts/review-2026-11-13`, output `R/verify-historical-review.json` | **2**, `HISTORICAL_REPRODUCTION_UNAVAILABLE`. |
| C7 | `& PY -B R/run_checks.py sample` | **1**; 91 passed, 1 failed, 2 skipped. All 94 exact selected IDs and expanded pytest arguments are saved. |
| C8 | `& PY -B R/run_checks.py photo` | 0; the failed report-photo test passes alone, with a diagnostic plugin recording HTTP 201. |
| C9 | `& PY -B R/run_checks.py sample-diagnostic` | 0; same 94 IDs, 92 passed, 2 skipped. Diagnostic plugin records HTTP 201 for the photo job. |
| C10 | `node R/registry-audit.cjs`; `node R/polyp-input-audit.cjs` | 0 each; independent registry and scorer-input audits. |
| C11 | `& PY -B R/run_checks.py reconciliation` | 0; output matches the frozen reconciliation exactly. |
| C12 | `& PY -B R/run_checks.py polyp` | 0; output matches the frozen comparison exactly. |
| C13 | `& PY -B R/run_checks.py probes` | 0; synthetic package, mocked guard and NLP invariants reproduced the observations below. |
| C14 | `& PY -B R/run_checks.py suspend` | 0; native Windows suspension semantics confirmed on the review-owned CPU child. |
| C15 | `& PY -B R/run_checks.py final-audit` | 0; XML parsing, historical comparison, evaluation bindings, reconciliation and polyp comparisons. |
| C16 | `Get-FileHash` and a PY stdin script computing raw/LF/CRLF hashes and line count of `supplement/installed-packages.txt` | 0; 290 lines; the report's `6751464b...` prefix matches the LF-normalized content. |

`run_checks.py` invokes the existing scorer and reconciliation through copies whose **output assignment alone** is changed to R. Their original output files remain untouched. The command JSON files disambiguate harness success from verifier/test success.

## Frozen evidence — AGREES

Commands C2, exit 0. Index SHA-256 is exactly `9df22e3b1f97dc2bedca5c69ab2b21c3a496a38e13264c45f4d678886a9d7a39`. Every one of its 43 entries matches both hash and size, before and after review. There is no indexed-file mismatch. See `frozen-hashes.json` and `post-review-frozen-hashes.json`.

The supplement is explicitly outside that index. Its raw CRLF hash is `6d5bdd2c69fe0845087f556182aa4db68f878a17a2d3f21d21f4c4ee0e1d9c09`; its LF hash is `6751464b5c27011982bddb6f3ed7b13a7338ad3a09a862c03631f648894296c2`. This explains the report's abbreviated hash without alleging modification. I did not establish historical package installation dates.

## 1. Runner — DISAGREES with the full preservation/integrity claim

Commands C1-C5, C15-C16, exit 0 for the decisive checks.

**Source identity: AGREES.** The runner refuses the wrong HEAD or unexpected dirty paths, stashes the specified plan documents, checks for a clean tree before execution, records the post-test tree and restores the documents. The manifest records clean source at `a8d475e2ff8cbb74a756e64c4d5323c7c426d9e9`; its complete 1,725-path inventory matches that commit. Independent comparison found 1,294 exact Git blob matches, 400 CRLF checkout matches, 22 Git LFS object-ID matches and nine mixed-line-ending checkout matches, with no unresolved difference. The preliminary raw-blob mismatches in `final-audit.json` are resolved by `commit-equivalence.json`; they are not source drift. Historical cleanliness is supported by these records, rather than independently observed at the original execution time.

**Step records: AGREES.** All ten `test-record.json` step hashes match their actual logs, and recorded exits/timings agree with the runner log. The frozen XML contains 2,783 passing and five skipped tests, no failures/errors. Browser output records 65 passes. These are validations of frozen records; I did not rerun the browser, frontend build, Docker deployment or online scans.

**D1 — P2, upload preservation is metadata-only.** `artifacts/evidence/p0-1-2026-11-20/run/p0_1_run.py:74` stores only size and `mtime_ns` at line 79. It never hashes upload content. The assertion that no stored upload changed is stronger than this comparison establishes: equal-size content with unchanged timestamps would be invisible. The report also says only hashes were stored, which is inaccurate for this snapshot. Correct the claim and use content hashes in a future preservation run; do not rewrite this frozen evidence.

The database row-multiset hashing and checkpoint hashing are reasonable for their stated comparisons. The counts-only record shows one removed/added row only in `worker_instances`, and unchanged user-facing table multisets; 37 checkpoint hashes match. However, database reads do not explicitly hold one transaction across all tables, so they do not establish an atomic database-wide snapshot under concurrent writes. **NOT_CHECKED:** I did not reopen current user data or independently recreate the original before/after snapshots. The machine and active jobs have since restarted.

**D2 — P2, `SHA256SUMS` has a stale `runner.log` hash.** `p0_1_run.py:251` hashes files before `log("done")` at line 254. Of 24 checksum entries, 23 match and `runner.log` does not. Removing exactly the final `done` line reproduces the recorded digest. This is an ordering bug, not evidence of tampering; the later frozen index correctly hashes the final log. Future runners must finish writing before hashing, with a new correction record for this run.

**D3 — P2, failed environment capture is silently discarded.** `p0_1_run.py:155` takes only stdout from `pip freeze`, ignoring exit status/stderr; line 165 consequently records an empty package list. The 290-line later supplement helps, but is outside the frozen index and is not a successful in-run environment capture. Future runners should use installed-package metadata, record command failures and freeze that metadata with the run.

## 2. Evidence package — DISAGREES with the required complete mismatch list

Commands C3-C6 and C13, exits as tabulated. Historical verdict comparison C15 exits 0.

The committed diff is documentation only, consisting of these six Markdown files:

- `docs/implementation/2026-11-19/CLAUDE_TAKEOVER_LEDGER.md`
- `docs/implementation/2026-11-20/CODEX_REVIEW_BRIEF_P0-1.md`
- `docs/implementation/2026-11-20/P0-1_EXECUTION_REPORT.md`
- `docs/implementation/2026-11-20/P0-2_MODALITY_GATE_PROPOSAL.md`
- `docs/implementation/2026-11-20/P0_IMPLEMENTATION_PLAN.md`
- `docs/validation/protocols/evidence/owner-decisions-2026-11-20.md`

Fresh `verify-current` returns exactly the expected two **finding types**, `CURRENT_SOURCE_MISMATCH` and `SOURCE_REVISION_ADVANCED`, but does **not** list all changed paths. It lists only the ledger, owner decisions and the owner's uncommitted `docs/validation/protocols/evidence/ocr-candidate-v1-results-2026-11-20.md`. That OCR change was left alone. The four newly committed documents above are absent from its mismatch list. An existing untracked `.claude/` directory is also visible to Git; I did not inspect it, and the verifier does not account for it.

**D4 — P1, current-source verification omits added source files.** `scripts/evidence_packages.py:372` iterates only the old manifest inventory. It never compares the current tracked-file set or checks current dirty/untracked source. My isolated synthetic probe adds `added.py` after building a package and still obtains `CURRENT_PACKAGE_VERIFIED` with no findings. It uses mocked Git responses and makes no commit. Fix inventory comparison, including additions/deletions and current source state, and add regression coverage. The brief's promised exact path list cannot be confirmed with this implementation.

Otherwise the current package has no modified/missing test evidence, no changed historical evaluation among 112 references, no registry change, and no checkpoint change; 37 checkpoints match. Its frozen original verification legitimately records no findings at the original source state.

**D5 — P2, known evidence-date defect CONFIRMED.** `scripts/evidence_packages.py:329` sets `NEW_EXECUTION_2026_11_15` regardless of package date. The fresh synthetic build reproduces it. P0-1 has zero `new_executions`, so this did not mislabel a copied P0-1 file. Use package/run provenance for future labels and test it without changing historical packages.

**Historical packages: AGREES.** Fresh statuses, finding lists and state counts match the frozen re-verifications for all three 13 November packages. Nonzero exits are their existing adverse verdicts, not passes. No historical package was modified.

## 3. Tests and comparison — AGREES on counts; fresh reproduction has qualifications

Commands C4, C7-C9 and C15; actual exits 0, 1, 0, 0 and 0 respectively.

I independently selected 94 exact IDs covering report-photo intake/extraction, clinical NLP adapters, managed upload reads, segmenter serving/TTA and GPU decisions. The selection also includes **every failure** in the earlier and frozen XML files: the sole earlier failure is `backend/tests/test_postgres_smoke.py::test_two_instances_share_one_postgres_database`. IDs are in `selected-test-ids.json`.

- Initial fresh run: **91 passed, one failed, two skipped**, exit 1. The report-photo OCR/masking workflow expected HTTP 201 for its analysis job and received 409 at `backend/tests/test_report_photo_intake.py:85`.
- The failing test rerun alone: **one passed**, exit 0.
- Same complete 94-ID selection rerun with response diagnostics: **92 passed, two skipped**, exit 0.

The initial failure is retained. Its response body was not captured, so its cause is **unresolved**; neither test-order interference nor a specific product defect has been proved. Inline capacity deferral can return 409 (`backend/app/routers/job_responses.py:9`), but assigning that cause to the first failure would be an inference. Do not describe the independent execution as an uninterrupted all-pass run.

**NOT_CHECKED / SKIPPED:** both PostgreSQL smoke tests skip because `MEDTWIN_TEST_POSTGRES_URL` is not set in this review's isolated test environment. In particular, the earlier failing test is selected but **not independently confirmed passing**. I neither created a database server nor connected to an existing live database. Other PostgreSQL variants and the entire full suite were not rerun.

Independent XML parsing confirms the frozen totals: backend 2,306 passed/five skipped; scripts 477 passed. The earlier suite has 2,300 passed/one failed/five skipped. No earlier ID is missing and no duplicate frozen ID exists. Exactly five backend IDs were added: two ResNet U-Net channel cases, unsupported architecture refusal, flip-TTA parity and unsupported-TTA refusal. The only earlier outcome change is the PostgreSQL two-instance test, failed to passed in the frozen records. That comparison agrees with the execution report.

## 4. Reconciliation — AGREES on actual findings; DISAGREES that the checks are exhaustive

Commands C10-C11 and C15, exit 0 each. Fresh reconciliation JSON equals the frozen JSON exactly: 47 entries, 37 checkpoints, 37 checkpoint hash matches, two issues. All named reports, cards, held-out prediction files and applicability references exist; 16 recorded applicability-reference hashes match.

**D6 — P2, two dataset tasks remain absent.** The reports for `brain_ct_rsna_ich_classifier` and `ecg_mitbih_beat_classifier` name `rsna-ich-slice-multilabel` and `mitbih-aami-beats`, respectively, neither present in `dataset_registry/tasks.json`. This independently confirms both reported gaps. Reconcile their rights, eligibility and task records in the planned P0-4 work; do not infer eligibility merely from a bundle's licence string.

Coverage limitation: `reconciliation/reconcile.py:38` checks report/card/prediction existence; lines 46-60 check report task and an optionally present dataset version. It does not comprehensively bind report model/checkpoint identity, prediction provenance, split identity and rights, nor compare every effective eligibility result. My additional report model-ID/dataset/checkpoint binding audit found **no actual binding mismatch**. Completeness therefore should be described narrowly, rather than inventing additional current corruptions.

The JavaScript audit flags raw `research_inference=true` versus effective `allowed=false` for the failed kidney model. **This is not a defect:** capability opt-in differs from permission to run; `research_gate` blocks its failed status and failed declared target. The frozen status record has those same blockers. I rejected this candidate finding after checking the semantics.

## 5. Polyp comparison — AGREES, within its stated scope

Commands C10, C12 and C15, exit 0 each. I verified 120 unique test image IDs, exactly the same saved-mask filenames in both arms, all 240 masks at 352 x 352, and all 120 reference-mask paths present inside the project before rescoring. No private path was followed.

The one scorer, nearest-neighbour reference resizing, foreground handling, per-image Dice and paired seeded 10,000-resample bootstrap reproduce the frozen JSON exactly:

| Space | Old Dice | New Dice | Difference | Image-bootstrap 95% interval |
| --- | --- | --- | --- | --- |
| Model resolution | 0.7679 | 0.8494 | 0.0815 | [0.0497, 0.1144] |
| Native resolution | 0.7678 | 0.8493 | 0.0815 | [0.0497, 0.1145] |

At model resolution the new arm wins on 95 images, loses on 24 and ties on one. Pairing preserves the correct within-image comparison. Without patient/procedure identifiers this is an **image-level** interval; correlated images could make it too narrow for a patient-level claim. The registry explicitly records unavailable patient IDs. This corroborates saved-mask scoring, not fresh checkpoint inference or an independent clinical comparison, and does not isolate architecture from the changed training recipe.

## 6. Risky changes at a8d475e2ff

Commands C1, C7-C9, C13-C14, with exits above. Only the requested high-risk paths and their necessary dependencies were reviewed; this is **NOT_CHECKED** for the remainder of the much larger commit.

**Photo-as-report intake and idempotency — AGREES for the tested contract.** `backend/app/routers/files.py:55` accepts explicit `REPORT`; lines 89-93 distinguish case/hash/modality for sequential idempotency. `backend/app/services/file_storage.py:219` restricts conversion to supported raster report formats and preserves the bytes. Replacement handling retains report reading. Fresh sequential intake and invalid-option tests pass. Concurrent multi-process idempotency was not independently exercised. The end-to-end OCR workflow has the transient failure recorded above.

**OCR context review — AGREES.** `backend/app/services/nlp_processor.py:650` returns unless certainty is `CERTAIN`, and only downgrades certainty/adds a review cue; it does not assign polarity. Extraction/secondary-model regressions pass, and eight direct polarity/certainty/fragment combinations preserve negation, temporality and experiencer. This tests software invariants on synthetic fixtures, not extraction accuracy on patient documents.

**TTA and ResNet U-Net — AGREES.** The branch at `backend/app/services/model_inference.py:348` constructs with `pretrained=False`, loads verified checkpoint bytes and avoids a weight download. Encoder feature stages and preprocessing agree with training. The `hflip` operation at line 675 matches `ml_training/segment.py:155`; CPU serving-logit parity for one/three channels, flip-mask parity and unsupported-mode/architecture refusal all pass. Actual GPU execution was not checked.

**Managed reads — AGREES for the covered confinement contract.** `backend/app/services/upload_store.py:55` checks resolved containment before materialization/streaming and refuses a final symlink. The fresh valid-path, outside-path, traversal and root-path cases pass. Native Windows junction/symlink adversarial races were not independently exercised; the frozen suite's two symlink skips remain skips.

**GPU pause/stop logic — DISAGREES.** Pure decision tests pass for temperature, hysteresis and VRAM. They do not exercise the combined control loop. Two independently reproduced defects require correction:

- **D7a — P1, overlapping pause reasons can strand a Windows job.** `ml_training/gpu_guard.py:129` suspends for heat even when duty pause already suspended it at line 143. Cooling suppresses its resume while `duty_paused` is true (line 136); duty resume at line 146 removes only one suspension. The mocked real control loop records `RUNNING` with one outstanding suspension. The native owned-child check independently confirms that two Windows suspensions need two resumes: heartbeat bytes stay at 6 after one resume and advance to 42 after the second. Use one physical suspension state derived from the union of pause reasons and test the interleavings.
- **D7b — P1, exceptions/interruption bypass child cleanup.** After spawning at `gpu_guard.py:110`, the monitoring loop at line 117 has no enclosing `try/finally`. A mocked `KeyboardInterrupt` after a heat suspension propagates with only `suspend` recorded: no resume, terminate or reap occurs. Resume/wait cleanup at line 154 is never reached. Add owned-process cleanup on interruption and monitor/write errors, retaining fault provenance. Process signalling also swallows `AccessDenied` at line 77, so state reporting should depend on confirmed outcomes. I did not interrupt or test-stop any live training job.

## 7. P0-2 proposal — DISAGREES with readiness for implementation

Commands C1 and C15, exit 0; source is the proposal and counts-only registry split metadata. No recogniser was trained and no gate was activated.

Validation-only threshold selection, frozen baselines, explicit refusal reasons, preserving existing refusals and separating synthetic stress tests are appropriate. Three protocol defects need resolution **before** the frozen protocol and implementation:

**D8a — P1, independence is asserted without an operational cross-source split audit.** Proposal lines 20-26 inherit source splits and call different sources independent. Registry records for Kvasir v2, GastroVision and Kvasir-SEG explicitly lack patient IDs; their near-duplicate grouping is within each source. A source name alone cannot establish cross-source independence. Freeze a source/role/exposure manifest; check exact and near duplicates across all training/calibration/evaluation sources and group transformed variants with originals; state unavailable patient/procedure separation honestly. Previously inspected OOD test sets are not newly blind evidence. Same-family external-source cases primarily test correct-family robustness and must be distinguished from wrong-declaration trials. Specify the model x declared family x actual family evaluation matrix and sample sizes.

**D8b — P1, the evaluation shortcut does not cover the proposed full gate or per-model acceptance.** At line 43, for fixed inputs with recogniser contradiction C and existing refusal B, the mathematics is valid: `P(B or C) >= P(C)` and `P(B or C) - P(B) = P(C and not B) <= P(C)`. No independence assumption is needed. But a recogniser rate below 95% is inconclusive about the combination, and these bounds are not measured combined rates/Wilson intervals. They must be labelled as bounds.

The proposal also adds quality refusals Q (lines 32-35). The complete upper bound is then `P(C or Q) <= P(C) + P(Q)`, not just `P(C)`. A synthetic 100-correct-input example with zero C and three new quality refusals violates the 2-percentage-point limit despite the recogniser-only bound being zero. Further, an aggregate family validation false-contradiction rate of 1% does not establish a 2-point test limit for every model/source within that family. Evaluate C and Q on each model's correctly specified test cohort, use the same input units as the hashed baseline, and cache per-image baseline decisions or run the full gate where bounds cannot settle acceptance. Specify threshold/tie rules, the validation selection criterion and the pass/fail versus inconclusive rule before looking at test results. Existing feature extraction need not be repeated where sufficient compatible per-image evidence is already frozen.

**D8c — P2, unknown-family outcomes and the family ontology are underspecified.** Line 25 asks whether unseen families return “not recognised”; lines 28-30 implement confident contradiction refusal with uncertain/uncovered fall-through. Logging `UNCERTAIN` is not a refusal and may permit prediction through a weak existing OOD reference. Freeze whether this is intentionally a contradiction-only gate, how unknown-family acceptance is scored and which outcomes actually suppress output. Define the mapping from every model declaration to the recogniser classes, including overlapping descriptions such as CT slice/head CT and blood-cell microscopy/malaria smear. Preserve the explicit research scope and never count an uncertain fall-through as successful refusal.

## Required changes and final verdicts

Resolve D7a-D7b in the guard and D4 in source verification, with targeted regression evidence from a new committed revision/package. Preserve the current frozen package. Correct the runner's preservation/checksum/environment claims and future tooling (D1-D3), fix the date label (D5), and retain the two task gaps (D6) as explicit unresolved P0-4 work until properly reconciled. Record and investigate the transient photo-test failure; obtain the PostgreSQL rerun in an authorized isolated environment before claiming independent coverage of that earlier failure. The existing online/deployment/toolchain and scientific holds remain open.

For P0-2, revise and freeze the independence audit, per-model full-gate evaluation/bound rules and refusal semantics (D8a-D8c) before implementation. Training, registration, activation and clinical claims are not authorized by this review.

**Overall P0-1 verdict: CHANGES_REQUIRED.**

**Separate P0-2 verdict: CHANGES_REQUIRED — the proposal may not proceed to implementation as written.**
