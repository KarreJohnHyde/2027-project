# Type-stub approval request · 27 November 2026

**Status:** `AWAITING_OWNER_APPROVAL`. Nothing in this request has been downloaded or installed.

**Why it is needed:** mypy reports `import-untyped` for three third-party packages that the repository imports. Without stubs, every call into them is typed `Any`, so mypy cannot check those call sites. The baseline run in `VERIFICATION_BASELINE_2026-11-27.md` silenced this error code for the whole run. This request replaces that blanket suppression with real stubs where a clean option exists.

**Metadata source:** the public PyPI JSON API, read on 27 Nov 2026. Only package metadata was read; no file was downloaded.

## Requested

### 1. `types-psutil==7.2.2.20261111` (recommended)

| Field | Value |
|---|---|
| Purpose | Stubs for `psutil`, which about 20 modules import. Among them: the backend admission and supervision services (`memory_admission`, `task_supervisor`, `job_queue`, `routers/system.py`), `ml_training/gpu_guard.py`, `run_recovery.py`, `volumetric_profile.py` and `scripts/biomedbert_queue_gate.py` |
| Matches | installed `psutil` 7.2.2 in `.venv` |
| Provenance | typeshed (`github.com/python/typeshed`), published by typeshed's `stub_uploader` |
| Licence | Apache-2.0 |
| Wheel | `types_psutil-7.2.2.20261111-py3-none-any.whl`, uploaded 2026-11-11 08:32 UTC |
| SHA-256 | `054f7b635fc908d3d27e49e8d274fbfed115a1a859f2edeae17519c0238286a1` |
| Dependencies | none (`requires_dist` is empty) |
| Content | `.pyi` stub files only; no executable code is imported at runtime |

**Why not the newest release:** the newest is `7.2.2.20261122` (SHA-256 `ee60d47c…8472`). It was uploaded on 22 Nov, five days ago. I recommend the 11 Nov release, which is 16 days old, so a fresh upload has had time to be noticed if it were faulty. Both are stubs for the same psutil 7.2.2.

### 2. `types-defusedxml==0.7.0.20260504` (recommended)

| Field | Value |
|---|---|
| Purpose | Stubs for `defusedxml`, used by the corpus readers (`ml_training/biomed_corpora.py`) |
| Provenance | typeshed `stub_uploader` |
| Licence | Apache-2.0 |
| Wheel | `types_defusedxml-0.7.0.20260504-py3-none-any.whl`, uploaded 2026-05-04 |
| SHA-256 | `a959e3a0a43b93e464bd625d91ec9193a2703ddc10443bdd627792485fae0b10` |
| Dependencies | none |

## Not recommended now

**`scipy-stubs==1.18.1.1`** (BSD-3-Clause, matches installed scipy 1.18.1, wheel SHA-256 `1a48be1702cad1ae9aa850c62ed157c988d990305880511d0e38994d502664f4`).

- **Why not:** it is not self-contained. It requires `optype[numpy]` (0.15 to 0.19), which brings in `numpy-typing-compat` and `typing-extensions`. That is three further packages for one stub set.
- **Proposed instead:** a per-module mypy override for `scipy.*` only, written in the configuration with its reason, rather than a run-wide suppression. It can be revisited if scipy typing errors start to matter.

## Installation plan, if approved

- **Location:** a separate directory, `D:\project\.venv-stubs`, installed with `pip install --target D:\project\.venv-stubs --no-deps --only-binary :all: --require-hashes`, using a hashed requirements file containing the two wheels above.
- **What stays untouched:** the training environment `.venv` and the verification environment `.venv-verify`.
- **How mypy finds the stubs:** `PYTHONPATH=D:\project\.venv-stubs` is set only for the mypy run. mypy asks the `--python-executable` interpreter for its search path, which includes `PYTHONPATH`. This is the same overlay approach already used for coverage.
- **Check after installing:** confirm that the `import-untyped` errors for `psutil` and `defusedxml` disappear, and report any new type errors that the stubs reveal. Those errors will be fixed or reported; they will not be suppressed.
- **Reversal:** delete the `.venv-stubs` directory. That step itself needs your approval, because it is a deletion.
