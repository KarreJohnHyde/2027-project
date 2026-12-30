# Workspace cleanup results · 11 December 2026

**Authority.** The owner accepted, on 11 December, the deletion of "demonstrably regenerable build outputs and mypy
caches", subject to exact-path validation. Only the nine paths below were deleted, all through
`scripts/ops/Invoke-MedTwinSafeCleanup.ps1` with an exact-path approval manifest. Nothing else in the
[cleanup plan](MEDTWIN_CLEANUP_PLAN.json) was touched; its owner-decision items (about 198 GB of datasets) remain
open.

## Checks before deletion

- **Dry run:** every path `WOULD_DELETE`, sizes equal to the plan. No reparse points, no Git-tracked files and no
  writes in the previous 60 minutes.
- **No user:** no running process served or read `dist` or `.cache/build-prod`. Repository references to `dist` are
  exclusion lists or the portable PostgreSQL package's own `dist\pgsql`. The only mention of `.cache/build-prod` is
  the 27 November acceptance note recording that the build passed.
- **Duplicates re-verified at deletion time:** all 182 GLB files in each build folder were byte-identical (SHA-256)
  to `public/`. 178 of the canonical models live in `public/anatomy/derived/`, which Git ignores; after deletion,
  full copies remain in `public/` and in three other places: the publication snapshots
  `.cache/verify/source-6724f1d` and `source-3e64234` (178 each), and
  `C:\MedTwin_Archives_moved\medtwin-storage-recovery-20261027\dist` (182).
- **mypy folders:** each held only `cache.N.db`, `CACHEDIR.TAG`, `.gitignore` and `missing_stubs`. The mypy result
  baselines (`.cache/verify/mypy-*.txt`) and `mypy-backend-run.ini` were kept.

## Deleted

| Plan ID | Path | Bytes | Rebuild |
| --- | --- | ---: | --- |
| CL-001 | `D:\project\dist` | 1,148,188,672 | `npm run build` |
| CL-002 | `D:\project\.cache\build-prod` | 1,148,226,281 | `npx vite build --outDir .cache/build-prod` |
| CL-003 | `D:\project\.cache\verify\mypy-cache-training-stubs` | 170,975,521 | `artifacts/acceptance-2026-11-27/mypy_repo.ps1 -Mode stubs` |
| CL-004 | `D:\project\.cache\verify\mypy-cache-training-nostubs` | 169,116,235 | same script, `-Mode nostubs` |
| CL-005 | `D:\project\.cache\verify\mypy-cache-backend-stubs` | 147,661,075 | same script, `-Mode stubs` |
| CL-006 | `D:\project\.cache\verify\mypy-cache-backend-nostubs` | 147,128,908 | same script, `-Mode nostubs` |
| CL-007 | `D:\project\.cache\verify\mypy2` | 124,215,539 | any mypy run with this cache directory |
| CL-008 | `D:\project\.cache\verify\mypy` | 49,082,642 | any mypy run with this cache directory |
| CL-009 | `D:\project\.cache\verify\mypy-backend` | 32,968,933 | any mypy run with this cache directory |
| | **Total** | **3,137,563,806** | |

## Measured disk space

| Drive | Free before | Free after | Change |
| --- | ---: | ---: | ---: |
| D: | 5,963,874,304 B | 9,102,770,176 B | +3,138,895,872 B (2.92 GiB) |
| C: | 25,882,128,384 B | 25,882,112,000 B | −16,384 B (the cleanup log) |

The space came back on D: itself; nothing was moved to another drive. Logs (outside the repository):
`%USERPROFILE%\MedTwin_Disk_Audit_20261211\cleanup-dry_run-20261211T165327Z.json` and
`cleanup-execute-20261211T170348Z.json`, with the approval manifest `approval.json`.

## After

`public/` still holds 182 GLB files; a sampled derived model still matches the publication snapshot; `git status`
shows no tracked change from the cleanup.
