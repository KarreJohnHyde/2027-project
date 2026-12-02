# P0-1 execution report: reproducible evidence and verification, 20 November 2026

**Outcome: every executed check passed.** The write-once evidence package for commit `a8d475e2ff` verifies with no findings. No user record, upload or checkpoint changed. Four CI checks could not run offline and are listed as NOT_RUN.

This is Claude Code's own report. It is not independent verification. Codex's independent review is requested in `CODEX_REVIEW_BRIEF_P0-1.md`.

> **Independent review result (21 November): CHANGES_REQUIRED** (`CODEX_REVIEW_P0-1.md`). Several statements below were stronger than the evidence. They are left as written, and the **Errata** section at the end corrects them. The frozen evidence is unchanged.

- **Frozen evidence index:** `artifacts/evidence/p0-1-2026-11-20/EVIDENCE_INDEX.json`, SHA-256 `9df22e3b1f97dc2bedca5c69ab2b21c3a496a38e13264c45f4d678886a9d7a39`. It lists 43 files with hashes and the source state of each. The evidence files are read-only.

## 1. Source state

- **Commit.** `a8d475e2ff8cbb74a756e64c4d5323c7c426d9e9` on `feature/medtwin-2-integration`. Local only, not pushed.
- **Tree.** Before the run, the only local changes were three plan documents: the takeover ledger, the OCR results record and the P0 plan. The runner backed them up, set them aside with `git stash`, and confirmed `git status` was empty. Every suite therefore ran on exactly the committed tree. Afterwards it restored the documents and confirmed they were byte-identical. `git status` was still empty after the tests (`run/tree-after-tests.txt`), so no suite wrote into tracked or unignored paths.
- **Other agents.** The Codex desktop app and its editor extension were running. No tracked file was written between the commit (21:13 local) and the end of the run, apart from the runner's own stash and restore.
- **Concurrent load.** Two processes competed with the suites:
  - CPU: pancreas training (cache building and epochs, below-normal priority, about 6.6 cores on average);
  - the malaria GPU trainer, which had crashed at about 21:08 with a CUDA out-of-memory error, before P0-1 started. Its process had not exited and spun about 0.7 of a CPU core while doing no GPU work. It was found after P0-1 and stopped at 23:23 with the owner's approval (`owner-decisions-2026-11-20.md`, decision 5; `artifacts/development/malaria-imagenet-gpu-v1/crash-record.json`).

  All tests ran with CUDA hidden.

## 2. Environment (`run/environment.json`)

| Item | Value |
| --- | --- |
| OS | Windows 11 (10.0.26300) |
| Python | 3.12.10, project `.venv`. CI uses 3.12 |
| Python packages | 290, recorded in `supplement/installed-packages.txt` (SHA-256 `6751464b…`). The runner's `pip freeze` file is empty because this virtual environment has no pip. The list was taken from package metadata after the run; the newest install in the environment is from 15 November, so nothing changed during the run |
| Node / npm | v24.22.1 / 11.19.1. **CI uses Node 22** |
| PyTorch | 2.14.1+cu130 (CUDA 13.0 build); CUDA hidden in every test step |
| GPU | RTX 5060 Laptop, driver 617.14, 8 GB (busy with the malaria job) |
| Docker | 29.9.3 |
| Lock files | Hashes in `environment.json`: `package-lock.json`, `pnpm-lock.yaml`, backend requirements, `uv.lock`, browser-QA lock |

## 3. Results at `a8d475e2ff`

| CI job / step | Command | Result | Time |
| --- | --- | --- | --- |
| Backend (core Python) | `pytest backend/tests scripts/tests -q -rs` with CI variables, plus a disposable PostgreSQL | **2,783 passed, 0 failed, 5 skipped** | 33 min |
| Frontend: type-check, lint, build | `npm run check` | passed | 14 s |
| Frontend: anatomy assets | `npm run test:anatomy-assets` | passed | 1 s |
| Frontend: runtime | `npm run test:runtime` | passed | 1 s |
| Frontend: surface geometry | `node --test tools/asset-pipeline/surface-bounds.test.mjs` | passed | <1 s |
| Browser: build | `npm run build:check` | passed | 1 s |
| Browser regression (Edge) | `npx playwright test` | **65 passed** | 6.5 min |
| Docker: Compose configuration | `docker compose config --quiet`, plain and hardened | passed | 2 s |
| Docker: worker profile isolation | `node tools/compose-qa/verify-profiles.mjs` | passed | 2 s |

