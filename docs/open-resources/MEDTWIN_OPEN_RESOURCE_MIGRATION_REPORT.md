# MedTwin open-resource migration report · 11 December 2026

The [11 December continuation](MEDTWIN_FINAL_ACCEPTANCE.md) records the owner decisions, 23 publisher-verified licence records, the three matching MSD archives, the paused queue and the remaining 52 strict-open findings. The [replacement matrix](MEDTWIN_RESOURCE_REPLACEMENT_MATRIX.csv) covers all registered datasets. The original first-pass record follows for provenance.

## Historical first pass

This report covers the first pass of the owner's open-resource directive: licence classification, hash-bound publisher
evidence, model lineage and a fail-closed release check. Only small publisher metadata records were downloaded; no dataset
was downloaded, deleted, moved or retrained. It is an engineering gate, not legal advice.

## What was done

- `scripts/open_resource_audit.py` classifies recorded licence terms against the owner's policy, derives a fail-closed
  status per dataset, traces each registered model to its training dataset and starting weights, and checks the release.
  `write` regenerates the reports in this folder; `check` fails on stale reports; `validate-release` exits non-zero while
  any served model or its training data is not verified open. 49 tests in `scripts/tests/test_open_resource_audit.py`; the
  drift test runs in the existing `scripts/tests` CI job.
- `rights_registry/open_licence_evidence.json` records hash-bound publisher evidence. Snapshots in
  `rights_registry/licence_evidence/` are never overwritten. Seven come from publisher APIs (DataCite for Zenodo and
  Mendeley Data records, PhysioNet's project API, the OSF API) and four are publisher files from local archives (three MSD
  `dataset.json` files and the ISLES 2022 `dataset_description.json`).
- `rights_registry/dataset_lineage_aliases.json` links derived manifests and tabular models whose names differ from the
  dataset registry. An alias is rejected when the licence the model or protocol records differs from the registry's.

## Current state

| Measure | Count |
| --- | ---: |
| Registered datasets | 83 |
| `VERIFIED_OPEN_REUSE` (publisher evidence matches an allowed licence) | 7 |
| `VERIFY_EXISTING_LICENCE` (open or permissive terms recorded, evidence incomplete) | 19 |
| `QUARANTINE_RESTRICTED` (restrictive terms, or in use with unknown terms) | 11 |
| `BLOCKED_UNVERIFIABLE` (unknown terms, not in use) | 46 |
| Registered models with open lineage | 0 of 47 |
| Blocking findings for the strict open release | 65 |

Verified open: HC18 (CC-BY-4.0), FETAL_PLANES_DB (CC-BY-4.0), ARCADE (CC0-1.0), PAD-UFES-20 (CC-BY-4.0), PTB-XL 1.0.1
(CC-BY-4.0), GastroVision (CC-BY-4.0) and MIT-BIH (ODC-By-1.0, attribution recorded).

## Findings

1. **ISLES 2022 is not open.** Its archive's data usage policy adds to CC BY 4.0 a term against redistributing "data or
   other materials" without the ISLES'22 team's written agreement. The dataset is quarantined; the registry's "CC BY 4.0
   with the ISLES'22 data usage policy" was accurate but incomplete.
2. **Five approved V9 protocols use quarantined data:** Kvasir v2, ACDC, ISLES 2022, EchoNet-Dynamic and MURA. Their
   estimated budgets total 22 GPU hours; ISLES is running now and 16.5 hours (Kvasir 2.5, ACDC 4.5, EchoNet 3.5,
   MURA 6.0) have not started. Their models cannot enter the strict open release.
3. **Starting weights block every image model.** The V9 receipts already record torchvision ImageNet weights as
   "non-commercial research use only". No registered model records its starting weights in a form the audit can verify,
   so all 47 models fail closed. The V9 3-D trainer (`ml_training/volumetric_multichannel.py`) builds randomly initialised
   networks, so 3-D runs on verified-open data can reach open lineage once the run records its trainer commit.
4. **UCI publishes licences only on HTML pages.** The UCI API and its DataCite DOIs carry no licence field, so the eleven
   UCI datasets (and the eleven tabular and survival models trained on them) stay at `VERIFY_EXISTING_LICENCE`.
5. **The MSD archives need an authenticity check.** The three MSD tasks state CC-BY-SA 4.0 in the publisher's
   `dataset.json`; attribution and share-alike obligations are recorded. They stay unverified until each archive is
   compared with a publisher checksum.
6. **Registry gaps.** The MSD pancreas data behind the pancreas cascade protocol is not registered. C-NMC 2019 and
   LIDC-IDRI are CC BY 3.0, which is permissive but not on the policy's list. The rights registry's 47 weight records
   carry no licence at all.

## Owner decisions

- **D1.** Keep the four unstarted quarantined V9 runs as research-only training, whose models the open release will
  exclude, or remove them from the GPU queue and keep their 16.5 estimated GPU hours for open-lineage work. Until you
  decide, the queue keeps its approved order; Kvasir starts after ISLES finishes.
- **D2.** Whether ImageNet, COCO or Kinetics pretrained weights may seed models in the open release. Without an
  exception, open image models must be trained from scratch or from weights with recorded open terms.
- **D3.** Whether CC BY 3.0 may join the allowed licences (C-NMC 2019, LIDC-IDRI).

## Not done in this pass

Kaggle and GitHub searches, acquisitions, the replacement matrix, the open images, anatomy and weights inventories,
`THIRD_PARTY_NOTICES.md`, the dataset integrity report, the all-organ coverage matrix and the forecasting deliverables.
Disk D: had 6.4 GB free, so no dataset acquisition was attempted. Release gating uses `validate-release`; wiring it into
the private validation gate is the next engineering step.
