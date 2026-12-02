# Owner decision: close SYNTAX stage 1 without a confirmation evaluation (27 November 2026)

**Protocol:** `arcade-syntax-class-imbalance-v1`, stage 1 under amendments 5 and 6.

**Decision:** recorded by Claude Code from the owner's message in chat. In the owner's words: "I do not authorize opening the SYNTAX confirmation half for A3. Preserve the confirmation cohort unopened for a future independently governed experiment."

## Final stage 1 outcome

| Item | Value |
|---|---|
| Runs | 6 of 6 authorised runs consumed (the aborted A0, A0, A1, A2, the interrupted A3 attempt and the A3 replacement) |
| Guard minutes | 146.8 of 300 consumed. The unused minutes do not authorise further runs |
| Amendment 6 | Merged as recorded (protocol SHA-256 after merge `672bcb56…`) |
| Selection | `stage1-decide`, unchanged registered rule: A3, key (0.06, 0.332), labelled `SINGLE_SEED_EXPLORATORY` |
| Selection record | `artifacts/development/syntax-imbalance-v1/stage1-decision.json`, write-once and unchanged (SHA-256 `3c9c3f7a…`) |
| Frozen checkpoint | `stage1-frozen/A3-s20261122-model.pt`, read-only, SHA-256 `ca3f87e2…bcca1`, preserved |
| Confirmation evaluation | **Not performed** |
| Confirmation half (101 images) | Sealed, preserved for a future, separately registered experiment |
| Registered acceptance | **Not demonstrated**, because it was never evaluated. A3 did not fail a confirmation evaluation; none took place |
| Promotion | Not authorised |
| Strict > 98 % objective | Not achieved (the task-specific 0.20 Dice gate is far stricter than anything observed, and is itself not comparable to 98 %) |

- **Outcome record:** written once to `artifacts/development/syntax-imbalance-v1/stage1-outcome.json`.
- **Comparison:** `syntax-stage1-comparison-2026-11-27.md` is kept unchanged, apart from a closing note pointing here.
- **Unchanged:** neither the selection decision nor the registered criteria are modified.
