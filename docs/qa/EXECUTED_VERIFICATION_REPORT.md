# Executed verification report: HEAD d1e58829c2 (22 November 2026)

## Run

| Item | Value |
|---|---|
| Command | `python scripts/run_verification_package.py --out artifacts/evidence/p0-round3-verification-2026-11-22-d1e58829c2 --set-aside docs/validation/protocols/evidence/ocr-candidate-v1-results-2026-11-20.md` |
| Commit | `d1e58829c26a581a2d952887dea2730eba396e49`. The tree was clean apart from the set-aside file, which was stashed and then restored byte-identical. |
| Host | Windows 11; 16 logical CPUs; 23.4 GiB RAM; RTX 5060 Laptop (CUDA hidden during tests); PostgreSQL test container reachable on 127.0.0.1:55439 |
| Concurrent load | GPU polyp v2 rerun2 under the guard; CPU pancreas trainer; Docker dev stack. Available RAM fell to 0.1–0.7 GiB at times. |
| Started and finished | 09:06:51 to 10:15:52 UTC |
| Runner exit | **1**, because the core suite failed. Every other step passed. |

## Steps

| Step | Exit | Duration | Result |
|---|---|---|---|
| core-python (`backend/tests`, `scripts/tests`) | 1 | 3,399 s | **9 failed, 2,845 passed, 5 skipped**, 10 subtests passed |
| frontend-check | 0 | 39 s | |
| anatomy-assets | 0 | 1.6 s | |
| runtime | 0 | 1.7 s | |
| surface-bounds | 0 | 0.4 s | |
| build-check | 0 | 3.8 s | |
| browser-regression (Playwright, Edge) | 0 | 683 s | **65 passed** |
| compose-config | 0 | 0.3 s | |
| compose-config-hardened | 0 | 0.3 s | |
| compose-profiles | 0 | 0.8 s | |

**Package:** built and verified (`verify_exit 0`); its commit equals HEAD; `SHA256SUMS` SHA-256 `96aee904b6f20ca7…`.

**Preservation passed:**
- database integrity `ok` before and after; schema unchanged;
- 835 rows before and after, none removed or changed;
- 217 uploads unchanged by content;
- 37/37 checkpoints match the registry, and none changed during the run.

The run overlapped the approved storage cleanup, so this also confirms that the cleanup touched no protected data.

## The nine core failures

All nine failed on resource admission or runtime-capacity refusals:

| Test | Failure |
|---|---|
| `test_case_d_regressions::test_reanalysis_supersedes_the_earlier_analysis_in_current_views` | `RESOURCE_ADMISSION_DEFERRED` |
| `test_case_workflow::test_combined_workflow_uses_existing_processor_and_preserves_boundaries` | job stayed `QUEUED` |
| `test_catalog_and_lab::test_transcribed_results_join_trends_without_double_counting` | 409 |
| `test_claim_handoff::test_http_revocation_is_consumed_without_returning_replacement_or_exception_text` | `RESOURCE_ADMISSION_DEFERRED` instead of `JOB_EXECUTION_REVOKED` |
| `test_document_parser_formats::test_docx_upload_runs_real_parser_and_persists_measurement` | `RESOURCE_ADMISSION_DEFERRED` |
| `test_durable_storage::test_an_upload_is_read_back_after_the_instance_lost_its_files` | `RESOURCE_ADMISSION_DEFERRED` |
| `test_ecg_fusion_inference::test_fusion_needs_age_and_sex_and_records_their_source` | "The model runtime is busy" (409) |
| `test_echo_inference::test_served_echo_model_estimates_ef_on_a_public_test_video_and_refuses_other_formats` | "The model runtime is busy" (409) |
| `test_edf_signals::test_upload_analysis_and_api_never_return_the_patient_field` | 409 |

**Isolation rerun.** The same nine IDs were rerun alone with the runner's environment, the PostgreSQL URL and the default 1,024 MiB admission floor. The floor was not changed. Memory was sampled every second.
- Result: **9 passed in 118 s**.
- Available memory: median 3.2 GiB, minimum 0.46 GiB.
- Command: `python scripts/isolate_failing_tests.py <run>/core-python-junit.xml artifacts/ops-staging/isolation-2026-11-22`.
- Outputs: `junit-default-admission.xml`, `pytest-default-admission.log` and `summary-default-admission.json` in that folder.

**Verdict:** these are resource failures of the host, not code regressions. No test was changed, skipped or weakened.

**Corrective measure:** before writing anything, the runner now asks a pure `admission_decision`. Its outcomes are `ADMIT`, `DEFER_LOW_RAM`, `DEFER_LOW_DISK`, `DEFER_ACTIVE_SUITE`, `ERROR_TELEMETRY` and `ERROR_CONFIGURATION`. Defaults: at least 6 GiB of RAM; at least 5 GiB free at the output and temp volumes; no other verification run. It records the decision in `admission.json` and the running trainers in `environment.json`. Tests: `scripts/tests/test_run_verification_package.py`.

Live readings, with both trainers active:

| Time (UTC) | Reading | Decision |
|---|---|---|
| 10:17 (first preflight version) | 5.9 GiB available | refuse |
| 10:40 (typed gate) | 6.9 GiB available | `ADMIT` |

The 6 GiB floor is provisional; see `docs/ops/TRAINING_TEST_RESOURCE_COORDINATION.md`, rule 1.

## Follow-up, 2026-11-22 afternoon

**Root cause of the two "model runtime is busy" failures** (echo and ECG fusion inference): a refused inline claim, the same memory-admission deferral as the other seven failures. Four routes reported it as a bare busy 409 with no job reference.

**Fix (commit `204b7f7ccd`):** these routes now answer through the existing `admission_deferred()`, with the reason, `Retry-After` and the queued job. The new regression test `test_a_refused_inline_claim_returns_the_queued_job_and_its_reason` failed before the change (`error_code` `CONFLICT`) and passes after it.

**Targeted run:** the 14 test files that use these routes, plus `test_memory_admission.py` and `test_case_d_regressions.py`, with CUDA hidden and available RAM 5.2 GiB at the start:
- 229 passed;
- 2 errors. Both are PostgreSQL tests; Docker had stopped with the owner's 11:05 UTC shutdown.

**PostgreSQL rerun after Docker restarted:**
- `test_postgres_memory_probes_are_outside_coordination_transactions` passes.
- `test_postgres_lock_contention_defers_and_recovers_without_attempt_burn` fails three times out of three, with available RAM between 0.79 and 1.10 GiB. The error is `'NoneType' object has no attribute 'attempts'`: the claim was refused by memory admission. With `MEDTWIN_MIN_AVAILABLE_MEMORY_MIB=0` it passes. That was a diagnostic only, not evidence.

Root cause: RAM_STARVATION, while both trainers and Docker were starting. That file deliberately keeps live admission, so the test stays unchanged.

## What this run does not establish

- **A passing package for `d1e58829c2`.** The runner's exit code is 1. A clean full run needs enough memory: run it after the polyp job finishes, or when the preflight passes.
- **Independent review.** Codex round 3 is blocked by the account's usage limit until 2026-11-25 20:41. The saved prompt is `artifacts/review-codex-2026-11-22/round3-recheck-prompt.txt`. Claude Code's own reading of the guard code is not independent review.
- **Clinical validity.** Test passes are software checks only.
