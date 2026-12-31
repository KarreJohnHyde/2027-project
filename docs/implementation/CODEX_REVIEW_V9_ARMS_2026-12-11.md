# Codex review of the V9 training arms · 11 December 2026

**Reviewer:** Codex, read-only (`codex exec -s read-only`), independent of the author. **Range:** `05d3476ea7^..1c4fa169a1` on `feature/medtwin-2-integration` (13 commits, 10 December). **Verdict:** changes requested, no P0. Codex opened no dataset, checkpoint or private path and made no edits; its stated limits are below.

## Findings and resolution

| # | Severity | Finding | Resolution |
| --- | --- | --- | --- |
| 1 | P1 | `--sealed-test` in `ml_training/volumetric.py` still validated test-split payloads and read test CT headers, while the result said `SEALED_NOT_OPENED`. | Fixed in `3d0af4ebbe`: a sealed run validates and reads train and validation only, and binds its protocol before any payload is read. A regression test deletes every test file and the sealed run still completes. No queued run uses this trainer. |
| 2 | P1 | Approval and development-only checks applied only when a protocol argument was given, so a V9 arm could train without `RUNS_APPROVED`. | Fixed in `3d0af4ebbe` (both 3D trainers) and `523ec911da` (detectors): SegResNetDS, focal Tversky, region loss, modality dropout, RetinaNet and non-default anchors refuse to train on real data without an approved protocol, and a protocol requires development-only or sealed-test mode. The synthetic test fixture stays exempt. |
| 3 | P2 | Protocol binding checks the manifest, candidate and approval, but not the launch settings (spacing, loss, model identity) written in the receipt. | **Open.** Each launcher is reviewed against its receipt before queueing, and every run records its full configuration. When a result is recorded, the run's recorded configuration is compared with the receipt and any difference is written into `development_results`. Binding structured settings in code needs a schema change across all V9 protocols; it is listed as follow-up work. |
| 4 | P2 | RetinaNet's two sigmoid outputs could return label 0, and `detect.predict` dropped labels, so a label-0 box would have scored as a stenosis. | Fixed in `3d0af4ebbe` before the RetinaNet run started: only label-1 boxes count. Faster R-CNN never returns label 0, so its results, including the recorded ARCADE small-anchor result, are unaffected. |
| 5 | P2 | Focal Tversky with gamma 0.75 has an infinite derivative when the Tversky index reaches exactly 1. | Fixed in `3d0af4ebbe`: the term is floored at 1e-6, and a test checks finite gradients at a perfect prediction. |
| 6 | P2 | The ISLES record claimed validation lesion-wise detection, but the trainer computed it only on the test path. | Fixed in `3d0af4ebbe`: with `--lesion-detection`, each validated epoch records lesion sensitivity, component precision and F1. Selection still uses Dice. The ISLES record now says when reporting began. |
| — | P3 | `OWNER_DECISIONS_2026-12-09.md` still describes the ARCADE split discrepancy as blocking, though the owner later approved the corrected split. | Left as written: it is the dated owner record. The protocol's approval section carries the later decision. |

Receipts of every run that had not started were refreshed in `67ac0e0b85` (RetinaNet pins `523ec911da`; hippocampus, ISLES, ACDC and glioma pin `3d0af4ebbe`). The fetal planes run already in progress uses `classification_development.py`, which none of these changes touch.

## Tests

On the fixed code: 53 detector tests, 57 multichannel and volumetric tests (arms, profile, resume faults and reproducibility, inference, surface metrics), 124 across all volumetric and detector test files, and the 16 V9 ledger tests all pass. CPU only, while the GPU queue ran.

## Not verified by the review

Codex did not check private manifests, actual split separation, checkpoint contents, reported performance, launchers, GPU scheduling, resource headroom or consumed budget, and it ran no test suite (its Python lacked PyTorch). Finding 5 is static reasoning; the floor was verified by the new test.
