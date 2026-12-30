# Owner decisions · 9 December 2026

**Recorded by:** Claude Code, from the owner's answer in the project thread at 04:59 UTC on 9 December 2026. It answers
the nine items of the 6 December [decision packet](OWNER_DECISION_PACKET_2026-12-06.md). The owner's message contained
a conditional table and a broader "approved" version; where the two differ, this record follows the more conditional
one. Standing limits that no item below lifts: no purchase or billable resource without separate financial approval,
no force push, public `main` only after every release gate passes, no sealed cohort opened, no promotion.

| Item | Decision | What it allows now | What still needs something else |
| --- | --- | --- | --- |
| A · 15 V9 protocols | Conditional approval within a 53 GPU-hour ceiling, split by workstream (below) | Registering the allocated protocols, one at a time, after the pre-run receipts | Unallocated protocols; any run above its row's ceiling; test access; promotion |
| B1 · Hosted PostgreSQL and private storage | Approved | Implementation on existing infrastructure, tested in staging | Any paid plan or billable resource (separate financial approval) |
| B2 · Guest retention | 30 days after the last meaningful guest activity (proposed default) | Implementing and testing the policy in staging | Destructive clean-up anywhere until staging verifies it; registered users are never in scope |
| B3 · Public `main` and the live site | Approved after every release gate passes | Preparing the sanitized candidate | The push itself until full regression, private acceptance, hosted CI, scans, review and storage checks pass |
| B5 · Dead `codex@openai-codex` settings entry | Leave unchanged | — | — |
| B6 · Architecture decision records | `docs/adr/` | ADRs there | — |
| B7 · TypeScript 7, `@types/node` 26, Playwright 1.65.1 | Isolated compatibility branches only | Testing on the existing `dep01/*` branches | Merging, unless a verified benefit and no regression |
| B8 · Medical-AI packages | MedMNIST: research evaluation approved. Report evaluation: high priority. BiomedBERT Phase 2, fusion, registration, forecasting: conditional | Preparation, protocol registration, baselines | Each training run needs its registered protocol, data rights and evaluation partition first |
| B9 · `starlette==1.10.0` | Approved if the version exists on PyPI and fits the lock | Install in an isolated environment, then regressions | Changing `.venv` while a regression runs on it |
| Entry-keys migration | Explicitly identified development and staging databases only | Backup, preflight, rollback and idempotency checks on a named database | Any unidentified or production database |
| Root duplicates | Archive, verify, remove | Done, see below | — |

## A. GPU budget mapped to the 15 protocols

The owner's ceilings are per workstream; a protocol counts once. Estimates are each protocol's own uninterrupted GPU
hours. Where a row's ceiling cannot hold every matching protocol, the one nearest the strict target that is ready
without extra prerequisites is allocated, and the rest stay unapproved.

| Workstream | Ceiling (h) | Allocated protocols (est. h) | Unallocated, stay unapproved |
| --- | ---: | --- | --- |
| Medical image classification | 3 | `fetal-planes-highres-v9` (3.0; gap −0.049, no calibration split needed) | `kvasir-v2-convnext-v9` (2.5, needs a named calibration split), `pad-ufes-multimodal-v9` (2.0), `cnmc-all-convnext-v9` (2.5), `gastrovision-convnext-v9` (3.0), `mura-study-convnext-v9` (6.0, above the ceiling) |
| Organ segmentation | 6 | `hc18-fetal-head-highres-v9` (2.0), `msd-hippocampus-gpu-v9` (2.5) | `acdc-cardiac-gpu-v9` (4.5, would exceed; licence terms unpublished) |
| Tumour segmentation | 8 | `msd-pancreas-cascaded-gpu-v9` (8.0) | `msd-liver-cascaded-gpu-v9` (8.0), `msd-glioma-gpu-v9` (8.0) |
| Disease and lesion detection | 6 | `isles22-stroke-gpu-v9` (5.5) | — |
| Coronary stenosis detection | 6 | `arcade-stenosis-highres-v9` (3.0) | — |
| ECG classification | 4 | none of the 15 matches | — |
| MedMNIST, BiomedBERT Phase 2, fusion, registration, forecasting | 2, 4, 4, 6, 4 | none of the 15; these rows apply to the B8 packages once their protocols are registered | — |
| Unmatched | — | — | `echonet-ood-recal-v9` (3.5, echo regression; Stanford AIMI terms) |

Allocated: 6 protocols, 24.0 of the 53 hours. Unapproved: 9 protocols.

