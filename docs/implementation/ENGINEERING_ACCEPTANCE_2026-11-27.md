# Engineering acceptance · 27 November 2026, evening

**Authorisation:** the owner, in chat on 27 Nov, for full local engineering acceptance, including isolated PostgreSQL. The owner also approved two type-stub packages.

**Final source revision tested:** `c8d94df8ff`. Commits after it change documentation only.

**Working tree:** the 85 uncommitted entries belong to Codex. They were present before this packet and were not touched. The suites ran against the working tree, so they include Codex's uncommitted backend and frontend changes.

**Resources:** mains power throughout. Free memory was 6.1 to 9.4 GiB for every suite, except the PostgreSQL attempt (below).

## Verdict

| | |
|---|---|
| Executable acceptance on SQLite, frontend and browser | **PASS**: no failures at the final revision |
| PostgreSQL acceptance | **BLOCKED**: memory admission; 235 PostgreSQL tests were not run in this packet (see below) |
| Engineering readiness | **Not declared**: PostgreSQL is a mandatory phase and has not been executed |

## Results

| Phase | Result at the final revision |
|---|---|
| Backend tests (SQLite) | **2,541 passed, 0 failed, 240 skipped**, 21 min 10 s |
| Backend coverage | **89.0 % statements** (23,844 of 26,793), **77.7 % branches** (6,776 of 8,722) |
| Scripts and `ml_training` tests | **1,006 passed, 0 failed**, 4 min 42 s |
| Scripts-suite coverage | `ml_training`: 72.6 % statements, 61.0 % branches. `scripts`: 26.3 % and 27.1 %, mostly one-off command-line tools. Subprocess-run modules (`process_exit`, `privacy_scan`, the BiomedBERT runner) are tested in subprocesses that coverage does not follow |
| Medical NLP through WSL (`MEDTWIN_TEST_WSL=1`) | scispaCy and medSpaCy adapter files: **13 passed**, 0 skipped |
| Frontend types | `tsc --noEmit`: **pass** |
| Frontend lint | `oxlint`: **0 errors**, 5 known warnings (unchanged) |
| Production build | `vite build` to `.cache/build-prod`: **pass** (`dist/` was not overwritten). The check build also passes |
| Frontend unit tests | runtime **21 of 21**; anatomy assets **3 of 3** |
| Browser tests (Edge, desktop and mobile viewports, isolated synthetic stack) | **75 of 75 passed**, 4.9 min |
| Release privacy scan | **pass**, after the fix below |
| Python lint on this packet's files | ruff clean, apart from the repository-wide conventions (FastAPI `Depends` B008, and import order that depends on the working directory because no ruff `src` is configured) |

## The 240 skipped backend tests

| Count | Reason | Status |
|---|---|---|
| 235 | `MEDTWIN_TEST_POSTGRES_URL` not set, across 16 files | **BLOCKED**: see PostgreSQL |
| 2 | the account cannot create symbolic links | environment; would need Windows Developer Mode or a privilege change, which is not made without the owner |
| 2 | WSL NLP opt-in | **executed separately: pass** (above) |
| 1 | RadGraph-XL model opt-in | **not executed**: dependencies and weights are not installed (`DEPENDENCIES_AND_WEIGHTS_MISSING`) |

## PostgreSQL: blocked, with exact requirements

**What happened:**
- Starting Docker Desktop also auto-started the older `medtwin-completion-20261113` compose stack (worker, frontend and backend containers, which have a restart policy).
- The WSL VM then held about 4.5 GB, and free memory fell to **4.07 GiB**, below the 6 GiB floor.
- Stopping those three containers was refused by the session's permission classifier, so they were left alone.
- No PostgreSQL test ran. Docker Desktop was stopped again, and free memory returned to 7.6 GiB.

**Second attempt, about 20:00 IST, under the owner's option (a). Still blocked; the legacy stack was restored.**

**Before stopping anything, recorded in `artifacts/acceptance-2026-11-27/legacy-stack-before.json`:**
- **Containers:** `medtwin-completion-20261113-{worker,frontend,backend}-1` (IDs `3268d61758ee`, `c822df1d8801`, `d7206f27d562`). All are compose project `medtwin-completion-20261113` with restart policy `unless-stopped`.
- **Storage:** the worker and backend mount the `medtwin_data` volume read-write plus read-only project folders; the frontend has no mounts.
- **Workload:** the worker had processed 0 jobs in every session, including this one, and the backend served only health checks. No other container was running.

**What was done:**
- The three containers were stopped gracefully with `docker stop --timeout 30`.
- **Admission then failed.** `psutil` reported **2.41 GiB available**, still under the 6 GiB floor after more than 2 minutes: Docker's WSL VM keeps about 4.3 GB with no container running, and the owner's own applications (browsers, IDE) hold the rest.
- Running below the floor is not authorised, so **no PostgreSQL test ran.**

**Restoration, recorded in `legacy-stack-after.json`:**
- `docker start` brought back the same three container IDs, running, with the frontend and backend healthy.
- Backend `/health` reports `database_status: CONNECTED`, and the frontend answers HTTP 200.
- Restart policies are unchanged (`unless-stopped`), and the `medtwin_data` volume is intact (created 2026-11-13).
- Docker Desktop was then stopped, as it was before this packet. The stack was running at shutdown, so it auto-starts on the next Docker start.

