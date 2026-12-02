# Independent review: strict >98% target gate (26 November 2026)

**Verdict: REQUEST_CHANGES**

| | |
|---|---|
| Reviewer | Claude Code, a separate session from the gate's author (Codex). This is a software review, not a scientific or clinical validation. |
| Reviewed | `backend/app/services/strict_targets.py`, SHA-256 `e99fa52b47e5…86e5` (uncommitted, on HEAD `0a3108237b`), and its fixture `backend/tests/test_strict_targets.py`, SHA-256 `36fbf220c6ba…7955`. |
| Against | V10 section C.1 (evidence-gated status logic) and its required regression tests. |
| Changes made | None to the gate or its tests. The author was still editing them. |
| Probes | `docs/reviews/strict_gate_review_probes.py`: 4 failed (findings R1–R3), 2 passed. Each probe reuses the author's own fully passing fixture and changes one thing. |

**Reproduce** from `backend/`:

```powershell
..\.venv\Scripts\python.exe -m pytest ..\docs\reviews\strict_gate_review_probes.py -p no:cacheprovider -o addopts=
```

## What holds

These requirements are correctly enforced:
- exactly 0.98 fails, and comparisons use exact decimals;
- a value of 0.9800001 with an interval that crosses 0.98 is a point pass only;
- null stays distinct from a measured zero;
- duplicate JSON fields and duplicate evidence identities are refused;
- test-exposed, non-independent or rights-unverified evidence is blocked;
- evidence registered before the freeze is refused;
- refusal counts must be consistent;
- a weak class row (recall 0, or specificity 0.95) prevents the aggregate pass;
- every classifier in the registry declares `supported_classes`, so per-class rows are required.

## Findings

| ID | Severity | Finding | Probe result | V10 clause |
|---|---|---|---|---|
| R1 | **High** | A core metric can be declared `applicable: false`. `_check_protocol` requires every core and overall metric to be present among the *required* rows but never checks `applicable`. `assess_model` then counts only applicable rows, and its scope check needs just one applicable core metric per class and subgroup. | Specificity switched off: `ALL_APPLICABLE_TARGETS_MET`. Every classifier metric except AUROC switched off (keeping coverage and refusal): `ALL_APPLICABLE_TARGETS_MET`. The CKD pattern (AUROC 0.997, specificity 0.952) would pass. | "High AUROC plus weak specificity fails aggregate"; a non-applicable target "is not a >98% pass". |
| R2 | **High** | The coverage floor and incorrect-refusal ceiling are unconstrained. A protocol may declare `coverage >= 0` and `incorrect_refusal_rate <= 1`. | A model answering 1 % of presented inputs and wrongly refusing 99 % of valid ones: `ALL_APPLICABLE_TARGETS_MET`. | "Abstention coverage and incorrect refusal cannot be hidden." |
| R3 | Medium | The unit check covers only the nine metrics in `ERROR_UNITS`. Any other lower-is-better metric (for example TRE, volume error, false-positive rate or false alarms per hour) accepts an unresolved unit such as `unknown`, and a required row counts toward the pass. | A required `tre < 3` row with unit `unknown`: accepted, `ALL_APPLICABLE_TARGETS_MET`. | "Unknown direction or missing unit is a configuration failure." |
| R4 | Low | `minimum_n` and `minimum_patients` only need to be at least 1. `independent_reviewer` is compared with `owner` as plain text. Deleting a freeze receipt allows re-freezing. | Not probed: these are procedural. | "Required sample sizes" frozen; independence. |

For R4, the history of the receipt files makes a re-freeze visible but does not prevent it.

## Suggested fixes

For the author to apply; none are applied here.

1. **R1:** in `_check_protocol`, raise `REQUIRED_METRIC_NOT_APPLICABLE` when any key in the task's prospective set has `applicable: false`. If the owner wants scientifically unsuitable core targets to stay declarable, give the model status `TARGET_NOT_ACHIEVABLE_OR_NOT_APPLICABLE` instead. V10 names that status, and it must never count as a pass.
2. **R2:** hold coverage to the same strict research bound as other bounded rates, `coverage > 0.98`, and incorrect refusal to `< 0.02`. At minimum, reject vacuous bounds. The exact floor is an owner decision and must be frozen before outcomes.
3. **R3:** in `Requirement.check_direction`, apply the unresolved-unit test (`UNRESOLVED_UNITS`) to every `direction == "lower"` metric, not only those in `ERROR_UNITS`. Add `tre`, `volume_error`, `fpr`, `fnr` and `false_alarms_per_hour` with their unit families.
4. Move probes R1–R3 into `backend/tests/test_strict_targets.py` as regression tests once fixed.

