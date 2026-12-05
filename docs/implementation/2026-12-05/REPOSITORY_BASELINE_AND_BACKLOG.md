# Repository baseline and backlog · 5 December 2026

Claude Code checked every tracked file at feature revision `69f6acd957` on `feature/medtwin-2-integration`. This record gives the result and the ordered work that follows from it. It contains no patient data and no credentials.

## Scope and method

The index held 2,029 tracked paths. 22 of them were the owner's engineering pack under `docs/claude-engineering/` and `START_CLAUDE_CODE.md`, staged at the time of the audit. The owner committed the pack at 11:30 in `f535ff7154`, together with two FigJam architecture documents that this audit did not cover.

Every file received an automated check that fits its format. A file marked **inspected** passed a parser or an equivalent check. This is not a manual code review and does not validate any scientific result. Nothing was executed except the parsers, and no file content was written to the audit output. The per-file results are kept locally in `.cache/medtwin-audit/`, which Git ignores.

| Path group | Files | Inspected | Metadata only | Not inspected |
| --- | ---: | ---: | ---: | ---: |
| `docs` | 832 | 816 | 14 | 2 |
| `backend` | 467 | 467 | 0 | 0 |
| `scripts` | 330 | 330 | 0 | 0 |
| `src` | 163 | 160 | 3 | 0 |
| `ml_training` | 75 | 75 | 0 | 0 |
| `tools` | 62 | 62 | 0 | 0 |
| Repository root | 39 | 36 | 3 | 0 |
| `dataset_registry` | 12 | 12 | 0 | 0 |
| `benchmarks` | 11 | 11 | 0 | 0 |
| `public` | 10 | 4 | 6 | 0 |
| `.figma` | 9 | 9 | 0 | 0 |
| `model_registry` | 6 | 6 | 0 | 0 |
| `.github` | 3 | 3 | 0 | 0 |
| `supabase` | 3 | 3 | 0 | 0 |
| `MedTwin_2_Validation_Kit` | 2 | 2 | 0 | 0 |
| `evidence` | 2 | 2 | 0 | 0 |
| `rights_registry` | 2 | 2 | 0 | 0 |
| `assets` | 1 | 1 | 0 | 0 |
| **Total** | **2,029** | **2,001** | **26** | **2** |

**Checks used:**
- Python syntax tree: 832 files.
- Markdown relative links: 441.
- JSON parse with a duplicate-key check: 414.
- TypeScript, TSX, CSS and HTML: 162. These blobs are identical to those in public candidate `dd45c6c`, where CI #42 passed `npm run check`.
- `node --check`: 66.
- PowerShell parser: 16.
- CSV row shape: 14.
- PEP 508 requirement parse: 13.
- Privacy scan of the public tree: 13. These are plain-text files with identical blobs and no format parser.
- `bash -n`: 9.
- Docker build in CI #42: 6.
- YAML: 6.
- JSON with comments: 4.
- TOML: 4.
- Backend tests in CI #42: 1.

**Metadata only (26 files):**
- Images that were decoded.
- GLB files whose header length was checked.
- A PDF whose signature was checked.
- A DOCX whose archive CRC was checked.
- SVG files that were parsed as XML.

**Not inspected (2 files):** two historical `.diff` records in `docs/implementation/patches/`. No suitable check applies to them.

**Result:**
- No check failed.
- No tracked file is missing.
- No file is an unavailable Git LFS pointer.

## Findings

