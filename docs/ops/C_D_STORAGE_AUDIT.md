# C: and D: storage audit and cleanup, 22 November 2026

**Scope:** read-only inventory of both drives, then deletion or a verified move of exact paths the owner approved in chat.

## Tools

| Tool | What it does |
|---|---|
| `scripts/ops/Get-MedTwinStorageAudit.ps1` | Read-only inventory. It walks each drive without entering junctions or symbolic links, and totals folders to a chosen depth. It lists large files and classifies the known cache locations as GREEN, AMBER or RED. `D:\MedTwin_Private` is totalled, but nothing inside it is listed. |
| `scripts/ops/Invoke-MedTwinSafeCleanup.ps1` | Deletes only the exact paths in an approval manifest. It is a dry run unless `-Execute` is given. Each item is refused, or deferred, when it hits a guard: see "Cleanup guards" below. Every decision, and the free space before and after, is logged. |
| `scripts/ops/Move-MedTwinVerifiedCopy.ps1` | Cross-volume move. It copies each file and verifies the copy's SHA-256. It deletes the source only when every file matches and the source is unchanged. It leaves a manifest in the destination and a pointer file at the old location. |

Tests run on synthetic fixtures only: `scripts/tests/test_ops_storage_scripts.py` (23 tests) and `scripts/tests/test_ops_verified_move.py` (3 tests).

Raw audit outputs, approval manifests and logs stay **outside the repository**, in `%USERPROFILE%\MedTwin_Disk_Audit_20261122`. They name files in the user profile.

### Cleanup guards

`Invoke-MedTwinSafeCleanup.ps1` refuses an item when it:
- has wildcards, `..`, a relative path, or is a drive, profile or project root;
- is, contains or lies inside a protected location: system, programs, repository history, `artifacts`, datasets, archives, private material, registries, uploads, environments, Docker or WSL disks;
- is RED, or AMBER without both a written plan and `-AllowAmber`;
- contains a junction or symbolic link;
- contains Git-tracked files;
- contains checkpoint, database or medical-format files, unless the owner accepted those exact types after being told what they are.

It defers an item, rather than forcing it, when the item:
- was written within the last hour;
- grew beyond the approved size;
- is locked by an open file.

## Baseline (2026-11-22 09:35 UTC)

| Drive | Size | Free | Content walked | Files | Not readable without admin | Reparse points (not entered) |
|---|---|---|---|---|---|---|
| C: | 464.5 GB | 41.44 GB | 405.7 GiB | 929,402 | 116 folders | 78 |
| D: | 488.3 GB | **7.39 GB** | 475.6 GiB | 1,300,352 | 8 folders | 1 |

### Largest consumers

**D:** 437 GiB of D: is `D:\project`. Almost all of it is datasets, which are RED:

| Folder | Size |
|---|---|
| `MedTwin_Datasets` | 109 GiB |
| `PNG` | 29 GiB |
| `RSNA_PNG` (the registered RSNA source archive) | 26 GiB |
| LUNA-style `subset0`–`subset4` | 57 GiB |
| `images`, `train-0`, `data`, `database`, C-NMC, PI-CAI folds and others | remainder |

Other D: folders:

| Folder | Size | Note |
|---|---|---|
| `artifacts` | 15.5 GiB | RED |
| `_derived` | 15.3 GiB | |
| `.venv` | 4.7 GiB | |
| `D:\MedTwin_Archives` | 15.1 GiB | |
| `D:\medtwin-storage-recovery-20261027` | 22.3 GiB | 21 unique archive zips, no same-size copy anywhere, plus a 1 GiB dist copy |

**C:**

| Item | Size |
|---|---|
| `C:\MedTwin_Datasets` (archives and extracted series) | 129 GiB |
| Docker data disk (`docker_data.vhdx`) | 56.6 GiB |
| `pagefile.sys` (system-managed; it grew from 23.4 to 27.2 GiB today under memory pressure) | 27.2 GiB |
| Claude desktop VM bundle | 10.9 GiB |
| `hiberfil.sys` | 9.4 GiB |
| A WSL distribution disk | 7.8 GiB |
| `%TEMP%` (5.5 GiB of it pytest folders) | 8.1 GiB |
| Chrome's on-device AI model | 4.0 GiB |

