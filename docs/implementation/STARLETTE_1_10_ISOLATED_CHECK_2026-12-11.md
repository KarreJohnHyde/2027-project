# Starlette 1.10.0 isolated check · 11 December 2026

Owner decision B9 (9 December 2026): `starlette==1.10.0` is approved if the version exists on PyPI and fits the lock; install it in an isolated environment first, then run regressions; do not change `.venv` while a regression runs on it.

## Facts checked

- PyPI lists starlette 1.10.0 (requires Python >= 3.11, `anyio>=4,<5`). FastAPI 0.159.1, pinned in `backend/requirements.txt`, requires `starlette>=0.46.0`.
- `backend/uv.lock` already pins starlette 1.10.0. The working `.venv` has 1.9.0.

## Isolated environment

`C:\MedTwin_Envs\starlette110-overlay`: a new venv from the same Python 3.12.10 whose own site-packages holds only starlette 1.10.0 (installed with `--no-deps`) and a `.pth` file that appends `.venv`'s site-packages after it. Imports resolve starlette 1.10.0 from the overlay and everything else from `.venv`; `.venv` was not modified (it still reports 1.9.0).

## Regression

The 13 web-layer backend test files (auth and access, browser sessions, full pipeline API, fusion routes, managed uploads, model router, registration authority, router integrity and concurrency, upload form parsing), run from `backend/`:

| Environment | Result |
| --- | --- |
| Overlay, starlette 1.10.0 | 129 passed, 2 skipped, 0 failed |
| `.venv`, starlette 1.9.0 | 129 passed, 2 skipped, 0 failed |

The two skips are the same in both runs. JUnit files were written to the session scratch folder only.

## Not done

- The full backend suite and the PostgreSQL acceptance run were not repeated under 1.10.0: the GPU training queue was running and available memory was about 5.8 GiB, below the 6 and 7 GiB floors.
- `.venv` is not upgraded yet. Upgrade it (`uv pip install starlette==1.10.0` or a lock sync) only when no training job or regression is using it, then run the full private gate before any release.
