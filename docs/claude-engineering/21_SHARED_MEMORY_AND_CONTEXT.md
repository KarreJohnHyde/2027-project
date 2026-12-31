# Shared memory and context

**6 December 2026.** Claude Code and Codex share state through the repository, not through a memory service. This file
names each store, who writes it and what must never go in it.

## Stores

| Store | Shared? | Writer | Holds | Must never hold |
| --- | --- | --- | --- | --- |
| `docs/implementation/EXECUTION_LEDGER.md` | Yes, canonical | Both agents, one hunk per session | Work done, test receipts, blockers, decisions, owner approvals as recorded | Secrets, patient data, private paths' contents, unverified claims |
| `docs/implementation/LATEST_HANDOFF.md` | Yes | Both agents | Current state and the next action | Same as the ledger |
| Registries (`model_registry/`, `dataset_registry/`, `rights_registry/`), `docs/research/V9_MODEL_IMPROVEMENT_LEDGER.md` | Yes | Per the protocols | Model, dataset and rights facts with hashes | Metrics that were not measured |
| Evidence folders under `.cache/verify/` | Local, not committed | The agent that ran the check | Receipts, JUnit, logs, review output | Anything copied to a public place without a privacy scan |
| Claude Code auto-memory (`~/.claude/projects/d--project/memory/`) | No, Claude Code only | Claude Code | Working lessons: tool pitfalls, owner preferences, pointers | Ledger facts as the only record, credentials, patient data |
| Codex memory (`~/.codex/memories_1.sqlite`) | No, Codex only | Codex | Codex's own working notes | Read by Claude Code |
| `D:\MedTwin_Private` | No, owner only | Owner and approved local runs | Patient documents, keys, private evidence | Agent prompts, commits, external tools |

## Rules

- **Resume from the ledger and handoff, not from memory.** A private memory can explain how to do something; the ledger
  says what was done. When they disagree, the ledger and the repository win, and the memory is corrected.
- **Write the fact where the other agent can see it.** A result, blocker or decision that only sits in one agent's
  private memory does not exist for the other agent.
- **One hunk per agent per session in the ledger.** Never stage, rewrite or commit the other agent's uncommitted hunk.
  When Codex has an uncommitted ledger hunk, Claude Code commits its own section with a plumbing commit that leaves
  Codex's lines in the working tree (the method used for `deb2440e6e`).
- **Correct, do not rewrite.** A wrong ledger statement is fixed by a later dated entry that names it, not by editing the
  historical entry.
- **No external memory services.** Do not send repository, evidence or medical content to a hosted memory, vector store
  or notes service without the owner's approval. None is approved.
- **Never store** passwords, API keys, tokens, database URLs with credentials, patient identifiers, report text,
  restricted datasets or checkpoint weights in any shared or private memory.

## Context budget

- Read `CLAUDE.md` imports, the latest ledger section and the handoff at the start of a session. Load other runbooks
  only for the work package at hand.
- Use read-only subagents for broad searches so their file dumps stay out of the main context; keep the conclusion,
  with paths.
- Before a context limit, write the state to the ledger or handoff first. A summary in the conversation is not durable.
