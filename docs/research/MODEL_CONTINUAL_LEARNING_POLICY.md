# Research-model continual-learning policy and lifecycle (22 November 2026)

**Status:** governance substrate, input-drift and shadow-comparison records are implemented, all disabled by default. No model has been proposed, trained, shadowed, monitored or promoted through them. The serving registry (`model_registry/models.json`) and the serving weights are outside their reach, and nothing in `backend/app` imports either module (this is tested).

## What is implemented

`ml_training/model_lifecycle.py`, with 19 tests in `scripts/tests/test_model_lifecycle.py`:

| Control | Behaviour |
|---|---|
| Policy | `enabled=false`, `auto_promote=false`, `research_only=true` by default. A policy asking for automatic promotion, or for anything other than research use, is a configuration error. |
| States | `REGISTERED → DATA_ELIGIBLE → BASELINED → CANDIDATE_TRAINING → CANDIDATE_VALIDATED → FROZEN_EVALUATION_PENDING → EVALUATED → SHADOW_ELIGIBLE → SHADOW_EVALUATED → AWAITING_HUMAN_APPROVAL → RESEARCH_PROMOTED → MONITORED`. Side states: `RIGHTS_BLOCKED`, `DATA_BLOCKED`, `RESOURCE_DEFERRED`, `TRAINING_FAILED`, `VALIDATION_FAILED`, `TEST_FAILED`, `SHADOW_FAILED`, `INSUFFICIENT_EVIDENCE`, `REVIEW_BLOCKED`, `ROLLED_BACK`, `RETIRED`. |
| Every transition | Allowed-edge check; compare-and-swap on the record version; an evidence gate; an idempotency key (a repeat is a no-op; a reused key with a different request is refused); one appended event in a SHA-256 hash-chained log (`verify-log` detects edits). A refused step writes nothing. |
| Data gate | Rights verified with recorded rights IDs. No PHI and no user-upload training. Train, validation and test manifest hashes are required, and the split must be patient-disjoint. |
| Training gate | Refused while the pipeline is disabled. Needs an operator approval ID and a resource admission of `ADMIT`. |
| Frozen test | Evaluated once. The `frozen_test_used` flag survives even a hand-edited state. A candidate that missed its predeclared thresholds must go to `TEST_FAILED`; it cannot reach shadow. |
| Shadow gate | Needs `shadow_status=COMPLETED` and a record that shadow outputs influenced no user. |
| Promotion | Needs an approval from a `human:` actor naming this exact candidate, model and candidate SHA-256, with the decision `APPROVE_RESEARCH_PROMOTION`. It moves a **research champion pointer** inside the store, never the serving registry, and keeps the previous champion. If the record write fails, the pointer is put back. |
| Rollback | Restores the previous research champion, or no champion. |
| Store location | Outside Git (default `artifacts/model-lifecycle/`); a store inside `model_registry/` is refused. |

**Limits stated honestly:**
- The human-approval check is procedural. An agent could write `human:` into a file, and every step is visible in the hash-chained log. It is not a cryptographic signature.
- The log detects edits made inside the file. It cannot detect the whole store being replaced.

## Input drift and shadow comparison (`ml_training/model_monitoring.py`)

Tested in `scripts/tests/test_model_monitoring.py` (67 cases). Default store: `artifacts/model-monitoring/`, outside Git.

