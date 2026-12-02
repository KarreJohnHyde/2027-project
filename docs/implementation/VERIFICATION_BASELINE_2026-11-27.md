# Verification baseline with the approved toolchain (27 November 2026)

**Approval:** owner, in chat, for `ruff==0.17.6`, `coverage==7.17.5`, `pytest-cov==7.1.0` and `mypy==2.4.1`, plus their reviewed dependencies.

## Installation record

**Resolution:**
- Resolved with `uv pip compile --generate-hashes`; the lock is in `.cache/verify/requirements-verify.lock`, which Git ignores.
- pytest was pinned to 9.1.1, the training environment's version.
- 15 packages: ast-serialize 0.13.1, colorama 0.4.6, coverage 7.17.5, iniconfig 2.3.1, librt 0.17.0, mypy 2.4.1, mypy-extensions 1.2.0, packaging 26.4, pathspec 1.1.1, pluggy 1.7.0, pygments 2.21.0, pytest 9.1.1, pytest-cov 7.1.0, ruff 0.17.6, typing-extensions 4.16.0.
- The 11 beyond the four approved are reviewed dependencies of those tools.

**PyPI review:**
- **Advisories:** every per-version JSON has an empty `vulnerabilities` list. For coverage, mypy, librt and ast-serialize this was read from summarised page tails.
- **Licences:** MIT, BSD, Apache-2.0 and PSF-2.0; pathspec is MPL-2.0 (file-level copyleft; acceptable for a development tool that is not redistributed).
- **Maintainers of the two new dependencies:** mypy's maintainers, under the mypyc GitHub organisation.
- **Python and platform:** Python 3.12 and win_amd64 are supported.

**Install method:**
- `--require-hashes --only-binary :all:` (wheels only; no source build, so no Rust toolchain).
- `.venv-verify` (Python 3.12.15): 69.9 MB installed. Exactly the 15 locked packages; manifest in `.cache/verify/installed-manifest.txt`.
- Coverage overlay `.venv-cov-overlay` (coverage and pytest-cov only, `--no-deps`): 1.6 MB.
  - It is added to `PYTHONPATH` only for coverage runs, so tests can import torch from the training environment.
- **`.venv` (training) is unmodified:** it still cannot import coverage or pytest_cov.

## Baseline results

| Phase | Tool | Result |
|---|---|---|
| Build (Python) | `compileall` on `ml_training`, `scripts`, `backend/app` | **pass**, exit 0 |
| Lint (Python), raw | ruff 0.17.6 check-only, default rule set (408 rules; the project has no ruff configuration) | **2,741 findings**, mostly style: UP045 614, I001 467, B008 422 (FastAPI `Depends` defaults, false positives), F401 198, UP006 191, UP017 178, … |
| Lint (Python), correctness subset | `--select F,E9,PLE,B023` | **240**: F401 unused imports 198, B023 loop-variable capture 32, F841 unused variables 10. **No undefined names, syntax errors or pylint errors.** **All 32 B023 findings were reviewed and are false positives**: in every case the closure is consumed within the same loop iteration (immediate bootstrap or LBFGS calls, `issue` and `in_block` helpers used before the loop advances). Files written this session: one F401 (`scripts/tests/test_biomedbert_queue_gate.py`), fixed. The remaining F401 and F841 findings are in older or Codex-owned files, and some in protected trainers, whose source hash is part of their identity; left as recorded |
| Format (Python) | `ruff format --check` | 560 of 572 files would be reformatted. **Not applied**: a repository-wide reformat would touch Codex-owned and protected files |
| Types (Python), new modules | mypy 2.4.1, `--follow-imports=silent`, third-party types from `.venv` | Backend: `model_governance`, `calibration_artifacts`, `fusion_contracts`, `forecast_supervisor`, **no issues** after typing fixes. `ml_training`: `durable_checkpoint`, `training_state`, `run_recovery` and `scripts/biomedbert_queue_gate`, **2 errors, both missing `types-psutil` stubs** (not approved; left as a gap) |
| Tests and coverage, `ml_training` (statements + branches) | pytest-cov, 110 tests pass | `durable_checkpoint` 92 %, `training_state` 90 %, `biomed_corpora` 90 %, `run_recovery` 83 %, `gpu_guard` 83 %; total 83 % |
| Tests and coverage, queue gate | 18 tests pass | 69 % (the live-system probe is not unit-tested) |
| Tests and coverage, backend services | 120 tests pass | `calibration_artifacts` 97 %, `calibration_service` 96 %, `fusion_contracts` 95 %, `forecast_supervisor` 91 %, `model_governance` 85 %; total 94 % |
| Types (frontend) | `tsc --noEmit` | **pass**, exit 0 |
| Lint (frontend) | `oxlint` | exit 0, **5 warnings**, 0 errors (`src/lib/useAsync.ts`, `src/anatomy/AnatomyViewport.tsx`, `src/lib/router.tsx`). Not changed: React hook and fast-refresh behaviour needs a browser regression check |
| Security grep | secret, key and private-path patterns on changed files | 7 hits, **all false positives** ("mask-correction" and "task-appropriate" match the `sk-` pattern; two documents that say they do not touch `D:/MedTwin_Private`) |
| Diff review | this packet's own changes | typing-only refactors (`fusion_contracts`, `forecast_supervisor`, `model_governance`, `durable_checkpoint`, `run_recovery`) with unchanged behaviour (tests pass), plus new gate tests |

