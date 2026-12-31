MEDTWIN | CLAUDE CODE + CODEX LOCAL CONTROLLER

Requirements: Windows, Python 3.10+, Git, Claude Code CLI and Codex CLI available on PATH, both authenticated under your existing entitlements. No paid API key required by this script; provider usage and quota rules still apply. This does not connect to existing GUI sessions; each invocation creates a new CLI run. No extra Python libraries.

1. Extract this ZIP into D:\MedTwin-Automation (outside the repository). Open D:\project in Cursor. Stop or finish existing Claude/Codex sessions that are editing this checkout. Do not interrupt an active training job just to launch this controller; coordinate with it first.
2. In Cursor's PowerShell terminal, run:
   claude --version
   codex --version
   git status
   git branch --show-current
   py -3 D:\MedTwin-Automation\medtwin_agent.py
   If CLIs are missing, install via official docs and sign in interactively. If you are on main, choose an approved feature branch or create a new one after verifying existing changes: git switch -c feature/medtwin-agent-automation
3. Edit D:\MedTwin-Automation\task.txt for a specific task. The included task selects up to three current code-only review fixes. Edit config.json to include the actual trusted project test commands as arrays, e.g. [["python","-m","pytest","tests/test_example.py"]] (example only: replace with real commands and correct interpreter; use an activated existing environment). With no test_commands, the controller runs git diff --check only and never reports ready. Do not use test commands that launch training or require live patient data. Review commands before enabling them: tests run with your local account privileges, not in an agent sandbox.
4. Run: py -3 D:\MedTwin-Automation\medtwin_agent.py --run
   If the prior run left reviewed changes and you deliberately want to include them in the next review, inspect git diff and git status, stop other writers, and use --run --allow-dirty. This includes ALL current changes in the review. Never run on main or concurrently with another writer.
5. Read logs\<run>\result.json and agent/test logs; review the actual diff in Cursor. READY_FOR_HUMAN_REVIEW is not a clinical, release or security certification. Commit/push only after manual approval. No automatic commit or rollback.
6. Stop using Ctrl+C. Check no child processes are still running and inspect the working tree. If a crash leaves controller.lock, only remove it after verifying the prior controller and agents have stopped. Failed CLI calls stop rather than retrying or evading quotas. A timeout or interruption can leave partial edits; review before resuming.

Defaults: 3 rounds, one scoped task, no agent shell tool for Claude, Codex read-only/no approval escalation, 5 GiB project and 10 GiB system disk floors. These are conservative pause thresholds for small code tasks, NOT sufficient for dataset downloads/training. Full master prompt is included as reference, opt in via include_master_prompt=true. The narrow policy always takes precedence.

Security: Claude's tool restriction is not a filesystem sandbox, and Codex read-only does not prohibit reads. Review trusted project/user hooks, MCP servers, and CLI settings before starting; run only in a trusted, de-identified development checkout without accessible patient data or secrets. Avoid sending sensitive logs to providers. Project test commands are intentionally explicit. No automatic storage cleanup, dataset downloads, training, rate-limit bypass, or GUI manipulation. Use a separately approved controlled workflow for those steps. No Windows or real-provider end-to-end run was performed when creating this package.

Official CLI documentation:
https://code.claude.com/docs/en/headless
https://code.claude.com/docs/en/cli-reference
https://learn.chatgpt.com/docs/non-interactive-mode
https://learn.chatgpt.com/docs/cli/reference