## Owner decision for R2 (26 November 2026, in chat)

To meet all strict targets, a model must have:
- **coverage > 0.98** of valid, in-distribution inputs;
- **incorrect refusal < 0.02** on those inputs.

Unsupported, corrupted or out-of-distribution inputs must still be refused, and are not counted against coverage. If safe coverage cannot exceed 0.98, the model keeps its abstentions and its strict target stays unmet.

The fix should therefore freeze `coverage` as `> 0.98` and `incorrect_refusal_rate` as `< 0.02` for every protocol, instead of accepting declared bounds.

**Re-check at 08:21 UTC:** the gate file still had the reviewed hash `e99fa52b…`, and no fix had been applied. The verdict stands until the probes pass on a new version.

## Addendum, 26 November ~09:40 UTC: owner's requirement list, one new finding (R5)

The gate file is unchanged (`e99fa52b47e5`). No Codex session was reachable. The six original probes still give 4 failed, 2 passed. Four probes were added for the requirements in the owner's continuation brief; one of them fails.

| Owner requirement | Probe | Result on `e99fa52b…` |
|---|---|---|
| A mandatory metric cannot be declared not applicable | `test_r1_weak_specificity_cannot_be_declared_not_applicable` (original) | **Fails (R1)** |
| No AUROC-only pass | `test_r1b_auroc_alone_cannot_pass_a_classifier` (original) | **Fails (R1)** |
| Classwise metrics are mandatory | `test_omitting_a_supported_class_from_the_protocol_is_refused` (new); `test_registry_classifiers_declare_their_classes` (original) | Pass (`REQUIRED_METRIC_OR_CLASS_OMITTED`); pass |
| Coverage > 0.98, incorrect refusal < 0.02 | `test_r2_vacuous_coverage_and_refusal_bounds_are_refused` (original) | **Fails (R2)** |
| Reject unknown or incompatible units | `test_r3_lower_is_better_metric_with_unknown_unit_is_a_configuration_failure` (original) | **Fails (R3)** |
| Safe abstention for unsupported inputs is preserved | `test_r5_safe_refusal_of_unsupported_inputs_does_not_count_against_coverage` (new) | **Fails (R5, new)** |
| A missing mandatory metric blocks the aggregate | `test_a_missing_mandatory_measurement_blocks_the_aggregate` (new) | Pass |
| A failing mandatory metric blocks the aggregate | `test_a_failing_mandatory_aggregate_metric_blocks_the_aggregate` (new) | Pass |

