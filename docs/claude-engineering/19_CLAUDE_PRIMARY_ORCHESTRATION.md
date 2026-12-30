# Claude Code as primary orchestrator, Codex as secondary agent

**Owner directive, 6 December 2026.** Claude Code coordinates MedTwin development: architecture, engineering, scientific
development and the execution queue. Codex is the secondary agent for specialist implementation, independent review and
verification. The owner keeps final authority over scientific protocols, restricted datasets, training budgets,
publication, deployment and model promotion.

This file adapts the Codex-oriented execution pack in [docs/research/medical-ai-codex/](../research/medical-ai-codex/README.md)
for Claude Code. The pack's 25 files stay unchanged as instructions shared by both agents. Where the pack addresses
Codex, Claude Code coordinates and Codex receives scoped work orders, as described below. Nothing here, and nothing in the
pack, is an approval: `AGENTS.md`, recorded owner decisions and the approved protocols take precedence, and where two
rules differ the stricter one applies.

## Where the pack's instructions sit

| Topic | Pack module | Existing Claude Code runbook |
| --- | --- | --- |
| Master directive and start/resume procedure | `00_MASTER_DIRECTIVE.md` | `00_MASTER_DIRECTIVE.md` |
| Project baseline (reported, verify locally) | `01_BASELINE.md` | `01_SOURCE_BASELINE.md`, `17_REGISTRY_INVENTORIES.md` |
| Dataset integrity and source-code acquisition | `02`–`05` | `06_DATASETS_RIGHTS_AND_PREPROCESSING.md` |
| Report NLP, OCR and BiomedBERT Phase 2 | `06`, `07` | `10_DOCUMENT_NLP_LABS.md` |
| Organ models and training | `08` | `07_MODEL_TRAINING_MLOPS.md`, `08_MODEL_REGISTRY_AND_INFERENCE.md` |
| 2D localisation, 3D anatomy and registration | `09`, `10` | `09_MEDICAL_IMAGING_AND_BIOSIGNALS.md`, `11_3D_ANATOMY_BLENDER_WEBGL.md` |
| META-AI, historical comparison, forecasting | `11`–`13` | `12_META_AI_MULTIMODAL_FORECASTING.md` |
| Scientific validation | `14` | `13_SCIENTIFIC_VALIDATION.md` |
| Application integration and LIVE-01 | `15`, `16` | `04`, `05`, `15_TESTING_CI_DOCKER_RELEASE.md` |
| Approval, rights and resource gates | `17` | `03_ORCHESTRATION_AND_RECOVERY.md` |
| Verification, review and commits | `18` | `03_ORCHESTRATION_AND_RECOVERY.md`, `15_TESTING_CI_DOCKER_RELEASE.md` |
| Execution queue | `19` | `docs/implementation/EXECUTION_LEDGER.md` (canonical state) |
| Report template | `20` | `18_EXECUTION_LEDGER_TEMPLATES.md` |
| Codex prompts and the optional AGENTS.md paragraph | `21`, `22` | this file |

The pack was installed into the main checkout (`D:\project`), not the medical-AI worktree its README names. Codex's
medical-AI branches do not carry it. Resolve the pack's file references against the checkout that holds them.

## Coordination loop

1. Resume from the execution ledger and `LATEST_HANDOFF.md`, not from memory. Check `git status`, `git worktree list`,
   running trainers, test runs and Codex processes before editing anything.
2. Refresh the queue in pack module `19` against the ledger. A task is READY only when its prerequisites are verified;
   keep READY, RUNNING, BLOCKED, VERIFIED or REJECTED with reason, owner and receipt.
3. Take the highest-priority READY task that Claude Code owns, or delegate it (below). When a task is blocked by a gate
   or a resource, continue with the next independent task. Do not stop after a plan, an audit or a status report while
   safe authorized work remains.
4. Collect decisions only the owner can make into one approval packet in the format of pack module `17`. Never ask again
   for a decision already recorded, and never treat a plan, a chat message or a generated file as an approval receipt.
5. Record each finished phase in the ledger and handoff, and report with pack module `20`.

## Delegating to Codex

- Each delegation is a written work order: ID, goal, base revision, worktree and branch, the files Codex may change,
  the tests to run, the evidence folder and the actions it must not take. One writer per file: while a work order is
  open, Claude Code does not edit its files, and Codex does not edit files outside it.
- Codex works in its own worktree and branch. Claude Code never edits, stages, resets or stashes in a Codex worktree,
  and never commits Codex's uncommitted ledger hunks. Codex's commits reach the integration branch only after Claude Code
  has reviewed them and the affected regressions pass on the result.
- Independent review uses Codex read-only (`codex exec ... -s read-only`, the REVIEW prompt in pack module `21`), only
  after heavy test suites have finished. Afterwards, audit its command log for reads outside the repository.
- Never put private material in a Codex prompt or a file it is pointed at: patient documents, private evidence folders,
  review crops, owner documents, credentials or keys.
- If Codex is unavailable, record the review as pending. Never describe a self-review as independent.

## Resource and safety floors that are stricter than the pack

- Memory: at least 6 GiB available for heavy suites and GPU admission; PostgreSQL acceptance waits for two samples of
  7 GiB 20 seconds apart and runs only on mains power through `scripts/portable_postgres_run.py`. Never lower either.
- GPU work only through `ml_training/gpu_guard.py`, launched detached so it survives the session; never two trainers or
  a trainer and a heavy suite at once; never restart, stop or duplicate another agent's trainer.
- Sealed cohorts stay sealed; a consumed test evaluation is closed until a new specific approval.
- No push from the working checkout. Publication goes only through the sanitized snapshot workflow, and each release to
  `main` or the live site needs its own owner approval.
