# Reconciliation, document-extraction evaluation, kidney replacement preparation and recovery demonstration

Date: 2026-11-17 (afternoon session). Prepared by Claude Code at the owner's request in chat. The machine receipt is [RECONCILIATION_EXECUTION.json](RECONCILIATION_EXECUTION.json).

[OWNERSHIP_AND_REVIEW.md](OWNERSHIP_AND_REVIEW.md) records an owner direction naming Codex as sole engineering lead. This session followed the owner's later chat request. Codex processes were running, but had written nothing to the tree since 04:04; all existing uncommitted work was preserved.

Nothing was committed, pushed, published or deployed. No model was trained, promoted or activated, the model registry was not modified, and no clinical validity is claimed.

**Historical** below means results recorded by earlier receipts and only re-verified here by hash and record integrity. **Newly executed** means checks run in this session, listed with their commands in section 5.

## 1. Receipts reconciled with the current code

`scripts/reconcile_receipts.py` re-hashes every artifact the 2026-11-16/17 receipts cite and checks each cited test-evidence record against the snapshot it was recorded with. It also lists the file-level drift between that snapshot and today's tree. Nothing was re-executed by this tool.

- **Code identity.** Before this session the tree hashed to source snapshot `d8efbf28…` (778 files). That is exactly the snapshot of the two latest receipts: the integration milestone, and the QA audit of the supplied files.
- **What changed since.** Every file added or changed since then belongs to this session: seven new scripts and tests, and one opt-in option in `ml_training/volumetric_multichannel.py`. The final snapshot is `3ee6a4fa…`; the machine receipt lists every file. Application code under `backend/app` and `src` was not changed.
- **Artifacts.** All 242 artifact citations in the receipts resolve to present files. Nineteen citations (14 distinct source files) have changed since the older receipts (the 2026-11-16 playbook and advanced-upgrade receipts, and the early 2026-11-17 phases receipt). Those are later edits, which their successor receipts cover.

| Evidence record (historical) | Counts | Integrity | Drift to the pre-session tree |
| --- | --- | --- | --- |
| Integration full Python, zero skips required | 1,457 passed, 0 failed, 0 skipped | intact | 6 later non-Python files, as the receipt itself states |
| Integration acceptance | 102 passed | intact | none |
| Integration full browser | 53 passed | intact | none |
| QA audit browser regression | 52 passed, **1 failed** (F02) | failure retained | none |
| QA audit CT-series recheck | 1 passed | ad-hoc record format (no full snapshot); exit 0 | hash-bound only |
| Development-phases full Python (superseded) | 1,445 passed, 6 skipped | refused for skips | superseded by the zero-skip integration run |

### Verified, failed and awaiting external input

| State | Items |
| --- | --- |
| Locally verified (software only) | Zero-skip Python suite (1,457 tests), 102-test acceptance and 53 browser tests on snapshot `d8efbf28…`; isolated container smoke; EchoNet serving reproducibility; 22 of 23 playbook work orders in their software scope; 22 checkpoint loaders |
| Failed or open | QA findings F01 (hypothetical certainty hidden in synthesis, P1), F02 (completed head-CT result intermittently not displayed, P1), F03 to F05 (P2), F06 (P3); `ct_kidney_tumour_segresnet` FAILED_DECLARED_TARGET (tumour Dice 0); EchoNet R2 −0.07 (research only); five unbound adapters (MedCAT pack, three legacy imaging placeholders, DeepSA) |
| Not executed | Four-configuration browser matrix under CPU contention for the asynchronous head-CT path (2026-11-16 P0 decision). Only normal-load runs exist, one of which failed F02. P0 stays open. |
| Awaiting external input | Independent review for all 23 work orders; independent document annotations (see section 2); rights review of the two KiTS19 entries and the other `REVIEW_REQUIRED` resources; owner code licence; Git-history PHI clean-up; hosted CI. The pull request for branch `p0-stabilization-2026-11-15` (`03a731c`) was never opened: no PR or CI run exists, and `main` is unchanged at `388cded`. A Vercel Blob token for the three-asset pilot is not configured. |

## 2. Independent document-extraction evaluation

**Evaluator audit.** See [the evaluator audit](../../clinical/annotation-packet/EVALUATOR_AUDIT.md) for all nine findings. The three that matter most:

- **A1.** The independent-report evaluator OCRs every page and runs a subset of the rules. Production reads the PDF text layer and runs the full pipeline. A real evaluation with that evaluator would therefore not measure production.
- **A2.** The `medtwin.document-fields.v1` evaluator pairs fields by occurrence key, so one missed field shifts every later one.
- **A5.** The evaluation permission gate accepts only commercial scope, which conflicts with the research profile chosen on 2026-11-14. This needs an owner decision.

**Field-level errors, measured on synthetic reports.** `scripts/document_extraction_stress.py` writes six synthetic reports three ways:

- plain text;
- born-digital PDF;
- image-only PDF, which production OCRs.

It reads each through the production entry point and compares the output with truth frozen from the generator specification before extraction (truth SHA-256 `f1ad3627…`, identical in runs 2 and 3). These are synthetic documents written to exercise known layouts, so the rates below are not accuracy estimates for real reports.

| Path | Catalogued numeric fields | Correct | Wrong attribute | Missed | Spurious | Statements correct |
| --- | --- | --- | --- | --- | --- | --- |
| Plain text | 53 | 46 | 3 | 4 | 0 | 7 / 8 |
| Born-digital PDF | 53 | 46 | 3 | 4 | 0 | 7 / 8 |
| Image-only PDF (OCR) | 53 | 43 | 3 | 7 | 0 | 5 / 8 |

| Error (all paths unless noted) | Root cause from isolated probes |
| --- | --- |
| "Glucose, Fasting" missed | Glucose accepts a qualifier only in parentheses; "Glucose Fasting" also fails. |
| "Potassium 5.6 H mmol/L" and "Glucose (Post Prandial) 142 H" missed | A flag between value and unit drops the whole field. |
| Printed flags H/L not captured (vitamin D "L") | A trailing flag after the interval is ignored in every layout tested. |
| "Total WBC Count 7,800 /cumm" missed | Thousands separators are not parsed; "7800" works. |
| Albumin and eGFR intervals missing | The interval reader looks past the end of the line. A following row that starts with a comparator value ("eGFR > 90", "CRP < 0.5") voids the interval. Albumin alone is read correctly. |
| "Possible early cholecystitis" yields no statement | Cholecystitis is not in the statement vocabulary. |
| OCR only: SpO2, RBC count, TSH, two statements missed | OCR removed spaces ("Noevidenceofpleuraleffusion", "RBCCount") and misread "SpO2" as "Sp02" and "µIU" as "μlU". |
| Not extracted, uncatalogued | Urine pH and specific gravity (coverage gap, reported separately) |

Through a deterministic adapter, the repository's v1 evaluator scored the same predictions as follows:

- **Joint recall:** 0.868 (text), 0.887 (born-digital) and 0.830 (OCR).
- **Unit errors:** it counted 2 of 49 paired fields as unit errors for the unitless placeholder `{ratio}`.
- **Pairing:** on the text path it mis-paired the two glucose rows.
- **Blind spots:** it does not see interval or flag errors.

These are concrete instances of audit findings A2 to A4.

**Annotation and adjudication packet.** [docs/clinical/annotation-packet](../../clinical/annotation-packet/README.md) contains:

- the roles (two blinded annotators, an adjudicator, a distinct final reviewer);
- the annotation guide, adjudication protocol with agreement thresholds, and sampling plan (about 35 documents for ±5 points, about 100 for ±3 points, strata and site hold-out);
- templates for inventories, permission records, decisions, role attestations and the exposure log.

`scripts/adjudicate_document_annotations.py` adds double-annotation comparison, Cohen's kappa, a private worksheet and decision merging; 4 new tests pass with the 25 existing annotation tests. The owner-supplied reports stay development inputs and are listed as ineligible for any test split. **Missing:** permitted source documents and four named people.

## 3. Kidney-tumour replacement experiment: prepared and verified, not trained

`scripts/kits_replacement_preflight.py` checks the experiment before any training. 15 of 16 checks pass:

| Check | Evidence |
| --- | --- |
| Permissions | Manifest licence gate CC BY-NC-SA 4.0. The licence evidence file is unchanged (`88548ff9…`), and the publisher's licence file was re-read live today. **Blocking:** the rights registry still lists both KiTS19 resources as `REVIEW_REQUIRED`. Whether trained weights count as share-alike adapted material belongs in that review. |
| Activation block | Registry entry still FAILED / FAILED_DECLARED_TARGET, `validated: false`; registry file hash unchanged by the run |
| Patient splits | 210 patients, one split each; split recomputed from `sha256(20261109:patient)` with 0 mismatches; no duplicate image or mask bytes; tumour present in all 146 / 32 / 32 patients |
| Preprocessing | All 146 training cases cached under key `0ce196391598`. Labels are only 0/1/2. Tumour kept after 3 mm resampling in every case (retention ratio median 1.002, minimum 0.933); window saturation of tumour voxels median 0%. Tumour-centred patch probability was 0.30. |
| Class-aware metrics | Recomputed from the 32 saved held-out predictions: tumour Dice 0.000 with zero predicted tumour voxels in 32 / 32, kidney 0.8329, matching the record. A kidney-only model scores 0.4165 on the old macro rule (it was selected at 0.4124) and 0 on the new rule. |
| Protocol | [kits19-tumour-replacement-v1.json](../../validation/protocols/kits19-tumour-replacement-v1.json) frozen before training (SHA-256 `1280022d…`) |

**Root cause.** The failure is in training, not the data:

- 20 epochs × 60 iterations, about 3 minutes of GPU time;
- training loss still falling at the last epoch;
- `init_filters` 8;
- no tumour monitoring;
- a selection rule that a kidney-only model satisfies.

**Protocol.** Same data, split and preprocessing, changing only the implicated factors:

- 300 × 200 iterations;
- `init_filters` 16;
- class weights 0.5 / 1 / 3;
- the new `--selection minimum_structure` rule, added to `ml_training/volumetric_multichannel.py` (default unchanged; 2 tests);
- a stop rule at epoch 75.

**Predeclared research gate.** Test tumour Dice at least 0.50 with patient-bootstrap lower bound at least 0.40, kidney Dice at least 0.80, at most 3 of 32 tumour-positive patients with no predicted tumour, and absolute volume bias at most 50 ml. This is not a clinical threshold. The failed entry stays as it is; a passing candidate would be sealed separately and still needs review.

## 4. Worker restart, retry, persistence and backup restoration (disposable state)

`scripts/recovery_demonstration.py` builds a fresh stack in a temporary directory: SQLCipher database, encrypted uploads, generated keys and a seeded test clinician. It uploads synthetic reports only and deletes the state afterwards. All 10 checks passed in each of runs 2, 3 and 4. Run 3 ran while the full test suite loaded the CPU; run 4 used the final script, after the privacy fix in section 5. Crash to completion took 22.5 to 24.1 s. The table shows run 2.

| Check | Result |
| --- | --- |
| Worker completes queued report analyses | 2 / 2 SUCCEEDED |
| Worker process tree killed while its OCR job was RUNNING | Job stayed RUNNING. A new worker reclaimed it after the 6 s lease; SUCCEEDED on attempt 2 with exactly one analysis run (no duplicate result). Crash to completion: 23.7 s. |
| Cancelled job retried | Child SUCCEEDED; a repeated retry returned the same child; the parent stays CANCELLED |
| Source-linked export | 78 measurements, each linked to an upload whose downloaded bytes match the recorded SHA-256; 32 / 32 text quotes found verbatim in their source; 46 PDF measurements carry page coordinates |
| Full restart | Same account and an identical export hash `650c2058…` |
| Encrypted backup (writers stopped, separate backup key) | 9 files, verified, keys not included |
| Simulated loss, restore to a new directory, original mount restored | Checksums verified, database integrity ok (29 tables); export identical to before (`650c2058…`); new work completes |

**Scope.** This is a local, single-host demonstration on disposable state. It does not cover off-host recovery, Docker or PostgreSQL recovery, or production key custody. The exports are synthetic research demonstrations, not clinical evidence.

## 5. Newly executed checks, commands and hashes

