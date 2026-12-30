# Reusable execution and evidence templates

Do not replace repository `EXECUTION_LEDGER.md` and `LATEST_HANDOFF.md`; follow their existing format or append linked dated evidence. Keep unredacted data local. The following are templates, not actual results.

## Work package
```yaml
id: WP-REPLACE
status: DISCOVERED
priority: P2
owner: UNASSIGNED
reviewer: UNASSIGNED
base_commit: null
scope_paths: []
architecture_nodes: []
meta_ids: []
model_ids: []
dataset_ids: []
dependencies: []
owner_approval: REQUIRED_IF_APPLICABLE
expected_behavior: null
observed_behavior: null
plan: []
acceptance: []
verification_commands: []
evidence_paths: []
resource_check: null
rollback: null
blockers: []
next_action: null
```

## Bug / failure record
```yaml
id: MT-DOMAIN-000
observed_at: null
commit: null
environment: null
classification: UNKNOWN
priority: UNASSESSED
component: null
paths: []
expected: null
actual: null
repro: []
evidence: []
redacted_error: null
root_cause: UNCONFIRMED
confirmed_impact: []
potential_impact: []
fix_proposal: null
regression_tests: []
status: OPEN
resolution_commit: null
review: null
```

## Scientific measurement
```yaml
model_id: null
candidate_id: null
checkpoint_sha256: null
protocol_sha256: null
commit: null
dataset_id: null
split_id: null
cohort_exposure: UNKNOWN
rights_approval: UNKNOWN
n: null
n_patients: null
metric: null
scope: null
unit: null
direction: null
threshold: null
value: null
ci_lower: null
ci_upper: null
coverage_valid: null
incorrect_refusal_valid: null
unsupported_rejection: null
reviewer: null
status: NOT_EVALUATED
evidence: null
```

## File and feature dispositions
| Path/feature | Requirement | Implemented | Wired API/UI | Tests | Actual runtime | Science/rights/security | Status | Issue/evidence |
|---|---|---|---|---|---|---|---|---|
| TBD | TBD | UNKNOWN | UNKNOWN | NOT_RUN | UNKNOWN | UNKNOWN | NOT_INSPECTED | TBD |

## Test receipt
| Commit | Command + cwd | Environment | Passed | Failed | Skipped | Not run | Exit | Evidence | Skip reason | Reviewer |
|---|---|---|---:|---:|---:|---:|---|---|---|---|
| TBD | TBD | TBD | — | — | — | — | — | — | — | — |

## End-of-session checklist
- [ ] Every change traced to issue/WP, file owner and requirement.
- [ ] No secrets, private data, unreviewed rights or sealed cohort exposure.
- [ ] Source/checkpoints/datasets preserved; active trainers unaffected.
- [ ] Targeted + relevant regression receipts, or exact blockers/skip reasons.
- [ ] Scientific metrics separate from software verification; no fabricated results.
- [ ] Diff/staged review, explicit commit identity if authorized, rollback point.
- [ ] Ledger/handoff updated; next eligible action and approval request recorded.
