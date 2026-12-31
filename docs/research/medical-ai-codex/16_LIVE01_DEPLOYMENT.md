# LIVE-01 durability, deployment and release coordination

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Scope and current state
Separate workstream. `6724f1d` research prototype, CI #45 six jobs passed; frontend/backend deployment reported ready. API-only probe returned 401 when responding database case count dropped 1→0; readiness reported temporary storage/no durable copies. Exact instance transition unverified. Local 69/69 PostgreSQL run was on an unfrozen tree; mutation checks detected old download defect; review requested that verified bytes and served bytes be identical. Recheck latest local status before editing.

## Execute only with file ownership
Coordinate with LIVE-01 owner. Do not overwrite unrelated changes. Resolve download integrity via a single verified byte source or equivalent proven invariant, with no premature 200 or partial bytes on invalid payload; rerun SQLite/PostgreSQL and mutation tests on frozen candidate. Verify hosted shared PostgreSQL, private durable object storage and consistent encryption configuration; no paid provisioning without approval. Verify cross-instance sessions, case isolation, logout/expiry, restart recovery and byte-exact retrieval, then synthetic Historical Comparison. Keep research usage profile and no real patient data in live smoke tests.

## Done when
Independent review passes, immutable candidate and exact CI/deploy revision verified, durable readiness and synthetic live cross-instance tests pass. Until then LIVE-01 open and production readiness unverified. Keep separate ledger and do not force-push or bypass CI.
