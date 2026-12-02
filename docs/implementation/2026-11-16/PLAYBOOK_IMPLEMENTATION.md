# Engineering master playbook implementation ? 16 November 2026

The owner's implementation request authorizes this local code follow-up. It extends the existing MedTwin implementation; historical expansion reports remain unchanged. The complete research/clinical program is not asserted as finished.

## Delivered changes

- **MT-030:** The existing archive importer rejects normalized path collisions, file/directory conflicts, reserved marker names and linked destinations. Existing imports and duplicate candidates are compared against archive file SHA-256 bytes. Audit-only/failed archives cannot falsely prove that duplicate content is present. Unique staging preserves interrupted work and existing imports.
- **MT-140/150/160:** Strict chronological persistence/linear baseline evaluation now works through the authenticated evaluation API, existing persistence/access policy, typed frontend, Validation Center, saved-run reopening/download and offline CLI. It preserves source hashes and excludes missing outcomes, incompatible units, censored values, poor quality, insufficient history and temporal/patient leakage. Scores are equal-patient MAE/RMSE on observed later measurements. Patient-cluster bootstrap requires at least 20 patients. The supplied fixture and CLI execution are synthetic; live forecasting stays disabled.
- **MT-170:** All 23 work orders have source/API/test/gate mappings. A recorder binds actual pytest/Playwright executions to source and artifact hashes. The verifier recomputes individual JUnit outcomes and rejects stale source, failed/skipped tests, missing evidence, altered hashes, nonzero exits and unresolved test identifiers. Catalogue checks also cover PowerShell sources. This is inspectable local evidence, not independent attestation.
- **MT-190:** The existing disposable load harness has bounded parameters, preserves previous measurements, records all 5xx/transport errors, and returns failure for missing instrumentation, failed logins or pool/server errors. Expected refusal statuses remain explicit.
- Existing CT training, native meshes, paired evaluation, annotation snapshots, rights and release controls remain available. CI includes the new backend/script/browser tests. No new dependency was added.

## Executed verification

Final source-bound runs: **179 backend/script tests and 13 browser tests passed**, zero failures/errors/skips. Frontend typecheck/lint/build, tree privacy scan and `git diff --check` passed. Backend checks include real synthetic encrypted database/upload recovery, auth/demo isolation, native geometry, CT preparation, signals, source-linked measurements, rights, paired inference, worker recovery and release refusal.

The new temporal upload computes its fictional known series, downloads JSON, then survives page reload and reopening from saved runs. An initial browser test failed because its new reload selector used a button role for the existing radio control; that failure and trace remain retained. The corrected run passes without weaker assertions.

The bounded encrypted synthetic load profile completed **152 requests**, four successful login probes, zero HTTP 5xx/transport failures, zero pool timeouts and peak three checked-out connections. Status counts include expected 400/403/404/422 refusals. The profile lasted eight seconds with four workers and zero CPU burners. It does not demonstrate production capacity or before/after improvement.

The offline temporal CLI completed three synthetic observed-outcome comparisons, created no checkpoint and enabled no live forecast. Its fixture scores are software arithmetic controls, not patient performance.

Full current snapshot and artifact hashes, exact record paths, retained prior runs, hardware and preservation checks are in `PLAYBOOK_EXECUTION.json`. The source snapshot is `1c55c52cd7b9936c1704c541c3930540f0817f43cc9f06dce383d2ec989f7b76`.

## Current work-order gates

The completion verifier returns **exit 2** deliberately: 22 selected software acceptance paths have local evidence, while the read-only census order is not represented as an executable feature test. Every source reference resolves. All 23 orders retain independent-review/external requirements. No entire scientific milestone is marked complete.