**R5 (High, follows from the owner's R2 decision):** `_check_protocol` requires the coverage row's `denominator_type` to be `all_presented_inputs` (`strict_targets.py:320`). The owner decided that coverage is measured over valid, in-distribution inputs, and that unsupported, corrupted or out-of-distribution inputs are refused without counting against it.

The probe's scenario:

- 1,000 inputs are presented, and 50 are unsupported and correctly refused;
- all 950 valid inputs are answered;
- there is no incorrect refusal.

The gate returns `TARGET_NOT_MET` for coverage (0.95). Once R2 freezes coverage at > 0.98, any cohort with more than 2 % unsupported inputs would fail a model that refuses them safely. That pushes toward answering unsupported inputs.

**Suggested fix for R5, combined with R2:**

- Measure coverage over valid in-distribution inputs. The gate already calls that denominator `valid_inputs`, the one used for incorrect refusal.
- Freeze `coverage > 0.98` and `incorrect_refusal_rate < 0.02` for every protocol.
- Adjust `REFUSAL_COUNTS_INCONSISTENT` to the new denominators.
- Optionally record a separate, required unsupported-input refusal row (refusals among unsupported inputs), so that safe abstention is evidenced rather than only allowed.

Over valid inputs, coverage + incorrect refusal = 1, so the two bounds then state the same requirement twice. That is consistent with the owner's wording.

A first draft of the R5 probe was invalid, and I corrected it before recording the result. It set the refusal row's `support_n` to 950 but left `support_patients` at 1000, and the gate rightly rejected that with `TARGET_CONTRACT_INVALID`.

## Re-review, 26 November ~14:00 UTC: **PASS** for R1, R2, R3 and R5

Codex revised the gate, which is still uncommitted: `strict_targets.py` SHA-256 `5e68958b99a5…` and `test_strict_targets.py` `7f09c9a5e7f9…`, written at 13:43 UTC. Codex started from Claude Code's proposed patch (`docs/implementation/patches/`) and went further:
- stricter unit families: TRE in millimetres; registered volume and events-per-hour units; endpoint errors limited to known endpoint units or the canonical unit of a registered analyte;
- protocol and evidence schema v3;
- an independent eligibility benchmark, pinned by path and hash, dated no later than the freeze, by an annotator who is not the protocol owner, with per-input categories (eligible, wrong organ, unsupported modality, corrupt, out of distribution, other, unknown);
- a per-input disposition record (prediction, refusal or failure);
- a required `unsupported_input_rejection` row (> 0.98).

Every coverage and refusal row must equal the counts derived from dispositions against the benchmark (`DISPOSITION_BENCHMARK_COUNT_MISMATCH`). A failed job on an eligible input counts as not covered; on an unsupported input it counts as neither accepted nor rejected.

| Check | Result |
|---|---|
| Codex's suite `backend/tests/test_strict_targets.py` | 125 passed |
| The 10 review probes | 10 passed. The R5 probe was re-expressed for schema v3 with the same scenario: 950 eligible inputs all answered, 50 unsupported all refused, coverage 950/950. |
| New adversarial probe: crashes on eligible inputs count against coverage | Passed (`TARGET_NOT_MET`) |
| New adversarial probe: rows that overstate the per-input record | Passed (`DISPOSITION_BENCHMARK_COUNT_MISMATCH`) |

**Still open (low):**
- R4, procedural:
  - annotator and reviewer independence is still a case-insensitive text comparison;
  - deleting a freeze receipt still allows re-freezing (visible only in history);
  - the `minimum_n` floors are owner-set.
- Not verified by this reviewer: the consumers outside the gate (`scripts/export_strict_targets.py`, `StrictTargetPanel.tsx`). The gate is still uncommitted; Codex commits it.

No strict protocol has been frozen. Freezing may proceed once Codex commits this version and the owner freezes a protocol.

## R4 follow-up, 26 November ~15:00 UTC: verifiable provenance, ready for integration

The owner asked that reviewer independence stop relying on name comparison. A new Claude Code module provides the checks. It is a separate module: the gate is still Codex's file, and it is **not wired in yet**.
- `backend/app/services/review_provenance.py`
- its tests, `backend/tests/test_review_provenance.py`: 25 passed;
- six mutation checks: each disabled safeguard made a test fail.

**Review records.** A record (`docs/reviews/records/*.json`, schema `medtwin.review-record.v1`) states:
- the author and the reviewer;
- the exact SHA-256 of every reviewed and evidence file;
- the verdict.

`verify_record` checks what the repository can show:
- whether the reviewed files are unchanged since the review;
- whether they are committed;
- whether git's commit trailers attribute those bytes to the reviewer;
- whether author and reviewer declare different sessions;
- whether the record was committed strictly after the reviewed bytes;
- optionally, an SSH signature by the owner (`ssh-keygen -Y`, OpenSSH 9.5 is installed), checked against a committed allowed-signers file that no agent-attributed commit has changed.

It returns a level, not a yes/no:

| Level | Meaning |
|---|---|
| `SELF_REVIEW` | The same agent or session is on both sides, or git attributes the reviewed bytes to the reviewer. |
| `UNVERIFIED` | Any check failed or cannot be shown. |
| `PROVENANCE_CONSISTENT` | Every check passes except the signature. Identities are still self-declared. |
| `OWNER_ATTESTED` | The owner's key signed the committed record. The bytes are unchanged and committed before the record. |

**Freeze receipts.** `receipt_findings` reads a receipt's git history and reports:
- `RECEIPT_DELETED_AFTER_COMMIT`;
- `RECEIPT_REFROZEN_IN_HISTORY`;
- `RECEIPT_CHANGED_SINCE_COMMIT`;
- `RECEIPT_NOT_COMMITTED`.

This turns "a re-freeze is visible in history" into a check the gate can enforce.

**Limits, stated plainly.** Every agent on this machine runs as the same Windows user. Without a key that only the owner holds, no local check can prove who reviewed what. Claude Code's commits carry a trailer; Codex's and the owner's do not, so they cannot be told apart in git. That is why a Codex review of unattributed bytes stays `UNVERIFIED` unless the owner signs it.

**Suggested integration** (Codex's file):
- call `verify_record` where `strict_targets.py` now compares `annotator` and `independent_reviewer` with `owner`;
- require at least `PROVENANCE_CONSISTENT`, or `OWNER_ATTESTED` if the owner prefers;
- call `receipt_findings` in `_receipt` and refuse on any finding.

The minimum level is an owner decision. R4 stays open until this is integrated.

## Effect on reported status

None today. No protocol is frozen, so every model is `BLOCKED` with `FROZEN_PROTOCOL_MISSING`, and the ledger correctly reports 0 models meeting every strict target. The loopholes matter at the first protocol freeze. Fix them before any protocol is frozen.
