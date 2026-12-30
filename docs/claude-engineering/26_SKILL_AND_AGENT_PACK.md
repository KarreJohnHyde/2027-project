# MedTwin skill and agent pack

**8 December 2026.** Claude Code's project-local skills and specialist agents for MedTwin, built from the owner's
"Claude Code Skills, Agents & Engineering Master Directive" (MedTwin revision 2.0, 8 December 2026). A skill is a
procedure, not an approval: `AGENTS.md`, runbook 19 and the approved protocols still apply, and the stricter rule wins.
Routing for skills that existed before this pack stays in `24_SKILL_ROUTING_MATRIX.md`.

## Where the pack lives

| Item | Path | Tracked |
| --- | --- | --- |
| Specifications (source of truth) | `scripts/claude_skill_specs.py` | Yes |
| Renderer, installer, validator, registry, rollback | `scripts/claude_skill_pack.py` | Yes |
| Tests | `scripts/tests/test_claude_skill_pack.py` | Yes |
| SHA-256 registry of rendered files | `docs/claude-engineering/skill-pack-registry.json` | Yes |
| Installed skills | `.claude/skills/medtwin-*/SKILL.md` (77) | No (`.claude/` is ignored) |
| Installed agents | `.claude/agents/medtwin-*.md` (14) | No |
| General skill specifications | `scripts/claude_user_skill_specs.py` | Yes |
| Installed general skills | `~/.claude/skills/john-*/SKILL.md` (39, all projects) | No |

Edit the specifications, never the installed files; then run `install`, `validate` and `registry`. Install refuses to
overwrite a file it did not generate, and `uninstall` removes only its own files.

```powershell
.\.venv\Scripts\python.exe scripts\claude_skill_pack.py install
```

```powershell
.\.venv\Scripts\python.exe scripts\claude_skill_pack.py validate
```

The validator checks unique `medtwin-` names, frontmatter, non-empty sections, that every referenced repository path
exists, that `medtwin-*` dependencies exist, that side-effecting skills are manual-only, that read-only agents have no
write tools, that no text looks like a secret, and that installed files match the specifications.

## Primary engineering workflow

Superpowers (synced plugin, 7.0.2, loaded) is the primary general workflow: it is already installed, loaded and used by
runbook 24. ECC is not installed as a plugin or hook stack; `ECC-main/` is a local reference checkout excluded from Git,
from which four reviewed skills were copied earlier (runbook 20). The two do not run competing hooks. The MedTwin skills
add MedTwin gates on top and name the Superpowers or ECC skill they build on.

## Skills

Manual-only skills (`disable-model-invocation: true`) commit, publish, deploy, train or run heavy acceptance; only the
user starts them: `medtwin-git-commit`, `medtwin-release`, `medtwin-ml-train`, `medtwin-gpu-experiments`,
`medtwin-live-verification`, `medtwin-private-acceptance`, `medtwin-deployment-readiness`,
`medtwin-regression-coordinator`. The other 69 are available to the model by description.

