# Baseline and evidence boundaries — 6 December 2026

These are reported local results, not independently rerun by the pack author. Verify against local Git and artifacts. Public snapshot `6724f1d` is older than the local workstream.

| Item | Last reported evidence |
|---|---|
| Medical AI branch | `codex/medical-ai-work-program-2026-12-05` |
| Latest clean commit | `c02b14cf6f` |
| Earlier audit commits | `2515bb8c5c`, `aa99589601`; 12 deliverables already committed |
| Current local worktree evidence | `.cache/codex-medical-ai-20261205/docs/implementation/EXECUTION_LEDGER.md`; `docs/research/medical-ai-program/README.md` in that worktree |
| DOCX | Paragraph/table document order, table-cell provenance, stale-quotation highlight refusal; synthetic measurement and negated right-kidney finding verified |
| CSV/XLSX | Document-only CSV routing persisted across versions; cell provenance; stale-highlight protection |
| Registry | 83 datasets; older inventory 40 present/43 absent; 341 anatomical profiles audited |
| Integrity | 37/37 canonical checkpoints; 173 referenced GLBs |
| Brain archives | 3/3 ZIP hashes match; 106 and 13 possible cross-split identity flags; 639 retained external stroke files; all three training/evaluation ineligible |
| BreastMNIST + RetinaMNIST | 1,824 train/validation records, identical manifests on rerun, test arrays unopened |
| BiomedBERT | Phase 1 literature-only frozen results; Phase 2 draft BIO decoder synthetic validation passed; protocol and fresh clinical cohort pending |
| Latest verification | 155 backend, 32 research-script, 41 runtime tests, five Edge workflows, zero skips |
| Historical Comparison | Local browser workflow passed; live persistence not verified |
| Forecast supervision | Abstains; no new patient-level forecasts |
| Scientific result | No new models trained/promoted; earlier V9 ledger 0/60 strict passes; 15 training protocols previously awaiting decisions; refresh exact statuses |
| LIVE-01 | Open separate deployment workstream; `6724f1d` research prototype deployed, CI #45 6/6, Vercel reported ready; live state loss and durability unresolved |

## Canonical references
- `dataset_registry/tasks.json`, `dataset_registry/public_acquisition.json`, `dataset_registry/multimodal_resources.json`, `model_registry/models.json`, `rights_registry/resources.json`.
- `docs/research/V9_MODEL_IMPROVEMENT_LEDGER.md`, `docs/implementation/META_AI_STATUS_2026-11-27.md`, `docs/architecture/AS_BUILT_ARCHITECTURE.md`, `docs/research/MODEL_COMPARISON_AND_FORECAST_ELIGIBILITY.md`.
- `docs/research/medical-ai-program/README.md` and `docs/implementation/EXECUTION_LEDGER.md` on the reported medical-AI branch. Resolve actual locations rather than fabricating missing files.
- Source transcript retained in `archive/SOURCE_TRANSCRIPT.md`; historical directives are non-operative references. No blanket training or release authorization is inferred from them.