## Actions taken (owner-approved in chat on 2026-11-22)

| Batch | Items | Class | Outcome | Freed |
|---|---|---|---|---|
| 1 | Old pytest sessions `pytest-8/28/39/81/130/131`; Go build cache; uv cache; `D:\project\.cache\docker-scout-aborted` | GREEN | 9 deleted. `pytest-132` was deferred (written within the hour) and stays on disk. The npm cache is deferred until the verification run ends. | 4.59 GiB |
| 2 | Five scratch groups: 22 `medtwin-e2e-*`, 4 `medtwin-smoke-*` and 1 `medtwin-codex-focused-*` folders, plus `pytest-of-unknown` | GREEN; the owner accepted the test databases, DICOM uploads, EDF/NIfTI/GLB fixtures and smoke checkpoints inside after disclosure | 32 items: 18 deleted. 14 were left part-deleted by a bug, then deleted: see below. | 13.83 GiB |
| 2 | Trivy Java vulnerability DB (`%LOCALAPPDATA%\java-db`) | GREEN; the owner accepted `trivy-java.db` by name | deleted | (in batch 2 total) |
| 2 | `D:\project\_derived\cache\msd_brain_tumour` | AMBER with plan | deleted | (in batch 2 total) |
| 2 | `D:\project\.cache\ocr-candidates` | AMBER with plan | deleted | (in batch 2 total) |
| 3 | `D:\medtwin-storage-recovery-20261027` (283 files) | Move | moved to `C:\MedTwin_Archives_moved\medtwin-storage-recovery-20261027`; 283/283 copies verified by SHA-256 before the source was removed; manifest SHA-256 `d47cc2b0…`; pointer file at `D:\medtwin-storage-recovery-20261027.MOVED-TO.txt` | 22.29 GiB moved off D: |

**Batch 2 notes:**
- The brain-tumour cache was preprocessed `.npy`/`.npz` volumes; no job uses it, and the trainer rebuilds it on its next run.
- The OCR candidate cache held engines used only by `scripts/ocr_candidates`; the backend uses RapidOCR models in `.venv`.

**Batch 4, after the verification run ended (10:16 UTC):**
- `pytest-132` (0.54 GiB) was deleted. It first stopped part-way on 103 read-only Git object files from test repositories. The script now clears the read-only flag inside an approved folder before deleting; locks are still never broken. Covered by `test_read_only_files_inside_an_approved_folder_are_deleted`.
- The npm cache (0.41 GiB) was deferred again, because npm wrote to it during the run. It remains approved and can go once it has been idle for an hour.