**Skipped tests (5), each with a stated reason:**

- medSpaCy and scispaCy need `MEDTWIN_TEST_WSL=1`;
- RadGraph-XL needs `MEDTWIN_TEST_RADGRAPH=1`;
- two symbolic-link tests: this Windows account cannot create symbolic links.

**Departures from CI:**

- `-p no:cacheprovider` was added.
- `MEDTWIN_TEST_POSTGRES_URL` pointed at the disposable PostgreSQL container, so the PostgreSQL variants ran instead of skipping. This covers the CI PostgreSQL job.
- Edge was used instead of Playwright's Chromium.
- Node is 24, not 22.

### Comparison with the reported 2,301 (`comparison/junit-comparison.json`)

| Run | Scope | Result |
| --- | --- | --- |
| 20 November, uncommitted tree | `backend/tests` only | 2,300 passed, 1 failed, 5 skipped. The failure, the PostgreSQL smoke test's fixed pseudonym, was fixed and passed on rerun the same day, giving the reported 2,301 |
| P0-1, `a8d475e2ff` | `backend/tests` | 2,306 passed, 0 failed, 5 skipped |
| P0-1, `a8d475e2ff` | `scripts/tests` | 477 passed |

- **Five backend tests are new since the earlier run:** two segmenter serving-parity cases, an unknown-architecture refusal, flip test-time-augmentation parity, and an unknown-augmentation refusal.
- **No earlier test is missing.**
- **One outcome changed:** the PostgreSQL smoke test, from failed to passed.

### Not run, with reasons (also in the package's open blockers)

| CI check | Reason |
| --- | --- |
| Dependency advisories (`pip-audit`) | Not installed. It queries an online advisory database, so running it needs the owner's approval to download it and send the dependency list |
| `npm audit`, the pnpm lock check and `pnpm audit` | Online registry and advisory queries; `npm ci` would also reinstall `node_modules` |
| Docker image build, disposable deployment and deployment smoke test | Builds and starts a deployment beside running containers and pulls base images. The Compose configuration and profile checks ran instead |
| Playwright Chromium install | Edge was used |

## 4. User data and checkpoints (`run/preservation.json`)

Snapshots were taken before and after with read-only connections. Only hashes are stored. *(Corrected in Errata E1: uploads were compared by size and modification time, not by content hash.)*

| Item | Before | After | Change |
| --- | --- | --- | --- |
| Development database rows | 834 | 834 | One row in `worker_instances` changed: the running development worker's own presence record. No user, case, upload, run or audit row changed. Integrity check `ok` both times |
| Stored uploads | 217 | 217 | none added, removed or modified |
| Registered checkpoints | 37 | 37 | all 37 match their registry hashes; none changed |

## 5. Evidence package

- **Package.** `artifacts/evidence/p0-1-2026-11-20/package`, built by `scripts/evidence_packages.py build-current`:
  - kind `RELEASE_COMMITTED_SOURCE`, commit `a8d475e2ff`, working tree clean;
  - 1,725 tracked source files hashed;
  - registry and dataset states recorded;
  - 112 historical evaluation files referenced by hash only;
  - 13 open blockers: 9 from the requirements register and the 4 NOT_RUN checks above.
- **Manifest.** SHA-256 `75d738546c2ba2476970b3938412853db5b48ea893ea6529a226ddc9ccee215b`.
- **Verification.** `verify-current` gives **CURRENT_PACKAGE_VERIFIED**, with no findings, no registry change and no checkpoint change.
- **Historical packages (13 November)**, re-verified into `historical/`. Each verdict is unchanged from 15 November, and none of these packages was modified:

  | Package | Verdict |
  | --- | --- |
  | universal | `HISTORICAL_REPRODUCTION_UNAVAILABLE` |
  | completion | `HISTORICAL_EVIDENCE_MODIFIED` |
  | review | `HISTORICAL_REPRODUCTION_UNAVAILABLE` |

## 6. Registry reconciliation (`reconciliation/reconciliation.json`)

