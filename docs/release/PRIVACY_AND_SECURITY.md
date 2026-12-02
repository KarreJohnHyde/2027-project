# Privacy and security boundaries

All new case-derived endpoints enforce existing case access. Mesh generation checks active associated sources, stored source binding, source bytes, native grid and spacing. Withdrawn or superseded inputs are refused. Private GLBs contain source/model/mask provenance and must be treated as case artifacts, not automatically redistributable assets.

Annotation snapshots require case write access, contain source hashes and versioned corrections/masks, and retain independent decision state. They do not grant training permission or turn edited model masks into independent ground truth. Existing originals and review decisions remain unchanged.

Paired evaluation requires de-identification/authorization attestation, bounds file size and row count, suppresses uploaded values in validation errors, and persists through the existing evaluation store. Real research computations additionally require the canonical dataset authorization gate. Results remain exploratory until independent pairing and artifact binding are verified.

No new database migration, account reset, storage-key change or raw-file replacement is required. Existing encrypted storage, access control, job leases, cancellation and audit logging are preserved.

The local history blocker in [PHI_RELEASE_BLOCKER.md](../security/PHI_RELEASE_BLOCKER.md) remains open. A passing tree scan does not clear Git history or every binary. Use the established sanitized publishing workflow; this implementation never pushes or bundles Git metadata.
