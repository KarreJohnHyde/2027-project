# ECC install receipt · 26 November 2026, 18:50 UTC

Scope: a narrow, project-local install of three ECC skills for Claude Code. This follows the owner's V12 directive (Part I §3–4), which authorises a reviewed minimal project-local installation only.

## What was installed

| Skill | Destination | SHA-256 |
|---|---|---|
| `verification-loop` | `.claude/skills/verification-loop/SKILL.md` | `503aebee7d414f559c4874600081a40b1e7aea269b58073c5c9660c6641b00a0` |
| `healthcare-phi-compliance` | `.claude/skills/healthcare-phi-compliance/SKILL.md` | `02f9091e652f278a722230d5b96948d6ceaf10f9f37bc4c7eb6ddaad7bc8a271` |
| `pytorch-patterns` | `.claude/skills/pytorch-patterns/SKILL.md` | `168c8740f548414a75f576265ddb03329be98ed57f06c5edaf79c7cd4b6a9cf4` |

- Each file is plain Markdown guidance. None contains scripts, hooks, MCP servers, network calls or permission changes.
- All three were read in full before copying. They contain no instructions that conflict with the project's safety rules.
- Nothing else was installed:
  - no hooks, rules, agents, commands, MCP configuration, plugin or global setting;
  - no `npm install`, no `npx`, no ECC script executed.
- `.claude/` is not tracked by git. The skills stay local to this workstation.

## Provenance

- Source used: the npm registry tarball `ecc-universal@2.2.3` (`https://registry.npmjs.org/ecc-universal/-/ecc-universal-2.2.3.tgz`, 7,196,413 bytes).
  - Its SHA-512 matches the registry's published `dist.integrity` (`sha512-2xDcL0lCJ9O7GTGm5fNqEZuuWsJOkvIi68/QWTho3DbKFta02EoycXFQh7TCrp4M4YFur0vKQOlOon4jgmJ55A==`).
  - A matching registry hash shows the bytes are what npm serves. It is not a publisher signature and not a security audit.
- The registry's `repository.url` is `git+https://github.com/affaan-m/ECC.git`; licence MIT.
- **The local `D:\project\ECC-main` ZIP is not byte-identical to the published 2.2.3 release**, although its `VERSION` file says 2.2.3:
  - `mle-workflow`, `pytorch-patterns`, `search-first` and `healthcare-phi-compliance` match;
  - `tdd-workflow`, `verification-loop`, `context-budget`, `python-testing` and `fastapi-patterns` differ even after line-ending normalisation;
  - most likely the ZIP is a later branch snapshot.
  - For that reason the skills were copied from the verified tarball, not from the ZIP.

## Why the documented installer was not used

ECC's `install --profile minimal --target claude` is broader than its name suggests:

- `rules-core`: every rule;
- `agents-core`: every agent;
- `commands-core`: every command plus helper scripts;
- `platform-configs`: configurations for many harnesses, including `scripts/auto-update.js`;
- `workflow-quality`: 53 skills.

`capability:machine-learning` additionally pulls in `framework-language`, `database`, `devops-infra` and `security`. The installer also needs its npm dependencies installed first. That exceeds the authorised minimal install and would add standing context to every session, so it was not run.

## Workspace hygiene

- `/ECC-main/` was added to `.git/info/exclude`. This is local only and not committed. It prevents accidental staging of the ECC tree.
- Discovery does not reach `ECC-main`:
  - `pytest.ini` `testpaths = backend/tests`;
  - TypeScript `include: ["src"]`.

## Rollback

Delete the three folders under `.claude/skills/` and remove the `/ECC-main/` line from `.git/info/exclude`. Nothing else changed.

## Not done (would need a separate owner decision)

- Native plugin installs (Claude `/plugin`, Codex `codex plugin`), hooks, MCP, ECC memory vault, global (`~/.claude`) installs, Codex-side setup.
