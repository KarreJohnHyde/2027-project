# Verification, independent review, Git and handoff

1. Establish clean or explicitly owned baseline; inspect Git status, worktrees, relevant AGENTS instructions, current ledger and test config. Do not overwrite unrelated working trees. Run failing-before/passing-after focused regressions; do not weaken tests or skip silently.
2. Freeze exact candidate, data/weights hashes and environment. Run appropriate backend, scripts, frontend/runtime, browser and PostgreSQL tests under existing admission guards. Record exact commands, counts, exit codes, skips, environment and evidence paths. If a historical runner masks failures, implement maintained successor rather than change immutable evidence. Do not assert a working-tree test proves a different commit.
3. Independent reviewer inspects code and evidence read-only; classify findings by severity, reproduce confirmed defects, fix, rerun and request re-review. If independent agent unavailable, label self-review, do not invent independent PASS.
4. Inspect `git diff`, `git diff --check`, status, staged paths and secret/privacy/rights scans. Use explicit `git add -- <owned paths>` and descriptive commits for verified work; never `git add -A` when other work may exist. Preserve original checkpoints and raw data. Commit all eligible changes locally; no force-push, no automatic public release, no private paths or secrets. Keep actual clinical outputs and raw verification receipts in private ignored storage.
5. Record exact candidate commit, evidence, changed files, independent review and remaining blockers in existing canonical ledger. Use [20_REPORT_TEMPLATE.md](20_REPORT_TEMPLATE.md). Record current branch/worktree and next safe command. If no eligible action remains, provide exact approval packet, not another generic plan.

## Source scope
### WORK PACKAGE 10 — EXECUTION AND COMMIT ALL VERIFIED WORK

Claude Code and Codex must coordinate implementation and independent review.

- Use isolated branches and worktrees where needed.

- Continue safe non-conflicting work when another task is blocked.

- Respect GPU, memory, temperature, power and resource safeguards.

- Do not repeat questions already resolved through owner authorization.

- Commit all completed and verified work in descriptive, logically separated commits.

Preserve other agents' uncommitted changes, raw evidence, private datasets, restricted weights and secrets.

- Do not push unverified or unauthorized publication content.

### 15. COMMIT ALL VERIFIED WORK

Commit all completed and verified:

- Dataset registry updates.

- Source-code acquisition manifests.

- Dataset download utilities.

- Cleaning and preprocessing scripts.

- Dataset preparation scripts.

- Split generators.

- Training implementations.

- Testing and evaluation code.

- Model cards.

- Scientific reports.

- Documentation.

- Licence evidence.

- Reproducibility manifests.

- Regression tests.

Do not commit private datasets, unauthorized medical images, restricted checkpoints, secrets, credentials or ignored raw verification evidence.

- Preserve other agents' work.

- Use descriptive and logically separated commits.

### 13. Commit all verified work

Commit all completed and verified implementations, dataset manifests, training scripts, evaluation code, integration changes and evidence updates.

- Use logically separated commits.

- Preserve other agents' uncommitted work.

- Do not publish restricted datasets, medical information, unauthorized weights or credentials.

### 14. Required execution report

The next report must clearly distinguish:

- Datasets actually acquired.

- Datasets actually prepared.

- Source codes actually integrated.

- Models actually trained.

- Training epochs completed.

- Candidate checkpoints produced.

- Actual measured performance.

- Independent evaluations completed.

- Models promoted or rejected.

- Application capabilities improved.

- Exact remaining approval decisions.

- Exact blockers.

- Commit hashes.

Do not describe synthetic validation or infrastructure readiness as completed medical model training.

Proceed with every eligible and authorized task. Where no training run is currently authorized, provide the exact approval packet instead of another broad development plan.
