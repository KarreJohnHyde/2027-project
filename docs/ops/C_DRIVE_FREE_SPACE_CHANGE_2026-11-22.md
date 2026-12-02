# C: free-space change since 10:44 UTC, 22 November 2026: read-only audit

**Scope:** read-only. Nothing was deleted, moved or changed. Raw scan outputs are kept in the session scratch only.

**Question:** C: was reported at 38.9 GB free and later at 29.8 GB. Where did about 9 GB go?

## The numbers, in one unit

| Time (UTC) | Source | C: free bytes | GiB | GB (decimal) |
|---|---|---|---|---|
| 10:43:54 | Cleanup log `cleanup-execute-20261122T104354Z.json` | 38,889,123,840 | 36.22 | 38.89 |
| 17:04:01 | `Get-PSDrive C` | 32,116,658,176 | 29.91 | 32.12 |
| **Change** | | **−6,772,465,664** | **−6.31** | **−6.77** |

The "38.9" in the 10:45 UTC report was in **decimal GB**, from the cleanup log. Every later "29.8–29.9" was in **GiB**, from `Get-PSDrive`. Comparing the two overstated the drop by about 2.6 units. The real decrease is **6.31 GiB**.

The storage audit's result table (`C_D_STORAGE_AUDIT.md`, "C: free after 29.77 GB") matches the low point right after the 20.8 GiB archive copy reached C:. The cleanup logs show C: at about 36 GiB free by 10:16 UTC, so that row is not the final state. This note corrects it without editing the historical record.

## Where it went (scan of 911,188 files on C:, 117 entries unreadable without administrator rights)

| Item | Change since 10:44 UTC | Evidence |
|---|---|---|
| Docker data disk `docker_data.vhdx` | none: 56.56 GiB, as this morning | rewritten (Docker restarted after the shutdown), same size |
| `pagefile.sys` | **−0.75 GiB**: 27.2 GiB to 26.45 GiB (27,080 MiB allocated) | resized by Windows at the restart |
| `hiberfil.sys` | none: 9.36 GiB | rewritten at the 11:05 UTC shutdown |
| WSL disk `ext4.vhdx` | none: 7.75 GiB | rewritten, same size |
| **New files** | **+2.11 GiB** | see the next three rows |
| ├ `%TEMP%\medtwin-wp-v5-002b` | +1.20 GiB | pytest working folders from Claude Code's focused backend test run at 15:36–15:38 UTC (test fixtures, about 43 MiB each); no process holds it |
| ├ Claude Code update 2.1.330 | +0.38 GiB | installed 15:36 UTC |
| └ Chrome, McAfee logs, Codex cache and others | +0.5 GiB | small items |
| Existing files that grew (upper bound) | ≤ +1.35 GiB | mostly this session's Claude Code transcript (0.59 GiB), McAfee and Chrome |
| **Explained** | **about +2.0 to +2.7 GiB** | |
| **Not visible without administrator rights** | **about 3.6 to 4.3 GiB** | Most likely `System Volume Information`, where restore points and shadow copies live (`Get-ComputerRestorePoint`: access denied), or NTFS metadata. The Recycle Bin is empty. Windows Update installs today were at 08:47–09:00 UTC, before the baseline. |

## Follow-up (17:25 UTC, still read-only, no elevation)

- **A shadow copy was created during the window.**
  - Application log, VSS event 8231 at **11:00:30 UTC**: "Snapshot creation initiated", started by a scheduled task (`taskhostw.exe … -Periodic`).
  - VSS event 8224 at 11:03:32 UTC: the service went idle. The owner shutdown followed at 11:05.
- **How that fits the missing space.** A persistent snapshot keeps copy-on-write copies of every block overwritten afterwards, in `System Volume Information`, which a non-administrator scan cannot see. After the restart, the Docker and WSL disks were rewritten in place at the same file size. Writes like that grow the copy area.
- **The finding.** This is consistent with the unexplained 3.6–4.3 GiB, but not confirmed. Only `vssadmin list shadowstorage` (administrator) shows the allocation.
- **Ruled out:**
  - no volume-snapshot errors in the System log;
  - no new crash dump (`C:\Windows\Minidump`: 2 files, 0.02 GiB);
  - `MEMORY.DMP` absent or unreadable.

## Options (owner decision; nothing done)

| # | Action | Gain | Note |
|---|---|---|---|
| 1 | In an administrator prompt, run `vssadmin list shadowstorage` and `vssadmin list shadows` (read-only) | Identifies the unexplained 3.6–4.3 GiB | Only shows it; resizing shadow storage is a system setting |
| 2 | Approve deleting `%TEMP%\medtwin-wp-v5-002b` by exact path | 1.20 GiB | Claude Code's own pytest scratch; it needs exact-path approval under the storage rules |
| 3 | The earlier owner-only options in `C_D_STORAGE_AUDIT.md` | Docker compaction up to about 49 GB; hibernation 9.4 GB | Unchanged |