**Fault found and fixed during batch 2.** The first version renamed each folder to `<name>.medtwin-cleanup-<timestamp>` before deleting it. In 14 e2e folders that pushed Playwright screenshot paths past 260 characters, so deletion stopped part-way. Nothing outside the approved folders was affected, and the script did not force anything. The fix is a short pending name plus `\\?\` long-path deletion. It is covered by `test_paths_longer_than_260_characters_are_deleted_completely`. The 14 approved remainders were then deleted.

**Refused and kept on purpose:** `%TEMP%\medtwin-round3-c3b6fa04`, another agent's isolated checkout. It contains junctions to the real `artifacts`, `node_modules` and `_derived` folders. A naive recursive delete could have destroyed project data, so it stays until its owner removes the junctions themselves.

**Second verification of the move:** a separate pass re-hashed all 283 files in `C:\MedTwin_Archives_moved\medtwin-storage-recovery-20261027` against `MOVE-MANIFEST.json`. Result: 0 mismatches.

## Deviation record: caches and scratch deleted before the reviewer's "keep for now"

**Order of events (UTC, 22 November):**

| Time | Event |
|---|---|
| 09:41 | The owner answered "Safe cleanup = all four groups" in chat. "D: actions" was ambiguous: all three actions and "None" were both selected. |
| 09:46 | Claude Code asked again. The owner answered "D: actions = All three" and "Test scratch = Delete them". The second question disclosed the DICOM uploads, test databases and smoke checkpoints inside the scratch. |
| 09:49 | Brain-tumour cache, OCR candidate cache and the scratch folders deleted under those answers (`approval-2-2026-11-22.json`). |
| 10:0x | The owner pasted an external reviewer's recommendation to keep both caches and the medical-format scratch "for now". It arrived after the deletions. |

The deletions followed the owner's explicit in-chat answers. They diverge from the reviewer's later recommendation, and that divergence is recorded here, not hidden. From now on no project data is deleted without path-specific authorization.

**What was lost, and what survives:**

| Deleted | Originals verified intact | Rebuild cost |
|---|---|---|
| `_derived/cache/msd_brain_tumour`: 676 `.npy` and 338 `.npz` preprocessed volumes, 9.19 GiB | All 968 image and mask files in `_derived/datasets/msd-brain-tumour/manifest.json` are present. The 822 train and validation files match their recorded SHA-256. The 146 test-split files were checked for presence only and not opened. The registered `brain_mri_glioma_segresnet` checkpoint is not affected; checkpoints are covered by the verification run's preservation check. | Rebuilt automatically by the trainer, and only when brain-tumour training runs again: CPU preprocessing of 484 cases (the original build time was not recorded separately). No rebuild is scheduled. |
| `.cache/ocr-candidates`: EasyOCR and Paddle candidate environments and weights, 1.86 GiB | The comparison's results document (`docs/validation/protocols/evidence/ocr-candidate-v1-results-2026-11-20.md`) and the scripts remain. The backend's OCR uses RapidOCR models in `.venv`. | About 1.9 GB of re-download, and only if the candidate comparison is rerun |
| 33 test-scratch folders in `%TEMP%` | No registered model, evidence package or dataset referenced them. The e2e suite's DICOM inputs come from the 36-slice control series in `.cache/e2e-controls/cq500-head-ct-series` (still present) and from fixtures generated per run. The stored upload copies in the scratch could not be matched byte-for-byte to those inputs, and the owner was told so before approving. | None needed: each test run creates new scratch |

## Approval event log (append-only)

**Sources:**
- Approvals are the owner's chat answers.
- Manifests and execution logs are in `%USERPROFILE%\MedTwin_Disk_Audit_20261122\` (`approval-*.json`, `cleanup-logs\`, `move-logs\`).
- Byte counts are logical file bytes taken from the logs. Volume free-space changes are reported separately, under Result.

| Event | Time (UTC) | Source | Exact scope | Executed | Log, manifest SHA-256 prefix | Result |
|---|---|---|---|---|---|---|
| AE-01 | ~09:41 | Owner chat: "Safe cleanup = all four groups" | 8 pytest sessions; 29 scratch folders; Trivy, Go, uv and npm caches; `D:\project\.cache\docker-scout-aborted` | Yes, see EX-01 | `approval-green-2026-11-22.json` (`d2d346f0f0b7`) | |
| AE-02 | ~09:41 | Owner chat: D: actions, all three **and** "None" selected | Brain-tumour cache, OCR cache, archive move | **No**: treated as ambiguous and asked again | | |
| AE-03 | ~09:46 | Owner chat: "D: actions = All three"; "Test scratch = Delete them", after disclosure of the DICOM, database and checkpoint contents | Brain-tumour cache; OCR cache; archive move to `C:\MedTwin_Archives_moved`; the 33 scratch folders | Yes, see EX-02 to EX-04 | `approval-2-2026-11-22.json` (`aec79d22ae2c`) | |
| AE-04 | ~10:05 | Owner pasted an external reviewer's text: approve the move, Scout, conditional pytest, and caches after verification; **keep** the brain-tumour cache, OCR cache and medical scratch | | Arrived after EX-02 | | Recorded as **AUTHORIZATION_DEVIATION_REPORTED**: the deletions followed AE-03 and diverge from AE-04. No further deletion without exact-path approval. |
| AE-05 | 2026-11-22 (V4 directive) | Owner pasted the V4 directive | Only finish the archive move, npm cache and `pytest-132` | `pytest-132` yes (EX-05, EX-06); move already finished; npm still deferred | | |

| Execution | Time (UTC) | Log | Outcome counts | Logical bytes removed |
|---|---|---|---|---|
| EX-01 | 09:43:24 | `cleanup-execute-20261122T094324Z.json` | 9 deleted, 1 deferred (`pytest-132`), 31 refused by guards | 4,926,438,950 |
| EX-02 | 09:49:38 | `cleanup-execute-20261122T094938Z.json` | 18 deleted, 14 partial (MAX_PATH fault) | 14,849,419,189 |
| EX-03 | 09:53:15 | `cleanup-execute-20261122T095315Z.json` | 14 deleted (completing EX-02's partials) | 32,053,906 |
| EX-04 | 09:55–10:02:35 | `move-logs\verified-move-execute-*.json` | MOVED: 283/283 copies SHA-256 verified before the source was removed; independent re-hash 0 mismatches; manifest `d47cc2b0532e` | 0 removed; 23.93 GB moved from D: to C: |
| EX-05 | 10:16:34 | `cleanup-execute-20261122T101634Z.json` | npm cache deferred (recently written); `pytest-132` partial (read-only Git objects) | 584,389,036 |
| EX-06 | 10:17:41 | `cleanup-execute-20261122T101741Z.json` | `pytest-132` remainder deleted | 6,833 |

**Preservation, observed at 10:36 UTC after all of the above:**
- database integrity `ok`, 835 rows;
- 217 uploads;
- 37/37 registered checkpoints match the registry by SHA-256.

A fresh content-level baseline, with per-upload hashes and row fingerprints, is `artifacts/ops-staging/preservation-baseline-20261122T103649Z.json`, SHA-256 prefix `b4e151b5c80381ad`. It is not committed: it is local evidence.

## Docker data disk: assessment only, no action

`docker system df` on 22 November:

| Type | Total | Active | Size | Reclaimable |
|---|---|---|---|---|
| Images | 8 | 7 | 7.67 GB | 0.25 GB |
| Containers | 13 | 7 | 4.2 MB | |
| Volumes | 7 | 4 | 1.63 GB | 0.15 GB |
| Build cache | | | 0 | |

About 9.3 GB is live data inside a 56.6 GB virtual disk, so compaction would return roughly 44–46 GB to C:.

Do not compact without separate owner approval. Prerequisites:
- no verification run, training job or test database depends on Docker at the time;
- the two named volumes in use (`medtwin-completion-20261113_medtwin_data` and the test database's volume) have a backup;
- an administrator prompt runs the steps in `docs/directives/MEDTWIN_MASTER_2026-11-19.md` lines 113–125.

## Result

| Drive | Free before | Free after | Change |
|---|---|---|---|
| C: | 41.44 GB | 29.77 GB | −11.7 GB: received the 22.3 GB of moved archives, offset by 10.6 GB of deletions |
| D: | 7.39 GB | **40.79 GB** | +33.4 GB |

## Owner-only options not taken

These need administrator rights, a system setting or a product decision. Claude Code did not do them.

| Option | Likely gain | Why it is the owner's |
|---|---|---|
| Compact Docker's data disk: steps in `docs/directives/MEDTWIN_MASTER_2026-11-19.md` lines 113–125 | up to about 49 GB on C: | Administrator diskpart. It stops Docker, including the PostgreSQL test database and the dev stack, so run it outside a verification run. |
| Windows Disk Cleanup, including Windows Update cleanup | varies | Administrator; the owner manages Windows Update |
| Turn hibernation off (`powercfg /h off`) | 9.4 GB on C: | A system setting; also disables fast startup |
| Remove Chrome's on-device AI model in Chrome's settings | 4 GB on C: | Chrome re-downloads it unless the feature is turned off |
| Uninstall unused apps (games, an editor last used 23 Oct) | 3–6 GB on C: | The owner's software |
| Unknown WSL distribution disk | 7.8 GB on C: | Contents unknown; never deleted blindly |
| Archive versus extracted copies of the same datasets on C: and D: (for example the MSD Liver tar on C: and its extraction on D:, and LIDC on both) | tens of GB | Data decision. Registries and manifests reference specific copies; hashes and references must be checked first. |
| `pagefile.sys` | shrinks by itself | System-managed. It grows under commit pressure and normally shrinks after a restart. No setting change is proposed. |