- 47 registry entries; 37 have checkpoints, and **37 of 37 hashes match**.
- Every evaluation report, model card, held-out prediction set and applicability reference that is named exists. Every applicability reference hash matches, and `validation_status.json` agrees with the registry.
- **Two gaps (P0-4):** the evaluation reports of `brain_ct_rsna_ich_classifier` (`rsna-ich-slice-multilabel`) and `ecg_mitbih_beat_classifier` (`mitbih-aami-beats`) name dataset tasks that are absent from `dataset_registry/tasks.json`. Their rights and eligibility are recorded only in the model bundles.

## 7. Model results examined during P0-1

- **Polyp segmenter, same-protocol comparison** (`artifacts/implementation-2026-11-20/polyp-adoption/same-protocol-comparison.json`).
  - **Setup:** both checkpoints' saved test masks were re-scored by one scorer against the same publisher masks. The 120 test image IDs are identical, the dataset version is `4c97d049…` and the input is 352 px.
  - **Reproduction:** the scorer reproduces both reported results: 0.7679 (MONAI U-Net, 25 October) and 0.8494 (ResNet-18 U-Net, 20 November).
  - **Difference:** +0.0815, paired image bootstrap 95 % CI [0.050, 0.114]. The new model is better on 95 images and worse on 24. Native resolution gives the same result.
  - **Caveats:** Kvasir-SEG has no patient identifiers, so the interval resamples images and may be too narrow. The gain belongs to the training recipe as a whole (architecture, ImageNet initialisation, schedule), not to the architecture alone.
- **Liver CT, CPU run** `ct_liver_tumour_segresnet_cpu_r1` (protocol `msd-liver-cpu-v1`): **FAILED_DECLARED_TARGET**.

  | Criterion | Result | Target | Outcome |
  | --- | --- | --- | --- |
  | Liver Dice | 0.934 (lower bound 0.918) | 0.90 | pass |
  | Tumour Dice, 19 tumour-positive patients | 0.368 (lower bound 0.219) | 0.40, lower bound 0.30 | **fail** |
  | Tumour-positive patients with no tumour predicted | 3 of 19 | at most 30 % | pass |

  The run, checkpoint and verdict are kept. Nothing is registered, and the thresholds are unchanged.

## 8. Resources (`resources/summary.json`)

- **Sampling.** Every 30 s from 22:56 local, when the Python suite was 64 % complete, until the runner finished, giving 38 samples. The first 64 % of the Python suite was not monitored, because monitoring was added at the reviewer's request after the run started.
- **CPU.** Mean 74 % during the Python suite and 83 % during the browser suite.
- **Memory.** Free RAM never fell below 3.0 GB.
- **Disk.** Reads peaked at 45 MB/s and writes at 22 MB/s.
- **Who used the CPU.** Pancreas training averaged about 6.6 cores at below-normal priority, and the tests ran at normal priority.
- No failure or stall occurred, so no rerun was needed.

## 9. Which evidence comes from which source state

| Clean tree at `a8d475e2ff` (P0-1) | Uncommitted working tree, 20 November, before the commit (not re-executed) |
| --- | --- |
| Every suite in section 3, the package and its verification, the historical re-verification, the reconciliation, the polyp same-protocol comparison, and the liver verdict (the judge ran from the commit; training ran 16:14–22:38 on the then-uncommitted tree) | The earlier full suite (`full-suite-final`), the polyp applicability rebuild, CPU serving parity (`serving-parity-cpu.json`), both OCR candidate comparisons, and the private counts-only OCR diagnostic |

## 10. Defects found during P0-1

1. `scripts/evidence_packages.py` `build_current` labels copied evidence `NEW_EXECUTION_2026_11_15` whatever the date. P0-1 avoided `--new-evidence` and indexed its evidence separately. Fix: label with the package's own date, with a regression test.
2. The project `.venv` has no pip, so `pip freeze` returns nothing. Future runners should record packages from package metadata.
3. Dataset registry gaps for RSNA ICH and MIT-BIH (section 6).
4. The local toolchain differs from CI: Node 24 against 22. A CI run on a pushed branch would close this, but pushing needs the owner's approval.

## 11. Remaining blockers

