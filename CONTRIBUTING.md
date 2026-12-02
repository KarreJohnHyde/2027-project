# Working on MedTwin

Codex owns the implementation and separate critical-review workflow under the owner's [current engineering instructions](docs/implementation/2026-11-17/OWNERSHIP_AND_REVIEW.md). Existing users, cases, uploads and original research assets must be preserved. Clinical activation and independent scientific approval are separate from software acceptance.

Use the existing pinned environments and lockfiles. Do not restart the owner's running Vite preview. Frontend checks are `npm run check`, `npm run test:runtime` and `npm run test:anatomy-assets`. Python core checks are `python -m pytest backend/tests scripts/tests -q -rs`; read every skip reason.

For a fully provisioned Windows workstation, use an **empty disposable PostgreSQL database** and the existing WSL NLP/model artifacts:

```powershell
# Set MEDTWIN_TEST_POSTGRES_URL in this process environment. Do not use an application database.
.venv\Scripts\python.exe scripts/verify_all_integrations.py --output artifacts/NEW-full-integration-run --disposable-postgres-attested
```

This command enables real NLP integrations, runs all backend and script tests, and rejects any skip, error, failure or source change. It does not install dependencies, approve dataset rights or fabricate checkpoints. An unavailable integration must be repaired or reported as blocked.

Build the frontend before running the browser suite from `tools/browser-qa`; use the existing Playwright configuration for isolated encrypted application state. Production/personal databases and uploads are never test fixtures. Keep patient text, source images, credentials, restricted data and application storage out of commits, PRs and CI artifacts.

Open a review with the concrete problem, resulting behavior, exact executed checks, input/model provenance and outstanding boundaries. Use the repository PR template. Do a separate critical-review pass covering asynchronous races, access control, migration preservation, performance and source rights. Never label synthetic or repeatedly inspected development examples as independent validation.

`origin` points to the owner's official repository, but current local and remote histories have no common ancestor. Do not reconcile them automatically or bypass the local privacy guard. Commits, pushes, merges, remote branch changes and publication require explicit owner approval.
