# Starting the API and worker against an existing database: side effects and procedure · 28 November 2026

**Why this exists.** `backend/medtwin.db` was migrated on 28 November (`ENTRY_KEYS_MIGRATION_PLAN_2026-11-28.md`), but the API and worker were deliberately not started against it. Normal startup writes to the database and touches the upload folder. This page lists every such side effect, read from the code at `e1b771e0ac`, so the owner can decide how and when to start them.

## Side effects of starting the API (`backend/app/main.py`, `lifespan`)

| Step | Effect on the database | Effect on files | State of `medtwin.db` on 28 Nov |
|---|---|---|---|
| `require_approved_migrations` | Read only (`schema_migrations`) | None | Passes: nothing approval-gated is pending |
| `Base.metadata.create_all` | Creates any table the models define but the database lacks | None | No-op: 0 model tables missing |
| `run_migrations` | `CREATE TABLE IF NOT EXISTS schema_migrations`; applies pending migrations; on PostgreSQL only, `ALTER TYPE ... ADD VALUE IF NOT EXISTS` | None | No-op: nothing pending |
| `upload_store.startup_cleanup` | None | Deletes leftover plaintext working copies under `UPLOAD_DIR/.work` (decrypted temporaries, never the stored uploads) | Not inspected: the real upload folder was not opened |
| `seed_reference_assets` | Inserts any missing L1 reference-anatomy rows (`anatomical_assets`); never updates or deletes | None | 8 rows exist; inserts happen only if the code lists assets not yet present |
| `seed_development_data` | Only if `DEV_SEED_ENABLED=true` (development or test only): creates the configured development user and an optional empty case | None | Depends on the environment used to start |

## Additional side effects of starting the worker (`backend/app/worker.py`)

- **The same migration, table and `.work` cleanup steps as the API.**
- **Registration:** `worker_registry.Presence` inserts a `worker_instances` row and refreshes its heartbeat while running. The database has 12 earlier rows.
- **Job processing:** `_consume` claims eligible `queued_jobs` and runs their handlers, which read uploads and write findings, measurements and run records.
  - On 28 Nov the database had 23 jobs, all `SUCCEEDED`, and none queued or running. A worker started now would claim nothing until a new upload is analysed.
  - `--drain` exits once nothing is eligible; `--once` processes at most one job.

## What has been verified, and where

- **API startup on a migrated copy:** two starts without the approval variable (Stage C behaviour check), with a temporary upload folder. Readiness reported migrations and database ready, and a synthetic entry and its retry worked.
- **The original:** passes the startup gate without approval; `create_all` would add nothing; nothing is pending.
- **Not verified:**
  - API or worker processes started against the original.
  - Sign-in as an existing account. There are no credentials to use, and none should be used.
  - The contents of the real `uploads/.work` folder.

## Recommended procedure for the owner's next normal start

1. **Stop any other process using `backend/medtwin.db`**, and record the SHA-256 of `medtwin.db` (with `-wal` and `-shm` if present).
2. **Optionally,** start the worker once on a fresh copy of the database with an empty temporary `UPLOAD_DIR`, using `python -m app.worker --drain`. It should register, find nothing eligible and exit 0.
3. **Start the API normally** (`scripts/dev.ps1`, or the usual command) without `MEDTWIN_APPROVED_MIGRATIONS`, then check `/api/v1/system/readiness`.
   - Expected: database, migrations and model registry ready.
   - `storage_encryption` reflects your key configuration. Since `e1b771e0ac` it reports only the error type if the keys are unusable.
4. **Sign in as you normally do** and open a case you know. This is the functional check of existing-user access, which only the account holder can do.
5. **Start the worker normally.** It registers itself and waits for new jobs.