**What would unblock it (owner's choice):**
- (1) close memory-heavy applications for about 30 minutes during the run, since about 6 to 7 GB is needed beyond the Docker VM;
- (2) a WSL memory cap in `%UserProfile%\.wslconfig`, which is a persistent configuration change needing separate approval;
- (3) a native PostgreSQL installation for tests only, which is a new dependency needing approval.

**Last PostgreSQL evidence:** `3e666bf6e0`, earlier on 27 Nov: 25 of 25 passed in `test_postgres_provenance_and_integrity.py`. The other 210 PostgreSQL tests have no run in this packet.

**To unblock, one owner decision:**
- (a) allow `docker stop` of the three `medtwin-completion-20261113-*` containers during the run, which is reversible with `docker start`; or
- (b) set their restart policy to `no`, which is a configuration change; or
- (c) accept a run below the 6 GiB floor, recorded as such.

**Then:** `artifacts/acceptance-2026-11-27/run_pg_acceptance.ps1` runs all 16 files against the disposable container `medtwin-admission-pg-608eaa7dab`. That container has the `synthetic-admission-qa` label and no volumes, and the script refuses any other container. No new image is needed.

## Failures found and fixed in this packet (all regressions from Claude Code's own earlier commits)

1. **Release privacy scan** (`test_release_privacy`).
   - **Cause:** the held-out sentinel the `SECRET` constant (its value is not repeated here) in `scripts/tests/test_bioscope_held_out_isolation.py` (from `9ada47c459`) was shaped like a credential.
   - **Fix:** renamed it to `HELD_OUT_MARKER` (`8b45fc0ddd`). The scanner and its allowlist are unchanged.
2. **Serving boundary** (`test_nothing_in_the_serving_backend_imports_monitoring_or_the_lifecycle`).
   - **Cause:** META-09 (`e74a7a27b5`) made `backend/app` import the lifecycle and monitoring modules.
   - **Fix:** the status is now computed offline (`ml_training/model_governance_report.py`). It writes a read-only snapshot, and the backend reads only that snapshot (`a79e38b787`). The test is unchanged.
3. **Revealed by the new psutil stubs.** `ResourceSampler` in `scripts/run_verification_package.py` crashed if `psutil.disk_io_counters()` returned `None`. Fixed, with 2 regression tests (`95642e6452`, `096c291935`).

## Type checking (mypy 2.4.1, repository-wide, two runs so that each module has one name)

| Run | Without the stubs | With the approved stubs |
|---|---|---|
| `backend/app` (215 files) | 606 errors in 100 files | **601 errors in 99 files**; 566 are not about imports |
| `ml_training` + `scripts`, excluding tests (259 files) | 926 errors in 191 files | **914 errors in 184 files**; 648 are not about imports |

**What the stubs changed:**
- 18 `import-untyped` errors for psutil and defusedxml are gone.
- They revealed 3 real typing findings. One is the sampler defect above, now fixed. The other, `audit_model_readiness.py:658`, is a dict value-type inference with no runtime effect; it is reported, not changed.

**What remains:**
- **Untyped third-party packages:** sklearn, torchvision, scipy (stubs deferred by the owner), pycocotools, pandas, pypdfium2 and others.
- **`import-not-found` for `app.*` in `scripts`:** these scripts import the backend by path.
- **Not suppressed:** neither is hidden.

**Two run notes:**
- **Parser:** mypy's native parser rejects valid Python at `ml_training/nlm_tb_review.py:190` (the soft keyword `match` after a semicolon). The runs use `--no-native-parser`, which suppresses nothing.
- **Duplicate module names:** five `ml_training` modules import the backend as `backend.app.*`. The backend run therefore skips following `ml_training.volumetric_manifest` (`.cache/verify/mypy-backend-run.ini`), and that module is checked in the other run.

## Dependency installation (owner-approved)

- **Packages:** `types-psutil==7.2.2.20261111` and `types-defusedxml==0.7.0.20260504`.
- **Checks before installing**, against PyPI's per-version JSON: wheel SHA-256 equal to the request; Apache-2.0; Python ≥ 3.10; no dependencies; not yanked; files hosted on files.pythonhosted.org; source is typeshed.
- **Installation:** with `uv pip install --target D:\project\.venv-verify\stubs --no-deps --only-binary :all: --require-hashes`, from `.cache/verify/requirements-verify-stubs.lock`.
- **Untouched:** the training `.venv`. `scipy-stubs` was not installed.

## New tests from coverage gaps

| Area | Tests |
|---|---|
| Atlas registration gate (L1 only) | 9 tests (`37cfef28ac`) |
| Fusion routes: cross-case and cross-user isolation; latest-run routes | 2 API tests (`ce1a0fe8f5`) |
| Usage gate: hash-bound rights, fail-closed | 7 tests (`ce1a0fe8f5`) |
| Upload deletion confinement and durable-copy failures | 8 tests (`1f9915f822`; its message says ten, but the count is eight) |
| Experimental BiomedBERT: privacy at the API, domain notice | 3 tests (`2ea1573dff`); 22 in that file |
| Governance snapshot | 5 backend and 5 offline tests (`a79e38b787`) |

## Experimental BiomedBERT serving: measured

**Probe:** one real extraction per served task, through the full verified path, on one synthetic literature-style sentence. This is not an evaluation.
- **First call:** 6.5 s, including re-hashing the 534 MB encoder bundle and loading it.
- **Later calls:** 0.03 s.
- **Peak resident memory:** 1,112 MiB.
- **Output:** spans only; `scores` is `null`.

**Run scripts** for every phase are in `artifacts/acceptance-2026-11-27/` (ignored by Git): `run_full_suites.ps1`, `run_e2e.ps1`, `mypy_repo.ps1` and `run_pg_acceptance.ps1`. Logs, JUnit and coverage JSON are in `.cache/verify/`.

## Not executed in this packet

- PostgreSQL (blocked, above).
- RadGraph-XL (dependencies and weights missing).
- Symbolic-link tests (account privilege).
- **Independent review:** Codex hit its usage limit until 3 Dec, 18:17.
- **Physical-device mobile testing:** mobile is covered by viewport emulation in Edge only.
