# Private validation, skip ledger and test-integrity review (3 December 2026)

Research software only. Nothing here is clinical validation, and no model was promoted.

## Two validation workflows

| | Public CI (GitHub Actions, published snapshot) | Private validation (the development host) |
|---|---|---|
| What it covers | Everything that needs no restricted artifact: application, API, security, privacy, metric and tooling tests, the frontend and the browser suite | The same tests, plus every test that loads a checkpoint, an OOD reference, a local cohort, a derived mesh or a recorded run |
| Missing private artifact | The test skips and names the missing file | The test fails (`MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS=1`) |
| PostgreSQL | Separate smoke job | The full backend suite runs against portable PostgreSQL 16.16, so the PostgreSQL tests run as well |
| Verdict | Job status | `scripts/private_validation_gate.py` over the junit files: `PASS` only with no failure and no blocking skip |
| Can support promotion | No | Necessary but not sufficient: promotion also needs independent evaluation and owner approval |

**The switch.** Both guard helpers read `MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS`: `backend/tests/private_artifacts.py` and `scripts/tests/private_artifact_guard.py`.
- Only the exact value `1` turns private mode on. Any other value leaves the public behaviour.
- `test_organ_coverage` has a separate public-checkout branch. Under private mode it no longer falls back to it; it fails when the derived meshes are missing.

**The gate.** Some skips sit in places a helper cannot reach: `skipif` markers, module-level `importorskip`, and inline skips in older tests. The gate therefore reads the junit files after the run.
- It records every skip with its exact reason; that record is this ledger.
- It blocks on failures, unreadable or inconsistent reports, reports with no executed tests, and skips outside the listed test-and-reason pairs. The permitted exceptions are:
  - `OWNER_OPT_IN`: the WSL language-model tests (`MEDTWIN_TEST_WSL=1`) and the RadGraph-XL test (`MEDTWIN_TEST_RADGRAPH=1`).
  - `HOST_PRIVILEGE_SYMLINK`: tests that need the right to create symbolic links. That needs Developer Mode or elevation, which the owner has not granted.

**Promotion is also blocked in code.** Activation is refused with `ARTIFACT_FILES_MISSING` when any registered artifact file is absent. It is refused with `CHECKPOINT_HASH_MISMATCH` or `SPLIT_MANIFEST_HASH_MISMATCH` when a file differs from its recorded hash (`backend/app/services/model_registry.py`). A green public CI run therefore cannot stand in for the model checks.

## Review of `cebc16ae89` and later commits

Every removed line and every added skip, retry, timeout or tolerance in `cebc16ae89~1..983b4e6dd2` was reviewed.

| Change | Finding |
|---|---|
| CI backend job `timeout-minutes: 90` | Caps a hung job; it does not change any test. |
| Pixel-audit pool uses the spawn start method | Removes the fork-after-threads deadlock on Linux. Results are unchanged. |
| 21 private-artifact guard calls in 12 test files (some in fixtures that cover a whole file; 61 skips on the public replica) | Each guard skips only when a named file is absent. A present but altered file still fails through the hash checks. Private mode now fails instead of skipping. |
| GLB header assertions in `test_anatomy_manifest_and_rights` | Moved unchanged into their own guarded test. The manifest, derivative and licensing assertions still run everywhere. |
| Heart reference-geometry assertion in `test_organ_coverage` | Unchanged where the meshes exist. On a public checkout it now asserts the opposite: no geometry is linked and the gap is reported. One gap was found and fixed in `714a9637b5`: private mode could take the public branch. |
| `test_survival_inference` imports moved | Only so the guard can name both files. The assertions are unchanged. |
| GPU guard suspension tests | Bounded waits replace fixed sleeps (next section). No retry or skip was added, and the frozen window is unchanged. |
| Detector resume identity stores paths as text | A fix that lets a run resume. The identity keys are unchanged. |

No assertion, acceptance threshold, OOD threshold, security check or medical validation requirement was weakened.

## GPU guard suspension tests (Windows)

