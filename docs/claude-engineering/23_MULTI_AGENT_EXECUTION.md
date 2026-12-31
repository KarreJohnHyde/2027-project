# Multi-agent execution, verification and resource scheduling

**6 December 2026.** How Claude Code hands work to Codex and to its own subagents, how their work is checked, and how
runs are scheduled on this laptop. Runbook 19 sets the roles; runbook 03 sets the work-package lifecycle. This file
adds the work-order form and the checks. It also covers the proposed topics "agent verification" and
"resource-aware orchestration".

## Agents

| Agent | Role | Writes | Never |
| --- | --- | --- | --- |
| Claude Code | Orchestrator, implementer, integrator | Its own worktrees and branches; the ledger section it owns | Edits, stages, resets or stashes in a Codex worktree |
| Codex (`codex exec`) | Specialist implementer under a work order; independent reviewer (`-s read-only`) | Only the files its work order names, in its own worktree | Reads private paths; commits outside its branch |
| Claude subagents | Bounded read-only research and searches | Nothing, unless the task names one file it owns | Spawned for work the main session can do directly |

One writer per file. While a work order is open, Claude Code does not edit its files.

## Work order

Each delegation to Codex is written down before it starts. Keep a copy in the evidence folder.

```yaml
id: WO-YYYYMMDD-NN
task: one sentence
baseline: commit SHA the work starts from
worktree: path, and branch
allowed_files: []          # the only files Codex may change
prohibited: []             # paths and actions it must not touch, always including private stores
instructions: []           # exact steps; reference pack modules by number
skills: []                 # Codex skills to use, by their real names only
tools: []                  # e.g. pytest, ruff; no network unless approved
acceptance: []             # observable conditions
tests: []                  # exact commands and working directory
evidence: .cache/verify/<folder>
commit_policy: one logical commit per change, explicit staging, message states tests run
resource_limits: CPU only unless a GPU approval is cited; no heavy suite while another runs
stop_conditions: []        # e.g. a needed file outside allowed_files, a failing test it cannot explain, a gate
```

Do not name a skill, MCP tool, slash command or setting that has not been verified to exist
(`20_AGENT_CAPABILITY_REGISTRY.md`).

## Verification

| Check | Who | When |
| --- | --- | --- |
| Failing test first, then the fix | The implementer | Each defect |
| Focused tests and Ruff on changed files | The implementer | Before commit |
| Diff review of every Codex commit | Claude Code | Before it reaches an integration branch |
| Cross-boundary and full regression | Claude Code | On the frozen candidate, at its exact revision |
| Independent review | Codex read-only (pack module 21, REVIEW) | After heavy suites finish |
| Command audit of the review | Claude Code | After each Codex review: list every file it read and flag any outside the repository or under a private path |

- A self-review is never described as independent. If Codex is unavailable, record the review as pending.
- Each finding is checked against the code before it is fixed, and answered as fixed, rejected with a reason, or left
  open with a reason.
- A test result names its revision, command, environment, and pass, fail, skip and not-run counts. An interrupted
  run is not a pass. A permitted skip is listed separately from passes.
- Software verification and scientific validation are reported separately.

## Resource scheduling

The floors in runbook 19 apply. In practice on this laptop:

| Work | Admission | Never alongside |
| --- | --- | --- |
| GPU training | Owner approval for that run; `ml_training/gpu_guard.py`, launched detached | Another trainer or a heavy suite |
| Full backend or browser suite | At least 6 GiB available, on mains | A trainer, a PostgreSQL run or a Codex implementation run |
| PostgreSQL acceptance | `scripts/portable_postgres_run.py`: two samples of 7 GiB 20 s apart, on mains | Any other heavy work |
| Codex review | After heavy suites finish | A suite that it might slow and so make time-sensitive tests fail |
| Docs, ledger, read-only audits | Any time | Edits to files a running suite reads |

- Check before starting: running trainers and suites, free RAM, power source, disk on both volumes, and recent
  standby events (Kernel-Power 506/507).
- If a run is refused for resources, wait or do other safe work. Never lower a floor to make a run start.
- Under memory pressure some queue tests defer by design (`RESOURCE_ADMISSION_DEFERRED`). Rerun before blaming code.
