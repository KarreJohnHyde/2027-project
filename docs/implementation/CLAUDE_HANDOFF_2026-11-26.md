# Claude Code handoff · 26 November 2026, 08:45 UTC (updated 13:10 UTC)

## Update on 28 Nov, night: PostgreSQL acceptance passed, META-11 balance, startup verified

**PostgreSQL 16.16 portable (`dffe632d2a`).** This was the owner-approved option 4.

- **Integrity:** the SHA-256 matches the published checksum, and 72/72 binaries carry EDB Authenticode signatures.
- **Isolation:** loopback only, with no service.
- **Result:** the full backend run at `e1b771e0ac` gave **2,867 passed, 0 failed, 5 skipped**. All 253 previously skipped PostgreSQL tests passed, each verified by ID. Coverage: statements 89.23%, branches 78.16%.
- **Memory:** lowest 4.79 GiB while the tests loaded models (admitted at 7.78 GiB). The server stopped cleanly.
- **Record:** `POSTGRES_ACCEPTANCE_2026-11-28.md`.

**Other commits:**

| Commit | Change |
|---|---|
| `f817a334b1` | 20 confirmed-dead frontend modules removed. The built JS is identical; only the CSS rules those modules alone used are gone. 6 modules kept with reasons, and dated traceability corrections were appended. |
| `e1b771e0ac` | Readiness no longer echoes exception messages or paths. Typing: backend 558 → 506. |
| `dc34d5398b` | META-11 covariate-balance diagnostics (backend, API, Research Lab table) |
| `f00c2822c8` | API and worker startup verified on a disposable copy of the migrated database. The worker processed 0 jobs; synthetic sign-in, session and sign-out worked; the original is unchanged. |

**Pending owner steps:**

- normal start on the real database, and sign-in to an existing account (`STARTUP_SAFETY_PROCEDURE_2026-11-28.md`);
- approval to start the worker against the original.

**Review:** the package is expanded with items J–M. Codex is unavailable until 3 Dec 18:17, so no review has been run.

## Update on 28 Nov, evening: SQLite migration applied, full suites green, files/volume fixes, UI token

**Entry-keys migration on `backend/medtwin.db` (`f515b006cf`).** This was under the owner's conditional approval: this migration on this database only.

