# MedTwin workspace cleanup audit (11 December 2026)

Dry run only: nothing has been deleted or moved. Plan: `MEDTWIN_CLEANUP_PLAN.json` (exact paths and sizes).

- Regenerable or duplicate items proposed for deletion: **3.14 GB**, pending the owner's exact-path approval, because they contain protected file types (GLB copies, SQLite caches) that the deletion tool will not remove without it.
- Items needing an owner decision (unregistered, restricted or possibly duplicate datasets): **198.0 GB**.
- Kept: publication snapshots, portable PostgreSQL, release evidence, integration and Codex worktrees.

| ID | Path | GB | Disposition | Proposed action |
|---|---|---:|---|---|
| CL-001 | `D:\project\dist` | 1.15 | DUPLICATE_VERIFIED_REGENERABLE | DELETE_AFTER_OWNER_EXACT_PATH_APPROVAL |
| CL-002 | `D:\project\.cache\build-prod` | 1.15 | DUPLICATE_VERIFIED_REGENERABLE | DELETE_AFTER_OWNER_EXACT_PATH_APPROVAL |
| CL-003 | `D:\project\.cache\verify\mypy-cache-training-stubs` | 0.17 | SAFE_REGENERABLE_JUNK | DELETE_AFTER_OWNER_EXACT_PATH_APPROVAL |
| CL-004 | `D:\project\.cache\verify\mypy-cache-training-nostubs` | 0.17 | SAFE_REGENERABLE_JUNK | DELETE_AFTER_OWNER_EXACT_PATH_APPROVAL |
| CL-005 | `D:\project\.cache\verify\mypy-cache-backend-stubs` | 0.15 | SAFE_REGENERABLE_JUNK | DELETE_AFTER_OWNER_EXACT_PATH_APPROVAL |
| CL-006 | `D:\project\.cache\verify\mypy-cache-backend-nostubs` | 0.15 | SAFE_REGENERABLE_JUNK | DELETE_AFTER_OWNER_EXACT_PATH_APPROVAL |
| CL-007 | `D:\project\.cache\verify\mypy2` | 0.12 | SAFE_REGENERABLE_JUNK | DELETE_AFTER_OWNER_EXACT_PATH_APPROVAL |
| CL-008 | `D:\project\.cache\verify\mypy` | 0.05 | SAFE_REGENERABLE_JUNK | DELETE_AFTER_OWNER_EXACT_PATH_APPROVAL |
| CL-009 | `D:\project\.cache\verify\mypy-backend` | 0.03 | SAFE_REGENERABLE_JUNK | DELETE_AFTER_OWNER_EXACT_PATH_APPROVAL |
| CL-010 | `D:\project\.cache\verify\source-9bdd7c5` | 1.40 | KEEP_RESEARCH_EVIDENCE | NONE |
| CL-011 | `D:\project\.cache\verify\source-6724f1d` | 0.99 | KEEP_RESEARCH_EVIDENCE | NONE |
| CL-012 | `D:\project\.cache\verify\source-dd45c6c` | 0.99 | KEEP_RESEARCH_EVIDENCE | NONE |
| CL-013 | `D:\project\.cache\verify\source-c314135` | 0.99 | KEEP_RESEARCH_EVIDENCE | NONE |
| CL-014 | `D:\project\.cache\verify\source-ce41ff4` | 0.99 | KEEP_RESEARCH_EVIDENCE | NONE |
| CL-015 | `D:\project\.cache\verify\source-3e64234` | 0.98 | KEEP_RESEARCH_EVIDENCE | NONE |
| CL-016 | `D:\project\.cache\verify\source-cf91158` | 0.98 | KEEP_RESEARCH_EVIDENCE | NONE |
| CL-017 | `D:\project\.cache\portable-pg16` | 0.74 | KEEP_ACTIVE | NONE |
| CL-018 | `D:\project\.cache\publication` | 0.35 | KEEP_RESEARCH_EVIDENCE | NONE |
| CL-019 | `D:\project\.cache\completion-release` | 0.15 | KEEP_RESEARCH_EVIDENCE | NONE |
| CL-020 | `D:\project\.cache\claude-integrate-20261206` | 0.94 | KEEP_ACTIVE | NONE |
| CL-021 | `D:\project\.cache\codex-*` |  | KEEP_ACTIVE | NONE |
| CL-022 | `D:\project\RSNA_PNG` | 28.23 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-023 | `D:\project\PNG` | 31.66 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-024 | `D:\project\picai_public_images_fold0` | 5.38 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-025 | `D:\project\picai_public_images_fold1` | 5.17 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-026 | `D:\project\picai_public_images_fold2` | 5.28 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-027 | `D:\project\picai_public_images_fold3` | 5.51 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-028 | `D:\project\picai_public_images_fold4` | 5.57 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-029 | `D:\project\siim-acr-pneumothorax` | 4.89 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-030 | `D:\project\HAM10000_images_part_1` | 1.37 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-031 | `D:\project\HAM10000_images_part_2` | 1.40 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-032 | `D:\project\C-NMC_Leukemia` | 10.42 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-033 | `D:\project\MURA-v1.1` | 3.37 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-034 | `D:\project\subset0` | 11.99 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-035 | `D:\project\subset1` | 11.35 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-036 | `D:\project\subset2` | 12.98 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-037 | `D:\project\subset3` | 12.53 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-038 | `D:\project\subset4` | 12.27 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-039 | `D:\project\train-0` | 14.35 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-040 | `D:\project\bone_marrow_cell_dataset` | 6.94 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-041 | `D:\project\CORD` | 3.36 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-042 | `D:\project\COVID-19_Radiography_Dataset` | 0.81 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-043 | `D:\project\TB_Chest_Radiography_Database` | 0.69 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-044 | `D:\project\lung_colon_image_set` | 1.89 | REVIEW_REQUIRED | OWNER_DECISION |
| CL-045 | `D:\project\checkpoint0033_4scale.pth` | 0.56 | REVIEW_REQUIRED | OWNER_DECISION |

Bytes are logical sizes from a scan that skipped reparse points. Same-volume moves would free nothing.
