# MedTwin — Claude Code Engineering Pack

**Purpose:** repository-wide execution supplement derived from the two supplied FigJam exports and accessible GitHub sources. 19 modular Markdown runbooks (`docs/claude-engineering/00` through `18`). All source groups, file types, 47 registered model IDs, 83 dataset task IDs, META-01–14 and diagnostic/recovery workflow covered as instructions. The 1,996 tracked files have been enumerated by GitHub tree metadata, not individually read or tested. Local full-file audit is a required first task.

## Install without overwriting existing directives
1. Extract this archive into a temporary folder. Copy the **`docs/claude-engineering/`** directory into the MedTwin repository at `D:\project` (or your actual verified repository root). Review any existing files before merging; never overwrite unrelated work.
2. Preserve root `CLAUDE.md`, which at the inspected snapshot contains `@AGENTS.md`. Read existing owner-approved instructions first. Optionally append the single import below to the existing root `CLAUDE.md` after review; do **not** replace it.
   ```markdown
   @docs/claude-engineering/00_MASTER_DIRECTIVE.md
   ```
3. Open Claude Code from the repository root and paste `START_CLAUDE_CODE.md` (included). Claude should first perform the read-only baseline, then execute eligible work packages. Approvals for training, sealed test cohorts, rights, destructive operations and publication remain in force. Existing root instructions control.

## Runbook index
- [`00_MASTER_DIRECTIVE.md`](00_MASTER_DIRECTIVE.md)
- [`01_SOURCE_BASELINE.md`](01_SOURCE_BASELINE.md)
- [`02_REPOSITORY_COVERAGE.md`](02_REPOSITORY_COVERAGE.md)
- [`03_ORCHESTRATION_AND_RECOVERY.md`](03_ORCHESTRATION_AND_RECOVERY.md)
- [`04_FRONTEND_UI_UX.md`](04_FRONTEND_UI_UX.md)
- [`05_BACKEND_DB_WORKERS.md`](05_BACKEND_DB_WORKERS.md)
- [`06_DATASETS_RIGHTS_AND_PREPROCESSING.md`](06_DATASETS_RIGHTS_AND_PREPROCESSING.md)
- [`07_MODEL_TRAINING_MLOPS.md`](07_MODEL_TRAINING_MLOPS.md)
- [`08_MODEL_REGISTRY_AND_INFERENCE.md`](08_MODEL_REGISTRY_AND_INFERENCE.md)
- [`09_MEDICAL_IMAGING_AND_BIOSIGNALS.md`](09_MEDICAL_IMAGING_AND_BIOSIGNALS.md)
- [`10_DOCUMENT_NLP_LABS.md`](10_DOCUMENT_NLP_LABS.md)
- [`11_3D_ANATOMY_BLENDER_WEBGL.md`](11_3D_ANATOMY_BLENDER_WEBGL.md)
- [`12_META_AI_MULTIMODAL_FORECASTING.md`](12_META_AI_MULTIMODAL_FORECASTING.md)
- [`13_SCIENTIFIC_VALIDATION.md`](13_SCIENTIFIC_VALIDATION.md)
- [`14_FAILURE_INTELLIGENCE_AND_SECURITY.md`](14_FAILURE_INTELLIGENCE_AND_SECURITY.md)
- [`15_TESTING_CI_DOCKER_RELEASE.md`](15_TESTING_CI_DOCKER_RELEASE.md)
- [`16_ROADMAP_DOCUMENTATION_FIGJAM.md`](16_ROADMAP_DOCUMENTATION_FIGJAM.md)
- [`17_REGISTRY_INVENTORIES.md`](17_REGISTRY_INVENTORIES.md)
- [`18_EXECUTION_LEDGER_TEMPLATES.md`](18_EXECUTION_LEDGER_TEMPLATES.md)

Added after the pack was installed:

- [`19_CLAUDE_PRIMARY_ORCHESTRATION.md`](19_CLAUDE_PRIMARY_ORCHESTRATION.md): Claude Code as orchestrator, Codex as secondary agent (owner directive, 6 December 2026)
- [`20_AGENT_CAPABILITY_REGISTRY.md`](20_AGENT_CAPABILITY_REGISTRY.md): verified tools, skills, memory stores and MCP servers, with MCP and tool rules
- [`21_SHARED_MEMORY_AND_CONTEXT.md`](21_SHARED_MEMORY_AND_CONTEXT.md): shared state, private memory and context budget
- [`22_CODEBASE_GRAPH_AND_INTELLIGENCE.md`](22_CODEBASE_GRAPH_AND_INTELLIGENCE.md): existing architecture and traceability maps, and how to use them
- [`23_MULTI_AGENT_EXECUTION.md`](23_MULTI_AGENT_EXECUTION.md): work orders, verification and resource scheduling
- [`24_SKILL_ROUTING_MATRIX.md`](24_SKILL_ROUTING_MATRIX.md): skill routing, skill governance and continuous learning
- [`25_TASK_DEPENDENCY_GRAPH.md`](25_TASK_DEPENDENCY_GRAPH.md): task queue form and dependency order

The proposed topics 26 to 29 are covered inside these files rather than as separate files: continuous learning in 24,
resource-aware orchestration and agent verification in 23, and MCP and tool governance in 20.

## What this pack is not
No code changes, training, test execution, model promotion or GitHub write was performed when generating these directives. No live synchronization to Figma/FigJam exists. The exact repo snapshot, source-reported metrics, and diagram labels are recorded in `01_SOURCE_BASELINE.md`; local state and newer evidence must be reverified. The proposed architecture is software-only and research-only. Strict >98% is an aspirational task-specific scientific target, not a promised result or clinical certification.