| Control | Behaviour |
|---|---|
| Policy | `enabled=false`, `store_raw_inputs=false`, `influence_serving=false` by default. A policy asking to store raw inputs or to influence serving is a configuration error. While disabled, references and plans (metadata) can be registered; drift and shadow results are not recorded. |
| Reference distributions | Versioned per model (`references/<model>/v0001.json`, write-once, append-only versions). Each one is bound to a checkpoint SHA-256 and a source manifest hash. It is built only from the training or validation split, never the test split, with at least 200 observed values per feature. It stores decile edges (rounded to 6 significant digits), bin counts, missing counts and an optional declared input envelope. Bins with fewer than 5 members are merged, so no small cell is stored. |
| Drift method `medtwin.input-drift.psi-deciles.v1` | Per feature, three checks:<ul><li>PSI against the reference bins, with 0.5-count smoothing, the same convention as the research-lab cohort drift check;</li><li>the share of inputs outside the declared envelope;</li><li>missingness shift.</li></ul>Thresholds are fixed in the method:<ul><li>PSI ≥ 0.10 is suspected; PSI ≥ 0.25 is drift;</li><li>any input outside the envelope is suspected; more than 5 % outside is drift;</li><li>a missingness shift of ≥ 0.10 is suspected;</li><li>a window needs at least 50 rows.</li></ul>Statuses:<ul><li>`NO_DRIFT_DETECTED`, `DRIFT_SUSPECTED`, `DRIFT_DETECTED`;</li><li>`INSUFFICIENT_SAMPLES`;</li><li>`INCOMPATIBLE_REFERENCE`: a changed checkpoint, a new feature, another method version, or an unregistered or edited reference.</li></ul> |
| Refused inputs (nothing computed or written) | Identifier-like field names, such as patient, MRN, UHID, phone, e-mail, address, date, `*_id` or file names; non-numeric, boolean, NaN or infinite values; malformed rows. Image models supply per-image summaries (`image_input_summary`: geometry and intensity statistics), never pixels. |
| What records contain | Aggregates only: no rows, no per-case scores, no group keys, no hashes of inputs. The tests check that a record's size does not grow with the number of rows. |
| Candidate versus current | A comparison plan is declared first and is write-once:<ul><li>metric and direction;</li><li>margin ≥ 0;</li><li>seed;</li><li>at least 1,000 resamples;</li><li>confidence;</li><li>at least 10 groups.</li></ul>The cohort must be validation, retrospective research or silent prospective. The frozen test is refused here, because it is used once, in the lifecycle.<br>Paired per-case scores get a percentile group bootstrap. Its draws are identical to `ml_training.common.bootstrap_ci`, which a test checks. Statuses:<ul><li>`IMPROVED`: the lower bound is above the margin;</li><li>`REGRESSED`: the upper bound is below 0;</li><li>`NOT_IMPROVED`: the upper bound is at or below the margin;</li><li>`INCONCLUSIVE`;</li><li>`INSUFFICIENT_SAMPLES`.</li></ul> |
| Shadow records | Shadow records are refused unless:<ul><li>`influenced_users=false`;</li><li>`served_outputs_from="current"`;</li><li>the candidate and current checkpoints differ;</li><li>the comparison comes from the same plan.</li></ul>A shadow record is stored once per pre-registered plan. A plan changed after registration is refused, so a rerun needs a new plan.<br>`lifecycle_evidence` binds the record to one candidate: the model, the candidate SHA-256 and the base checkpoint must all match. It gives the lifecycle's `SHADOW_EVALUATED` gate its evidence and suggests a next state (`REGRESSED` → `SHADOW_FAILED`, `INSUFFICIENT_SAMPLES` → `INSUFFICIENT_EVIDENCE`). The caller, not this module, makes the transition. |
| Action | None. `review_advice` returns advice for a person, for example `HUMAN_REVIEW_CONSIDER_ROLLBACK` on drift, always with `automatic_action: NONE`.<br>A test runs this whole sequence:<ol><li>promotion through shadow;</li><li>recorded drift, after which the champion still stands;</li><li>a human rollback restores the previous champion pointer byte for byte;</li><li>a repeated rollback request is a no-op;</li><li>both hash chains verify;</li><li>the serving registry is unchanged.</li></ol> |
| Audit | Every registration and result is appended to `audit.jsonl`. It is hash-chained with the same helper as the lifecycle's `events.jsonl`. Stored records carry a `record_sha256`, and an edited record is refused when loaded (`RECORD_TAMPERED`). |

**What drift does not tell you:** input statistics are not accuracy. A stable input distribution does not show that a model is still correct, and drift does not show that it is wrong. Every drift record says `accuracy_established: false`.

## What is NOT_IMPLEMENTED (deliberately)

- A candidate **trainer** hooked to the lifecycle. Training stays with the existing trainers and protocols (`ml_training/segment.py`, `classification_development.py`, `volumetric_multichannel.py`), which already seal candidates (`ml_training/candidate_bundle.py`, `DevelopmentRun.candidate`).
- A **shadow inference runner** or a **serving-side drift collector**. Nothing runs a candidate beside the served model or collects live inputs. The records above take inputs and paired scores that a separate, approved process supplies. Without trustworthy labels, prediction distributions are not accuracy, so none is reported.
- Any **serving route switch**. Changing what the application serves stays a separate, explicit owner decision, outside this module.
- Any background daemon or scheduler.

## Policy rules (binding on any future use)

1. User uploads and clinical reports are never training data by default. Adding data needs per-archive and per-annotation rights, verified de-identification, consent for the purpose, and a curator.
2. Model predictions are never ground truth. Pseudo-labels are a separate, approved exploratory experiment and can never be test truth.
3. Test-cohort members, their near-duplicates and their augmented copies never enter training or validation. A test-exposed cohort is recorded as such.
4. A new training run needs the operator's approval of budget, data rights and checkpoint plan, plus a resource admission of `ADMIT`. Active trainers are never interrupted.
5. A candidate is compared with the champion on the same eligible cohort, with paired uncertainty. Interim validation numbers are never compared with a held-out result from another protocol.
6. Promotion is research-only and needs the owner's exact approval. Clinical or production use is out of scope.
