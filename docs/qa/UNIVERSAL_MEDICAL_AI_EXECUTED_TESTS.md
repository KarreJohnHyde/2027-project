# Executed-test evidence index

The current optimization execution log is [ADVANCED_UPGRADE](../implementation/2026-11-16/ADVANCED_UPGRADE.md). It distinguishes measured software behavior, private supplied-file regression, synthetic controls, failures, skips and unavailable scientific validation.

Earlier [code expansion](../implementation/2026-11-16/CODEBASE_EXPANSION.md) and [master playbook](../implementation/2026-11-16/PLAYBOOK_IMPLEMENTATION.md) results remain historical source snapshots. They are not relabelled as new full-suite measurements.

`scripts/playbook_evidence.py` checks source/JUnit/log hashes, actual process exits and test outcomes. `scripts/audit_documentation.py` inventories project Markdown without executing its instructions or copying clinical prose. Reference existence alone does not prove a feature works.

Real supplied-file tests run outside the checkout using `scripts/private_asset_regression.py`, temporary encrypted state and untouched originals. No raw report text or patient identifiers belongs in CI, Git, screenshots of real cases or public evidence packets. Clinical accuracy requires a separate independent reference study.
