# Approval, rights, compute and execution gates

## Required decision packet
A plan, chat suggestion, or generated Markdown file is **not** an approval receipt. Read actual repository authorization records and owner decisions. Proceed only for exact authorized scope; never ask again for a valid recorded decision. If missing, present one consolidated table with these fields:

| Protocol/task | dataset and split hashes | candidate/code/protocol hash | rights and access | GPU/CPU budget | requested action (train/test/promote separately) | approval evidence | blocker |
|---|---|---|---|---|---|---|---|
| Populate from actual registry | | | | | | | |

Include all 15 known protocols (refresh actual count), BreastMNIST, RetinaMNIST, Phase 2, fusion, registration and forecasting as applicable. Distinguish permission to prepare, train, open a sealed test, promote and publish. No default approval from this file. Treat previously canceled stages or consumed test evaluations as closed until new specific approval.

## Rights and privacy
- Collect authoritative licence text, hashes, citation, version, original publisher and permitted purpose for data, annotations, code, weights and meshes separately. Unknown or conflicting rights stay blocked. Do not fabricate a reviewer, approval or date. Never bypass credentials, DUA or access gates. No PHI, private URLs, tokens or restricted payloads in Git or shared reports.
- Local research use is not commercial or clinical approval; public demo uses synthetic data unless privacy and permissions are independently established.

## Resources
- RTX 5060; verify actual driver, VRAM, disk headroom, power and guard configuration. Respect existing memory floor (historically 6 GiB; recent PG admission 7 GiB), using the stricter applicable protocol. Do not lower it. Check mains power where required and temperature limits. Serialize heavy workloads, use atomic checkpoints and restore optimizer/scheduler/RNG state where supported. Record any GPU nondeterminism.
- Respect each approved GPU/CPU budget and stopping criterion. Never assume unlimited background execution; record process state and restart instructions before leaving. Continue lightweight independent tasks if blocked. Do not terminate owner's apps or another agent's process.

## Gate sequence
Rights/access → source and split checks → protocol and budget approval → resource admission → train/validate → candidate freeze → separate held-out authorization → independent evaluation → review → promotion approval → CI and publication approval. Failure at any gate stops only that gated operation; other independent eligible work may proceed.

## Source scope
### 10. TRAINING RELIABILITY AND HARDWARE SAFETY

Respect the RTX 5060 GPU, available VRAM, power conditions, temperature limits and established memory admission gates.

Implement:

- Mixed precision where validated.

- Gradient accumulation.

- Adaptive batch sizing.

- Memory-efficient data loading.

- Atomic checkpoints.

- Optimizer and scheduler recovery.

- RNG-state restoration.

- Interrupted-training detection.

- Reproducible training configurations.

- Early stopping based on predeclared criteria.

- Safe GPU scheduling.

- Disk-space checks.

- Preserve every original canonical checkpoint.

- Do not allow simultaneous trainers or verification jobs to exceed established resource budgets.

### 13. DATASET AND SOURCE-CODE RIGHTS

Reconcile all existing and newly acquired rights records.

Separate:

- Dataset rights.

- Annotation rights.

- Source-code licences.

- Pretrained weight licences.

- Model derivative rights.

- Anatomical asset licences.

- Redistribution restrictions.

- Non-commercial research restrictions.

- Publication permissions.

Kaggle or GitHub availability alone does not establish authorization to train, redistribute or commercialize.

- Keep unknown-rights resources blocked.

- Do not invent reviewer identities, approval records or permissions.

### 12. Resource-efficient execution

Respect existing GPU, memory, power and temperature safeguards.

- Use lightweight CPU tasks while GPU or memory-intensive work is blocked.

- Avoid running multiple expensive workloads simultaneously.

- Use atomic checkpoints and reproducible recovery.

- Continue independent work without interfering with LIVE-01 or another agent's active worktree.