## Why the 32 B023 (loop-variable capture) findings are false positives

B023 warns when a function defined inside a loop reads a loop variable. It is a bug only if the function runs after the loop has moved on, for example when it is stored and called later: it would then see the last iteration's value. In all 32 cases, the function is called before the iteration ends:

| File:line | Closure | Where it runs |
|---|---|---|
| `backend/app/services/paired_evaluation.py:185-191` (9) | `delta` / `difference` reading `y`, `a`, `b`, `rows`, `groups` | `delta(_auroc)` and `delta(_average_precision)` are called on the next lines, inside the same pair iteration; `_bootstrap` calls `difference` synchronously |
| `ml_training/biomed_corpora.py:132-146` (4) | `walk` reading `parts`, `cues`, `scopes` | called for each sentence of the same document, before the next document is read |
| `backend/app/services/evaluation_metrics.py:214` (2) | `metric` reading `success_mask`, `denominator_mask` | passed to `_bootstrap` on the next line, which calls it synchronously |
| `backend/app/services/evaluation_metrics.py:652-653` (2) | bootstrap lambdas reading `error` | consumed by `_bootstrap` inside the same dictionary literal |
| `backend/app/services/longitudinal_intake.py:102` (2) | `issue` reading `prefix`, `exam` | called only inside the same examination iteration |
| `backend/app/services/nlp_processor.py:1321` (2) | `in_block` reading `line_start`, `block_end` | used within the same block iteration |
| `backend/app/services/nlp_processor.py:1812` (2) | `screen` updating `masked` | a per-iteration counter dictionary, used within that iteration |
| `ml_training/ecg.py:91-92` (5) | LBFGS `closure` reading `optimizer`, `a`, `z`, `b`, `t` | `optimizer.step(closure)` calls it synchronously in the same label iteration |
| `ml_training/hc18_development.py:200` (1) | bootstrap lambda reading `values` | consumed by `bootstrap_ci` on the same line |
| `ml_training/volumetric_report.py:107` (1) | bootstrap lambda reading `dice` | consumed by `bootstrap_ci` inside the same dictionary literal |
| `scripts/evaluate_head_ct_cq500.py:119` (2) | bootstrap lambda reading `y`, `p` | consumed by `bootstrap_ci` inside the same dictionary literal |

No `noqa` suppressions were added. Rewriting these closures to bind their variables as default arguments would silence the rule without changing behaviour. That is a style choice for each file's owner, not a fix.

## Typing fixes made (behaviour unchanged, tests pass)

- **`forecast_supervisor`:** a typed `_finite_number` helper replaces `isinstance` checks that mypy could not see through. The accepted values are identical.
- **`fusion_contracts`:** an explicit `None` check before the time-window arithmetic (previously guarded through `_aware`), and container annotations.
- **`model_governance`, `run_recovery`, `durable_checkpoint`:** container annotations, and `scan` no longer reuses a parameter name with a different type.

## Not executed, and why

- **Full-repository mypy:** not attempted. The baseline started with the new typed modules, as requested; older modules come next, one at a time.
- **Coverage of the whole backend and scripts suites:** not run in this packet. The full backend suite also needs PostgreSQL for three tests.
- **Independent review:** none available.
- **Full engineering acceptance:** waits for BiomedBERT to finish, Codex's changes and the resource check.

**Medical correctness is not shown by any of these results.** Coverage percentages measure which code the synthetic tests execute.
