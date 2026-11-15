# Phase P0, final stabilization (2026-11-15, evening)

Local work only; nothing pushed. Measured on the development workstation (16 logical CPUs, 23.4 GB RAM) while the
GastroVision development experiment was training on the CPU.

## 1. Database connection exhaustion

**Root cause.** A request's SQLAlchemy session takes a pooled connection at its first query and keeps it until the
transaction ends. Authentication (`get_current_user`) is the first query of almost every request, so every
authenticated request held a connection for its entire duration, including endpoints that never touch the database
after sign-in (`/capabilities`, `/modalities`, `/models`, `/analytics/research`, `/chest-radiograph-model`). Under CPU
load those endpoints computed for 30-45 s; 40 of them filled the 20 + 20 pool and sign-in waited 30 s and failed. The
readiness endpoint did the same with its own session (a `SELECT 1`, then slow registry and storage checks).

**Fix.** `app.services.auth.release_connection(db)` ends the authentication transaction right after the user is loaded
(committing any session-refresh write, without expiring the loaded user), so the connection returns to the pool before
the endpoint runs; later queries open their own short transactions. `/system/readiness` does its database reads first
and releases before the slow checks. Authorization is unchanged (case access is still checked by fresh queries). The pool
size was not raised. Tests: `backend/tests/test_db_connection_release.py`.

**Observability.** `app.services.db_pool_monitor` records connection hold time per route template, peak checked-out
connections, pool timeouts and request latency (aggregates only; no request content). Readable at
`GET /api/v1/system/db-pool` only when `MEDTWIN_DB_POOL_METRICS=1`.

**Reproduction and measurement.** `scripts/db_pool_stress.py` starts a throwaway backend configured like the browser
suite (SQLCipher database, encrypted uploads, inline jobs, synthetic seed), then for 60 s sends 48 concurrent workers
through every resolvable GET endpoint (95) while a probe signs in every 0.25 s and 12 busy-loop processes load the CPU.

| Measure | Before | After |
| --- | --- | --- |
| Requests completed in 60 s | 924 | 1,571 |
| Sign-in failures | 3 (500 and dropped connection) | 0 |
| Sign-in latency p95 / max | 30.5 s / 30.5 s | 1.70 s / 2.14 s |
| Peak connections checked out (of 40) | 40 | 21 |
| Pool timeouts | 2 | 0 |
| Longest connection hold | 44.7 s (`/analytics/research`) | 2.07 s (`/cases/{id}/provenance`) |
| Server 500 responses | 10 | 0 |

Raw reports: `artifacts/db-pool-2026-11-15/before.json`, `after-auth-release.json`, `after.json`, `after-final.json`.

**Second defect found by the stress test.** `GET /uploads/{id}/wsi/tissue` returned 500 for any upload that is not an
imaging container (`ImagingReadError` escaped before the whole-slide check). It now returns the intended 400
`NOT_A_WHOLE_SLIDE_IMAGE`; test `backend/tests/test_wsi_tissue_refusal.py`. Dropped connections seen in the first
measurements were a client keep-alive race (client reused a connection as uvicorn's 5 s idle timeout closed it); with a
2 s client keep-alive expiry they disappeared, confirming they were not server failures.

**Remaining capacity limit.** Inline job execution (used by the browser suite) runs model inference inside the request
thread; under heavy CPU oversubscription a 36-slice head CT series inference took more than 4 minutes (section 2). The
worker execution mode runs such jobs outside request threads.

## 2. Browser regression (Playwright, Microsoft Edge, full suite of 30 tests)

| Run | Anatomy models | Extra CPU load | Passed | Failed | Pool timeouts / tracebacks / unhandled / 500 in server log |
| --- | --- | --- | --- | --- | --- |
| 1 | published | none | 30 | 0 | 0 / 0 / 0 / 0 |
| 2 | absent (CI condition) | none | 30 | 0 | 0 / 0 / 0 / 0 |
| 3 | absent | 12 busy-loop processes | 30 | 0 | 0 / 0 / 0 / 0 |
| 4 | published | 12 busy-loop processes | 29 | 1 | 0 / 0 / 0 / 0 |

Run 4's failure: `workflow.spec.mjs` "native head CT series is analysed slice by slice" exceeded its 240 s wait for the
model result; the page showed the run still in progress ("Running"). No error, sign-in failure, pool timeout or 500
occurred. It is a CPU capacity limit of inline inference under 12 extra busy processes plus training, not a recurrence
of the pool defect; it is reported as a failure, not relabelled. Logs and JSON results:
`artifacts/report-runs/2026-11-15/remediation/p0-browser-matrix/`.

## 3. Licensing QA check (updated 2026-11-15)

The 2026-11-13 live audit asserted the commercial profile. On 2026-11-14 the owner switched to the non-commercial
research profile (`MEDTWIN_USAGE_PROFILE` defaults to research outside production). The audit now checks, on a fresh
isolated QA stack: permitted research use of an individually authorized, licensed source is served; commercial use of
the same source is refused by the usage policy; a model without licence evidence stays blocked
(`DATASET_LICENSE_UNVERIFIED`); restricted (2) and non-commercial (5) anatomy assets stay out of public distribution.
Result: `VERIFIED_DECLARED_ENGINEERING_SCOPE`, 12/12 checks. The audit is not idempotent on a reused stack (a second run
on the same stack failed in its fictional-timeline step); run it on a fresh stack. The 2026-11-13 evidence is unchanged.

## 4. Anatomy asset hosting, local validation with approved assets only

A local server stood in for object storage on a separate origin and served three approved files only
(`heart-interior-dundee/preview.glb` CC-BY-SA-4.0, `brain-budi/standard.glb` CC-BY-4.0, `liver-9darsh/standard.glb`
CC-BY-4.0), each staged after its SHA-256 matched the manifest. With the frontend built against
`VITE_ANATOMY_ASSET_BASE_URL`, the report-export browser test passed (studio rendered, no unavailable state, zero page
errors). The browser's HEAD probes and GETs went to the asset origin with the site's `Origin` header; responses carried
`Access-Control-Allow-Origin`, `model/gltf-binary` and `Cache-Control: public, max-age=31536000, immutable`; served
bytes matched the manifest SHA-256; an unapproved file returned 404 (shown by the app as not published). Evidence:
`artifacts/asset-host-check-2026-11-15/`. No file was uploaded to Vercel Blob: that needs the owner's store, token and
cost approval, then the 166 redistributable files in stages; the 5 non-commercial and 2 restricted files stay out.

## 5. P0 acceptance matrix

| Item | Status |
| --- | --- |
| Pool exhaustion root cause fixed and measured | done |
| Sign-in reliable under concurrent slow requests and CPU load | done (0 failures; p95 1.70 s) |
| Browser suite, models published / absent, normal load | 30/30, 30/30 |
| Browser suite under extra CPU load | absent: 30/30; published: 29/30 (inference time limit, no errors) |
| Licensing QA check on current configuration | done, 12/12 |
| Asset hosting with approved assets | validated locally; Vercel Blob upload awaits owner |
| Publication candidate | prepared separately, not pushed (owner approval required) |
| `scripts/verify.ps1` after the fixes | all steps passed; pytest 1312 passed, 6 skipped; typecheck, lint, build, privacy scan |

P0 is not labelled fully complete: browser run 4 failed one test on an inference time limit under deliberate CPU
oversubscription. The decision needed is whether that capacity limit is acceptable for inline execution, or heavy series
inference should move to the worker path in the browser suite as well.
