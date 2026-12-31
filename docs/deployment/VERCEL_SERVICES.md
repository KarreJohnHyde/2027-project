# Deploying MedTwin on Vercel (Services)

`vercel.json` deploys the repository as one Vercel project with two services. The owner's first deployment (2026-10-30, project `medtwin`, https://medtwin-seven.vercel.app, public, open registration) was made with the CLI from a staged copy of exactly the allowlisted files (see "Deploying from a staged copy"); this page is the operator's guide. MedTwin remains a research prototype: a deployment is not clinical validation, and real patient documents must not be uploaded to a deployment that is not approved for them.

## Topology

| Service | Root | Built as | Public route |
| --- | --- | --- | --- |
| `app` | `.` | Vite static build (`npm ci`, `npm run build`, `dist/`) | everything not routed to `backend`; extension-less paths fall back to `index.html`, missing files return 404 |
| `backend` | `backend/` | Python runtime, FastAPI `app.main:app`, Python 3.12 | `/api/*` and `/health`, path unchanged (the API owns `/api/v1`) |

- `benchmarks/` is not a service: it is a command-line load test whose result JSON the API reads.
- No service bindings: the browser calls `/api/v1` on the same domain, and the backend calls no other service.
- No worker service: analysis jobs run inside the upload request (`MEDTWIN_JOB_EXECUTION=inline`, the default), within the function's 300-second limit.
- The `app` service sends the same security headers as the nginx image (CSP, frame denial, no referrer).

Vercel Services and large functions are Beta; the Python runtime is generally available.

## How the backend is packaged