| Work order | Acceptance path | Software evidence | Remaining external gates |
| --- | --- | --- | --- |
| MT-000 | Source census and evidence matrix | IMPLEMENTED_UNVERIFIED | INDEPENDENT_REVIEW_NOT_RUN, CURRENT_HOSTED_AND_PRIVATE_RESOURCE_CENSUS_NOT_VERIFIED |
| MT-005 | Account and evidence preservation | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN |
| MT-010 | GLB reliability | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, HOSTED_CI_ON_SANITIZED_SOURCE_SHA_NOT_VERIFIED |
| MT-020 | Rights-aware execution | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, OWNED_CODE_LICENCE_UNDECIDED, RESOURCE_RIGHTS_REVIEW_REQUIRED |
| MT-030 | Safe acquisition and archive inventory | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, REAL_DATA_INVENTORY_AND_ACQUISITION_NOT_VERIFIED |
| MT-040 | Reversible preprocessing | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, MODALITY_SPECIFIC_REAL_DATA_VALIDATION_REQUIRED |
| MT-050 | Versioned data and split contracts | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN |
| MT-060 | Scoped CT segmentation baseline | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, REAL_CT_DATA_RIGHTS_AND_GROUPING_NOT_VERIFIED, REAL_HELD_OUT_TRAINING_NOT_RUN, HOSTED_CI_NOT_VERIFIED |
| MT-070 | Anatomy curation and export | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, ANATOMY_RIGHTS_AND_BLENDER_VISUAL_REVIEW_REQUIRED |
| MT-075 | Source-aligned imaging viewer | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN |
| MT-080 | Native image-derived mesh | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, INDEPENDENT_GEOMETRY_AND_REAL_SEGMENTATION_VALIDATION_REQUIRED |
| MT-090 | Task-specific imaging routing | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, REAL_TASK_SPECIFIC_HELD_OUT_EVIDENCE_REQUIRED |
| MT-100 | Clinical documents and measurements | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, INDEPENDENT_REAL_DOCUMENT_VALIDATION_REQUIRED |
| MT-110 | Digital signal pathways | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, SUBJECT_INDEPENDENT_EXTERNAL_SIGNAL_VALIDATION_REQUIRED |
| MT-120 | Paired multimodal evidence | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, GENUINELY_PAIRED_HELD_OUT_COHORT_REQUIRED |
| MT-130 | Same-case longitudinal comparisons | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN |
| MT-140 | Chronological baseline evaluation | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, REAL_CHRONOLOGICAL_OUTCOMES_AND_MODEL_VALIDATION_REQUIRED |
| MT-150 | Durable API and worker contracts | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN |
| MT-160 | Connected UI and failure states | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, FULL_ACCESSIBILITY_AND_ALL_PAGE_ACCEPTANCE_NOT_VERIFIED |
| MT-170 | Evidence-backed QA | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN |
| MT-180 | Research release controls | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, SANITIZED_HISTORY_PRIVACY_REVIEW_REQUIRED, RIGHTS_AND_HOSTED_CI_NOT_VERIFIED, RELEASE_NOT_AUTHORIZED |
| MT-190 | Resource and concurrency controls | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, REPRESENTATIVE_BEFORE_AFTER_LOAD_PROFILE_NOT_VERIFIED |
| MT-200 | Research deployment and recovery | LOCALLY_VERIFIED | INDEPENDENT_REVIEW_NOT_RUN, OFF_HOST_RECOVERY_AND_DEPLOYMENT_TARGET_NOT_VERIFIED, DEPLOYMENT_NOT_AUTHORIZED |

## Preservation and release boundaries

All 18 protected pre-existing edit hashes still match the prior expansion record. Model/task/release/anatomy registries are unchanged against HEAD; new schema/fixture files are additive. Tests and the load harness use disposable state. No persistent user database, original upload, checkpoint or historical evidence was replaced. No real medical archive was inspected/extracted, no real dataset was acquired, and no real-data model training, clinical activation, commit, push or deployment occurred.

The latest hosted CI observation was freshly read through the GitHub connector: main remains `388cdedde33b24da01e9b2a2285a4023b8e69ebe`, and [CI run 43723468411](https://github.com/KarreJohnHyde/2027-project/actions/runs/43723468411) remains failed. Local work is on the existing dirty feature checkout and has not been published. Known local-history privacy restrictions remain active.

Qualified ownership/licensing decisions, exact authorized data and patient mappings, real held-out scientific experiments, comprehensive anatomy/accessibility review, independent Claude review, successful hosted CI on a sanitized tested SHA, approved off-host recovery and deployment remain unresolved. They cannot be supplied by code or a synthetic result. Use [the implementation contracts and reproduction commands](../playbook/README.md) and the existing release runbook for bounded follow-up.