- **Preflight passed:** one pending migration, one missing table; one historical key, unambiguous and expired.
- **Backup:** made with the SQLite backup API, SHA-256 `df075597…`. A restore was verified on 37/37 tables.
- **Rehearsal and behaviour checks:** passed.
- **Rollback rehearsal:** byte-identical to the preflight, and the pre-migration app starts.
- **Cutover:** 36/36 pre-existing tables unchanged and one `entry_keys` row. The original now starts without approval.
- **Where the evidence is:** the protected files are in `D:\MedTwin_Private\db-migration-2026-11-28\`, and the full record is in `ENTRY_KEYS_MIGRATION_PLAN_2026-11-28.md`.
- **Not done:** the API and worker were not started against the original. Their startup writes rows and cleans the real uploads.

**Full suites on the latest source:**

| Suite | Result | Revision |
|---|---|---|
| Backend | 2,581 passed, 0 failed, 258 skipped (253 PostgreSQL, 2 WSL NLP opt-in, 2 symlink privilege, 1 RadGraph). Coverage: statements 89.03%, branches 77.76%. | `f515b006cf` |
| Browser (Edge) | 84 passed, 1 skipped (the opt-in audit), 0 failed, 10.7 min | `9707359232` |

Both runs include the other agents' uncommitted work in the tree.

**Fixes:**

- **`5ed1c88fe5`:** an upload with `examination_id=0` was stored unchecked, failed on the foreign key and returned 500. It is now refused with 404 before anything is stored. Form-boolean parsing tests added (20).
- **`f492bca461`:** volumetric inference refuses a tuple or dict network output with `MODEL_OUTPUT_INVALID` instead of raising `AttributeError`. Numerics are unchanged (11 tests).
- **mypy:** backend 564 → 558; training 914 unchanged.

**UI (`9707359232`):**

- Shared `text-2xs` token (11 px, rem-based). 298 uses were swapped in 64 files, and the 8–10 px text in 8 live components was raised to it.
- `/universal` has fewer nested boxes (UI-09).
- **Screenshot evidence:** 26 routes × 3 viewports before and after. 54/78 are pixel-identical with the header masked; the rest differ only in run-specific values, apart from `/universal`.
- **Tests:** `ui-layout.spec` 7/7, including a new UI-09 test.

**Review package:** `artifacts/review-codex-2026-11-28/review-prompt.txt`, items F–I, with the cutover scripts copied for reading. **No review has been run.** Codex is unavailable until 3 Dec 18:17.

**PostgreSQL:** still blocked. Measured: Docker's VM leaves about 2.4–2.6 GiB available against the 6 GiB floor. Options are in `POSTGRES_RESOURCE_OPTIONS_2026-11-28.md`; portable PostgreSQL 16 for tests is recommended and needs approval.

## Update on 28 Nov, afternoon: concurrent entry keys fixed, analysis.ts removed, approval gate

**`92c23f391d`:** database-enforced entry keys (approved by the owner for implementation and isolated testing).

- **New table.** `entry_keys` has a unique `(kind, key_hash)` constraint, so simultaneous same-key requests on `/auth/enter` or `/auth/guest` open one account, even across processes.
- **Losing requests** reopen the winner's account, or get 409 while it is still being created.
- **Failures** release only this request's claim, so no orphan claim, account, case or session is left.
- **Takeovers.** An expired claim (1 h) or an abandoned pending one (5 min) is taken over by exactly one retry.
- **Migration `2026_11_28_001_entry_keys`.** It adds the table and carries each key over once, to the earliest session's account. Nothing else is altered.
- **Not applied anywhere.** The API, worker and provisioning now refuse to start on an existing database until `MEDTWIN_APPROVED_MIGRATIONS` names the version. `backend/medtwin.db` was last written on 27 Nov and is untouched.
- **Plan for the owner:** [ENTRY_KEYS_MIGRATION_PLAN_2026-11-28.md](ENTRY_KEYS_MIGRATION_PLAN_2026-11-28.md).
- **`src/lib/analysis.ts` deleted.** It produced an artificial confidence and was imported nowhere. Audit: [SCORE_SEMANTICS_AUDIT_2026-11-28.md](SCORE_SEMANTICS_AUDIT_2026-11-28.md); no other fabricated output was found.

**`d35fa590df`:** fixed a pre-existing privacy-scan failure. The 27 Nov acceptance report quoted a held-out test sentinel value.

**Verification (verification-loop phases 1–6, all run):**

| Phase | Result |
|---|---|
| Build | `build:check` passes |
| Types | `typecheck` passes. mypy: backend 564, training 914, the same error set as before the packet. |
| Lint | `npm run lint`: the 5 known warnings. Ruff findings in the touched files: unchanged (71). |
| Tests | Full backend run: 2,580 passed and 1 failed (the privacy scan, since fixed and re-run: 2 passed), with 258 skipped. `test:runtime`: 21/21. Entry-key tests: 18 SQLite pass. |
| Coverage | Backend 89.0% total, branches 77.8% |
| Security | No secrets or PHI in the added lines. The healthcare-phi-compliance review found nothing stored, logged or returned beyond a hash, an opaque id and a timestamp. |
| Diff review | Reviewed file by file. Only this packet's hunks were committed; files with other agents' edits were left alone. |

**Frozen evidence:** all 93 files in the three frozen manifests match.

**Still blocked:**

- **PostgreSQL acceptance.** All 18 PostgreSQL variants of the new tests are written but skip. Memory had recovered to 7.4 GiB on mains power, but Docker plus the disposable container would still need about 4.3 GB.
- **`cases.py` typing.** It has another agent's uncommitted edits, so it was left untouched. `files.py` is next.

## Update on 28 Nov: score semantics in reports and exports, auth hardening, typing (backend 601 → 564)

**`d6d0a10a04`:** score semantics in reports and exports.
- The export (schema 4.1.0) adds `finding_score_semantics`.
- The printed report states each score's meaning.
- Older findings show as "meaning not recorded".
- Audit: `SCORE_SEMANTICS_AUDIT_2026-11-28.md`; "Withheld" was a design choice, not a rule.

**`2adf58fd72`:** session-contract checks made explicit.
- Concurrency, expiry and key-kind tests added; 47 auth and session tests pass.
- `routers/auth.py` mypy errors: 19 → 1.
- This corrects my earlier claim about the 9 errors: 7 were `Optional` session values, not `Column` typing.

**`0e8db0aaae`:** `model_inference` and `job_queue` mypy errors: 39 → 20.
- Every finding is classified; the remaining 20 are SQLAlchemy and numpy typing limitations.
- 728 passed (185 skipped, PostgreSQL only).

**Repository mypy, same configuration:**
- backend 601 → 564 (non-import 566 → 529);
- training and scripts unchanged at 914.

**Known limitation, not fixed:** `entry_key_hash` has no unique index, so two simultaneous first requests can create two visitors. Closing it needs a schema migration.

**Still blocked (on battery):** PostgreSQL and the full suites.

## Update on 27/28 Nov: META-05 frontend, META-03 score display, auth retry defect

**`14adfffed9`:**
- `EvidenceAlignmentPanel` on /cases and the shared `ConfidenceSemantics` (with `lib/confidenceSemantics.ts`).
- Finding cards now show the score kind and calibration state; never a percentage.
- A browser test passes.

**`184361a4f2`:** a retried /auth/enter or /auth/guest no longer reopens a deactivated account or crashes on a missing one; it returns 409. The fix was found through mypy (`routers/auth.py` 19 → 9).

**Still waiting on mains power and freed memory:**
- PostgreSQL;
- the full backend regression after META-03.

## Update on 27 Nov, late night: META-03 wired, META-10 frontend, V12 recovery draft

**V12 master (`bd4ba20425`):**
- The 243.6 KB original was never saved to disk.
- `docs/directives/MEDTWIN_V12_MASTER_RECOVERY_DRAFT_2026-11-27.md` holds the verbatim activation prompt, the later directives, a source manifest and the missing items.

**META-03 (`85ce917c4f`):**
- `confidence_contract` is on every stored inference output; values are unchanged.
- An approved artifact is reported beside the stored value, never replacing it.
- Tests: 17 new; 37 real-checkpoint and 410 related tests pass.

**META-10 (`7ed07592f7`):**
- Forecast supervision panel on /biomarkers.
- A browser workflow test passes.

**Waiting on the owner for PostgreSQL:**
- The laptop is on battery and available memory is about 5 GiB.
- The owner needs to plug in mains and close Chrome, ChatGPT and Edge.
- Antigravity IDE hosts the session and must stay open (it has an unsaved file).

**Full backend regression after META-03:** pending mains power.

## Update on 27 Nov night: PostgreSQL option (a) still blocked; UI/UX remediation; tool evaluation

**PostgreSQL, option (a) (`ef6942909f`):**
- The legacy stack was stopped gracefully and then restored: same container IDs, healthy, database CONNECTED, restart policies unchanged, volume intact.
- Available memory was still only 2.41 GiB, because the Docker VM holds about 4.3 GB. **No PostgreSQL test ran**, as the floor requires.
- The owner's options are listed in the acceptance report.

**UI (`bde30f14cf`, ledger: `UI_REMEDIATION_LEDGER_2026-11-27.md`):**
- 14 of 16 items fixed and measured in Edge.
- UI-08 and UI-13 wait for a Codex handover.
- A new phone overflow on `/research/analytics` was found and fixed.
- Browser suite: 81 passed, 0 failed.

**Tools (`7351ed5099`):**
- Ponytail's skill text is adopted project-locally.
- Graphify and Anatomy are deferred; Rust Anything is inactive.
- The five requested skills are not installed; a consolidated request is waiting for owner decisions.

**Master directive:** `MEDTWIN_V12_CLAUDE_CODE_ECC_ULTIMATE_MASTER.md` is not in `D:\project`. Its contents were not reconstructed.

## Update on 27 Nov evening: engineering acceptance (PostgreSQL blocked), fixes, stubs, BiomedBERT reconciliation

**Acceptance (`5cda46a8b8`, report: `docs/implementation/ENGINEERING_ACCEPTANCE_2026-11-27.md`):**
- Final source revision: `c8d94df8ff`.
- Backend: 2,541 passed, 0 failed, 240 skipped; coverage 89.0 % statements, 77.7 % branches.
- Scripts: 1,006 passed.
- WSL NLP: 13 passed.
- Frontend: types, lint, builds and units all pass.
- Edge browser tests: 75 of 75.
- **PostgreSQL is BLOCKED.**
  - Starting Docker auto-starts the old `medtwin-completion-20261113` stack, which drops free memory to 4.07 GiB.
  - Stopping those containers was refused by the permission classifier.
  - The owner decision needed is in the report.
  - Readiness is not declared.

**Fixed regressions** (all from Claude Code's own earlier commits):
- the privacy-scan sentinel (`8b45fc0ddd`);
- the META-09 serving boundary, now served from an offline snapshot (`a79e38b787`);
- the sampler on missing disk counters (`95642e6452`, `096c291935`).

**Stubs:**
- `types-psutil` and `types-defusedxml` were installed, hash-checked, into `.venv-verify\stubs`.
- mypy reads them through `PYTHONPATH`.

**BiomedBERT:**
- **Held-out:** all four authorised evaluations had already run once each. The records were reconciled, with nothing repeated (`8c92c23225`).
- **Experimental serving:**
  - now states its evaluated domain;
  - API privacy tests added (`2ea1573dff`);
  - measured peak memory is 1,112 MiB.
- **Phase 2 draft:**
  - adds LoRA and span-boundary arms;
  - makes predicted-cue scope evaluation required;
  - requires fresh data for any independent claim (`c8d94df8ff`).

**SYNTAX replication draft:** authorisation summary table added (`80408bc1b6`). It is still not approved.

**Independent review:**
- `codex exec` is refused by the account usage limit until **3 Dec, 18:17**.
- The prompt is ready in `artifacts/review-codex-2026-11-27/`.
- No independent review exists yet for this work.

**New tests from coverage gaps:**
- the atlas L1 gate;
- fusion route isolation;
- usage-gate rights binding;
- upload deletion confinement.

## Update at 12:00 UTC on 27 Nov: BiomedBERT Phase 1 development complete; verification toolchain; GPU numerics

### BiomedBERT Phase 1 (`6a353a4c85`)

- All four tasks are developed and frozen. Held-out data is not opened; nothing is promoted.
- Evidence: `docs/validation/protocols/evidence/biomedbert-phase1-development-2026-11-27.md`.
- Selection split (optimistic):

| Task | Score | Comparator |
|---|---|---|
| NCBI | 0.759 | 0.628 |
| BC5CDR | 0.836 | 0.760 |
| BioScope cues | 0.831 | 0.309 |
| BioScope scope | PCS 0.382 | 0.009 |

- **Budget:** 1,996 of 14,400 s.
- **BioScope cues:** the first attempt failed on a 32,768-character cap. It was fixed (`3232dedcbe`, token-identical below the cap) and retried with the owner's approval.
- **bioscope-scope:** a memory refusal by develop's own admission check was misfiled as FAILED. The gate was fixed so such refusals are waits (`fb3ccb8f14`).
- **Next:** the owner decides on any held-out evaluation, per task, through `record-approval`.

### Verification toolchain (owner-approved)

- **Installed:** ruff, coverage, pytest-cov and mypy in `.venv-verify` (hashed lock, wheels only). The coverage overlay is `.venv-cov-overlay`. The training `.venv` is unchanged.
- **Baseline:** `docs/implementation/VERIFICATION_BASELINE_2026-11-27.md`.
- **mypy now clean on:**
  - the backend services;
  - `durable_checkpoint`, `training_state`, `run_recovery` and the queue gate (missing psutil stubs aside);
  - `common`, `gpu_guard`, the SYNTAX analysis scripts and the BiomedBERT modules.
- **Lint:** all 32 B023 findings reviewed as false positives.

### GPU numerics (`6a353a4c85`)

- Strict deterministic mode: battery and mains runs are bit-identical.
- Trainer settings: runs are nondeterministic within one power state.
- No historical run is claimed bit-reproducible.

### SYNTAX

- Closed, as recorded at 07:35.
- Replication protocol draft: `docs/validation/protocols/drafts/syntax-seed-replication-protocol-DRAFT-2026-11-27.md`. Not approved to run.
- The partition depends on `protocol_id`; see the draft.

## Update at 07:35 UTC on 27 Nov: owner closes SYNTAX stage 1; BioScope leak fixed; full-state training; toolchain request

### SYNTAX stage 1 closed by the owner (`9f9612247b`)

- The confirmation half is **not opened** and is preserved for a future, separately registered experiment.
- **Outcome:**
  - 6 of 6 runs and 146.8 of 300 guard minutes used;
  - A3 selected as single-seed exploratory;
  - confirmation not performed, so acceptance is not demonstrated (not failed);
  - no promotion; the > 98 % objective is not achieved.
- **Outcome record:** written once to `stage1-outcome.json`. The selection record is unchanged.
- **Root cause (`297e726378`):**
  - rare segments are mostly missed thin distal branches;
  - the wrong labels go to sibling branches;
  - seed variance has never been measured.
- **Draft next experiment:** a 2-run seed replication, then one centreline-aware comparison. Not registered and not authorised.

### BioScope reader (`b0ecc14153`)

- Held-out documents are now skipped by DocID before parsing and excluded from totals.
- The development-path fingerprints are identical before and after: train 1,037 documents `e916a579…`, selection 113 documents `80ef3e13…`.
- Separation is logical, not physical.
- The queue was held while idle, then relaunched; revision 4 is running again.

### Integrity, recovery and training state

- **`recovery_admission`** reports `checkpoint_integrity`: MANIFEST_VERIFIED, LEGACY_NO_MANIFEST_BYTES_BOUND_BY_OWNER_AUTHORIZATION or NOT_VERIFIED (`04cfffaeb4`).
- **Serving already verifies:** `model_inference._load` hashes the bytes before deserialising.
- **`ml_training/training_state.py`** (`2d69a59699`): full-state capture and restore.
  - A resume is bit-exact on CPU, including the sampler, augmentation and GradScaler.
  - Existing trainers are unchanged.

### Toolchain (`44da7aa242`)

- **Frontend:** `tsc` exit 0; `oxlint` exit 0 with 5 warnings.
- **Python:** only pytest is installed.
- **One approval request:** `docs/implementation/DEPENDENCY_APPROVAL_REQUEST_2026-11-27.md` (ruff, coverage, pytest-cov, optional mypy). Nothing installed.

### Still waiting

- BiomedBERT waits only for mains power.
- The mains-power numerics probe is pending.

## Update at 07:20 UTC on 27 Nov: SYNTAX stage 1 complete; durability fixes; BiomedBERT waiting for mains power

### SYNTAX stage 1 (`b0ab65a9b7`)

- **A3 replacement run:** guard exit 0 at 07:02:14 UTC; 40 epochs, best epoch 31; 32.2 guard minutes, on battery.
  - `model.pt` SHA-256 `ca3f87e2…bcca1`, equal to the hash in its report.
- **Ledger:** 6 of 6 runs, 146.8 of 300 guard minutes.
- **Amendment 6:** merged into the protocol as text; new protocol SHA-256 `672bcb56…`.
- **`stage1-decide`:** INTERVENTION_SELECTED, arm **A3**, with key (0.06, 0.332) against A2 (0.05), A1 (0.04) and A0 (0.00).
  - Labelled SINGLE_SEED_EXPLORATORY.
  - Frozen as `stage1-decision.json` (write-once) and `stage1-frozen/A3-s20261122-model.pt` (read-only, byte-exact).
- **Confirmation half:** NOT OPENED; the owner decides. On the select half, A3 meets only the segment-16c detection analogue of the registered confirmation criteria (see `docs/validation/protocols/evidence/syntax-stage1-comparison-2026-11-27.md`).

### Durability and recovery

- **Commits:** `b7ea8b4e7d`, `f319ca58f0`, `bd5e724bce`.
- **`ml_training/durable_checkpoint.py`:** generation-based checkpoint writes; 15 tests.
- **`common.save_resume`:** now writes through it, keeping `resume.pt.previous` and `resume.pt.manifest.json`.
- **`load_resume(verify_manifest=True)`:** opt-in, because of Codex's volumetric tests; a request is filed.
- **`gpu_guard` session records:** now atomic, with a schema version, guard and trainer PID plus creation time, and monotonic elapsed time.
- **`run_recovery`:** adds the PID-reuse check, duplicate trainers, `RESUME_CHECKPOINT_INVALID`, `RESUME_BLOCKED_IDENTITY_CHANGED`, `--inspect`, and `recovery_admission`, which never launches anything.

### Reproducibility evidence

- **CPU resume experiment (`a68d982864`):** a full-state resume is bit-identical; without the loader generator (as in `segment.py`) the maximum difference is 0.0276.
- **GPU probe on battery:** strict deterministic mode is repeatable; with the trainer's settings, runs differ from step 0 (loss difference 2.6e-6), because `nll_loss2d` has no deterministic CUDA kernel.
- **Pending:** the same probe on mains power, to compare power states.

### BiomedBERT

- **Queue:** revision 4 (`cpu_biomedbert_phase1_develop_r4_2026-11-27.cmd`, PID 17148) runs the tested gate (`scripts/biomedbert_queue_gate.py`).
  - It waits on: battery, under 6 GiB free memory, a running trainer, low disk, or A3 not yet ended.
  - It holds for review on: A3 not ending cleanly, an A3 checkpoint mismatch, a protocol hash mismatch, a duplicate queue, an interrupted earlier task, a frozen candidate without a report, or the budget spent.
- **Every check passes except mains power.**
- **Preflight** (`artifacts/training/resumable/biomedbert_preflight_2026-11-27.json`): encoder and 8 development files verified; sealed files checked by metadata only.
- **BioScope isolation tests:** `9ada47c459`.

### Verification loop (ECC skill, invoked)

- **Passed:** compile; 254 tests; security grep clean; diff reviewed and two docstring/spacing fixes made.
- **Not run:** pyright, ruff and coverage, because they are not installed.

## Update at 06:40 UTC on 27 Nov: A2 finished; A3 interrupted by a power-off and rerun under amendment 6; BiomedBERT queued

### A2 (class-aware sampling, seed 20261122)

- Guard exit 0 at 19:18:53 UTC on 26 Nov, after 21.6 guard minutes; 40 epochs; best epoch 30.
- `model.pt` SHA-256 `7005c9117a326591ce59dd2f16ac50e27e357425a78883c07237b85692152a21`.
- Registered key **(0.05, 0.337)**: unfloored primary 0.0502, against A1's (0.04, 0.347) and A0's (0.00, 0.364).

### A3: interrupted, then rerun under amendment 6

- The first attempt was admitted at 19:18:53 UTC (needed 24.8 minutes, 186.0 remained).
- The owner powered off at 19:19:31 UTC: event 1074 from Explorer, then logoff, sleep and hibernate. The PC resumed at 06:21 UTC on 27 Nov.
- A3 died 36 seconds in, before epoch 1. It wrote no validation output; the confirmation half and test split were not opened.
- That attempt counts as run 5 of 5. Asked in chat, the owner chose **"Rerun A3 as run 6"** (amendment 6):
  - decision record: `docs/validation/protocols/evidence/owner-decision-syntax-amendment-6-2026-11-27.md`;
  - code: `6389defb76`.
- The interrupted folder is now `A3-s20261122-interrupted-shutdown`. It was renamed only (1104 files before and after) and has an `interruption-record.json`.
- The replacement started at 06:30:02 UTC from `gpu_syntax_imbalance_stage1_A3_amendment6_2026-11-27.cmd`.
  - Its training command is identical to the amendment 5 launcher's.
  - Trainer SHA `ccdc22f1…`, protocol SHA `fff4c88e…` and manifest SHA `02e87091…` are identical to A1 and A2.
- Amendment 6 goes into the protocol JSON only after A3 finishes, so the protocol bytes stay identical for the run.

### Secondary analysis

- `scripts/syntax_stage1_secondary.py` (`567c4ccd96`, `1f11c4508d`) counts image-level TP, FP and FN per segment from the saved select-half masks.
- It reproduces the trainers' own `select_half_targets` for A1 and A2 exactly.

### BiomedBERT

- `cpu_biomedbert_phase1_develop_2026-11-27.cmd` was launched through WMI at 06:31 UTC.
- It waits for "A3 replacement end" or "A3 replacement stopped" in the SYNTAX log. It then runs the registered admission before each task: no trainer, at least 6 GiB free, at least 5 GiB disk.
- It runs `develop` for ncbi-disease-ner, bc5cdr-ner, bioscope-cues and bioscope-scope, within the 4-hour ledger.
- It never reads sealed files.
- Log: `artifacts/training/resumable/cpu_biomedbert_phase1_2026-11-27.log`.

### Other changes

- **META matrix:** META-05 is runtime and API connected; META-03 has a serving contract that is not yet wired.
- **Codex queue:** added the META-05 frontend and the META-03 serving hook.

### For the owner

**A power-off ends every detached job.** Please avoid powering off while the BiomedBERT queue runs: up to about 4 hours after A3 ends.

## Update at 19:05 UTC: A1 finished, A2 running; META-10 supervisor, META-03 lifecycle, ECE contract

- **A1 (class weights, seed 20261122):** guard exit 0 at 18:57 UTC after 21.6 guard minutes; best epoch 30.
  - `model.pt` SHA-256 `ce09dd77cdf24b427ebcd3d558f385b72e912868b2139dc5cc2a32bdaad27f25`.
  - Select half: vessel Dice 0.774, mean foreground Dice per image 0.347, macro segment Dice 0.244.
  - Segment 10: Dice 0.050 over 34 images (reference or predicted). Segment 16c: Dice 0.031 over 18 images.
  - Registered key (floor to 0.01): **(0.04, 0.347)**, against A0's (0.00, 0.364). Provisional until A2 and A3 finish.
- **A2 admission:** projection 21.6 min per arm (measured A1); needed 49.7, remaining 207.6 → admitted; started 18:57 UTC.
- **Ledger at 19:00 UTC:** 92.7 of 300 guard minutes, 4 of 5 runs.
- **META-10 (`028200962b`):** `backend/app/services/forecast_supervisor.py` and `POST /api/v1/cases/{id}/forecast-supervision`, with 25 tests.
  - Every forward-looking request abstains today: no evaluated forecast model, baseline or simulation is registered.
  - The frontend wiring is requested from Codex.
- **META-03 lifecycle (`2326db85a3`):** `calibration_artifacts.py`; the serving lookup returns None until an approved, evaluated artifact exists. 10 tests.
- **ECE contract (`b5b85fa833`):** `docs/validation/CALIBRATION_METRIC_CONTRACT.md`; the four implementations are pinned by 6 tests.
- **Also:** `4dd8e89942` (calibration functions, docstring corrections), `57de170e14` (fusion pilot tests), `84768e2cf7` (BiomedBERT held-out gate).

## Update at 18:36 UTC: A0 finished, amendments 3–5 merged, A1 running

- **Owner decision (Option 1, recorded as amendment 5, `a00dddf110`):**
  - Stage 1 only, at most 300 guard minutes and 5 runs in total; stage 2 is cancelled; no further loader changes.
  - Selection is single-seed and exploratory. The confirmation half stays sealed until the owner decides.
- **A0 (seed 20261122) finished:** early stop after epoch 30, best epoch 20, guard exit 0 at 15:17 UTC.
  - Checkpoint `model.pt` SHA-256 `f59c733acf9f985ca3e21605a2c92edf502af93dad33612e37311d7c50fb1300`.
  - Select half (99 images): vessel Dice 0.773, mean foreground Dice per image 0.364, macro segment Dice 0.234.
  - Rare segments: 10 → Dice 0.0 (11 reference images, 0 predicted); 16c → Dice 0.0002 (7 reference images, 1 false-positive image of 92).
  - Selection key (floor to 0.01): rare-segment score 0.00, tie-break 0.364.
  - Resume limitation: training data order after the epoch-7 resume differs from an uninterrupted run.
- **Protocol:** amendments 3, 4 and 5 merged verbatim (`6ff5b2290e`); the diff only adds lines. 54 SYNTAX tests passed.
- **Ledger at 18:35 UTC:** 71.4 of 300 guard minutes used (A0 65.2 + aborted A0 5.6 + A1 0.6 so far); 3 of 5 runs.
- **A1 admission (18:35 UTC):** projection 52.7 min per arm; needed 1.15 × 3 × 52.7 = 181.8; remaining 229.2 → admitted.
- **Launcher:** `artifacts/training/resumable/gpu_syntax_imbalance_stage1_A1-A3_amendment5_2026-11-26.cmd` (gitignored), started 18:35 UTC.
  - Runs `stage1-admit` before each arm; a refusal stops that arm and all later arms.
  - Since this update, an arm that exits with a non-zero code also holds later arms for review.
  - The training command is the registered one, unchanged.
- **After A3:** `python -m ml_training.syntax_stage_selection stage1-decide`.
  - If an intervention wins, freeze it and ask the owner before opening confirmation.
  - Otherwise record NO_INTERVENTION_SELECTED, with confirmation unopened.
- **BiomedBERT Phase 1:** development code complete (scope head, scispaCy and medSpaCy ConText comparators, driver with admission).
  - Training waits until SYNTAX ends and at least 6 GiB is free.
  - The held-out step deliberately refuses to run in this version.

## Update at 15:00 UTC: SYNTAX budget will not cover stage 1; BiomedBERT protocol registered

- **SYNTAX budget finding (owner decision needed before A1):**
  - Ledger: 50.7 of 240 guard minutes used, 2 of 8 runs.
  - A0 resumed epochs take about 117 s each, against the protocol's planning figure of about 29 s per epoch (1,166 s for 40 epochs). Guard telemetry shows the GPU at about 4 % use: the run is limited by CPU data loading.
  - Projection: at A0's end (about 15:36 UTC) about 148 minutes remain. A1–A3 with the corrected validation loader would take about 74 s per epoch, about 153 minutes for three arms, before heat pauses or any margin. Stage 2 cannot fit.
  - Under the rule "if the budget is insufficient, stop and report", A1 is **not** to be launched without an owner decision.
  - Amendments 3–4 are still merged after A0 finishes, as recorded; the merge does not start any run.
- **BiomedBERT Phase 1 code:**
  - Protocol registered: `docs/validation/protocols/biomedbert-phase1-v1.json` (`bd1daab8c6`).
  - Corpus readers with the sealed-file guard; integrity counts on training and selection data only.
  - Runner (`b105bd434a`): cached frozen features, four registered head candidates, budget ledger, frozen-candidate record, once-only held-out pass. 6 + 7 tests passed.
  - Still to write: the cue-conditioned scope head and the WSL baselines.
  - No training on real data yet.

## Update at 14:45 UTC (A0 running; BiomedBERT Phase 1 acquired)

Note: the "15:15 UTC" heading below was an estimate written at about 14:20 UTC. The clock times in this update are measured.

- **SYNTAX A0 resumed at 14:30:49 UTC.**
  - The game closed about 14:27. The existing watcher saw 3 quiet minutes, and every launch check passed: trainer copy `43E11BF7…0613`, protocol `BFAB67FE4BDE…`, `resume.pt` unchanged since 08:58, no other trainer, 9.7 GiB free.
  - Launcher PID 3668, guard 27604, trainer 17964.
  - The trainer logged `resumed_after_epoch: 7`: the optimizer and schedule continue, but the data order differs from an uninterrupted run, so it is not an equivalent run.
  - Epochs 8–12 took about 100 s each (epoch 8 about 228 s including start-up). Validation Dice went from 0.258 to 0.311; the selection primary stayed 0.0. These are validation numbers only.
  - Next: when A0 finishes (40 epochs), merge amendments 3–4, run A1–A3, check the Stage 2 budget.
- **BiomedBERT Phase 1** (owner-approved; `1dca71d05e`): model and corpora acquired and verified. Details in `docs/research/MEDICAL_BERT_APPROVAL_PACKET_2026-11-26.md`.
  - BioScope has no clinical text; its merge tool is not to be run.
  - Training has **not** started. It waits for SYNTAX to finish; about 3–6 GiB is free while A0 runs.
  - Before training: register the Phase 1 protocol (tasks, splits, baselines, metrics, one held-out evaluation per frozen candidate).
- **Kidney r2 `best.pt`:** full SHA-256 `bd67539d40566e5cb62e4d9c77b201200ddbc24f33b72aff179582bb3cb94a52`, unchanged on disk.
- **Review independence (owner decision):**
  - Routine reviews: `PROVENANCE_CONSISTENT`.
  - Protocol freezing: `OWNER_ATTESTED` plus explicit owner approval.
  - Integration request filed for Codex.

## Update at about 15:15 UTC (V11 live-state continuation)

- **Live state:**
  - The game is still running, so A0 is held. The existing watcher `blc3uj9lf` keeps waiting and launches nothing.
  - The GPU is idle (0 %, 41 °C). No trainer is running. About 9 GiB of memory is free.
  - SYNTAX budget: 24.2 of 240 GPU minutes, 2 of 8 runs.
  - Codex last wrote files at 13:44 UTC and has committed nothing since.
- **Kidney r2:** summarised from the stored registered result; no inference was repeated. Unchanged: `MET_DECLARED_RESEARCH_GATE`, not promoted.
- **Strict gate R4** (`e8cab66a7e`): `backend/app/services/review_provenance.py`.
  - It checks review records against file hashes and git history, with an optional owner SSH signature, and returns `SELF_REVIEW`, `UNVERIFIED`, `PROVENANCE_CONSISTENT` or `OWNER_ATTESTED`.
  - It also reports deleted, re-frozen or edited freeze receipts.
  - 25 tests passed; six mutation checks were all caught.
  - It is not wired into the gate, which is Codex's file; the request is filed.
  - The three review records from 14:00 UTC verify as `UNVERIFIED` (`ARTIFACT_NOT_COMMITTED`, `SESSION_NOT_DECLARED`). The reviewed bytes are unchanged.
- **Medical BERT approval packet** (`e8cab66a7e`): `docs/research/MEDICAL_BERT_APPROVAL_PACKET_2026-11-26.md`.
  - BiomedBERT at revision `e1354b7…`, MIT licence, publisher LFS SHA-256 `ad7bbb66…c193`.
  - Local conversion to safetensors with `weights_only=True`.
  - Training data: NCBI Disease, BC5CDR and BioScope.
  - At most 4 CPU hours.
  - Awaiting the owner. Nothing has been downloaded.
- **Volumetric resume fault tests** (`99bf12a870`): other settings, corrupted state and an overwritten snapshot are each refused before any file changes. 3 new tests; 17 passed with the existing suites.

## Update at 14:00 UTC (V11 activation)

- **Independent reviews** (Claude Code of Codex, separate sessions), all **PASS**; details in `REQUESTS_FOR_CODEX_2026-11-26.md` (`5a22891d6e`):
  - Strict gate R1, R2, R3, R5 (`strict_targets.py` `5e68958b…`): Codex's suite 125 passed; review probes 12/12 (R5 re-expressed for schema v3, plus 2 new adversarial probes).
  - Codex's fix to my volumetric resume change: a real bug in `1f92b61d27`, where a schema-1 continuation followed by a second interruption recorded the wrong stream. Volumetric suites: 46 passed.
  - GI/fracture interface note: one nit.
- All three are still uncommitted by Codex.
- **V9-005 OCR/NLP contracts** (`2569179026`):
  - OCR, document and NLP suites: 264 passed, plus 19 opt-in real-runtime tests (WSL medSpaCy and scispaCy, RadGraph-XL), all passing.
  - The three bundled RapidOCR models are now pinned by hash.
  - Medical BERT is still missing weights. An approval packet (one backbone, one corpus with verified terms) is the next step.
- **SYNTAX A0:** still waiting. The game is open (GPU idle at 0 %), and the watcher requires the game to be closed.
- **Ownership** follows Codex's V11 brief, `docs/implementation/MEDTWIN_V11_CODEX_BRIEF.md`, section 23:
  - Codex: strict gate, datasets, training pipelines, computer vision, 2D/3D, anatomy coverage, registration, specialist alignment;
  - Claude Code: Kidney/SYNTAX, reviews, NLP/BERT/OCR, evidence graph, documents, Meta-AI, analytics, security/database, integration.
- The V11 Claude Code master file named in the owner's prompt was not supplied. V9, V10 and the activation prompt were.

## State at 13:10 UTC

- **Kidney r2: finished and evaluated once.** Verdict `MET_DECLARED_RESEARCH_GATE`. Not promoted. The record is `docs/validation/results/KITS19_CPU_R2_REGISTERED_TEST_2026-11-26.md`.
  - Kidney Dice 0.923 [0.909, 0.935].
  - Tumour Dice 0.574 [0.457, 0.685].
  - 32 patients; 2 tumours missed; volume bias +34.3 ml.
- **SYNTAX A0: not resumed yet.** Admission failed at 13:00 UTC: a game (`RobloxPlayerBeta.exe`) was using the GPU (53 %, 66 °C).
  - A background watcher waits until the game has closed and the GPU has been quiet for 3 minutes. It launches nothing.
  - Then: admission checks, then `gpu_syntax_imbalance_A0_resume_2026-11-26.cmd`.
  - Guard minutes used: still 24.2 of 240.
- **SYNTAX rules:** owner-approved amendment 4 (pending file, revised `e69112c713`) and its code, `ml_training/syntax_stage_selection.py` (`59d8c5ad5f`, 19 tests).
- **Volumetric trainer:** resume schema 2 (`1f92b61d27`). An interrupted and resumed run equals an uninterrupted one exactly on CPU. Preservation goes under `history/`, with recovery validation. 45 tests pass.
- **Strict gate:** a proposed fix for R1, R2, R3 and R5, **not applied** (`00b338ceda`, `docs/implementation/patches/`). With it, 10/10 probes and 84 suite tests pass; the current gate still gives 5/10. The gate file is unchanged.
- **Codex is active again** (IDE agent) since about 12:52 UTC. It is editing organ-coverage files and running its own verification. Its uncommitted entries rose to 66. Requests and handover are in `docs/implementation/REQUESTS_FOR_CODEX_2026-11-26.md`.

This is a separate file because Codex holds `LATEST_HANDOFF.md` and `EXECUTION_LEDGER.md` as uncommitted edits. Merge it into them once those are committed.

## Owner decisions recorded in chat on 26 November

| Decision | Effect |
|---|---|
| Resume Kidney r2 from its verified epoch-34 checkpoint to epoch 50 | Relaunched 08:23 UTC through the unchanged queue launcher `artifacts/training/resumable/cpu_queue_2026-11-19.cmd` (CPU only, detached). The trainer logged `resumed_from_epoch: 34`. The 32-patient test runs once at completion, as before; its marker was absent before the resume. |
| Run the SYNTAX imbalance protocol: at most 8 runs, at most 4 GPU hours | Protocol state is `RUNS_APPROVED`. Stage 1 (A0–A3, seed 20261122) runs under `ml_training.gpu_guard` with unchanged limits, through `artifacts/training/resumable/gpu_syntax_imbalance_stage1_2026-11-26.cmd`. Outputs go to `artifacts/development/syntax-imbalance-v1/`. |
| Strict gate coverage rule | Coverage > 0.98 and incorrect refusal < 0.02 on valid in-distribution inputs; safe refusal of unsupported inputs unchanged. Recorded in `docs/reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md`. |

## Do not edit while SYNTAX runs are active

- `ml_training/segment.py`: its SHA-256 is part of every run's resume identity, so an edit strands an interrupted run.
- `ml_training/segment_imbalance.py`.
- `docs/validation/protocols/arcade-syntax-class-imbalance-v1.json`.

Kidney r2 uses `ml_training/volumetric_multichannel.py`, which must stay unchanged until it finishes. The post-kidney RNG-resume patch (V8-007) waits for that.

## SYNTAX experiment state

**Kidney r2 at resume:** best epoch 30 (validation tumour Dice 0.555, kidney 0.903). The resume holds optimizer, scheduler and scaler state but no RNG state, so it is not bit-identical to an uninterrupted run.

**Kidney r2 at 09:05 UTC:** epoch 36 of 50.

- Epoch-35 validation: tumour 0.592, kidney 0.916, macro 0.754.
- This is the new best; `best.pt` was rewritten (SHA-256 `27FC577F…`).
- Epochs take about 8–11 minutes, so it should finish in roughly 2.5–3.5 h, before its one test.
- These are validation numbers only, not test results.

**Kidney r2 at 09:40 UTC:** epoch 39 of 50.
- Training epochs now take 680–712 s; before the interruption they took 446–498 s.
- Validation runs at epochs 40, 45 and 50, so the run should finish around 12:20 UTC. The one registered test follows.

**Resume lineage**, from the trainer log:
- resumed from epoch 33 (epoch 34 then took 1,493 s);
- resumed from epoch 34 at 08:23 UTC.

**Checkpoints:**
- **The epoch-34 resume state and the epoch-30 `best.pt` no longer exist.** By design the trainer rewrites `resume.pt` every epoch and `best.pt` on each new best. They were replaced at epoch 35 and were never copied, so they cannot be preserved now. Their recorded SHA-256 prefixes are `b1cfb0…` and `87fd14…`.
- The historical failed run `artifacts/training/ct_kidney_tumour_segresnet-20261109/` is intact.

**RNG state:**
- The trainer's resume restores model, optimizer, scheduler, scaler, best state and epoch records, but no RNG state.
- Patch sampling after each resume restarts from the seed `config.seed + start_epoch - 1`, so the patch stream differs from an uninterrupted run.
- The run is reproducible from its recorded resume points, but not bit-identical to an uninterrupted run.
- The fix (save and restore the RNG state, and continue the patch index instead of re-seeding) waits until Kidney r2 exits.

**Test report script:** `scratchpad/kidney_r2_test_report.py`.
- It applies `kits19-tumour-replacement-cpu-v1` to the trainer's single stored test evaluation, using the trainer's own patient bootstrap (2,000 resamples, seed 20261119). It never predicts the test again.
- Primary: tumour Dice ≥ 0.5 over tumour-positive patients, with a lower bound ≥ 0.4.
- Guards: kidney ≥ 0.8; at most 3 zero-prediction patients; tumour volume bias ≤ 50 ml.
- Dry-run on the stored record of the failed 20261109 run, it reproduces that run's failure: tumour 0.000 with all 32 patients unpredicted, kidney 0.833 [0.804, 0.858].

Fixes made before or during stage 1, each a dated protocol amendment:

| Issue | Fix | Commit |
|---|---|---|
| Tie rule (equal primaries go to the higher foreground Dice) was not implemented in `segment.py` | Selection key is now (primary, select-half foreground Dice) | `50179eaf84` |
| The "no improvement for 10 epochs" stopping rule was not implemented | Implemented on the selection key and recorded in the run report | `50179eaf84` |
| The trainer refused the manifest: `CROSS_SPLIT_GROUP_LEAKAGE` (one near-duplicate group spans train and the confirm half, one spans train and test) | Protocol `data.train_exclusion` drops the 3 flagged training rows. Validation and test are unchanged, and the leakage check still runs on all remaining rows. | `484c9a2539` |
| No tool predicted the unopened confirm half from an exact checkpoint | `segment_imbalance predict`: SHA-checked, write-once, CPU, no TTA. Smoke-tested on the select half only: the baseline reproduced 0/11 and 0/7 rare-segment detections. | `244234948e` |
| A0's epoch-1 noise primary (0.000083) would outrank every later epoch | Primary floored at 0.01 resolution before the tie rule. The amendment records that it followed that one observation. The aborted A0 (5.6 GPU minutes, counted) is kept as `A0-s20261122-aborted-amendment2`. | `14a4804450` |

### SYNTAX paused and diagnosed (owner decision "Pause SYNTAX, diagnose", 08:59 UTC)

**Symptom:** A0 took 121–166 s per epoch against the baseline's 29 s. Guard telemetry showed about 25 s of GPU work per epoch and about 85 s of idle GPU between the end of training and the validation forward pass. Heat pauses were negligible (5 of 532 samples).

**Cause:** the validation DataLoader is not persistent. With `--workers 4` on Windows, every epoch started four new worker processes, each re-importing torch and MONAI. This ran under the guard's below-normal priority, with process-tree duty pauses, while Kidney r2 used about 8 of 16 cores.

CPU-only timings (no GPU):

| Step | Time |
|---|---|
| Import of `ml_training.segment` | 7.7 s |
| 4 fresh workers, tiny dataset | 14 s |
| 4 fresh workers, validation set | 39 s |
| Same 99 images with 0 workers | 0.9 s |
| `summarise` | 3.7 s |
| `evaluate_half` | 1.1 s |

Disk was ruled out (NVMe at 3 %) and so was guard suspension.

**Fix, first version (`8653854e49`), superseded and never used for a run:**

- Protocol runs used a 0-worker validation loader.
- The commit claimed the batches are identical with any worker count. **That was wrong.** On the real select half, 44 % of image values differed from the 4-worker batches, by at most 1.2e-6. The cause: the per-image standardisation rounds differently with the trainer's 2 intra-op threads, while workers use 1.

**Fix, current version (`6a0d96a6c7`, trainer SHA-256 `CCDC22F1…`):**

- Protocol runs build the select-half batches once, in-process, with one intra-op thread, then restore the run's thread count.
- On the real select half, all 13 batches (images and masks) are bit-identical and in the same order to A0's 4-worker batches. They load in 0.6 s instead of 44 s.
- At A0's epoch-7 weights on CPU, even the first version gave identical predictions, `summarise()` output and selection key. That is one checkpoint on one device, so it is not a general claim.
- Tests: protocol runs load once with 1 thread; the default path is unchanged; the thread count is restored on failure; bit-for-bit against a real worker on 256×256 images, a test that fails without the one-thread wrap. SYNTAX 54 passed, segmentation regressions 34 passed.

**A0 resume (owner: resume from epoch 7, no restart, isolated path preferred):**

1. When Kidney r2's process has exited, including its one 32-patient test, check that no training process remains, the GPU is idle, free RAM is at least 6 GiB and the GPU is cool.
2. Run `artifacts/training/resumable/gpu_syntax_imbalance_A0_resume_2026-11-26.cmd`. It runs the byte-exact original trainer from `artifacts/development/syntax-imbalance-v1/A0-original-trainer/segment.py`.
   - That copy is SHA-256 `43E11BF7…0613`, identical to `git show 14a4804450:ml_training/segment.py`.
   - It runs as a script with `PYTHONPATH=D:\project`; the shared `ml_training/segment.py` is not touched.
   - The launcher refuses to start if the copy or the protocol (`BFAB67FE…`) differs.
3. Checked on CPU before launch, with the trainer's own `run_identity` and `load_resume`:
   - The identity is accepted: configuration (26 keys), trainer, protocol and manifest hashes, and the run's split manifest.
   - The checkpoint holds epoch 7 (best key (0.00, 0.229)), optimizer state for 97 tensors, the scheduler at step 875 of 5,000, and RNG state.
   - The data order after the resume differs from an uninterrupted run, because the shuffle generator is re-seeded.
4. Measure the resumed epoch times against the 121–166 s seen with Kidney running.
5. After A0 finishes, merge amendments 3 and 4 verbatim from `docs/validation/protocols/pending/arcade-syntax-class-imbalance-v1.amendments-3-4.json` into the protocol, then run A1–A3 with the stage-1 launcher.

**Run ledger** (aborted runs counted; limit 8 runs and 240 guard-minutes):

| # | Run | Status | Guard minutes |
|---|---|---|---|
| 1 | A0 s20261122, aborted (amendment 2) | Aborted after epoch 1 | 5.6 |
| 2 | A0 s20261122 | Paused after epoch 7; resumes from epoch 7 | 18.6 so far |
| 3–5 | A1, A2, A3 s20261122 | Not started | – |
| 6 | Best stage-1 intervention, s20261123 | Reserved: reduced stage 2, owner-approved | – |
| 7 | A0 s20261123 | Reserved: reduced stage 2, owner-approved | – |
| 8 | – | Unused, not reserved | – |

Used: 24.2 minutes; 215.8 remain. My earlier report called the stage-2 runs "runs 7–8". That was wrong for the resume path: they are runs 6 and 7.

Stage 2 starts only if the remaining minutes cover 1.15 × twice the longest of A1–A3. Otherwise the exact shortfall is reported and no arm is chosen without the owner (amendment 4).

**Next after stage 1:**

1. Reduced stage 2 (owner-approved, amendment 4): the best intervention arm plus A0, seed 20261123 only, if the budget gate passes.
2. Choose the arm by the mean over both seeds of the floored select primary. The intervention needs a strictly higher mean than A0.
3. If A0 is chosen or the arms tie, record `NO_INTERVENTION_SELECTED` and leave the confirm half unopened.
4. Otherwise, freeze one checkpoint by the amendment rule.
5. `predict --half confirm` for the frozen candidate and the registered baseline (`3a388207…`).
6. `evaluate --half confirm --record <new file>`, once.

## Independent reviews (Claude Code of Codex)

| Item | Verdict | Where |
|---|---|---|
| Strict >98% gate (`strict_targets.py`, uncommitted) | **REQUEST_CHANGES**:<ul><li>R1: a required metric can be declared not applicable;</li><li>R2: vacuous coverage and refusal bounds pass;</li><li>R3: unknown units are accepted for TRE and similar metrics;</li><li>R5 (new, 09:40 UTC): coverage is fixed to all presented inputs, so safe refusal of unsupported inputs fails coverage, contrary to the owner's decision.</li></ul>Original six probes: 4 fail, 2 pass. Of the four added: R5 fails; the class-omission, missing-metric and failing-metric probes pass. The gate is unchanged (`e99fa52b…`); no fix applied. Handover: `docs/implementation/REQUESTS_FOR_CODEX_2026-11-26.md`. | `docs/reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md`, probes `strict_gate_review_probes.py` |
| Report alignment (`report_alignment.py`, uncommitted) | **PASS** (18 probes). Observation: GI and fracture compare only positive outputs, and the interface should say so. | `docs/reviews/REPORT_ALIGNMENT_REVIEW_2026-11-26.md`, probes `report_alignment_review_probes.py` |

## Blocked or waiting

- **Full acceptance package with PostgreSQL:** waits for Kidney r2 (about 7–8 h) and the SYNTAX runs. Docker is stopped; starting it previously pushed available RAM under the 6 GiB floor.
- **Strict gate fixes:** Codex's file.
- **Codex's 64 uncommitted files:** Codex's to commit or hand over.