| Area | Skills |
| --- | --- |
| Orchestration and memory | `medtwin-orchestrate`, `medtwin-plan`, `medtwin-memory`, `medtwin-find-skills`, `medtwin-skill-health`, `medtwin-resource-guard` |
| Engineering | `medtwin-repo-assess`, `medtwin-code`, `medtwin-debug`, `medtwin-review`, `medtwin-test`, `medtwin-runtime-verify`, `medtwin-api`, `medtwin-database`, `medtwin-postgres`, `medtwin-inference-contracts`, `medtwin-upload-download`, `medtwin-ui-ux` |
| Security and access | `medtwin-security`, `medtwin-gateway-auth`, `medtwin-guest-demo` |
| Release | `medtwin-git-commit`, `medtwin-release`, `medtwin-deployment-readiness`, `medtwin-live-verification`, `medtwin-private-acceptance`, `medtwin-regression-coordinator` |
| Evidence and graphs | `medtwin-capability-audit`, `medtwin-evidence-graph`, `medtwin-code-graph`, `medtwin-diagrams`, `medtwin-organ-coverage` |
| Data | `medtwin-data-analysis`, `medtwin-visualization`, `medtwin-dataset-governance`, `medtwin-dataset-rights` |
| ML | `medtwin-ml-train`, `medtwin-gpu-experiments`, `medtwin-ml-evaluate`, `medtwin-metric-gate`, `medtwin-calibration-abstention`, `medtwin-mlops`, `medtwin-model-registry`, `medtwin-model-selection` |
| Imaging and signals | `medtwin-medical-imaging` (router), `medtwin-dicom-nifti`, `medtwin-modality-gate`, `medtwin-segmentation`, `medtwin-detection`, `medtwin-classification`, `medtwin-ecg`, `medtwin-eeg`, `medtwin-cardiology`, `medtwin-medical-ai` |
| Documents and NLP | `medtwin-medical-nlp` (router), `medtwin-clinical-ocr`, `medtwin-clinical-ner`, `medtwin-concept-linking`, `medtwin-labs`, `medtwin-document-provenance`, `medtwin-nlp` |
| LLM and agents | `medtwin-llm-engineering`, `medtwin-rag`, `medtwin-ai-agents`, `medtwin-safety-assistant` |
| 3D anatomy | `medtwin-blender`, `medtwin-3d-web`, `medtwin-viewer`, `medtwin-anatomy-assets`, `medtwin-roi-registration` |
| Multimodal and time | `medtwin-multimodal-fusion`, `medtwin-longitudinal`, `medtwin-forecasting-research` |
| Writing | `medtwin-documents`, `medtwin-paper-research`, `medtwin-publication`, `medtwin-web-research` |

Deduplication: the directive's general list and its MedTwin list overlap. `medtwin-medical-imaging` and
`medtwin-medical-nlp` route to the specialist skills instead of repeating them; `medtwin-repo-assess` builds on
`medtwin-capability-audit`; `medtwin-debug`, `medtwin-code`, `medtwin-review` and `medtwin-plan` add MedTwin gates to
the Superpowers and `code-review` skills rather than replacing them. The directive's "Node gateway" does not exist in
this repository; `medtwin-gateway-auth` covers FastAPI and Supabase auth instead and says so.

## Agents

| Agent | Tools | Model | Writes |
| --- | --- | --- | --- |
| `medtwin-architect` | Read, Grep, Glob | opus | No |
| `medtwin-researcher` | Read, Grep, Glob, WebSearch, WebFetch | sonnet | No |
| `medtwin-ml-auditor` | Read, Grep, Glob | opus | No |
| `medtwin-security-reviewer` | Read, Grep, Glob | opus | No |
| `medtwin-qa-verifier` | Read, Grep, Glob, PowerShell | sonnet | Runs tests only |
| `medtwin-devops` | Read, Grep, Glob, PowerShell | sonnet | No remote writes |
| `medtwin-backend-engineer`, `medtwin-frontend-engineer`, `medtwin-ml-engineer` | Read, Grep, Glob, Edit, Write, PowerShell | opus | Assigned files |
| `medtwin-llm-agent-engineer`, `medtwin-nlp-engineer`, `medtwin-3d-engineer` | Read, Grep, Glob, Edit, Write, PowerShell | sonnet | Assigned files |
| `medtwin-data-scientist` | Read, Grep, Glob, PowerShell | sonnet | `artifacts/scratch` only |
| `medtwin-documentation` | Read, Grep, Glob, Edit, Write | sonnet | Assigned docs |

The main session is the orchestrator. Agents are on demand. The delegation contract in runbook 23 applies: objective,
allowed paths, expected evidence, budget and stop condition in every assignment; one writer per file; a reviewer never
verifies its own work. PowerShell is the shell because the Bash tool fails on this host (auto-memory note).

## What this pack does not do

