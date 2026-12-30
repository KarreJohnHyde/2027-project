# Codebase graph and engineering knowledge

**6 December 2026.** MedTwin already has hand-maintained maps of how its parts connect. This file lists them, says how
current each one is, and sets the rules for using them. No new graph generator was added: none of the current work
packages needs one. Add one only when a work package shows it saves real effort, and record that reason in the ledger.

## Existing maps

| Map | What it connects | Last updated | Kept current by |
| --- | --- | --- | --- |
| `docs/architecture/RUNTIME_GRAPH.md` | UI, API, authorization, database, storage, queue, workers, model gates | 18 Nov 2026 (HEAD `df8e8054b2`) | Hand edit. Check against code before relying on it. |
| `docs/architecture/AS_BUILT_ARCHITECTURE.md` | Each runtime capability, its code, its evidence | 6 Dec 2026 (row 68) | Hand edit, with the test evidence that supports each row. |
| `docs/implementation/REQUIREMENTS_TRACEABILITY_MATRIX.md` | Requirement → source line → test → evidence → scientific status | 23 Nov 2026 | Hand edit. |
| `docs/research/traceability.json` | Manuscript claims → evidence | 23 Nov 2026 | Hand edit. |
| `docs/research/META_AI_VALIDATION.json` with `scripts/verify_meta_ai_traceability.py` | META-01 to META-14 → sources, tests, training, evaluation, artifacts | 2 Dec 2026 (`7ea86a1cba`) | The script checks that every referenced file and symbol exists. It runs no model. |
| `model_registry/`, `dataset_registry/`, `rights_registry/`, `docs/research/V9_MODEL_IMPROVEMENT_LEDGER.md` | Models → checkpoints → datasets → rights → metrics | Per protocol | Registry tooling and protocols. |
| FigJam references in `docs/claude-engineering/figjam/` | Intended architecture (N-01 to N-24) | 5 Dec 2026 export | Design reference only. |

## Questions and where to answer them

| Question | First source | Then confirm with |
| --- | --- | --- |
| What calls this function? Who reads this column? | `git grep -n` on the symbol, across `backend/`, `src/`, `scripts/`, `ml_training/` | Read each caller; run the tests that cover it. |
| What does this change touch? | The `change-impact` skill, using the maps above | The actual diff after the change; tests that cover each touched path. |
| Which test covers this route or service? | `git grep` in `backend/tests/`, `scripts/tests/`, `src/**/*.test.*` | Run that test on the exact revision. |
| Which model serves this task, from which checkpoint and dataset? | `model_registry/`, then `dataset_registry/` and `rights_registry/` | Checkpoint SHA-256 against the registry; the applicable protocol. |
| Is this META-AI capability wired? | `META_AI_VALIDATION.json`, `scripts/verify_meta_ai_traceability.py` | The API route, the UI caller and a test that runs the path. |

## Rules

- **A static link is not evidence that a path runs.** An import, a call edge or a matrix row shows a possible path.
  Only a test or an observed run on the exact revision shows that it executes, and only an approved evaluation shows
  that a model is accurate.
- **Never invent a relationship.** Every edge in a map must cite a file and line, a registry entry or a test. Mark
  unknown links as unknown.
- **Date every map.** When a map is older than the code it describes, say so and check the code before relying on it.
  `RUNTIME_GRAPH.md` predates the LIVE-01 storage and session work.
- **Correct a map in the same commit as the code change** that makes it wrong, when the change is yours.
- **Keep private material out of maps.** Paths may be named, but not patient data, credentials or private evidence
  content.