| Check | Command | Result |
| --- | --- | --- |
| Receipt reconciliation | `python scripts/reconcile_receipts.py --output artifacts/reconciliation-2026-11-17/receipts.json` | 7 receipts, 242 artifacts present, record integrity as in section 1 |
| Extraction stress test | `python scripts/document_extraction_stress.py --output artifacts/document-extraction-stress-2026-11-17/run-3` | Section 2; truth `f1ad3627…` |
| Root-cause probes | Isolated-line rule probes and OCR text inspection (synthetic lines) | Section 2 table |
| Adjudication and annotation tests | `python -m pytest scripts/tests/test_adjudicate_document_annotations.py scripts/tests/test_review_document_annotations.py` | 29 passed |
| Kidney preflight | `python scripts/kits_replacement_preflight.py --output artifacts/kits-replacement-preflight-2026-11-17/preflight.json` | 15 / 16 passed; rights review blocking |
| Trainer tests and smoke | `python -m pytest scripts/tests/test_volumetric_selection.py backend/tests/test_training_volumetric.py backend/tests/test_volumetric_quality_publish.py backend/tests/test_volumetric_run_preservation.py`; `python -m ml_training.volumetric_multichannel smoke --work-dir TEMP` | 10 passed; smoke COMPLETE |
| KiTS19 licence | Live read of the publisher's `data/LICENSE` | CC BY-NC-SA 4.0 confirmed |
| Recovery demonstration | `python scripts/recovery_demonstration.py --output artifacts/recovery-demonstration-2026-11-17/run-2` (repeated as run-3 and run-4) | 10 / 10 passed in all three runs |
| Full Python suite, first run | `python -m pytest backend/tests scripts/tests --junitxml=artifacts/session-2026-11-17-verification/full-python-junit.xml` | 1,457 passed, **1 failed**, 5 skipped. The release privacy scan flagged a line in the new `scripts/recovery_demonstration.py` whose username literal followed `password =` (no secret was exposed). The line was restructured; no allowlist was changed. The scan and its test then passed (2 tests). |
| Full Python suite, final | `python -m pytest backend/tests scripts/tests --junitxml=artifacts/session-2026-11-17-verification/full-python-final-junit.xml` | **1,458 passed, 0 failed, 5 skipped.** The skips are optional real integrations not enabled in this ordinary run: WSL medSpaCy/MedCAT and scispaCy, RadGraph-XL, and two PostgreSQL tests (no disposable PostgreSQL URL). Codex's earlier required-integration run enabled them with zero skips; that is historical evidence for the pre-session code. |
| GitHub state | Read-only API queries for the branch, PRs and CI runs | No PR, no CI run; `main` unchanged |

Artifact SHA-256 values are in the machine receipt. These failed or interrupted attempts are retained, not counted:

- **Extraction stress smoke run.** Its harness scored the unitless `{ratio}` placeholder as a unit error and paired repeated analytes by order only. Both harness defects were fixed before run 2.
- **Extraction stress run 1.** Interrupted when the console pipe was closed early; no report was written.
- **Recovery run 1.** The harness had not created the state directory, so the API could not start.
- **Verification harness of 2026-11-16.** Interrupted at its first step.

## Unresolved blockers

- **Owner decisions:**
  - KiTS19 rights review, and permission to run GPU training (on hold since 2026-11-13);
  - how research-profile evaluations are permitted (A5);
  - opening the pull request;
  - a Vercel Blob token, if the asset pilot should proceed.
- **External people and data:** permitted, unexposed source documents and four distinct reviewers for the document reference.
- **Open defects:** F01 to F06; the extractor errors in section 2.
- **Not yet executed:** the four-configuration contention matrix for the asynchronous head-CT path (P0).

## Next experiment

The kidney-tumour replacement under protocol `kits19-tumour-replacement-v1`. It can start as soon as two things are true:

- the KiTS19 rights entries are reviewed;
- GPU training is cleared.

Command:

```powershell
python -m ml_training.volumetric_multichannel train --development-only --selection minimum_structure --epochs 300 --iterations-per-epoch 200 --init-filters 16 --class-weights 0.5 1 3 --foreground-probability 0.67 --validate-every 10 --seed 20261117 ...
```

The remaining arguments as in the protocol. The single test evaluation follows only after selection is final.

In parallel, independent of that decision, fix the seven extractor errors as one development change and re-run the synthetic stress test. Its results stay development evidence; only the annotated, unexposed reference can estimate real accuracy.
