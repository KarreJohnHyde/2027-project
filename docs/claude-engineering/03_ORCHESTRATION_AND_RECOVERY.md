# Autonomous orchestration, handoff and recovery

## Work package lifecycle
`DISCOVERED → BASELINED → REPRODUCED → PLANNED → APPROVAL_REQUIRED/READY → IMPLEMENTED → TARGETED_VERIFIED → REGRESSION_VERIFIED → REVIEWED → CLOSED` or `BLOCKED/DEFERRED/REOPENED`. Follow current repository execution ledger and latest handoff. Maintain a single owner per changing file/active trainer and a reviewer independent of author where available. Read-only parallel audits are useful; do not duplicate training or commit other agent's edits. Do not use destructive git reset/clean/checkout, force push, broad stash, dependency upgrades or deleting checkpoints to simplify work.

## Resource and training admission
Check current process list, GPU utilization/temp/VRAM, RAM, disk both volumes, battery/mains, worker jobs, active trainers and logs. Follow existing guard (`ml_training/gpu_guard.py`) and resume (`ml_training/training_resume.py`). Historical board 77°C pause, 70°C resume and 6 GiB full-suite host floor: use actual approved per-run config and current thresholds, do not relax them. Queue admission 1024 MiB is a separate service constraint, not sufficient proof for a full test run. Keep test CPU/memory loads separate from active GPU/CPU training. Never disable thermal/power/safety guards; use bounded runs and checkpoints. Avoid issuing commands that stop existing containers/training processes not owned by current work package.

## Restart / power loss / disk issue
Re-read `LATEST_HANDOFF.md` and `docs/ops/C_D_STORAGE_AUDIT.md`. Verify process identity/logs, resume.pt and best.pt manifest/hashes, epoch, optimizer/scheduler/scaler/RNG, dataset split/transform and code hash, free space, power. Do not repeat deletions/moves or automatically restart a stopped trainer; get explicit authorization as required by handoff. If resume differs from uninterrupted path, record CPU/GPU deterministic settings, exact deltas, RNG coverage, tolerances and unresolved nondeterminism. Preserve last good state; atomic temp write/fsync/rename with checksum; never overwrite canonical registry checkpoint. Avoid reading or deleting partial files; isolate crash leftovers after approval.

## Safe Git and coordination
Use focused diffs, `git status`, `git diff --check`, staged review, tests on exact revision. Record commit and parent, test receipts, approval and rollback target. Commits only approved scope; never blindly `git add -A` including private data. Do not push or advance main until owner authorizes and publication gates pass. Do not commit secrets, actual patient data, local DB, local training weights, restricted images or unsanitized logs. Preserve `NOTICE`, `CITATION.cff`, attribution. Use existing sanitized snapshot workflow, private gate and public CI, no force push. Review all skip reasons. If dirty source or competing agents, isolate worktree or wait for ownership decision; continue safe audit. Preserve other agent work.

## Daily handoff template
- WP / owner / reviewer; base and HEAD; file scope; current state.
- Evidence links, exact command + environment + exit, pass/fail/skip/not-run; source and dataset/checkpoint hashes where permitted.
- New/changed issues, model candidates, blockers, requested approvals, rollback plan.
- Trainer PIDs (local only), run status, resource headroom, sealed cohort access history.
- Three highest priority executable next actions; explicitly identify remaining work. No promises of future asynchronous execution.
