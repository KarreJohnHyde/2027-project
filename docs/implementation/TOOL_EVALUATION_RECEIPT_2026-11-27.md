# Development-tool evaluation receipt · 27 November 2026

**Scope:** Part B of the owner's V12 UI/UX continuation directive.
- Inspection was local and read-only. No install script, hook, MCP server or package manager was run from any of these trees.
- The upstream identities below are what the files declare. They were not compared with the upstream repositories online.

**Version control:** the three trees that Git did not already ignore were added to the local-only `.git/info/exclude`, as `ECC-main` already is: `/graphify-8/`, `/ponytail-main/` and `/rust-anything-main/`. No tracked ignore policy changed, and nothing from these trees is staged.

## Decisions

| Folder | Declared identity | Licence | What it is | Decision |
|---|---|---|---|---|
| `ECC-main` | affaan-m/ECC | (reviewed earlier) | Engineering skills | **Kept**: `verification-loop`, `healthcare-phi-compliance`, `pytorch-patterns` in `.claude/skills`, unchanged |
| `ponytail-main/ponytail-main` | `ponytail` plugin 5.3.3, Dietrich Gebert | MIT (`LICENSE` sha256 `fb1bc690…`) | A "smallest complete change" coding skill, plus a plugin with Node hooks | **Skill text adopted project-locally; plugin and hooks not installed** (below) |
| `graphify-8/graphify-8` | `graphifyy` 0.9.121 (Python ≥ 3.11.5) | Apache-2.0, parts MIT (`LICENSE` sha256 `cfc7749b…`) | A code and document knowledge graph. Code is parsed locally with tree-sitter (no LLM); docs and media need a model backend | **Deferred**: needs a new Python package and its dependencies (approval request below) |
| `anatomy-main` | `anatomy` skill (MIT), inside a "vinext-starter" Next.js/Cloudflare site template | MIT (`LICENSE` sha256 `87c078ab…`) | A skill for isometric SVG/WebGL figures that explain technical ideas as physical objects. Not medical anatomy | **Deferred**: 33.6 KB of instructions per use, needs Node 20 and Chrome for its checks; nothing in the current work needs it |
| `rust-anything-main/rust-anything-main` | `rust-anything` 5.0.1 (Rust 2024) | MIT OR Apache-2.0 | An incremental rewrite-to-Rust tool with an MCP server (`.mcp.json`: `rust-anything mcp`) and a 16.7 KB skill | **Inactive**, as directed. No Cargo, MCP or skill activation |

### Ponytail: what was adopted and what was not

**Adopted:** `skills/ponytail/SKILL.md` was copied verbatim to `.claude/skills/ponytail/SKILL.md`.
- SHA-256 `9badd22a32e19cb884e46dfa8d3aae82bb81dfa5484105b8b4f0262df823a509`, identical to the source.
- It is plain text with no executable parts.
- **Why it is compatible:** its "Never cut" rule keeps validation at trust boundaries, error handling, security and accessibility. MedTwin's own rules (CLAUDE.md, master directives, owner decisions) take precedence wherever they are stricter.
- **Rollback:** delete that one folder.

**Not adopted:**
- the plugin (`.claude-plugin/plugin.json`, sha256 `82f8b30e…`);
- its hooks, which run Node on SessionStart, SubagentStart and every UserPromptSubmit;
- its per-task ledger in `~/.config/ponytail/band/`;
- its optional webhook.

These are executable hooks and a data sink, so they need separate approval.

### Graphify: what an approved trial would be

- **Install:** `uv tool install "graphifyy==0.9.121"` into an isolated tool environment. There is no `[mcp]` and no model-backend extra; the training `.venv` is untouched.
- **Index scope:** code only, with a source allowlist:
  - **included:** `backend/app`, `ml_training`, `scripts`, `src`;
  - **excluded:** `.env*`, databases, uploads, `_derived`, `artifacts`, datasets, checkpoints, `D:\MedTwin_Private` and the vendor trees.
- **Leak check first:** a synthetic sentinel file proves that excluded content never reaches the graph.
- **No external calls:** no docs or media pass, since that would call a model backend.
- **Still to be checked before the request:** the exact wheel hashes and the full dependency list, which `uv.lock` pins (tree-sitter grammars, networkx, rapidfuzz, pyyaml, numpy).

## The five skills named in the owner's second prompt: not installed; consolidated request

**Why nothing was installed:** each of these installs runs third-party code (`npx …` or an interactive `/plugin install`). Several also add global hooks, background services or global configuration. The standing owner rules require separate approval for global settings changes, executable hooks, MCP servers and unreviewed installs. The UI/UX directive B1 asks for exactly this consolidated request instead. No upstream source has been reviewed yet.

| Skill | Install path (as given) | What it adds | Main risk for MedTwin | Recommendation |
|---|---|---|---|---|
| Find Skills (vercel-labs/skills) | `npx skills add vercel-labs/skills --skill find-skills -a claude-code [-g]` | A skill that searches for and installs other skills | Can install further unreviewed skills | Project-local only, after review; recommend-only, never auto-install |
| Superpowers (obra/superpowers) | `/plugin install superpowers@claude-plugins-official`, interactive, so only the owner can run it | Planning, TDD, debugging and review workflows | Overlaps with ECC and native planning; the plugin may add a SessionStart hook | Owner runs the install after reviewing it; check the hook list first |
| Claude-Mem (thedotmack/claude-mem) | `npx claude-mem install` | Lifecycle hooks, a background worker and a local store of session observations | **Persists tool outputs, which here can include case text**; duplicates the existing memory | **Not recommended** without a privacy design (exclusions, local-only storage, retention) |
| Impeccable (pbakaus/impeccable) | `npx impeccable install --providers=claude --scope=project`, then `/impeccable hooks on` | Frontend design guidance, plus optional design-check hooks | Hooks run on edits; a design system could conflict with MedTwin's tokens | Project-scope skill text after review; hooks off |
| Task Observer (rebelytics) | `npx skills add rebelytics/one-skill-to-rule-them-all --skill task-observer -a claude-code [-g]` | Observes sessions and proposes edits to other skills | Self-modifying instructions | Defer; if adopted, proposals only, each reviewed |

**Owner decisions needed, per skill:**
1. approve or decline the download (file, source and size are reported before it runs);
2. choose project or global scope;
3. allow or refuse hooks.

**Rollback in every case:** remove the skill folder or plugin, and restore `settings.json` from its backup. Nothing is installed until those answers exist.
