# Second independent review of the V9 arms and recovery work · 11 December 2026

Reviewer: Codex, read-only (`codex exec -s read-only`), range `1c4fa169a1..f6818a3a0d` on
`feature/medtwin-2-integration`. Verdict: changes requested, one P1 and three P2 findings, no P0. The reviewer ran no
training or regression suite and opened no restricted payloads.

## Findings and resolutions

| # | Severity | Finding | Resolution | Evidence |
|---|---|---|---|---|
| 1 | P1 | The GPU queue runner used a per-session mutex, and a job could outlive a killed runner, so two jobs could overlap. | Machine-wide exclusive lock file; before each launcher the runner waits while any trainer or `gpu_guard` process is alive; it also exits while the earlier runner version is running. | `ec66250e37`, `0a5ff81f61`; dry runs: second copy refused while the lock is held, live HC18 processes detected, earlier runner detected. |
| 2 | P2 | Previous finding 3 only partly fixed: weight decay, dropout, decoder depth, validation cadence, AMP, sliding-window settings and CT normalisation were outside the receipt. | `launch_settings()` binds every `Config` field except a short operational list (paths, device, workers, cache layout, protocol path). The four unstarted 3D receipts were refreshed from each launcher's real arguments (33 settings). | `c2c5821981`, `31a344780f`; `test_launch_settings_bind_every_training_relevant_field`; glioma re-verified MATCH. The single-channel trainer (`volumetric.py`) has no V9 run queued; its binding is unchanged and is recorded here as open. |
| 3 | P2 | Recovery accepted identical weights even if other checkpoint fields (such as the dataset version) differed. | Every checkpoint field except the weights and temperature must now be identical. The fetal planes recovery was rechecked: all fields identical, so its result stands. | `ec66250e37`. |
| 4 | P2 | Failed or skipped launchers still gave a successful runner exit. | The runner exits 1 when any launcher failed, was skipped or is missing. | `ec66250e37`; dry run exit 1 with one failing launcher. |

The reviewer confirmed the six findings of the first review as fixed, finding 3 partly (now completed above). It also
noted that recovery hashes every manifest row, test rows included, through `pixel_evidence(..., verify_bytes=True)`;
it reads bytes to verify hashes and does not decode or score test images.

## Still open

- Launch-settings binding for the single-channel volumetric trainer, before any V9 run uses it.
- A regression test for the recovery script's metadata check. It was verified on the fetal checkpoints only.
