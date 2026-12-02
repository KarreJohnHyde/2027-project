# Dependency approval request: Python verification tools (27 November 2026)

**Status:** awaiting the owner's decision. Nothing has been downloaded or installed.

## Why

The verification-loop skill has six phases. For the Python code, three of them could not run: type checking, linting and coverage. The tools are not installed.

## Inventory: what is already installed

| Area | Tool | Status | Result today |
|---|---|---|---|
| Python tests | pytest 9.1.1 (pinned in `backend/requirements-dev.txt`) | installed | used for every test run |
| Python lint | ruff, flake8, pylint | **none installed** | not run |
| Python types | mypy, pyright | **none installed** | not run |
| Python coverage | coverage, pytest-cov | **none installed** | not run |
| Python installer | pip | not in `.venv` | `uv 0.13.4` is installed at `C:\Users\johnn\.local\bin\uv.exe` |
| Frontend types | `tsc` (`npm run typecheck`) | installed | **exit 0** (8 s) |
| Frontend lint | `oxlint` (`npm run lint`) | installed | **exit 0**: 5 warnings, 0 errors (React-hook and fast-refresh advisories in `src/lib/useAsync.ts`, `src/anatomy/AnatomyViewport.tsx` and `src/lib/router.tsx`) |
| Frontend format | `oxfmt` | installed | not run |

The frontend needs nothing new.

## Requested packages (one decision)

Versions, licences and sizes were read from PyPI's JSON on 27 November 2026.

| Package | Version | Licence | Wheel (Windows, CPython 3.12) | Size | Runtime dependencies | Purpose |
|---|---|---|---|---|---|---|
| ruff | 0.17.6 | MIT | `ruff-0.17.6-py3-none-win_amd64.whl` | 10.4 MB | none | lint (replaces flake8, pylint and isort; no overlap) |
| coverage | 7.17.5 | Apache-2.0 | `coverage-7.17.5-cp312-cp312-win_amd64.whl` | 0.23 MB | none | coverage measurement |
| pytest-cov | 7.1.0 | MIT | `pytest_cov-7.1.0-py3-none-any.whl` | 0.02 MB | coverage[toml] ≥ 7.10.6, pluggy ≥ 1.2, pytest ≥ 7 (all satisfied by the two rows above and the installed pytest) | `--cov` for pytest |
| mypy (optional; see below) | 2.4.1 | MIT | `mypy-2.4.1-cp312-cp312-win_amd64.whl` | 11.4 MB | typing_extensions, mypy_extensions, pathspec, librt, ast-serialize | type checking |

**Total download:** about 10.7 MB without mypy, and about 22 MB plus mypy's dependencies with it.

**Type checker: choose one only.**
- mypy is recommended over pyright. The PyPI pyright wrapper downloads a Node package at first run, which is a second, unpinned download.
- mypy brings two dependencies I have not reviewed: `librt` and `ast-serialize`. Their versions, licences and sizes would be listed before installing.
- Expect many findings at first: most of `ml_training/` and `backend/` was written without strict typing. The first run would be a baseline, not a gate.

## Installation

- **Destination:** the project environment `D:\project\.venv` only. Nothing global, no system Python, no hooks.
- **Method:**
  1. Run `uv pip install --python .venv\Scripts\python.exe ruff==0.17.6 coverage==7.17.5 pytest-cov==7.1.0` (plus `mypy==2.4.1` if approved).
  2. Then pin the same versions in `backend/requirements-dev.txt`.
- **Integrity:** uv verifies the hashes PyPI publishes for each file.
  - A pinned, hashed lock (`uv pip compile --generate-hashes`) can be added if you want reinstallation reproducible byte for byte.

## Security notes

- All four come from PyPI over HTTPS and carry no install scripts; they are wheels, not source builds.
- ruff ships a compiled binary (written in Rust) inside its wheel. It is a development tool only; it adds no Rust code, toolchain or build step to MedTwin, consistent with the decision to defer Rust.
- None of them needs network access, credentials or telemetry at run time.
- None of them reads data outside the paths given on the command line.
- None reads patient data. Lint, type checking and coverage run on source code and synthetic tests.

## Expected benefit

The three missing verification-loop phases (lint, types, coverage) could run on every work packet. Coverage would show which durability, recovery and governance paths the tests do not reach.

## Not requested

- black: ruff formats.
- flake8, pylint, isort: replaced by ruff.
- pyright: overlaps with mypy.
- bandit and pip-audit: a separate security-tooling decision if wanted.