**Superseded the same day (project chat, 06:01 UTC).** The owner raised the aggregate ceiling to **70 GPU hours**,
authorized all 15 protocols (63.5 estimated hours) and kept **6.5 hours** for justified recovery runs, optimization
and additional experiments. Redistribution inside the 70 hours needs no further approval. The per-workstream ceilings
above no longer apply; the 70-hour aggregate does. GPU work for the B8 research packages (MedMNIST, BiomedBERT Phase 2,
fusion, registration, forecasting) comes from what the protocols leave unused plus the reserve. ACDC and EchoNet proceed
only if their licence checks permit the use. Every protocol still needs its pre-run receipts before its state changes,
and consumed hours are recorded per run in the ledger.

**Before any allocated run,** and only then, its protocol file moves from `PROPOSED_AWAITING_OWNER_APPROVAL` to an
approved state with this record as its receipt. Claude Code first records the frozen training-code hash, the split
hashes, the starting checkpoint identity, a re-verified dataset manifest and a rights review for the exact use, and
confirms that the trainer implements the protocol's candidates (the HC18 protocol also asks for a small-head sampling
arm first). Runs go through `ml_training/gpu_guard.py`, detached and resumable, one at a time, never beside a heavy
test suite, on mains power with at least 6 GiB available. Selection uses the validation split only. Every historic test
set is exposed, so a development gain is not a held-out result.

### Readiness of the six allocated protocols (checked 9 December)

All six dataset manifests exist and match the SHA-256 their protocol declares. None of the six protocols' candidate
architectures is implemented in `ml_training/` yet: the trainers offer a ResNet-18 U-Net
(`pretrained_unet.py`), the existing classifiers and detectors, and MONAI networks. Before any run, each arm needs
trainer code (with tests) and, for pretrained arms, the starting weights.

| Protocol | Arms | Runnable without a new download or dependency | Needs |
| --- | --- | --- | --- |
| `arcade-stenosis-highres-v9` | Faster R-CNN v2 with small anchors; RetinaNet v2 | Arm 1: its COCO weights are already cached | Anchor configuration code; RetinaNet COCO weights for arm 2 |
| `msd-hippocampus-gpu-v9` | nnU-Net 3D full-res; UX-Net or SegResNet-DS | SegResNet-DS (MONAI, trained from scratch) | nnU-Net v2 package for arm 1 |
| `msd-pancreas-cascaded-gpu-v9` | Cascaded ROI SegResNet; nnU-Net cascade | Cascaded SegResNet (MONAI) | Cascade code; nnU-Net v2 for arm 2 |
| `isles22-stroke-gpu-v9` | SegResNet-DS DWI/ADC/FLAIR; nnU-Net; Swin UNETR | SegResNet-DS and Swin UNETR (MONAI, from scratch) | Multi-channel loader code; nnU-Net v2 for arm 2 |
| `hc18-fetal-head-highres-v9` | ResNet-34 U-Net; ConvNeXt-Tiny U-Net++ | None | ImageNet weights for ResNet-34 and ConvNeXt-Tiny; the small-head sampling arm the protocol asks for |
| `fetal-planes-highres-v9` | ConvNeXt-Tiny; EfficientNet-B2 | None | ImageNet weights for both |

The owner approved the five downloads (ResNet-34, ConvNeXt-Tiny, EfficientNet-B2 and RetinaNet COCO weights, and
nnU-Net v2 in its own environment) on 9 December. Arm 1 of `arcade-stenosis-highres-v9` is implemented in commit
`a18b3aca75` (`--anchor-profile v9-small`, `--validation-select-salt`).

**ARCADE split discrepancy (blocks the ARCADE run).** The protocol's data section describes the publisher's split
(1,000 train / 200 validation, select 110 / confirm 90 images). The detector refuses that manifest
(`CROSS_SPLIT_DETECTOR_IDENTITY:group_id`) because 9 duplicate groups cross train and validation. The 2 December
development split (`arcade-stenosis-split-rebuild-2026-12-02.json`, Option B, rebuilt manifest `782568f4…`) removes
the leakage and gives 903 train / 268 validation; with the protocol's salt the confirm half is 124 images. The protocol's
baseline checkpoint `d06224b4…` is not the 2 December run (`b48efc47…`). A prepare-only check with the rebuilt split
passed (`artifacts/development/v9-arcade-small-anchors-prepare-20261209`, status `PREPARED_NOT_TRAINED`, 0 images
opened). Running on the rebuilt split changes the protocol's data and baseline, so the run waits for the owner to
approve a revised data section; the protocol stays unapproved until then.

## Root duplicates removed

`00_MASTER_DIRECTIVE.md`, `21_CODEX_PROMPTS.md` and `22_AGENTS_ADDENDUM.md` matched their copies in
`docs/research/medical-ai-codex/` byte for byte; `install_medTwin_codex.py` matched the owner's copy in Downloads. No
tracked file or root script referred to them. They are archived in ignored
`artifacts/archive/root-duplicates-2026-12-09.zip` (SHA-256 `b8dbbf313fbf9a59…`, with a manifest of each file's
SHA-256), the archive was extracted and re-hashed, and only then were the four root files removed.