**Symptom.** `test_windows_counts_suspensions_so_the_old_pattern_froze_the_job` and `test_the_suspension_controller_never_leaves_a_real_process_frozen` failed in a full-suite run on a loaded machine (the CI #24 replica, 3 December). In isolation, on the same build, they passed 10 of 10 runs. These tests are Windows-only, so Linux CI never runs them.

**Causes.**
- **Start.** The fixture slept a fixed 0.5 s before the test suspended the process. The venv's `python.exe` is a launcher that starts the real interpreter as a child, so on a busy machine the test could suspend the launcher before the writer existed. The writer then ran unsuspended.
- **Resume.** The resume check compared file sizes across one fixed 0.6 s window. A process that was just resumed on a loaded machine can take longer to be scheduled.

**Fix** (`714a9637b5`).
- The fixture waits for the first heartbeat write (up to 60 s, and fails if none arrives).
- The resume check returns as soon as the file grows, with a 15 s cap.
- The frozen check keeps its 0.5 s window.
- Teardown kills the whole process tree.

**Evidence.**
- A mutation run left the tree suspended: the resume check returned False after 15.0 s. After a real resume it returned True in 0.031 s.
- With the fix, the whole file passed 10 consecutive runs of 33 tests while GPU training was running.
- A full-suite run follows below.
- The suspension behaviour under test is unchanged: the job must stay frozen while any pause holds, and must run again when the last pause is released.

## Private regression, 3 December 2026

The local chain ran with `MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS=1` and CUDA hidden. It used the working tree at `983b4e6dd2` with then-uncommitted V12 and coronary changes. The receipts cover that run and do not identify the later publication candidate.

| Suite | Result | Runtime | JUnit SHA-256 |
| --- | --- | --- | --- |
| Backend with disposable PostgreSQL 16.16 | 2,943 passed, 5 skipped, 0 failures | 33 min 38 s | `692aa4c4588657902a1a2e437d42df184ff3f257c23bc5f8bb3043f14d507537` |
| Scripts | 1,059 passed, 10 passing subtests, 0 skips | 4 min 43 s | `02a7e843988a0d7e4dffee28e8793912f88376e7fc59ce6266c03dbb844e0677` |

PostgreSQL verified the disposable database identity and shut down with zero remaining processes. The revised gate independently re-read both JUnit files and returned `PASS`, with five permitted skips and zero blocking skips. Its regression tests reject empty reports, inconsistent totals and reuse of a permitted reason by an unrelated test. The Windows GPU guard suite passed all 33 tests in an additional isolated run. Receipts are stored locally under `.cache/verify/regression-2026-12-03/`.

The clean-revision run on `5ab0f3160699c2ed19c0eb78d0f087bb43c7be2e` on 4 December returned `PASS` with 2,948 backend passes, 1,069 scripts passes, 10 passing subtests and the same five permitted private skips. It generated a fresh PostgreSQL identity receipt and JUnit under `.cache/verify/private-exact-5ab0f31606-20261203-233441/`.

The recovery delta `b393d64742` touched the CI workflow and one script test. The audited backend and its tests had identical Git blobs. The full scripts suite reran on `b393d64742` with 1,069 passes and 10 passing subtests. Both backend release-privacy checks passed again. The combined receipts returned `PASS` with five permitted skips and zero blocking skips. The follow-on browser-only delta passed all 18 private Edge checks with required-artifact mode enabled. Its public replica passed 17 checks and skipped one private CT execution test, naming the control image, checkpoint and applicability reference it requires.

## Skip ledger

### Private regression

Each row below was skipped. None contributed to a pass count.

| Test identifier | Exact reason | Missing prerequisite | Gate disposition | Capability and alternative evidence | Release impact |
| --- | --- | --- | --- | --- | --- |
| `test_clinical_nlp_adapter::test_real_medspacy_without_unverified_medcat_in_wsl` | `set MEDTWIN_TEST_WSL=1 to run medSpaCy in WSL without unverified MedCAT` | Owner opt-in for the WSL model run | Permitted | medSpaCy context extraction. Mocked adapter tests ran, and the 24 November handoff records a separate live run. | Current exact-revision live WSL evidence remains open. |
| `test_scispacy_adapter::test_real_scispacy_in_wsl_negates_a_denied_disease` | `set MEDTWIN_TEST_WSL=1 to run scispaCy in WSL` | Owner opt-in for the WSL model run | Permitted | scispaCy clinical negation. Mocked adapter tests ran, and the 24 November handoff records a separate live run. | Current exact-revision live WSL evidence remains open. |
| `test_radgraph_adapter::test_real_radgraph_on_the_demo_ct_report` | `set MEDTWIN_TEST_RADGRAPH=1 to run the RadGraph-XL model` | Owner opt-in for RadGraph-XL | Permitted | Runtime RadGraph extraction. Mocked adapter tests ran, and the 24 November handoff records a live adapter check. | Current exact-revision live RadGraph evidence remains open. |
| `test_managed_upload_reads::test_symbolic_link_is_refused_even_when_it_points_inside` | `this account cannot create symbolic links` | Windows symbolic-link privilege | Permitted | Upload resolver refusal for an in-root symlink. Other managed-read tests ran. | Requires a host that supports symlinks for the exact case. |
| `test_managed_upload_reads::test_symbolic_link_escaping_the_root_is_refused` | `this account cannot create symbolic links` | Windows symbolic-link privilege | Permitted | Upload resolver containment for an escaping symlink. Other managed-read tests ran. | Requires a host that supports symlinks for the exact case. |

### Public CI

CI #25 advanced beyond the earlier 76% stall and was cancelled at the 90-minute limit after its last progress line at 95%. GitHub retained the console log and had no backend JUnit artifact for that run.

CI #27 completed the Linux Python suite with 3,309 passes, 10 passing subtests, zero failures and 707 skips. The classifier pixel scan and segmentation data-loader equivalence tests both passed. The downloadable `core-python-results` artifact contains the exact reasons and test identifiers. The local CSV under `artifacts/acceptance-2026-12-03/ci27-public-skip-ledger.csv` adds the prerequisite, authorization, affected capability, alternative evidence and release impact for each row. JUnit SHA-256 `407cf15a630fa2a8535a5aa5e1bc38581b02a048084876dbe9ccb28098057414`. [CI #27 artifacts](https://github.com/KarreJohnHyde/2027-project/actions/runs/47175407200)

| Public Python skip reason | Count | Alternative evidence |
| --- | ---: | --- |
| Windows-only workload, privilege or harness | 486 | Private Windows regression and isolated GPU guard checks |
| PostgreSQL test URL absent from the Python job | 115 | Public disposable PostgreSQL smoke and full private PostgreSQL runs |
| Local artifact or model prerequisite absent | 101 | Artifact-complete private regression and checkpoint inventory |
| WSL NLP or RadGraph owner opt-in | 3 | Adapter tests and the separately recorded prior live checks |
| Optional TotalSegmentator dependency | 2 | Private installed-stack verification |

## Candidate-bound private acceptance

The independent source review identified a gap between auditing the skips in a report and proving both suites completed on the proposed candidate. Release acceptance now requires `scripts.private_validation_gate --candidate <full SHA>` with a fresh backend JUnit and a fresh scripts JUnit. `scripts.private_validation_run` writes the matching receipt beside each JUnit. The gate checks the candidate, JUnit hash, successful pytest exit, complete collection with zero deselection, private artifact mode and verified disposable PostgreSQL identity for the backend suite. Successful pytest subtests can count toward the XML suite's total without adding separate testcase elements. The gate binds the collected test count to actual testcase elements.

The portable PostgreSQL harness supports `-CandidateCommit <full SHA>` and `-EvidenceDirectory <fresh path>` for the full backend suite. Use `python -m scripts.private_validation_run scripts --candidate <full SHA> --junit <fresh scripts.xml>` for the scripts suite. Run both with `MEDTWIN_REQUIRE_PRIVATE_ARTIFACTS=1`. Earlier JUnit reports remain available for auditing their skips and failures.

The 4 December run on `b9d8bf75d3a4cb92d09d6a713c23423a48b90af6` returned `CANDIDATE_ACCEPTANCE PASS` with zero failures and zero blocking skips. All five skips match the private rows above. It ran on AC with 6.82 GiB available after PostgreSQL startup, verified the disposable test URL, and stopped PostgreSQL cleanly. The two suites ran in private mode with zero deselections.

| Suite | Result | Elapsed | JUnit SHA-256 |
| --- | --- | --- | --- |
| Backend with disposable PostgreSQL 16.16 | 2,939 passed, 5 permitted skips | 35 min 58 s | `d3914287476a678b26843090787f6b30dbf6b7bc8345e8ef6e026967ae8d265b` |
| Scripts | 1,077 passed and 10 passing subtests | 4 min 56 s | `f5e4e183153724089774553fbf42f1c64726d14fcc2dd020a47c0c7a73689944` |

Receipts are under `.cache/verify/candidate-bound-b9d8bf75d3-20261204-094730/`. Between this run and `5ab0f31606`, ten tests for the withdrawn GastroVision comparison were removed and one always-run survival quality-refusal test was added. Tests for withholding the comparison and showing the raw classification remain in the backend and browser suites.

CI #29 on `3e64234` recorded 3,308 Python passes, 10 passing subtests and 707 skips. Its per-test ledger is `artifacts/acceptance-2026-12-03/ci29-public-skip-ledger.csv`. The JUnit SHA-256 is `fb96552257fcb5df48066f17bb6e564b9f22530050b5c3540a3f9c8f6c6a615e`. The separate Chromium job reported 81 passes and seven skips. [CI #29 artifacts](https://github.com/KarreJohnHyde/2027-project/actions/runs/47264973312)

### CI #29 Chromium skips

These seven entries were skipped. Earlier local Edge regression exercised all six artifact-backed paths. The public layout regressions cover loading, navigation and viewport geometry, and the optional screenshot sweep can be enabled separately. [Earlier local Edge JUnit](../../.cache/verify/v12-integration-browser-2026-12-03/edge-junit.xml)

| Test | Prerequisite named by the browser test | Gate disposition and impact |
| --- | --- | --- |
| `capability-enablement` legacy brain entry dispatches real CT inference | CT control image, registered RSNA checkpoint and applicability reference | Expected public omission. Private evidence covers real specialist dispatch. |
| `new-specialty-models` `blood_smear_malaria_cell_classifier` on an uploaded held-out test image | Local NIH malaria dataset manifest and its referenced test image | Expected public omission. Private evidence covers the upload-to-research-result workflow. |
| `new-specialty-models` `ultrasound_fetal_plane_classifier` on an uploaded held-out test image | Local fetal-plane dataset manifest and its referenced test image | Expected public omission. Private evidence covers the upload-to-research-result workflow. |
| `tabular-models` typed values inside and outside the envelope | Available UCI heart disease model and checkpoint | Expected public omission. Private evidence covers the typed-value workflow and refusal. |
| `ui-audit` records layout geometry and screenshots for every route and viewport | `MEDTWIN_UI_AUDIT_OUT` | Opt-in capture. Public layout and viewport assertions ran. |
| `workflow` public digital CT control shows real checkpoint output separately | Local public-dataset control image prepared by `scripts/prepare_e2e_ct_control.py` | Expected public omission. Private evidence covers the research checkpoint path. |
| `workflow` native head CT series is analysed slice by slice | At least three files from a local CT control series prepared by `scripts/prepare_e2e_ct_series.py` | Expected public omission. Private evidence covers browser series handling and source links. |

### Acceptance evidence after CI #29

Both exact symlink tests that required Windows privilege passed in CI #29 on Linux. In the first isolated private run on `3e64234`, the scripts suite found a missing telemetry companion file and skipped six Windows harness cases because it could not find the project virtual environment. That attempt remains recorded with exit 1. After supplying both local prerequisites, the full exact-commit scripts suite passed 1,077 tests and 10 subtests with zero skips, deselections or failures. The fresh receipt in `.cache/verify/candidate-bound-3e64234-20261204-r2/` records JUnit SHA-256 `5500de5e74b05626aa50bba76425101ee21db2bc0bf7d18d697693395ab5cd50`.

The first exact-commit backend attempt rejected anatomy files whose resolved path pointed outside the isolated checkout. It was stopped after that failed assertion, the gate returned `BLOCKED`, and portable PostgreSQL shut down cleanly. The verification copy now has local materialized files inside its `public/anatomy/derived` directory. The manifest check resolved all 41 declared tiers in that checkout and matched their expected sizes. `test_reference_and_dataset_are_distinct_from_model_support` passed in private mode on the exact commit after the repair. The publication worktree contains only the sanitized source and its existing public assets.

Run `r4` was stopped by the 12:08 host restart. Run `r5` started at 12:12 with 7.07 GiB free and finished at 12:51. The full backend suite then passed on exactly `3e64234` against disposable PostgreSQL 16.16: 2,939 passed, 5 permitted skips, 0 failures. The gate returned `PASS` for both suites. The server identity check passed and no PostgreSQL process remained. JUnit SHA-256 `d485d14575b6bff38aee8ec9f20e3dbc5fb6ec0cdca4a213062ba368a99032f5`; receipts are in `.cache/verify/candidate-bound-3e64234-20261204-r5/`. The five skips are the two WSL suites, the RadGraph model and the two symlink checks. Both symlink checks pass on Linux in CI.

## Released commit `ce41ff4`

Public `main` moved to `ce41ff486f72c827fe566550510e5a47547a1eec` on 4 December 2026. These results are for exactly that commit.

| Suite | Result | Elapsed | JUnit SHA-256 |
| --- | --- | --- | --- |
| Backend with disposable PostgreSQL 16.16 | 2,952 passed, 5 permitted skips, 0 failures | 37 min 55 s | `3252dc216f60e6d241dd41298c98c1656c329085e4cbf4c7b762c738785e60f7` |
| Scripts | 1,086 passed and 10 passing subtests, 0 skips | 5 min 36 s | `ee24ffe91db707e0dce8b5ca368fc97fe4d6811b7ef21fff184e4820e3fbf643` |

The gate returned `CANDIDATE_ACCEPTANCE PASS` for both suites. The five skips are the same as in the private table above. Receipts are in `.cache/verify/candidate-bound-ce41ff4-20261204-r2/`.

**First attempt.** A Windows sign-out stopped the first backend run. That attempt's scripts suite had already passed, so its receipt was reused, and the whole backend suite was run again.

**CI #30** recorded 3,329 Python passes, 10 subtests and 708 skips, and 81 Chromium passes with seven skips. The skip added since CI #29 is `test_v9_protocol_baseline_hashes_match_the_checkpoint_files`, which needs the private checkpoint files. It passed in the private run. [CI #30](https://github.com/KarreJohnHyde/2027-project/actions/runs/47304928845) · [CI #31 on `main`](https://github.com/KarreJohnHyde/2027-project/actions/runs/47352354014)
