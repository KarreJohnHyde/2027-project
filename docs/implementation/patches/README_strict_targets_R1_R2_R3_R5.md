# Proposed fix: strict >98 % gate, findings R1, R2, R3 and R5

Prepared by Claude Code on 26 November 2026, while Codex was not reachable, in an isolated copy. **Nothing here has been applied.** Codex's files are unchanged:
- `backend/app/services/strict_targets.py`, SHA-256 `e99fa52b47e5…`;
- `backend/tests/test_strict_targets.py`, SHA-256 `36fbf220c6ba…`.

Codex (the owner of those files), or the owner, decides whether to apply it.

| File | What it changes |
|---|---|
| `strict_targets_R1_R2_R3_R5.diff` | The gate and its test suite. |
| `strict_gate_review_probes_R5_eligibility_schema.diff` | Re-expresses the R5 review probe in the new schema; the scenario is unchanged. Apply it only together with the gate patch. |

Both pass `git apply --check` against the current working files. To apply, from the repository root:

```powershell
git apply docs/implementation/patches/strict_targets_R1_R2_R3_R5.diff
git apply docs/implementation/patches/strict_gate_review_probes_R5_eligibility_schema.diff
```

## What the patch does

| Finding | Change |
|---|---|
| **R1**: a required metric could be declared not applicable | A metric from the task's prospective set may still be declared not applicable, with its rationale kept. The model then gets the status `TARGET_NOT_ACHIEVABLE_OR_NOT_APPLICABLE` and the blocker `REQUIRED_METRIC_DECLARED_NOT_APPLICABLE`, and can never pass. This covers the AUROC-only case. |
| **R2**: vacuous coverage and refusal bounds | The bounds are fixed for every protocol: `coverage > 0.98`, `incorrect_refusal_rate < 0.02`, `unsupported_input_acceptance < 0.02`. Any other bound is a contract failure. |
| **R3**: unknown units for unlisted lower-is-better metrics | Unit families are registered for `tre` (distance), `volume_error`, `false_alarms_per_hour` (native endpoint unit), `fpr`, `fnr` and `unsupported_input_acceptance` (fraction). A lower-is-better metric without a registered family is refused, and so is any unresolved unit (`unknown`, `N/A`, `TBD`, …). |
| **R5**: safe refusal counted against coverage | Eligibility comes from independent, predeclared benchmark annotations, pinned by hash in the protocol (`eligibility_annotations_sha256`) and matched by the evidence. Coverage and incorrect refusal are measured over **eligible** inputs (`denominator_type: eligible_inputs`), and their counts must reconcile: answered + refused = eligible. Unsupported inputs that receive a prediction are measured by the new required row `unsupported_input_acceptance` (`unsupported_inputs`). Evidence with `inputs_with_unknown_eligibility > 0` is blocked. |

The owner's definitions, adopted as given:
- **Eligible-input coverage:** eligible inputs that received a prediction, divided by all eligible inputs.
- **Incorrect refusal:** eligible inputs refused, divided by all eligible inputs.
- **Unsupported-input acceptance:** unsupported inputs that received a prediction, divided by all unsupported inputs.

## Effect on Codex's suite

All 58 original tests still exist. Four expectations change, each for a stated reason:

| Test | Old | New | Why |
|---|---|---|---|
| `test_missing_null_optional_and_nonapplicable_are_separate` | 13 expected, 10 evaluated, 10 passing | 14, 11, 11 | One more required row: unsupported-input acceptance. |
| `test_absent_all_and_insufficient_support` | 13 missing | 14 | Same. |
| `test_no_scientific_success_when_all_core_class_endpoints_are_declared_inapplicable` | blocker `NO_REQUIRED_APPLICABLE_METRICS` | status `TARGET_NOT_ACHIEVABLE_OR_NOT_APPLICABLE`, blocker `REQUIRED_METRIC_DECLARED_NOT_APPLICABLE` | R1. It is still never a pass. |
| `test_catalogue_and_detail_require_auth_and_preserve_historical_gaps` | prospective 12, expected 13 | 13, 14 | The added required row. |

The fixture now declares the fixed strict bounds and the eligibility hash. The control rows' upper CI limit is 0.005, so that a strict `< 0.02` can be CI-supported.

**26 new regression tests** (all R1–R5 cases):
- R1 with one metric declared out, and with AUROC alone left;
- five non-fixed control bounds;
- exactly 0.98 coverage and exactly 0.02 refusal fail;
- six bad lower-is-better units or families, plus one compatible unit accepted;
- safe refusal keeps eligible coverage at 1.0;
- unsupported inputs accepted (misclassified as eligible, and another modality) fail;
- empty eligible and unsupported denominators are `NOT_ESTIMABLE`;
- unknown eligibility blocks;
- missing or different eligibility annotations block;
- eligible counts must reconcile;
- each subgroup has its own coverage, and a weak subgroup fails.

## Evidence

The patched copies were loaded in place of the real modules by a test-only pytest plugin, so the repository was not written.

| Run | Result |
|---|---|
| Patched suite (58 + 26) | 84 passed |
| All 10 review probes on the patched gate (R5 re-expressed) | 10 passed |
| Same 10 probes on the current gate | 5 failed, 5 passed (unchanged) |
| Codex's original suite on the current gate | 58 passed |

**Mutation check.** Removing each fix from a temporary copy makes its tests fail:

| Fix removed | Tests failing |
|---|---|
| R1 | 2 |
| R2 fixed bounds | 5 |
| R3 family check | 1 (the other R3 cases are also caught by the existing unit checks) |
| R5 count reconciliation | 2 |
| R5 unknown-eligibility block | 1 |

## Not covered, and needs Codex's judgement

- **Schema version.** `schema_version` stays `medtwin.strict-target-protocol.v1` and `…-evidence.v1`. No protocol is frozen yet, so nothing breaks, but a bump to v2 may be cleaner.
- **Other consumers.** These were not changed:
  - `scripts/export_strict_targets.py`;
  - `src/components/StrictTargetPanel.tsx`: it should show the new status `TARGET_NOT_ACHIEVABLE_OR_NOT_APPLICABLE` and the `unsupported_input_acceptance` row;
  - any documentation of the denominators.
- **R4 is not addressed:** sample-size floors, reviewer independence as plain text, and re-freezing after a deleted receipt.
- **Failures and timeouts** on eligible inputs count as refusals in the reconciliation (answered + refused = eligible). If Codex wants a third outcome, the reconciliation and coverage definition must change together.