- **The four NOT_RUN checks above.** The advisory scans need the owner's approval for network use.
- **13 November historical packages.** They cannot be reproduced; that stays recorded, and P0-1 is their current replacement.
- **Scientific holds (unchanged):**
  - the failed kidney tumour model;
  - liver tumour now also below target;
  - no independent annotated NLP corpus;
  - MedCAT pack not verified;
  - no longitudinal cohort;
  - no verified registration references;
  - wrong-modality acceptance, which is P0-2.

## Errata after independent review (21 November 2026)

Codex's review (`CODEX_REVIEW_P0-1.md`) found the following. Each was checked against the code by Claude Code. The frozen P0-1 evidence is not edited. A correction record sits beside it in `artifacts/evidence/p0-1-2026-11-20/corrections/`.

| # | Statement in this report | What the evidence actually establishes | Fix for future runs |
| --- | --- | --- | --- |
| E1 (review D1) | "217 uploads unchanged"; "only hashes are stored" | The runner compared each upload's **size and modification time**, not its content. A same-size edit that kept its timestamp would not have been seen. The database (row hashes) and the checkpoints (file hashes) were compared by content | `scripts/run_verification_package.py` hashes every stored upload's bytes |
| E2 (review D2) | `run/SHA256SUMS` lists the run files | It was written before the runner's final `done` log line, so its `runner.log` entry is stale (23 of 24 entries match). The frozen `EVIDENCE_INDEX.json` hashes the final log correctly. This is an ordering error, not tampering | The checksum file is written last |
| E3 (review D3) | Environment recorded | The in-run `pip freeze` failed silently and left an empty package list. The 290-package list was taken after the run, from package metadata, and sits outside the frozen index | Packages come from package metadata, and a capture failure is recorded |
| E4 | Database preserved | The before and after snapshots read each table separately, not in one transaction, so they are not an atomic database-wide snapshot. Only the worker presence row differed | Snapshots are read inside one transaction |
| E5 (review D4) | Brief: after the docs commit, `verify-current` lists every changed tracked file | `verify-current` re-hashed only the recorded inventory. It never reported the four documents *added* by the docs commit, nor any untracked source | `verify_current` now reports added tracked and untracked source as mismatches (regression test) |
| E6 (review D5) | — | Confirmed: copied evidence was labelled `NEW_EXECUTION_2026_11_15` whatever the date. P0-1 copied none, so no P0-1 file is mislabelled | Fixed, with a regression test |
| E7 (review D7a, D7b) | The GPU guard limits each job | Overlapping heat and duty pauses could leave a job suspended while reported as running: Windows counts suspensions. An error or interruption in the guard left its job suspended and unreaped | Commit cfa63d8c3e added one suspension controller and cleanup on interruption. *Correction after round 2:* that fix did not cover every path, and "owned cleanup on any exit" overstated it. A refused resume, setup failures, discovery refusals, an exited root and cleanup-stage errors were still open, and so were interval accounting and the traceback heuristic (R2-G1 to R2-G4). They are fixed in the commit after cfa63d8c3e, with regression tests |

**Independent test sample.** Codex ran 94 tests of its own choosing. The first run gave 91 passed, 1 failed and 2 skipped; the failure was an HTTP 409 in the photo-report OCR test. That test then passed alone and in a full rerun of the same 94 (92 passed, 2 skipped).

~~For a fresh inline job, a 409 can only come from a refused execution claim.~~ **Corrected after Codex round 2:** that was wrong. For a fresh inline job a 409 can also come from a lease lost after a successful claim (`JobLeaseLost`, returned as `JOB_EXECUTION_REVOKED` by `error_contract.py`; Codex reproduced it) or from a concurrent cancellation. The original response body was not recorded, so **the cause of that 409 is unresolved**. The test now pins memory admission, as other tests that do not test admission already do. That removes one possible cause, not the others. The assertion prints the response body if it happens again. The original failed test record is kept.

Codex's two PostgreSQL tests were skipped because its sandbox had no database URL. So the earlier PostgreSQL failure is **not independently confirmed** as passing.

## 12. Next

1. **Codex independent review** of this evidence, commit `a8d475e2ff` and the P0-2 proposal (`CODEX_REVIEW_BRIEF_P0-1.md`). Codex must not modify the evidence, open private patient documents or promote the gate.
2. **P0-2** (`P0-2_MODALITY_GATE_PROPOSAL.md`) only after that review. The modality gate is not promoted before then, and 95 % wrong-modality refusal is a minimum research milestone, not clinical validation.
