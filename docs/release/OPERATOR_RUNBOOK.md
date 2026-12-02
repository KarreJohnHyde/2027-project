# Research operation and maintenance

Use the canonical `/api/v1` service and existing managed Vite preview. The repository's `npm run dev:full` launcher can reuse verified local services; do not start another managed development server. Use dedicated temporary state for tests, never the existing user database/upload store.

For a software update, retain the previous code/image and separately protect the encrypted database/uploads and keys. Verify source hashes, rights, frontend/backend/browser checks and representative jobs on disposable state before an operational cutover. The new code adds no schema migration. Existing additive migrations must still be tested against disposable restored copies when database changes are made.

The canonical backup/restore procedure and exact encrypted recovery CLI are in [RECOVERY_AND_RELEASE_2026-11-09.md](../deployment/RECOVERY_AND_RELEASE_2026-11-09.md). Stop writers before a backup, retain keys independently and restore only into a new staging directory. Never restore over the live store. A same-disk synthetic drill is not off-host recovery.

Monitor job age/leases, worker progress, model input refusals, source-hash errors, response time, disk headroom and the existing database pool metrics. Bound compute with the existing queue and process settings. Retain request IDs and audit records; avoid source medical text in operational logs.

Review dependency and container advisories before each release and on the operator's maintenance schedule. Reproduce and record regressions before updating. On an incident, preserve redacted evidence, isolate the affected service, restrict access and follow the existing privacy/recovery procedures. Clinical deployment, retention policies, incident contacts and RPO/RTO require an approved operational owner; none is fabricated by this packet.