1. `docs/claude-engineering/README.md` (the owner's pack) has 19 links written relative to the repository root, so they resolve to `docs/claude-engineering/docs/claude-engineering/…`. The owner decides whether to correct them.
2. `docs/implementation/2026-11-19/USE_AUTHORITY.md` links to `artifacts/worker-use-authority-2026-11-19/HANDOFF.md`, which no longer exists locally. That document is a dated record, so it stays unchanged.
3. 36 documents contain 222 links to local evidence that Git ignores. Most point to `artifacts/development-2026-11-18/` (134 links), `artifacts/audits/` (19) and `artifacts/verify/` (14). These links work in this workspace but not on GitHub. Publishing that evidence requires the privacy and rights review for each item.
4. `decription.txt` (spelling as in the repository) is a dataset description from baseline commit `bfb798878f`. It is in the public tree, and nothing references it. It is recorded only; deleting or moving it needs the owner's approval.
5. Four list endpoints sort by `created_at` alone:
   - `backend/app/services/analytics_service.py:194`
   - `backend/app/routers/evaluation.py:521`
   - `backend/app/routers/prognosis.py:64`
   - `backend/app/routers/anatomy_studio.py:102`

   Records created within one clock tick can therefore swap order. Commit `85aa43bafc` fixed the same defect for the latest fusion run. Codex's review of the fix found three more cases:
   - the analysis-jobs list (`backend/app/routers/jobs.py:74`)
   - the default examination pair in the comparison (`backend/app/services/comparison_service.py:129`)
   - the examination order in the timeline and the workflow (`backend/app/routers/cases.py:539`, `backend/app/services/case_workflow.py:49`)

   On PostgreSQL, correcting an examination's date moved that examination behind another one on the same date. The default comparison then took the wrong prior examination.
6. Lab values in an uploaded report are extracted only after an analysis job is requested. On the live site, the synthetic urine rows (pH, specific gravity, ketones and protein) appeared once analysis was requested. This is how the system is designed, not a defect; my first live check omitted that request.

## Work completed on 5 December

| Commit | Change | Evidence |
| --- | --- | --- |
| `85aa43bafc` | The latest fusion run and the case statistics now break `created_at` ties by record id. | The first private gate on candidate `c314135` failed one fusion test. The cause was two runs created with the same SQLite timestamp. Two regression tests failed before the fix and pass after it. Codex review: PASS. |
| `69f6acd957` | `cross-spawn` moves from 7.1.0 to 7.1.2 in both lock files for GHSA-w3gc-668g-rf8f. | CI #41 failed its dependency audit on the new advisory. `npm audit` and `pnpm audit` now report no vulnerabilities. `package.json` is unchanged. |

**Public candidate `dd45c6c`:**
- Branch: `snapshot-2026-12-05`, which carries both commits on top of public `main` (`ce41ff4`).
- Privacy scan: clean. It read 2,971 blobs and 38 commit messages and flagged none.
- CI: [CI #42](https://github.com/KarreJohnHyde/2027-project/actions/runs/47482309250) passed all six jobs.
- Private gate: passed. The backend suite passed 2,979 tests with 5 permitted skips and no failures. Disposable PostgreSQL 16.16 served the PostgreSQL-specific tests; the other backend tests use SQLite. The scripts suite passed 1,086 tests and 10 subtests.
- Release: `main` was fast-forwarded from `ce41ff4` to `dd45c6c` at 11:24 IST. Vercel deployed both services.

## State at the start of work

- **Resources:** 5.9 GiB of 23.4 GiB RAM free, while the gate's PostgreSQL suite was running. 23.0 GB free on C: and 21.1 GB free on D:. On AC power. The GPU was idle.
- **Training:** no training job was running.
- **Models and data:** from the Codex audit of 4 December:
  - 47 registered model entries and 37 canonical checkpoint hashes, all intact.
  - 83 dataset entries.
  - 551 rights records, all `REVIEW_REQUIRED`.
- **Strict targets:** zero frozen protocols and zero strict passes. No registered model meets the strict `>0.98` target.
- **Clinical status:** no clinical activation.

## Backlog

| ID | Priority | Work | Owner | Prerequisites and gate | Tests and evidence | Rollback |
| --- | --- | --- | --- | --- | --- | --- |
| REL-05 | P0 · **Done** | Fast-forward public `main` to `dd45c6c`. Then confirm CI on `main` and the deployed site. | Claude Code | Owner release authorization (given). Full private gate PASS on `dd45c6c`. | [CI #43](https://github.com/KarreJohnHyde/2027-project/actions/runs/47486179093) passed all six jobs on `main`. Both Vercel deployments completed. Live checks with a synthetic guest passed, apart from LIVE-01. | Fast-forward `main` back to `ce41ff4`; this also needs owner approval. |
| ORD-01 | P1 · **Done locally** | Add an id tie-breaker to every ordering in finding 5. | Claude Code | None. This is local work and is not part of the released candidate. | `27fbe4fd10`. Five SQLite tests, three opt-in PostgreSQL tests and one frontend test each failed before the fix and pass after it. 455 tests in 38 related backend files, 41 frontend runtime tests and `npm run check` pass. Codex review: PASS WITH COMMENTS, twice. | Revert the commit. |
| ARCH-01 | P2 · **Done locally** | Map the 24 FigJam nodes and the 14 META workstreams to tracked source files and tests, with the gaps that have evidence. | Claude Code | None. Read-only mapping; no code changes. | [Node map](FIGJAM_NODE_SOURCE_MAP.md). A script confirmed that every cited path is tracked at `8228f4b8f9`. `scripts/verify_meta_ai_traceability.py` passed. Codex review: FAIL first, on scope and wording; all eight findings were checked against the code and fixed. The re-review passed with two comments, both fixed. | Revert the commit. |
| LIVE-01 | P1 | Guest sessions on the live site can move between Vercel instances, and each instance has its own temporary SQLite. | Owner | The owner sets `DATABASE_URL` and a storage service. Claude Code does not request or store credentials. | Repeat the live-site checks after the configuration. | No code change. |
| DOC-01 | P2 | Correct the 19 links in the engineering pack README. | Owner | Owner decision on the staged pack. | Markdown link check. | Not applicable. |
| DOC-02 | P3 | Decide how to treat links to local evidence that Git ignores (finding 3). | Owner | Privacy and rights review for each evidence item. | Markdown link check. | Not applicable. |
| DEP-01 | P3 | Review the open Dependabot pull requests, each in its own candidate. #1 updates GitHub Actions, #4 groups 15 compatible npm updates, and #2 and #3 move Playwright from 1.63.0 to 1.65.1 in `tools/browser-qa`. #5 (TypeScript 5.9.3 to 7.0.2) and #6 (`@types/node` 22 to 26) are major upgrades beyond the documented toolchain and need an owner decision first. | Claude Code with Codex review | Each candidate passes CI and the private gate. Merging a pull request publishes to `main` and needs owner approval. | CI and private gate per candidate. | Revert the commit. |
| GATE-01 | Owner gate | Rights review of the 551 records, GPU budgets, separate calibration and evaluation cohorts, the minimum review level for `review_provenance`, and strict-target protocol freezes. | Owner | Owner decisions. The experimental coronary checkpoint stays unapproved. The SYNTAX confirmation cohort stays sealed. | Not applicable. | Not applicable. |

## Recovery

- **Audit:** rerun it from a clean index with the same parsers. Results are bound to the revision and blob ids recorded in `.cache/medtwin-audit/file-audit.jsonl`.
- **Rollback:** `ce41ff4` remains the last released public revision until REL-05 completes. The local feature history stays intact.
