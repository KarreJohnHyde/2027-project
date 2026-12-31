# Cross-review: Codex open-resource branch, reviewed by Claude Code (11 December 2026)

**Scope.** The 21 commits from `14c7b70874` to `ce12e9ae80` on `codex/open-resource-implementation-20261211`, based on
`62644d49d5`. They touch 81 files: the open-resource audit and its evidence, weight lineage, the GPU queue runner, a
quarantine restore script, the private validation gate, segmentation persistence backtesting, registration and native
mesh services, the imaging viewer and DICOM series handling. Codex's uncommitted files in its own worktree were not
read or changed.

This is Claude Code's review of Codex's work. Codex's review of Claude Code's fix commits on
`claude/open-resource-review-fixes-20261211` is a separate work order (WO-REV-20261211-01) and is **pending**.
The protocol-receipt consequences are recorded in
[the V9 trainer hash reconciliation](../validation/protocols/evidence/v9-trainer-hash-reconciliation-2026-12-11.md).

## Verification on `ce12e9ae80` (disposable worktree, no private artifacts linked)

| Check | Result |
| --- | --- |
| Codex's new and changed Python tests (6 files) | 121 passed |
| `npm run check` (typecheck, lint, build check) | Exit 0 |
| `npm run test:runtime`, `npm run test:anatomy-assets` | 43 of 43 and 3 of 3 passed |
| Full `backend/tests` and `scripts/tests` on SQLite (1,654 s; available memory 5.3 to 8.6 GiB) | 3,992 passed, 3 failed, 378 skipped, 10 subtests passed. Skips: 266 need PostgreSQL, 106 need private artifacts (none linked, by design), 6 need the Windows harness. Two failures were `test_pretrained_segmenter_inference` asserting CPU while the GPU was visible: the run was started without the harness environment (`CUDA_VISIBLE_DEVICES=-1`, `ENVIRONMENT=test`), and both pass with it. The third is F7. |
| `open_resource_audit.py check` (drift) | Exit 0 only with `PYTHONPATH` set (finding F1) |
| `open_resource_audit.py validate-release` | 50 blocking findings (the handoff said 52) |

## Findings

| ID | Severity | Finding | Outcome |
| --- | --- | --- | --- |
| F1 | Important | `python scripts/open_resource_audit.py check` (the documented command) crashed with `ModuleNotFoundError: backend`, because the new release-component check imports `backend.app.*`. Tests passed only because pytest puts the root on the path. | Fixed in `76ccec0a87` with a regression test that runs the script with `python -I`. |
| F2 | Important | The private gate's new `--strict-open-root` imported `scripts.open_resource_audit` outside its `try`, so the gate crashed instead of returning a BLOCKED verdict. | Fixed in `76ccec0a87`: root on the path, `ImportError` is the fail-closed `OPEN_RESOURCE_AUDIT_UNAVAILABLE`. |
| F3 | Important (rights) | `bone-fracture-roboflow-v4` and `tez-roi-aug-kidney-stone` were `VERIFIED_OPEN_REUSE` on the uploader's "CC BY 4.0" label, while the evidence entries themselves say source-image rights and training clearance need separate evidence. The owner's policy rejects unverified mirrors. | Fixed in `ec520a73d1`: evidence on Roboflow Universe or Kaggle needs a hash-bound `upstream_source` record from the original publisher. Both datasets now block; release findings 52. |
| F4 | Important (governance), open | Edits to `ml_training/volumetric_multichannel.py`, `segment.py`, `detector_development.py` and `backend/app/services/volume_inference.py` change the working-tree SHA-256 values bound as `training_code_sha256` in the glioma, ISLES, ACDC, hippocampus, HC18 and ARCADE V9 protocols. No run is affected now (the queue has no runnable job), but glioma needs refreshed receipts and an independent review of the trainer diff before it can launch, and the ISLES `resume.pt` identity now needs the trainer from `62644d49d5`. | Recorded; owner decision on the replacement queue. |
| F5 | Information | The weight-lineage gate (`rights_registry/open_weight_evidence.json`) had no records, so every model failed with `WEIGHT_LINEAGE_UNRECORDED`, including scikit-learn and numpy models whose parameters can only come from fitting. | `cef4c749f0` adds `record-from-scratch` for those families. `6eb52db760` extends it to networks whose run record names a clean commit: the trainer files are read at that commit, any pretrained, hub or COCO path refuses the record, and every weight load is listed with a review note. A run trained from a dirty tree stays blocked. |
| F6 | Important (scientific), open | Codex's new `validation_halves` check in `ml_training/detector_development.py` refuses identity overlap across `group_id` and `audit_component`. It is correct, and it refuses the approved ARCADE corrected manifest (`samples.dev-rebuild-2026-12-02.csv`, 268 validation rows): 2 of its 195 near-duplicate components straddle the selection and confirmation halves, 68 rows in all (`SELECT_CONFIRM_IDENTITY_OVERLAP:audit_component`). Halves keyed by `group_id` are 144 and 124 rows; keyed by `audit_component` they pass the check but become 101 and 167. | ARCADE (Faster R-CNN and RetinaNet) stays held. Re-keying the halves changes the approved protocol, so it needs an owner decision; the check is not weakened. |