- `backend/pyproject.toml` and `backend/uv.lock`, which Vercel uses instead of `requirements.txt`, pin the same versions with two differences: OpenCV is the headless build (the GUI build that RapidOCR names needs libGL, which Vercel's runtime lacks), and `vercel-blob` is added. A backend test fails if the pins drift or the lock is stale; regenerate it with `uv lock` in `backend/`.
- PyTorch is not installed. The API starts without it; the research models report the missing dependency (their checkpoints are not in Git either).
- `backend/vercel_build.py` copies the evidence the API reads (model and dataset registries, validation reports, traceability, anatomy manifest, benchmark results) into the bundle, because Vercel bundles only `backend/`.
- The installed bundle is about 850 MB uncompressed, above the standard 500 MB Python limit, so it uses large functions (up to 5 GB). Set the environment variable `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` (Production and Preview): the project created on 2026-10-30 (Hobby plan) did not have them by default and the first build failed with `LAMBDA_SIZE_EXCEEDED` (837 MB).
- `.vercelignore` is a closed allowlist: a CLI deploy from a working copy uploads build inputs and evidence only, never datasets, databases, uploads, keys or model weights. Folders are re-opened by name (`!backend`), never with a trailing slash: the CLI tests folder paths without one, so `!backend/` left every folder closed and only 9 top-level files were uploaded (`scripts/vercel-config.test.mjs` now checks this).

## Two ways to run it

**Demonstration (nothing configured).** The SQLite database and uploads live in the instance's temporary directory, so they are lost when the instance stops (after a few idle minutes) and are not shared between instances. Browser sessions are rows in that database, so a session also ends when a request reaches another instance. On 5 December 2026, two synthetic-guest runs against the public site lost their session after five requests and after one request (`401 SESSION_EXPIRED`). Multi-step work such as a historical comparison therefore cannot be relied on in this mode. Every signed-in page shows a warning banner. Use synthetic data only.

**Persistent.** Configure all three:

1. A PostgreSQL database: set `DATABASE_URL` (a `postgres://` URL from Neon through the Vercel Marketplace, Supabase or any host works; the psycopg driver is installed). Schema creation and migrations run at start-up under an advisory lock, so instances starting together do not race.
2. A **private** Vercel Blob store connected to the project (it provides `BLOB_STORE_ID`; outside Vercel use `BLOB_READ_WRITE_TOKEN`). Every stored upload is also written there and fetched by instances that lack it.
3. `MEDTWIN_STORAGE_KEYS`: Blob storage accepts encrypted uploads only (AES-256-GCM, key held by the API), and refuses uploads without a key.

With both a database and an object store, `/api/v1/system/health` reports `temporary_storage: false` and the banner disappears.

## Environment variables

| Variable | When | Purpose |
| --- | --- | --- |
| `SECRET_KEY` | always | 32+ random characters. Without it every instance signs tokens with its own random key and users are signed out between instances. |
| `ENVIRONMENT` | persistent | `production` refuses a short `SECRET_KEY` and the development seed. |
| `DATABASE_URL` | persistent | PostgreSQL, as above. |
| `MEDTWIN_STORAGE_KEYS` | persistent | Base64 AES-256 key(s), newest first. Generate with `python -c "from app.services.storage_crypto import generate_key; print(generate_key())"` in `backend/`. |
| `BLOB_STORE_ID` / `BLOB_READ_WRITE_TOKEN` | persistent | Set by connecting a private Blob store, or a store token. |
| `DEV_SEED_ENABLED`, `DEV_SEED_USERNAME`, `DEV_SEED_PASSWORD`, `DEV_SEED_EMAIL`, `DEV_SEED_ROLE` | demonstration only | With `ENVIRONMENT=development`, creates one verified account at start-up (password 12+ characters). |
| `VERCEL_SUPPORT_LARGE_FUNCTIONS` | existing projects | `1` enables bundles above 500 MB. |

Never put secrets in `VITE_` or `NEXT_PUBLIC_` variables: those are compiled into the browser bundle. Leave `VITE_MEDTWIN_API_URL` unset so the browser uses the same domain.

### Persistent mode: settings to decide and known limits (LIVE-01, 5 December 2026)

- `MEDTWIN_STORAGE_ENCRYPTION=required` makes the API refuse any upload it cannot encrypt, instead of relying on the object store's own refusal.
- `ENVIRONMENT=production` also changes the default of `MEDTWIN_USAGE_PROFILE` from `research` to `commercial`. In that profile a model without a recorded commercial rights review is blocked, which fails closed. Set `MEDTWIN_USAGE_PROFILE=research` only if the owner decides that the public site is a research deployment.
- Browser sessions are database rows that store only a SHA-256 of the cookie value. With a shared `DATABASE_URL`, a session, its sign-out and its expiry apply on every instance. Bearer tokens additionally need the same `SECRET_KEY` on every instance.
- Rate limits are counted in each instance's memory. On Vercel the effective limit therefore grows with the number of running instances.
- The start-up schema lock is a session-level PostgreSQL advisory lock (`app/database.py`). It was tested on a direct connection. Before pointing `DATABASE_URL` at a transaction-mode connection pooler, test the lock behind that pooler or use the provider's direct connection string.
- Every instance needs the same `MEDTWIN_STORAGE_KEYS`. Before sending the first byte, a download checks the whole file: it must decrypt with a configured key and match the size and SHA-256 recorded at upload. Otherwise (a missing or wrong key, a damaged or truncated file, a changed legacy plaintext file) the API answers 500 with the generic `INTERNAL_ERROR` body, sends none of the file, and, for the patient portal, does not record a download. The stored copy is not changed, so restoring the right key makes the file readable again. Reading stops as soon as a file passes its recorded size. The check and the send use the same open file, so a file replaced in between (key rotation and durable-copy fetches both replace files) does not change what is sent; each download decrypts the file twice (check, then send). The check covers damage present when the download starts. A write into the same file after the check (MedTwin's own writers never do this) is found only while sending. An encrypted chunk that fails authentication ends the response at that chunk; on `/uploads/{id}/content` the client then receives fewer bytes than `Content-Length` (the portal sends no `Content-Length`). Bytes appended to an encrypted file are found only after the last recorded byte has been sent, when the client may already hold every byte and the server can only log the error. For a legacy plaintext file, growth ends the response before its last block, and a shorter file or a same-length change is likewise found only after its last byte has been sent. If two requests restore the same durable copy at once on Windows, and one download already holds the restored file open, the other request keeps that file instead of failing; both copies come from the same object and are checked before sending. With a malformed key (not 32 bytes after base64 decoding) a guest sign-in fails with 500: no document reaches the upload folder, the Blob store or the `uploaded_files` table, and no browser session is created, but the guest account and its empty case, which are committed before the first document is stored (`app/services/guest_demo.py`), stay in the database. See "Rotating the storage key" below.
- Each instance checks a pooled database connection before using it (`pool_pre_ping`). In the local test, an instance kept serving after PostgreSQL ended all of its connections.
- Each instance holds at most 15 PostgreSQL connections (SQLAlchemy's default pool of 5 plus 10 overflow). Hosted plans limit connections, so the limit has to cover 15 × the number of running instances. In the local test, with all 15 in use, a request waited the pool's 30 seconds and got the generic error body (a SQLAlchemy timeout maps to 500 `INTERNAL_ERROR`, not 503); the instance served again once the connections were returned.
- Nothing deletes guest data. Guest accounts, their cases and their uploads stay in the database and the Blob store after the guest session ends (`app/services/guest_demo.py`). A retention period, and whether to delete, is an owner decision; until then, use synthetic data only.

Local evidence without any hosted service: `backend/tests/test_postgres_serverless_instances.py` runs separate API processes against one disposable PostgreSQL database, with a file-backed stand-in for the private Blob store. It checks that a guest session and its encrypted uploads move to an instance that starts with an empty upload directory, that one guest cannot open another guest's case, that sign-out and expiry on one instance end the session on another, that two instances starting together on an empty schema wait for one schema creation, that an instance recovers after the database ends its connections and after its connection pool is exhausted, that an instance with another or a malformed storage key, or with a damaged durable copy, releases no document bytes, and that the right key serves the same documents again. Run it with `scripts/portable_postgres_run.py` (see `docs/implementation/PORTABLE_POSTGRES_RUNNER.md`). A hosted database and a real Blob store still need the live checks under "Checking a deployment".

### Rotating the storage key

`MEDTWIN_STORAGE_KEYS` is a comma-separated list. The first key encrypts new uploads; every key in the list can decrypt. Each file names the key that encrypted it, so a file stays readable only while its key remains in the list.

`scripts/storage_keys.py rotate --apply` re-encrypts the files of one local upload folder under the active key (`status` and a dry run come first; each rewrite is checked against the original SHA-256 before it replaces the file). It does not rewrite the durable copies in the Blob store, and on Vercel each instance's upload folder is temporary, so instances keep fetching the copies encrypted with the old key. In hosted persistent mode there is no tested way to retire a key: keep every key that encrypted a durable copy.

1. Generate the new key in `backend/` with `python -c "from app.services.storage_crypto import generate_key; print(generate_key())"`. Store it with the other deployment secrets; never in a `VITE_` variable, a repository file or a log.
2. **Add it for reading first.** Set `MEDTWIN_STORAGE_KEYS` to `OLD,NEW` in every Vercel environment that shares the database and Blob store, then redeploy. New uploads are still encrypted with the old key, so an instance that has not yet restarted can read everything.
3. **Make it active.** When no instance of the previous deployment is serving, set `NEW,OLD` and redeploy. New uploads now use the new key; earlier files still decrypt with the old one.
4. **Check.** `/api/v1/system/readiness` reports `storage_encryption.active_key_id` (the first 8 bytes of the key's SHA-256, in hex, which does not reveal the key) and `configured_keys`. Repeated requests should show the same values. Download one document uploaded before the rotation and one uploaded after it.
5. **Keep the old key.** Removing a key makes every file it encrypted unreadable (500 `INTERNAL_ERROR`). If that happens, put the key back: the files themselves are not changed by a failed read.

Steps 2 and 3 are separate so that no instance ever meets a file encrypted with a key it does not have.

## First professional account (persistent mode)

No public endpoint grants a professional role and the development seed is refused in production. With the hosted database's URL exported in a local shell, the operator runs, from `backend/`:

```powershell
$env:DATABASE_URL = '<the deployment database URL>'
$env:MEDTWIN_PROVISION_PASSWORD = '<a new password, 12+ characters>'
python -m app.provision --username dr.example --email dr@example.org --role clinician
```

An existing self-registered account is verified and given the role without touching its password. Every change is audit-logged.

## Project settings outside `vercel.json`

- **Git LFS** (Project Settings → Git): the published repository stores the 3D models (`public/models/*.glb`) and images in Git LFS. Without LFS the deployment serves 131-byte pointer files and the anatomy viewer cannot load them.
- **Request size**: Vercel accepts at most 4.5 MB per request. Larger uploads are rejected before reaching the API; the app shows an HTTP 413 message.

## What does not work on Vercel

- Research-model inference (no PyTorch, no checkpoints in Git), GPU telemetry and the background worker.
- Uploads above 4.5 MB (photographed report packets are usually smaller; DICOM series and volumes often are not).
- The derived anatomy library (not in Git; only the simplified reference models are published).

## Deploying from a staged copy

The 2026-10-30 deployment copied the files the allowlist admits (260 files, 8.8 MB) into a folder outside the
repository with no Git metadata, ran `scripts/privacy_scan.py --paths` on that folder (exit 0), built it with
`npm ci` and `npm run build`, and deployed it with `vercel link --project medtwin` and `vercel deploy --prod`. The
CLI's debug output (`--debug`, "Found N files") confirms the uploaded count matches the staged count. A production
deployment is public: Vercel's deployment protection applies to preview URLs only.

## Checking a deployment

`/health` and `/api/v1/system/readiness` report the database, migrations, upload storage (`temporary`, `durable_copies`), encryption and the model registry. After deploying: sign in, open a deep link directly (for example `/cases`), upload a small synthetic report, confirm it is analysed, and, in persistent mode, confirm it is still readable after the instance has been idle for ten minutes.

Local checks without deploying: `node --test scripts/vercel-config.test.mjs` and the backend tests `test_serverless_runtime.py`, `test_durable_storage.py` and, with a disposable database in `MEDTWIN_TEST_POSTGRES_URL`, `test_postgres_smoke.py`.
