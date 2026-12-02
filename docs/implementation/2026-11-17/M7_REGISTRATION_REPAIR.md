# Registration truth and history repair — software verified

Patient-to-atlas mapping remains **UNVALIDATED**. This repair makes the software report that boundary correctly and preserves earlier evaluations; it does not supply clinical registration evidence.

## Behavior

- Coordinate-fit mathematics and patient-mapping eligibility are separate. Neither a low synthetic TRE nor two-account manifest approval promotes a finding to L2/L3. Generic L1 and native source-space imaging remain separate available workflows.
- Raw and manifest coordinates require three finite numbers per point, bounded to ±10,000 declared millimetres. This is an operational numeric bound, not anatomical plausibility validation. Stored pre-repair manifests are checked again by the service. Non-finite solver transforms/errors cannot be persisted as usable results.
- Mean, median, p95 and outlier fraction describe held-out coordinate fit in declared, source-unverified units. Numerical round-trip error uses the same transform/inverse and measures arithmetic consistency only.
- Finding responses and evidence-graph projections show effective L1 with no patient anatomical region. Stored legacy L2/L3 values remain historical `recorded_*` fields. Legacy TRE/threshold values are kept separately from current effective values.
- Reevaluation retains the current mapping row identity and appends a case-scoped evaluation. First reevaluation snapshots every original finding mapping field and any original mapping row, including orphan L2/L3 findings with no mapping row. Missing historical actors/manifests are left unknown.
- A transactional finding lock serializes simultaneous evaluations on SQLite/PostgreSQL, including first evaluations. History requires case read access; evaluation requires write access. History uses bounded keyset pagination. Geometry stays out of global audit payloads.
- The anatomy panel distinguishes coordinate review from mapping, shows error limitations and exposes preserved evaluation history. The synthetic demo threshold also rejects NaN/Infinity/nonpositive/over-limit values before an audit write.

## Preservation and evidence

An encrypted, owner-and-SYSTEM-only local backup and restore rehearsal matched **32 tables and 821 rows**. The additive migration rehearsal preserved every original column and row, had zero foreign-key violations and passed integrity checks. A second migration applied nothing. No raw values or keys were emitted or supplied to external review. After complete checks and an idle-job check, the local development runtime was restarted and the migration applied. A read-only comparison afterward confirmed every original column and all 821 original rows remained unchanged, with zero integrity/foreign-key errors.

Migration `2026_11_17_002_registration_history` adds `anatomical_mapping_evaluations` and widens the PostgreSQL coordinate-frame field to 128 characters. It does not backfill invented evidence or rewrite old findings. Legacy snapshots are lazy; history deleted before this repair is unrecoverable. Case/finding retention deletion also removes case-scoped evaluation history.

| Check | Evidence / scope |
| --- | --- |
| Initial targeted batch | 31 passed / 1 fixture failure; missing synthetic user defaults corrected; failure retained. |
| SQLite/PostgreSQL concurrency batch | 37 passed, zero skips, exit 0, source unchanged. |
| Review-driven overflow/orphan fixes | 42 passed, zero skips, exit 0, source unchanged. |
| Independent Claude closeout | **47 passed, zero failures/errors/skips, exit 0, source unchanged**; actual Claude-triggered fixed MCP execution. `ACCEPT_FOR_SCOPED_SOFTWARE_REVIEW`. |
| Frontend | Typecheck, lint and check build exit 0; 5 landmark parser/permission tests pass. 24 existing lint warnings. |
| Registration browser workflow | Passed using installed Edge. Preserved failures document missing default Chromium and two stale/ambiguous test selectors; assertions were updated to the changed messages and the specific evaluation card. |
| Complete combined Python | **1,654 passed, zero failures/errors/skips, 11 warnings, exit 0, 636.80 s**; current source unchanged. `m7-full-combined-final/record.json`. |
| Complete combined browser | **64 passed, zero failures/errors/skips, exit 0, 322.70 s**; current source unchanged. `m7-browser-combined/record.json`. |
| Local runtime activation | API ready, web HTTP 200, new migration applied, history route present. Original rows preserved; no jobs queued/running before restart; owner workspace settings retained. |

Artifact root: `artifacts/master-directive-2026-11-17/`. Receipts include hashes, process status and exact source snapshots. Counts overlap; do not add them. The early combined run was deliberately interrupted before acceptance to fix the independent review's synthetic-threshold issue; its partial log/interruption receipt is retained. The full restart used a new empty owned PostgreSQL database. An earlier harness preparation passed directory targets to a file-only recorder and exited before running tests; it was corrected to enumerate the complete test-file set.

The development restart succeeded on its first attempt. Its first verification script incorrectly expected a protected capability endpoint to answer an unauthenticated request. The API correctly returned 401. Verification was corrected without bypassing authentication or creating a user/session record: protected-route refusal, schema presence, readiness, migration and web response pass. Authenticated registration behavior is established by the disposable API/browser suites; it was not re-queried against user records. The initial settings digest was calculated but not persisted, so the receipt leaves that comparison null and separately verifies the retained account setting and unchanged pre-restart file write time. The development database remains plaintext SQLite, an existing release blocker.

## Independent review and remaining limits

Actual Claude Code Sonnet first returned `NEEDS_FIX`, identifying oversized finite coordinates and incomplete orphan/finding-field snapshots. Both were repaired and regression-tested. The follow-up accepted scoped software behavior, then identified the demo-threshold robustness gap and stale docstrings; these were also repaired. The final closeout independently ran 47 checks and accepted the software scope. No browser, patient alignment, clinical model or off-host recovery validation is attributed to Claude.

Residual limitations: global audit emission follows the evaluation transaction, so an audit fault can leave a retained authoritative evaluation without its secondary audit event. Historical payloads intentionally retain raw claims, with explicit unvalidated flags; clients must use effective finding fields for current display. Two accounts do not prove two independent people or expertise. Multi-host database isolation modes outside the tested defaults are not validated by these checks.

M7 scientific completion still needs real independently reviewed source/atlas references, valid source geometry, anatomical plausibility checks, uncertainty and held-out evaluation. `LONGITUDINAL_DATASET_UNAVAILABLE` and `PREDICTIVE_ANATOMY_UNVALIDATED` remain. Kidney rights/hardware and MedCAT holds remain unchanged. M1 CPU/memory admission, physical worker supervision, mixed-workload capacity and release/off-host recovery work remain open. No commit, push, production deployment or GPU training occurred.