- The project pack itself installs no plugin, MCP server, hook or global setting. The plugins, language servers and
  `john-*` skills described below were added separately, with the owner's approval.
- Claude-Mem stays off: its capture and retention could not be shown to exclude private medical content.
- Skill readiness is not product readiness. A skill can be complete as a procedure while its feature is BLOCKED.

## Owner decisions of 9 December 2026

The owner approved all three open items on 9 December 2026: commit the pack, add the optional plugins and install the
general skills.

**Plugins**, installed with `claude plugin install <name>@claude-plugins-official --scope local`. Local scope means this
checkout on this machine only, recorded in the ignored `.claude/settings.local.json` (backup of the previous file in
ignored `artifacts/scratch/skill-pack-smoke-2026-12-09/`). Each plugin's files were read from the marketplace cache
before installing.

| Plugin | Version | What it adds | Smoke test (fresh `claude -p --model opus` session) |
| --- | --- | --- | --- |
| `pr-review-toolkit` | 1.0.1 | Six review agents, `/review-pr` | All six agent types listed |
| `claude-md-management` | 1.0.0 | Two CLAUDE.md skills | Both skills listed |
| `security-guidance` | 2.0.23 | Hooks: pattern warnings on edits, an LLM diff review at Stop, a review after `git commit` or `git push` | Writing `os.system(input())` to a scratch file produced its command-injection warning |
| `pyright-lsp` | 1.0.0 | Python language server | `goToDefinition` on `http_error` from `backend/app/main.py:322` returned `backend/app/error_contract.py:87` |
| `typescript-lsp` | 1.0.0 | TypeScript language server | Loaded; needs `typescript-language-server` |

The language servers were installed globally with npm: `pyright` 1.1.414, `typescript-language-server` 6.1.0 and
`typescript` 7.0.2. The project's own TypeScript stays at its `package.json` version.

`security-guidance` notes: its Stop-hook and commit reviews send changed paths, diff hunks and related file contents to
the Anthropic API, the same provider as the session, and cost usage on top of the session. On first run it installs
the Claude Agent SDK with `pip` into `~/.claude/security/`. Keep patient data out of diffs, as `AGENTS.md` already
requires. If Codex shares this checkout during a turn, the plugin's README suggests `ENABLE_STOP_REVIEW=0`; that is not
set. `SECURITY_GUIDANCE_DISABLE=1` switches it off.

**General skills.** 39 `john-*` skills from the general directive are installed in `~/.claude/skills` by
`scripts/claude_skill_pack.py install-user`, from `scripts/claude_user_skill_specs.py`. They contain no MedTwin rules
(the validator rejects any that mention MedTwin). `john-git-commit`, `john-release` and `john-ml-train` are manual-only.
A session started in an unrelated folder listed the 36 model-invocable `john-*` skills and no `medtwin-*` skills.
`validate-user` checks them, and `uninstall-user` removes only these files; `~/.claude/skills/synced` and `.trash` are
untouched. The general directive's `john-*` agents were not installed; the owner approved skills.

Still optional and off: Claude-Mem, Graphify, Blender MCP and Playwright MCP (the existing `tools/browser-qa` covers
browser checks).

The `codex@openai-codex` plugin shows "failed to load: cache-miss" in `claude plugin list`; Codex itself runs from PATH.

## Validation and rollback

Validation results are recorded in the execution ledger entry for 8–9 December 2026. To roll back:

- Project pack: `scripts/claude_skill_pack.py uninstall`. It leaves `change-impact`, `healthcare-phi-compliance`,
  `mcp-dependency-review`, `ponytail`, `pytorch-patterns`, `verification-loop` and any other non-generated file untouched.
- General skills: `scripts/claude_skill_pack.py uninstall-user`.
- Plugins: `claude plugin uninstall <name>@claude-plugins-official --scope local` for each of the five.
- Language servers: `npm uninstall -g pyright typescript-language-server typescript`.
