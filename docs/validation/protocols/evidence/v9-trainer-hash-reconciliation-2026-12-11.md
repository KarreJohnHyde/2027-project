# V9 trainer code hashes after Codex's open-resource branch (11 December 2026)

**Status:** review record. Nothing here approves, refreshes or launches a run. No protocol file was changed.

V9 protocols bind the SHA-256 of each trainer file as it stood in the working tree when the run was approved
(`pre_run_receipts.training_code_sha256`). Codex's commits `14c7b70874..ce12e9ae80` change the content of four of
those files. After the fast-forward, `.gitattributes` (`text=auto eol=lf`) writes them with LF endings, so their
working-tree hashes no longer match the receipts. Three other bound files (`ml_training/classify.py`,
`ml_training/pretrained_unet.py`, `ml_training/volumetric.py`) differ between checkouts only in line endings. Their content is
unchanged in Git, a fast-forward does not rewrite them, and their receipts still match in `D:\project`.

The trainers do not check these hashes when they start; only `launch_settings` is checked by
`ml_training/volumetric_multichannel.py`. The binding is therefore a review receipt, and a run launched without a
refreshed receipt would not be refused by the code.

## What changed, and whether it affects training

| File | Change | Effect on training, splits, initialization, metrics, preprocessing, checkpoints |
| --- | --- | --- |
| `ml_training/volumetric_multichannel.py` | `__main__` now calls `ml_training.process_exit.run(main)` instead of `sys.exit(main())` | None. On success the exit code is the same. On an unhandled error the process writes a guard event, prints the traceback and exits at once (`os._exit(1)`) instead of lingering, as the ISLES process did after its out-of-memory error. |
| `backend/app/services/volume_inference.py` | `structure_surfaces` passes `gradient_direction="descent"` to marching cubes and gains `round_for_display` (default keeps rounding) | None for training: the trainers import `build_network` from this file, which did not change. Display meshes get outward-facing triangle winding. |
| `ml_training/segment.py` | `build_masks` gains `frozen_labels`, used only when an imbalance protocol is set (SYNTAX) | None for HC18, whose manifest has `mask_file` and takes the unchanged binary-mask path. |
| `ml_training/detector_development.py` | `validation_halves` refuses a selection/confirmation split in which a `group_id` or `audit_component` appears on both sides; the halves can be keyed by `data.corrected_split.validation_group_field` | **Material for ARCADE.** Kept rows fall on the same side as before (the hash rule is unchanged), but the approved corrected manifest is now refused: 2 of 195 near-duplicate components straddle the halves (68 rows). Keyed by `audit_component` the halves pass the check and become 101 and 167 rows, which is a protocol change. |

## Per protocol

| Protocol | Files whose receipt no longer matches (bound → after merge) | Disposition |
| --- | --- | --- |
| `msd-glioma-gpu-v9` | `volume_inference.py` `fe18df9c0554` → `8a2da7699827`; `volumetric_multichannel.py` `36c2df931053` → `02cfe5022361` | Changes are not material to training. Refresh the receipt only with a CPU smoke of the exact launch command, after the queue is approved. Also blocked: the launcher waits on the ACDC log (ACDC was removed), and its preprocessing cache (about 9.2 GB) was deleted on 22 November and D: lacks the space. |
| `msd-hippocampus-gpu-v9` | same two files | The run finished on 10 December under the bound code. Its historical receipt stays as it is. A new run needs a new receipt. |
| `isles22-stroke-gpu-v9` | same two files | Quarantined by the owner on 11 December. No refresh; `resume.pt` stays tied to the trainer at `62644d49d5`. |
| `acdc-cardiac-gpu-v9` | same two files | Quarantined by the owner on 11 December. No refresh. |
| `hc18-fetal-head-highres-v9` | `segment.py` `b00143e33ec7` → `61c1c8a763d1` | Not material for HC18. Held anyway: its ImageNet-initialized encoders need verified weight rights or a from-scratch amendment. |
| `arcade-stenosis-highres-v9` | `detector_development.py` `259b34f24711`/`850b7f4b6a24` → `5b35ca97d90c` | Material. Held until the owner decides the validation halves; also held for COCO initialization rights. The new check is not weakened. |

Hashes are the first 12 hex digits of SHA-256 over the working-tree bytes; the post-merge values were computed from a
checkout of `ce12e9ae80` with the repository's own line-ending rules.

## Drift that was already on the feature branch

`scripts/verify_protocol_code_hashes.py` (added with this record) checks a protocol's current receipt against the
working tree byte for byte. Run on `D:\project` at `62644d49d5`, before any of Codex's commits:

| Protocol | Result | Cause |
| --- | --- | --- |
| `fetal-planes-highres-v9` | Mismatch: `ml_training/classification_development.py` | Changed by `aa5094a049` (resumed runs write their report) after the 9 December receipt at `4a47aca038`. The protocol is held for ImageNet initialization rights, so no launch is affected; its receipt needs a refresh before any run. |
| `arcade-stenosis-highres-v9`, `pre_run_receipts` | Mismatch: `detect.py`, `detector_development.py` | This receipt belongs to the finished Faster R-CNN run (`development_results[0]`). The RetinaNet arm has its own receipt (`arm_receipts`, candidate `retinanet_resnet50_fpn_v2_focal`), which matches at `62644d49d5` and no longer matches after Codex's `detector_development.py` change. |
| `msd-liver-cascaded-gpu-v9`, `msd-pancreas-cascaded-gpu-v9` | Refused: no receipt | Not approved for runs. |

All other V9 protocols matched before the merge.

## Not done, and why

- No receipt was refreshed. A refresh needs a CPU smoke of each exact launch command, and every affected run is
  either finished, quarantined, held for rights, or waiting for the owner to approve the replacement queue.
- The verifier is not yet called by any launcher. Wiring it in (exit code other than 0 stops the launch) belongs with
  the replacement queue the owner has not yet approved; adding the check inside a trainer would change that trainer's
  hash again.
