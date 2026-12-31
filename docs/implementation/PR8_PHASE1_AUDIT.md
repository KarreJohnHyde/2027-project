# PR 8 phase 1 audit

Codex reviewed public base `6724f1d16f0d2e8c64e219efb9897ff78606198a`, snapshot `ad1ecac0d53548c28e9fe31ad9be42fa0ba28e4e` and candidate `82970cf5976d53429094706194530868deb37fbe`.
The local dataset checks used the owner's separate preparation tree. No patient identifiers or local manifests are included here.

## Gate 1 ? Inventory incomplete

The candidate has 2,225 tracked files. The task register lists 83 dataset IDs and 54 tasks. The separate dataset inventory contains 33 records with a different scope. The model register lists 47 models. Local SHA-256 checks matched all 37 declared checkpoint paths. Ten entries declare no checkpoint. The audit cannot establish lineage for unregistered weights or all manuscript claims. The V9 ledger covers 60 entries including non-model pathways. Its historical results are separate from candidate evaluation.

## Gate 2 ? Rights and integrity blocked

All 83 dataset resource records require review. The task register records 37 verified authorizations and 46 without an authorization status. These fields do not establish permission for new uses. Eighty entries have a 64-character source digest recorded. No full archive rehash was performed. Fifty entries report no patient identifiers. Review the intended use, annotations and exact dataset version before admitting each cohort.

## Gate 3 ? Source overlaps require adjudication

The read-only scan used scripts/medtwin_dataset_audit.py read_rows and grouping_summary on immediate prepared samples.csv and manifest.json files plus PTB-XL metadata. It inspected 420,551 rows across 35 inputs, capped at 200,000 rows per input. RSNA-ICH was truncated. Rows may occur in multiple manifests. The scan does not establish patient independence, preprocessing isolation or absence of near duplicates.

- ARCADE stenosis had 11 group keys across splits and syntax had 2. Both manifests contained 1,500 rows. Determine what the keys represent and check retained sample lists before attributing patient overlap.
- PTB-XL 1.0.1 had three cross-fold low-resolution signal pairs with distinct patient keys. All six raw files matched publisher hashes. Loading the 21,430 eligible records after 407 exclusions and comparing decoded arrays confirmed two train/validation pairs and one train/test pair. The source check does not establish which records a historical checkpoint consumed. No protected labels should inform curation.
- ml_training/ecg_development.py already requires a source audit and blocks crossings unless development copies are curated. Reconcile the actual exclusions and frozen cohort hashes for each model. Preserve prior scores and partitions. Keep affected results out of independent qualification until reviewed.

## Gate 4 ? Coverage incomplete

The capability table describes 263 targets from a 44-entry registry snapshot. The current validation register has 41 ready but unvalidated, four missing weights, one unsupported and one failed. It records zero clinically activatable models. Reconcile missing and stale model IDs and task-to-endpoint mappings before assigning a coverage percentage. No new evaluation, training, model promotion or clinical qualification occurred.

## CI and next action

Run 52868853442 passed frontend, PostgreSQL, browser and Docker jobs. Backend reported 3,873 passes, one failure and 744 skips. The npm lock update left dependency rights records behind. The follow-up reconciles 23 new resources as review required, preserving prior entries. Local targeted tests of anatomy and rights, the V9 ledger and dataset auditing returned 28 passes and three skips. Pillow 13.0.0 remained in the dependency audit with no listed fix. Independent review and private qualification remain outstanding.