**If anything looks wrong:** stop both processes. The verified backup and the rollback steps are in the migration plan. The backup is in `D:\MedTwin_Private\db-migration-2026-11-28\`.

## Disposable-copy verification, 28 Nov 17:27 (owner-approved)

**Setup:**

- A fresh byte copy of `backend/medtwin.db`, taken while nothing had it open. The original's hash still matched the cutover record (`71bbead2…`).
- A new, empty upload folder in the private folder.
- Optional NLP off, Hugging Face offline, CUDA off, `MEDTWIN_JOB_EXECUTION=worker`, no approval variable.
- **Safeguards:** the check refuses unless the app's engine is the copy and the upload folder is isolated and empty. Only counts were printed.

| Check | Result |
|---|---|
| Worker, `python -m app.worker --drain` | Started, registered, `exiting after 0 job(s)`, exit 0 in 1.4 s. No job was claimed; the copy has 23 `SUCCEEDED` jobs, none queued. |
| API startup | Readiness: database ready; migrations ready with none pending; upload storage ready. The worker check said unavailable, which is correct because the drain worker had already exited. |
| Synthetic visitor sign-in | `/auth/enter` 201, session restore 200, sign-out 204, session afterwards 401 |
| Effect on the copy | `queued_jobs` and `findings` unchanged (23 and 23). `worker_instances` 12 → 13 (the drain worker's registration) and `users` 12 → 13 (the synthetic visitor). Integrity ok. Upload folder still empty. |
| The original | Unchanged (SHA-256 `71bbead2…`); no check process left running |

**Not verified:** existing-account access. Only the account holder can do this, and their credentials must not be requested or used. Steps 3 and 4 of the procedure above are the owner's check. The worker has not been started against the original; that needs the owner's separate approval.
## Worker on the original database: read-only inspection, 28 Nov (still on hold)

The inspection ran on a byte-identical copy of `backend/medtwin.db` (same SHA-256), opened read-only, and printed counts only.

| Item | Finding |
|---|---|
| Queued jobs | 23 in total, all `SUCCEEDED` (7 `RESEARCH_MODEL_INFERENCE`, 16 `UPLOAD_ANALYSIS`). **0 queued, running or otherwise non-terminal.** |
| Leases | 0 non-terminal jobs hold a lease. The columns are `lease_owner`, `lease_expires_at`, `execution_token`, `attempts` and `max_attempts`. |
| Worker state | 12 earlier `worker_instances` rows; 0 capacity reservations; 0 execution bindings; 0 native-exit observations |
| Inference runs | 12 `COMPLETED`, 11 `NOT_RUN`. `NOT_RUN` runs are records, not jobs: the worker claims only `queued_jobs` (`job_queue.process_next`). |
| Upload cleanup | The real `uploads/.work` exists and holds 0 entries, so startup cleanup would delete nothing |

**Would starting the worker process existing medical jobs? No.** Nothing is eligible. It would:

- add one `worker_instances` row with a heartbeat;
- wait for new jobs;
- process the analysis of any upload made while it runs, which is its normal function. Inference jobs pass the existing memory-admission check.

**Controlled plan, after the owner's approval:**

1. Start the API and sign in (steps 3–4 above).
2. Run `python -m app.worker --drain` once against the original. It should log `exiting after 0 job(s)` and exit 0. This confirms registration only.
3. Then start the normal worker (`python -m app.worker`, or through `scripts/dev.ps1`).
4. **Stop** with Ctrl+C (SIGINT/SIGTERM). The worker finishes its current job, closes its registration and exits.
5. Do not start a second worker on the same database unless you mean to.
## Controlled worker start on the original, 28 Nov 17:48 (owner-approved, start-and-stop only)

**Fresh preflight; every gate passed:**

- mains power, 7.71 GiB available;
- `medtwin.db` not held by any process, with no `-wal` or `-shm`, and no other worker or API running;
- a byte-identical copy (SHA-256 `71bbead2…`) showed 23 jobs, all `SUCCEEDED`, with 0 non-terminal jobs, 0 leases, 0 bindings and 0 reservations;
- `uploads/.work` empty;
- 0 pending migrations, and the startup gate passes without approval;
- 47 model-registry entries;
- no object-store or external-service environment variables;
- every table fingerprinted (866 rows, integrity ok).

**Run:** `python -m app.worker --drain --worker-id controlled-start-2026-11-28`, with explicit `DATABASE_URL=sqlite:///D:/project/backend/medtwin.db` and `UPLOAD_DIR=D:\project\backend\uploads`, Hugging Face offline, and CUDA off.

**Result:**

- Started, logged `exiting after 0 job(s)`, exit 0 in 1.3 s; no orphan process.
- **Database:** of 38 tables, only `worker_instances` changed (12 → 13 rows, this run's registration). Integrity ok, 0 foreign-key violations, nothing pending. The original's SHA-256 is now `920a4639…`.
- **Uploads:** `.work` still 0 entries; the top-level upload file count is unchanged (207).
- No job was submitted for testing.

The worker is not running now. Continuous operation starts only when the owner starts the stack (below).

## Owner: normal start and existing-account sign-in

1. Close anything else using the database. Then, in a PowerShell window at `D:\project`, run:
   `powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Mode dev`
   - `-Mode dev` is required; the default `qa` mode starts an isolated test stack.
   - This starts the backend on port 8000 against `backend/medtwin.db`, the worker, and the web app on port 8443.
   - Add `-NoWorker` to start without the worker.
   - **Startup effects, all verified above:** no migration runs, `uploads/.work` is empty so nothing is deleted, missing reference-asset rows would be added (none expected), and the worker finds 0 eligible jobs.
2. Open `https://localhost:8443` (or the URL the script prints), sign in as you normally do, and open a case you know.
3. Tell Claude Code only whether sign-in and the case view worked. Never share your password or any session value.
4. Stop with `powershell -ExecutionPolicy Bypass -File scripts\dev.ps1 -Stop`, or Ctrl+C in the windows it opened.