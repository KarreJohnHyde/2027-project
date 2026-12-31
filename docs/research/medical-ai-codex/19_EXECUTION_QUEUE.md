# Execution queue and dependency ordering

This is a proposed scheduling order, not authorization or proof of current state. Refresh against the actual branch, ledger and protocols. Do not rerun a completed audit absent drift.

| Priority | Ready work or gate | Module | Expected evidence |
|---|---|---|---|
| P0 | Reconcile brain identity/provenance without sealed-test tuning | 02 | Disposition and hash-bound manifest proposal |
| P0 | Consolidate real protocol approvals and resource budgets | 17 | Single decision packet |
| P1 | Eligible BreastMNIST/RetinaMNIST benchmark training | 08 | Frozen candidates and validation metrics, or exact gate |
| P1 | Acquire missing lawful source/data and prep train/val | 03–05 | Download receipts, source revisions, split checks |
| P2 | Real report benchmark and BiomedBERT Phase 2 | 06–07 | Approved cohort/protocol; candidate training if eligible |
| P3 | Weak existing organ models and missing specialties | 08–09 | Measured experiments, localization evidence |
| P4 | Patient-specific registration | 10 | Landmark cohort and TRE/surface evaluation |
| P5 | Matched learned fusion and META-AI | 11 | Paired benchmark and per-component status |
| P6 | Past/present comparison and longitudinal forecast cohort | 12–13 | Verified chronological comparisons and backtest evidence |
| P7 | Scientific validation, app integration and governance | 14–15, 18 | Independent evaluation and qualified runtime evidence |
| Parallel | LIVE-01 release closure, separate ownership | 16 | Durable live multi-instance verification |

## Scheduling rules
A task is READY only if its exact prerequisites are verified. Maintain READY / RUNNING / BLOCKED / VERIFIED / REJECTED with reason, owner and receipt. Execute eligible work in priority order; do not let blocked work prevent unrelated safe progress. Prefer data preparation and focused CPU checks during memory/GPU constraints. Use the existing ledgers instead of proliferating status docs. Stop only when no safe authorized work is left, or when an external gate requires owner action.
