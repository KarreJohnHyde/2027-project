# PostgreSQL acceptance on portable PostgreSQL 16.16 · 28 November 2026

**Result: the full backend suite passed against PostgreSQL. 2,867 passed, 0 failed, 5 skipped. All 253 tests that the SQLite run skipped for lack of `MEDTWIN_TEST_POSTGRES_URL` were run and passed, each one confirmed individually.**

This was under the owner's approval of 28 Nov: a verified portable PostgreSQL 16, used only for isolated acceptance testing. Option 4 of `POSTGRES_RESOURCE_OPTIONS_2026-11-28.md`.

## Distribution and integrity

| Item | Value |
|---|---|
| Version | PostgreSQL 16.16, the latest 16.x per postgresql.org/support/versioning; supported until 9 Nov 2028 |
| Source | EDB zip `postgresql-16.16-2-windows-x64-binaries.zip`. postgresql.org's Windows page links this archive for exactly this use ("include Postgres as part of another application"). |
| Download | `https://get.enterprisedb.com/postgresql/postgresql-16.16-2-windows-x64-binaries.zip`, 378,075,555 bytes |
| SHA-256 | `add1de261b150e6923266abee293f05050795e73f5356158aee4221a2170c073`, identical to the published `.zip.sha256`, which was fetched separately |
| Signatures | 72 of 72 `.exe` and `.dll` files carry valid Authenticode signatures from `CN=EnterpriseDB Corporation` |
| Extracted | Only `bin`, `lib`, `share` and the licence files: 1,638 files, 124 MiB. pgAdmin 4 (779 MiB), StackBuilder, docs and headers were not extracted. |
| Licence | PostgreSQL License (`server_license.txt`), with third-party licences in `commandlinetools_3rd_party_licenses.txt`. Used locally for testing; nothing is redistributed or committed. |
| Driver compatibility | psycopg 3.3.6 with SQLAlchemy 2.1.6; URL scheme `postgresql+psycopg` |
| Location | `D:\project\.cache\portable-pg16\` (git-ignored): `download`, `dist`, `data` (the test cluster) and `secret\pwfile` (a random test-only password) |

**Isolation:**

- No Windows service, no PATH or environment change, nothing started automatically.
- The server listens only on `127.0.0.1:55432`, after checking the port was free.
- `initdb` used scram-sha-256 authentication with the dedicated role `medtwin_test`. The database is `medtwin_acceptance`, and the data is synthetic only.

## Runner and safeguards (`postgres-portable-2026-11-28/run_pg_portable.ps1`)

**Before any test runs, the runner requires:**

- mains power, a free port, and no portable server already running;
- the server identity, checked by SQL: version 16.16, the expected data directory, the port, and `listen_addresses = 127.0.0.1`;
- a per-run marker comment on the database. `pg_identity_check.py` refuses unless the test URL reaches that exact marker and data directory, so a wrong URL cannot point the tests at any other database;
- at least 6 GiB available after the server starts (the admission threshold).

**While running:** available memory and PostgreSQL's working set are sampled every 30 s.

**In `finally`:** the server is stopped with `pg_ctl stop -m fast`, and the runner verifies that no portable `postgres.exe` remains.

**Two runner defects found and fixed during validation:**

- piping `pg_ctl start` hung PowerShell until the server stopped, because the server inherits the pipe;
- routing it through `cmd` still leaked the handle.

`pg_ctl` now runs via `Start-Process`, with output to files, and the runner waits only for `pg_ctl` itself. Both stuck validation attempts were stopped and their servers shut down with `pg_ctl stop`.

## Results

| Run | Source | Result |
|---|---|---|
| Validation | `f817a334b1` | Entry-key and smoke files: 38 passed, 0 skipped. That is all 18 entry-key PostgreSQL variants, including three separate processes racing for one key, and the 2 smoke tests. |
| Full backend with coverage | `e1b771e0ac` plus other agents' uncommitted work in the tree | **2,867 passed, 0 failed, 5 skipped**, 30m51s. Coverage: statements 89.23% (24,021/26,921), branches 78.16% (6,848/8,762). |

**The 253 previously skipped tests.** `junit-backend-full.xml` (SQLite, `f515b006cf`) was compared with `junit-backend-pg.xml` by test ID. All 253 tests skipped for want of PostgreSQL passed. Not passed: none. Per file:

| File | Tests |
|---|---|
| `test_supervised_use_authority` | 70 |
| `test_supervised_source_streaming` | 33 |
| `test_executor_interleavings` | 22 |
| `test_execution_binding` | 21 |
| `test_entry_key_concurrency` | 18 |
| `test_queue_concurrency` | 16 |
| `test_claim_handoff` | 13 |
| `test_job_reference` | 11 |
| `test_direct_worker_loss_recovery` | 10 |
| `test_postgres_worker_capacity` | 10 |
| `test_cpu_admission` | 9 |
| `test_postgres_worker_registry` | 6 |
| `test_postgres_queue_concurrency` | 5 |
| `test_registration_history` | 3 |
| `test_memory_admission` | 2 |
| `test_postgres_provenance_and_integrity` | 2 |
| `test_postgres_smoke` | 2 |

The PostgreSQL run also contains the 33 tests added since that SQLite run: 20 upload-form, 11 volume-output and 2 readiness-disclosure tests.

**Still skipped (5):**

- 2 Windows symlink-privilege tests: `test_managed_upload_reads.py:52` and `:65`;
- 1 RadGraph-XL test: `test_radgraph_adapter.py:76`, which needs `MEDTWIN_TEST_RADGRAPH=1` and the model;
- 2 WSL NLP tests: `test_clinical_nlp_adapter.py:124` (medSpaCy) and `test_scispacy_adapter.py:77`, which need `MEDTWIN_TEST_WSL=1`.

These are unchanged and need separate decisions.

## Resources (`memory-full-run.csv`, 62 samples)

- **Available memory:** 7.80 GiB before the server started and 7.78 GiB after, so admission passed. During the tests it ranged from 4.79 to 7.72 GiB.
- **Why it dipped:** the dips come from the test process loading models. PostgreSQL's working set was 84–183 MB.
- **Classification:** under the owner's 28 Nov clarification, the 6 GiB value is an admission threshold. No paging was seen at the spot checks (0 pages/s, 63 % commit), and no allocation failure or instability occurred.
- **Shutdown:** `pg_ctl stop` exit 0, no portable `postgres.exe` left, port 55432 closed.

## Not covered

- No existing PostgreSQL database was touched or migrated. That needs its own approval.
- This is not clean-commit acceptance: the tree contains other agents' uncommitted changes.
- No independent review has been run.
