# Codex: independent review of P0-1 (evidence and verification), 20 November 2026

Claude Code implemented and ran P0-1. You are the independent reviewer. Claude Code's own checks are self-review and are not reported as independent verification. Your findings go in `docs/implementation/2026-11-20/CODEX_REVIEW_P0-1.md`.

Start from Claude Code's report, `docs/implementation/2026-11-20/P0-1_EXECUTION_REPORT.md`. The evidence is frozen in `artifacts/evidence/p0-1-2026-11-20/EVIDENCE_INDEX.json` (SHA-256 `9df22e3b1f97dc2bedca5c69ab2b21c3a496a38e13264c45f4d678886a9d7a39`), and its files are read-only. First recompute every hash in the index and report any mismatch. The package list taken after the run is in `supplement/` and is not in the index.

After the freeze, one documentation-only local commit was made on top of `a8d475e2ff`, with the owner's approval. It is not part of the verified source state. So `verify-current` run on today's HEAD should report only two findings:

- `SOURCE_REVISION_ADVANCED`;
- `CURRENT_SOURCE_MISMATCH`, listing exactly the tracked files that `git diff --name-only a8d475e2ff HEAD` shows.

Confirm that, and confirm the diff touches documentation only.

## Rules

- **Read-only** for everything under review. Write only your review file and new folders under `artifacts/review-codex-2026-11-21/`.
- Do not push, deploy, rewrite history, change the registry or touch user data.
- **Never open `D:\MedTwin_Private`.** It holds the owner's patient documents, and no patient material may reach you or any external service. Review the counts-only records instead.
- Training runs in the background (CPU queue: pancreas, then kidney; GPU: malaria, then polyp v2). Do not stop, restart or duplicate them. Keep your test runs off the GPU (`CUDA_VISIBLE_DEVICES=-1`).

## What to review

1. **The runner:** `artifacts/evidence/p0-1-2026-11-20/run/p0_1_run.py`. Check:
   - that it really tested commit `a8d475e2ff8cbb74a756e64c4d5323c7c426d9e9` with a clean tree;
   - that its database, upload and checkpoint comparison is sound;
   - that the step records match the logs (`SHA256SUMS` in the same folder).
2. **The package:** `artifacts/evidence/p0-1-2026-11-20/package`. Run `python scripts/evidence_packages.py verify-current --package <it>` yourself and compare with `run/verify-current.json`. Confirm that the 13 November historical packages still give their earlier verdicts (`verify-historical`). Known defect to confirm or reject: `build_current` labels copied evidence `NEW_EXECUTION_2026_11_15` whatever the date.
3. **Test results:** `run/core-python-junit.xml` and `run/test-record.json`. Rerun a sample of at least 50 test ids of your own choosing, plus every failure, and report agreement. Compare the passing set with the 20 November full suite (`artifacts/implementation-2026-11-20/full-suite-final/junit.xml`).
4. **The reconciliation:** `artifacts/evidence/p0-1-2026-11-20/reconciliation/reconcile.py` and `reconciliation.json`. Are the checks complete? Are the two findings (RSNA ICH and MIT-BIH tasks absent from `dataset_registry/tasks.json`) correct?
5. **The polyp comparison:** `artifacts/implementation-2026-11-20/polyp-adoption/same_protocol_comparison.py` and its JSON. Are the old (0.768) and new (0.849) Dice computed on the same images by the same scorer? Is the paired image bootstrap appropriate, given there are no patient IDs?
6. **Commit `a8d475e2ff`.** Review the riskiest changes:
   - `backend/app/routers/files.py` and `services/file_storage.py`: photo-as-report intake and idempotency;
   - `services/nlp_processor.py` `ocr_context_review`: it may change certainty only, never polarity;
   - `services/model_inference.py`: test-time augmentation and the ResNet U-Net branch;
   - `services/upload_store.py`: managed reads;
   - `ml_training/gpu_guard.py`: pause and stop logic.
7. **The P0-2 proposal:** `docs/implementation/2026-11-20/P0-2_MODALITY_GATE_PROPOSAL.md`. Look at independence of the test sets, threshold selection, the union-bound evaluation shortcut, and the refusal semantics.

## Report format

For each item: verdict (`AGREES`, `DISAGREES` or `NOT_CHECKED`), the commands you ran and their exit codes, and any defect with file and line. Mark anything you could not reproduce.

End with one overall verdict, as the owner requires: **APPROVED**, **APPROVED_WITH_CONDITIONS** (list the conditions) or **CHANGES_REQUIRED** (list the changes). Give a separate verdict on whether the P0-2 proposal may proceed to implementation. The gate itself is not promoted on the basis of this review.
