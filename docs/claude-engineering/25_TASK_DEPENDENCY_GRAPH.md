# Task queue and dependency graph

**Snapshot 7 December 2026, 14:35 IST.** The execution ledger is the canonical state; this file gives the queue's
form and its dependency order at the snapshot. Update the ledger first, then this file. Status values follow runbook 19:
READY, RUNNING, BLOCKED, VERIFIED or REJECTED, each with a reason, owner and receipt.

## Record form

Every queued task carries these fields, in the ledger or here.

```yaml
id: Q-NN
workstream: LIVE-01 | integration | medical-ai | agent-tooling | governance
priority: P0-P4
preconditions: []        # verified facts that must hold before it starts
dependencies: []         # other Q- ids
scientific_requirements: []   # protocol, cohort separation, metric and threshold, or "none (software only)"
rights: []               # dataset and source rights for the exact use, or "none"
approvals: []            # owner approvals required, with the receipt once given
budget: null             # CPU/GPU time, memory floor, downloads; "none" if negligible
agent: Claude Code | Codex | owner
owned_files: []          # one writer per file
acceptance: []
verification: []         # exact commands or evidence
status: READY
blockers: []
```

## Dependency order

```mermaid
flowchart TD
  Q01[Q-01 Codex review round 4] --> Q02[Q-02 Answer round-4 findings]
  Q02 --> Q03[Q-03 Integrate LIVE-01 into the medical-AI integration branch]
  Q03 --> Q04[Q-04 Focused and full regression on the integration result]
  Q14[Q-14 Review Codex's two branches on the integration merge] --> Q04
  Q04 --> Q05[Q-05 Advance the feature branch]
  Q04 --> Q04a[Q-04a Codex review round 5]
  Q06[Q-06 Ledger and handoff entry] --> Q05
  Q07[Q-07 Consolidated approval packet] --> Q08[Q-08 Owner decisions]
  Q08 --> Q09[Q-09 LIVE-01 hosted database and storage]
  Q08 --> Q10[Q-10 V9 development training]
  Q10 --> Q12[Q-12 Independent evaluation and promotion decisions]
  Q09 --> Q13[Q-13 Release to main and the live site]
  Q05 --> Q13
```

## Queue at the snapshot

| ID | Workstream, priority | Agent | Depends on | Preconditions, science, rights, approvals, budget | Acceptance and verification | Status and blockers |
| --- | --- | --- | --- | --- | --- | --- |
| Q-01 | LIVE-01, P1 | Codex (read-only) | — | Heavy suites finished (PostgreSQL r9 done). No private paths in the prompt. | Review of `8d64424c71` and `64734b6e01` in `.cache/verify/codex-round4-live01-20261206`; command audit clean (2 of 19 commands flagged for naming private folders in exclusions; neither read one) | VERIFIED |
| Q-02 | LIVE-01, P1 | Claude Code | Q-01 | Each finding checked against code | `36cd23f500` (runner) and `e670496b21` (storage docs), five failing-first tests; the client-disconnect release stays PLAUSIBLE | VERIFIED |
| Q-03 | Integration, P1 | Claude Code | Q-02 | Integration worktree `.cache/claude-integrate-20261206` at merge `2bf846d6b6` | Clean merge of the LIVE-01 head; no conflict resolved without reading both sides | READY |
| Q-04 | Integration, P1 | Claude Code | Q-03, Q-14 | At least 6 GiB available (7 GiB twice, 20 s apart, for PostgreSQL), on mains; no Codex run or trainer at the same time. At the snapshot 4.3 GiB was available | Focused backend set, `scripts/tests`, `npm run check`, runtime tests, the PostgreSQL files through the new runner, then full regression; counts and JUnit hashes in the ledger | READY after Q-03 |
| Q-04a | LIVE-01, P2 | Codex (read-only) | Q-04 | After the heavy suites | Fifth review, of `36cd23f500` and `e670496b21`; command audit | READY after Q-04 |
| Q-05 | Integration, P1 | Claude Code | Q-04, Q-06 | Codex's uncommitted ledger hunk kept in place | Feature branch advanced; no push | READY after Q-04 |
| Q-06 | Governance, P1 | Claude Code | — | Plumbing commit that keeps Codex's hunk uncommitted | Ledger entry: rounds 3 and 4, r8 and r9 receipts, SQLite counts, Codex CLI correction, ECC decisions, integration merge, Starlette drift | VERIFIED (ledger section of 7 December) |
| Q-07 | Governance, P0 | Claude Code | — | Builds on `docs/research/medical-ai-program/MEDTWIN_EXECUTION_DECISION_PACKET_2026-12-06.md` (integration branch) | `docs/implementation/OWNER_DECISION_PACKET_2026-12-06.md`: V9 protocols (section A) and decisions B1 to B9 | VERIFIED |
| Q-08 | Governance, P0 | Owner | Q-07 | — | Recorded owner decisions with dates | BLOCKED: owner |
| Q-09 | LIVE-01, P0 | Claude Code | Q-08 | Approved shared hosted database, durable private storage and encryption; any paid service needs financial approval | Guest sessions survive across hosted instances; byte-exact downloads; full workflow across instances | BLOCKED: owner decision on hosted database and guest retention |
| Q-10 | Medical AI, P1 | Claude Code or Codex under a work order | Q-08 | All 15 V9 protocols declare `runs_approved: false`. Needs a frozen checkpoint, training-code and split hashes, exact-use rights review, a released budget, GPU via `gpu_guard.py` | Development training and validation only; historic test sets are exposed and cannot give a first look | BLOCKED: approvals |
| Q-11 | Agent tooling, P2 | Codex | — | Codex reinstalled `@openai/codex` 0.174.0 at 17:31 on 6 December; its uncommitted notes record the owner's approval in Codex's session | `codex --version` from PATH gave codex-cli 0.174.0 on 7 December | VERIFIED; the approval record reaches the shared ledger when Codex commits it |
| Q-14 | Integration, P1 | Claude Code | — | Codex's `codex/workspace-verification-2026-12-06` (`c42f848943`, `0bcd97895d`) and `codex/evaluation-cohort-binding-2026-12-06` (adds `f427885048`, `4020546d98`) both start from `2bf846d6b6`. Codex's worktree also holds uncommitted edits from 17:35 on 6 December, which stay Codex's | Read-only review of each commit; the `scripts/tests` files they touch pass; then merged into the integration branch before Q-04 | READY |
| Q-12 | Medical AI, P2 | Owner, then Claude Code | Q-10 | New independent cohort; separate test and promotion approvals | Registered metrics with confidence intervals; strict `>0.98` where the metric is eligible | BLOCKED |
| Q-13 | Release, P1 | Owner, then Claude Code | Q-05, Q-09 | Sanitized snapshot workflow; private gate; all public CI jobs; owner approval for this release | Public `main` and the live site at the verified revision; rollback revision named | BLOCKED: owner approval |

Separately gated medical-AI packages (BreastMNIST and RetinaMNIST, the OrganMNIST sets, BiomedBERT Phase 2,
independent report evaluation, learned fusion, registration, forecasting) follow the "Separate decisions" table of the
decision packet. SYNTAX Stage 1 and Kidney r2 decisions stand; a new run needs its own approval.
