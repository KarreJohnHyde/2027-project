# Engineering ownership and critical-review record

Owner direction, 2026-11-17: Codex is the sole implementation, architecture, debugging, model-engineering, security-audit, testing, documentation and quality-assurance lead. Previously assigned Claude Code responsibilities transfer to Codex. No task in this milestone was delegated to Claude Code or another agent.

Implementation and review are separate passes by the same engineering agent. That separation is not independent clinical, scientific, legal or anatomical approval.

## Protected data and repository boundaries

- Preserve existing registered users, cases, uploads, annotations, review history and original assets. Test state uses isolated SQLite/SQLCipher or explicitly disposable PostgreSQL; production/personal databases are not test targets.
- Reuse existing datasets, weights and anatomical assets under their source-specific rights. Do not train on the owner's personal reports or make false de-identification attestations.
- Never manufacture model outputs, successful tests, model accuracy or validation approvals. A working loader, passing software test and clinically useful model are separate claims.
- Target repository: `https://github.com/KarreJohnHyde/2027-project`. Project identity was verified against six identical committed source/configuration files before setting `origin`.
- Remote `main` and local HEAD have unrelated Git histories. No automatic merge, reset, force-push or history rewrite is appropriate. A separately approved synchronization must use an isolated checkout and a reviewed patch against remote history.
- No commit, push, merge or remote-branch mutation is authorized by this engineering milestone. Such actions require the owner's explicit approval.

## Second critical-review pass

| Finding | Resolution and verification |
| --- | --- |
| An API could keep a once-read model registry forever, including a subsequently revoked entry | Parse cache is keyed by bounded actual file bytes and path. Same-size and same-timestamp changes become visible. Invalid content fails closed instead of using the previous valid registry. Dedicated regression tests cover both cases and the size limit. |
| An asynchronous view could briefly retain data from its prior case/source before an effect reset | `useAsync` binds settled data to loader identity. New inputs hide old data synchronously; same-input refreshes may retain their own data. Existing task cancellation still discards obsolete completions. |
| Shell and model page could issue duplicate simultaneous registry reads | The API client shares only the in-flight registry promise, clears it on settlement and authentication changes, and never caches a result across a manual refresh. Both promise branches perform cleanup without an unhandled rejected fork. |
| Modal dialogs lacked keyboard focus containment and reliable return focus | Topmost-dialog focus trap, initial focus, Escape ownership, nested scroll locking and trigger-focus restoration added. Browser checks exercise both directions of Tab, Escape, keyboard search and mobile navigation. |
| Searching a page's name could rank a description-only match first | Page-name relevance now ranks exact/prefix/title matches ahead of description matches. Browser Enter navigation verifies the intended destination. |
| EchoNet's model card inaccurately said its report lacked a checkpoint hash | Actual checkpoint/report/reference hashes matched. Current serving reproduced the original metrics on the same 16 development videos, then the research entry was restored. Negative R2 and weak development scope remain visible. No weights or thresholds changed. |
| A passing minimal CI selection omitted many script tests and obscured optional integrations | Core CI now runs all backend and script test directories, saves JUnit and lists skip reasons. A separate local full-integration verifier enables the real optional integrations and rejects every failure, error or skip. Hosted Linux core CI is not represented as a full WSL/medical-artifact run. |
| Similar project files could conceal incompatible local/remote histories | Both project identity and lack of a common ancestor are recorded. Only `origin` was configured; no working-tree merge or publication occurred. The existing local privacy pre-push guard is retained. |
| Native Docker service inspection revealed that `extends` combined the generic and split worker profiles | Replaced service extension with YAML map inheritance so profile lists stay separate. A native Compose check verifies default, generic-worker and split-worker service sets. A rebuilt isolated runtime confirmed exactly one generic worker and passed the real proxy/queue/WebSocket smoke. |
| Visual review showed model discovery below unrelated activity history and a declared video architecture labeled missing | Activity/experiments became an on-demand panel, one filtered card uses full width and the architecture mapper distinguishes an unmapped declared method from absent metadata. Runtime/browser checks cover the corrected behavior. |

## Explicit remaining scientific and operational boundaries

The KiTS19 kidney/tumour checkpoint has zero held-out tumour Dice and remains blocked. A replacement needs a predeclared development protocol, class-aware training and validation, followed by an untouched test assessment. A passing test of that refusal does not repair the model's scientific performance.

The general MedCAT vocabulary pack is absent; the existing two-concept demonstration is not a general clinical terminology model. Legacy brain/lung/GI adapter placeholders and unsupported external DeepSA weights are not silently replaced by unrelated trained models. Research checkpoints and dedicated supported models remain available under their own input contracts.

Clinical accuracy, device verification, anatomical review, external validation, commercial/source rights and public-release/privacy decisions cannot be substituted with code-review evidence. Current test results and counts are in the [integration milestone report](INTEGRATION_UPGRADE.md).