| F7 | Important (privacy), pre-existing | `test_release_privacy` failed: `docs/implementation/RIGHTS_CHECK_ACDC_ECHONET_2026-12-09.md` (commit `affe1546b1`, 9 December, already on the feature branch before Codex's work) quoted a publisher's contact email address. The release privacy scan refuses any address that is not an allowlisted synthetic fixture. | Fixed on the fix branch: the address is replaced by a description of where it is published; the scanner and its allowlist are unchanged. The address remains in local Git history; public releases are built from sanitized snapshots without history. |

## ISLES out-of-memory stop (read from the run's own log)

`artifacts/development/v9-isles-segresnetds-20261210/run/job.log` shows epochs 1 to 5 completing normally. The failure
came at the first training step after the epoch-5 validation, inside `focal_tversky_loss` at
`torch.softmax(logits, dim=1)[:, 1:]`. That softmax runs in float32 (the deep-supervision loss casts each head with
`.float()`), and the Dice-CE term computes its own softmax over the same heads, so each step holds two float32
probability volumes per supervision head on top of the activations. Because the failure came on the first step after
validation, memory held or fragmented by the validation pass is the likely trigger; the log does not record allocator
statistics, so this part is inferred. After the first `CUDA_ERROR_OUT_OF_MEMORY` the context was unusable and the process stayed
alive; Codex's `ml_training/process_exit.py` now signals the guard and exits on an unhandled error.

Mitigations for a future volumetric protocol amendment, none applied: compute the softmax once and share it between the
two loss terms, release the allocator cache after validation, and lower the sliding-window batch during validation.
Glioma also validates every five epochs, so the same pattern applies to it. ISLES itself is quarantined and is not
restarted.

## Reviewed without findings

- `scripts/ops/run_gpu_queue.ps1`: re-reads the stop file and the queue after an orphan wait, so a removed entry no longer launches.
- `scripts/ops/restore_medTwin_quarantine.ps1`: refuses `..`, stream names, paths outside the root and reparse points; verifies size and SHA-256 before and after copying; never overwrites.
- `scripts/fetch_cxr_weights.py`: now verify-only; acquisition stays blocked for upstream rights.
- TCIA (C-NMC 2019, LIDC-IDRI) and UCI evidence: excerpts plus the full page SHA-256 and, for TCIA, the reviewed additional terms. MSD via the AWS open-data registry with archive checksums.
- `ml_training/segmentation_forecast.py`: a persistence baseline scored against observed follow-up masks; trains nothing, opens no sealed partition, exports no mask.
- `package.json`: adds the DICOM series test to `test:runtime`.

## Not reviewed line by line

The registration, native mesh, forecast-supervisor and imaging-viewer changes were checked only through their tests
and the frontend checks above. A line-by-line review of those files is still open.
