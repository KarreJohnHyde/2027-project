# Skill routing and governance

**6 December 2026.** Which skill to use for which MedTwin task, and how skills are added, changed or retired. It also
covers the proposed topic "continuous learning". States come from `20_AGENT_CAPABILITY_REGISTRY.md`. A skill is a
procedure, not an approval: every gate in `AGENTS.md` and runbook 19 still applies.

## Claude Code routing

| Task | Skill | Prerequisites | Verification | Stop or fail when |
| --- | --- | --- | --- | --- |
| A test fails, a crash, unexpected behaviour | `superpowers:systematic-debugging`, then `superpowers:test-driven-development` | The failure reproduces | The new test failed first for the stated reason, then passes; nearby tests pass | Three fixes fail: question the design and record it |
| A fix or feature | `superpowers:test-driven-development` | An owned file set; no open work order on those files | As above, plus Ruff on changed files | A needed change falls outside the owned files |
| Cross-module, migration, authentication or public-interface change | `change-impact` | The maps in runbook 22 | Planned impact compared with the actual diff | Impact on a protected or other-agent file |
| Answering a Codex review | `superpowers:receiving-code-review` | The review and its command audit | Each finding fixed, rejected with a reason, or left open with a reason | A finding conflicts with an owner decision: ask the owner |
| Before saying work is done | `superpowers:verification-before-completion`; `verification-loop` for a session-wide check | A frozen revision | Commands, exit codes and counts recorded | Any interrupted or skipped run reported as a pass |
| Code that touches patient or clinician data | `healthcare-phi-compliance` | — | No PHI in logs, errors, URLs, storage or commits | Any PHI found: stop and report without printing it |
| A proposed MCP configuration | `mcp-dependency-review` | The config file; nothing is run | Every mutable package reference listed | — |
| Reviewing PyTorch training code | `pytorch-patterns` | Training stays gated; read code only unless a run is approved | — | A change would alter a running trainer's resume identity |
| Keeping a change small | `ponytail` | — | — | — |
| Independent read-only research | `superpowers:dispatching-parallel-agents` or one subagent | The question can be answered without editing | Its paths and claims are checked before use | — |
| Isolated work beside other changes | `superpowers:using-git-worktrees` | `git worktree list` checked | — | The worktree belongs to Codex |
| Merging a finished branch | `superpowers:finishing-a-development-branch` | Regressions pass on the result | — | It would push or advance `main`: needs owner approval |
| Library or API facts | Context7 | The query names the library only | — | — |
| A chart in a report | `dataviz` | Real, sourced numbers only | Its palette validator passes | A number has no source |

`code-review` and `security-review` are available for a diff. Use the `max` or `ultra` levels only when the owner asks.

## ECC library skills (read per task, not active)

| Skill | Use for | Do not take from it |
| --- | --- | --- |
| `mle-workflow` | Leakage, timing and reproducibility checklists | Canary, A/B and rollout steps; its example AUC gate; its install command |
| `fastapi-patterns` | Thin routers, service transactions, deterministic pagination | `Base.metadata.create_all` at start-up, which bypasses `backend/app/migrations.py`; async SQLAlchemy, JWT and new packages |
| `postgres-patterns` | Indexes, `SKIP LOCKED` claims, pagination | Its `ALTER SYSTEM`, `REVOKE ALL` and `CREATE EXTENSION` block; Supabase RLS |
| `database-migrations` | Expand-contract, batched backfill, `CONCURRENTLY` | Prisma and Drizzle reset commands; anything run outside a disposable database |
| `python-testing` | Fixtures, parametrize, `tmp_path` | Its `addopts` (`--disable-warnings`, coverage targets) |
| `module-regression` | Exit-code gating | A separate `REGRESSION.md` ledger; it has no category for permitted skips |
| `agent-security-hardening` | Windows path containment, secret-hygiene tests | — |
| `react-patterns` | Derived state, hooks, accessibility | RSC and Next.js sections; new state libraries |
| `e2e-testing` | Flake diagnosis, trace habits | Quarantine by `test.skip`; a new Playwright layout beside `tools/browser-qa`; installs |
| `ai-regression-testing` | A regression test for every real bug | Its custom command; "don't test code that never had a bug" |

Rejected: `healthcare-eval-harness`, `codebase-onboarding`, `skill-scout`, `iterative-retrieval` (reasons in runbook 20).

## Codex skills

Codex has its own skills in `~/.codex/skills`. Claude Code does not read them. A work order names a Codex skill only
after Codex has listed it in that session. Otherwise the work order gives plain steps.

## Adding, changing or retiring a skill

1. Read every file in the skill, not just `SKILL.md`. Note scripts, hooks, settings changes, network calls, installs
   and deletions.
2. Check it against `AGENTS.md`, runbook 19 and the approved protocols. A skill that presents software checks as
   clinical safety, rewrites `CLAUDE.md`, installs software or sends repository content out is rejected.
3. Record the origin, version, SHA-256 of `SKILL.md`, decision and reason in runbook 20 and the ledger.
4. Install by copying the reviewed files into `.claude/skills/<name>/`. That folder is local and not committed. Never
   run a third-party installer or enable a hook without the owner's approval.
5. The registry state stays Installed until the skill has been used successfully for MedTwin work.
6. Retire a skill that misleads or conflicts: remove it from `.claude/skills/` (after looking at what is there) and
   record why.

## Continuous learning

- A lesson learned in a session goes to the place that matches it: a shared fact or decision to the ledger, a private
  working lesson (a tool pitfall, an owner preference) to the agent's own memory.
- A lesson becomes a permanent instruction (`CLAUDE.md`, `AGENTS.md`, a runbook or a skill) only after it has held on
  real work, and only through a reviewed commit. Never promote agent behaviour into instructions automatically.
- Hook-based learning skills, such as ECC `continuous-learning-v2`, stay disabled. They run shell hooks on every
  session and write outside the repository.
- When a lesson turns out to be wrong, correct or delete it where it lives, and note the correction in the ledger if
  others relied on it.
