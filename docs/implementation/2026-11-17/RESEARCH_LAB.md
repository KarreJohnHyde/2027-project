# Research Lab implementation

This is the nine-workstream milestone. The subsequent [research operations expansion](RESEARCH_OPERATIONS.md) documents the current fifteen workstreams, document extraction repairs, complete regression results and remaining phase gates.

Date: 17 November 2026. Open **Research → Research Lab** (`/research/lab`) after selecting a case.

This milestone implements first research versions of all nine requested workstreams. It preserves existing source evidence and registries. It does not establish independent clinical validation, patient physiology, treatment effects, or permission to train a model. No existing personal database, upload store, dataset, checkpoint, or anatomical asset was used as a test target. No model was trained, promoted, published, or clinically activated during this implementation.

## Delivered workflows

| Workstream | Executable software | Remaining evidence or operational requirement |
| --- | --- | --- |
| Evidence impact | Source/correction impact previews; transitive parent-product dependencies; source fingerprints including reviews and case context; current/stale history; correction-side preview; revision checks before report JSON export and printing; JSON export registration | Invalidation is deliberately conservative at source/case-context scope. Older unregistered exports cannot be discovered or recalled. Fingerprints bind stored upload hashes, not a repeated disk-byte scan. |
| Reviewer learning | Ranked hard-case queue; source-bound label proposals; independent approval; immutable dataset versions; database-enforced case partition locks and version uniqueness | One case is one subject group. Cross-case identity, previous exposure, lawful dataset purpose and model-update approval need separate review. Datasets remain training-ineligible. |
| Lesion tracking | Kidney volume observations at distinct documented dates; same-lesion/protocol declarations; independent record review; endpoint volume differences and propagation of supplied measurement bounds; side-by-side source previews | Identity, acquisition compatibility and measurement bounds require source review. Previews use independent source planes, without inter-exam spatial alignment or lesion localization. No progression claim. |
| Shadow evaluation | Frozen studies; opt-in durable GPU jobs for eligible registered 2-D binary classifiers; source-byte and existing input/content/applicability gates; prediction outputs isolated from Findings; imported batches; append-only outcomes from another verified reviewer; cumulative counts, refusals, pending outcomes and subgroup suppression | A real prospective cohort and independently adjudicated outcomes have not been collected. Imported receipts do not prove execution. Actual queued runs bind the checkpoint but still require validation of their scientific use. |
| Disagreement investigation | Select active evidence; compare examination/date/assertion/certainty/unit context; retain existing conflicts; append an assessment and rationale for review | Differences are not automatically errors or contradictory diagnoses. No overwrite, automatic reconciliation or assumed statistical independence. |
| Experiment factory | Immutable input/recipe/code/split protocols; resource budgets; independent protocol/candidate review; failed/cancelled/completed run receipts; sealed test-use reservation; local allowlisted development trainer with process-tree memory/time supervision; eight-role candidate sealing | Local training requires separately reviewed rights and explicit authorization. The existing kidney training hold and failed-target block remain. Imported metrics are declarations until verified. The code hash binds the trainer entrypoint, not its complete dependency closure. |
| Multi-site validation | Independently reviewed pinned Ed25519 site keys; coordinator-signed evaluation packages; local signature-verifying aggregate runner; signed count imports; small-cell refusal; replay prevention; per-site history and pooled counts | Approved existing coordinator/site keys, participating institutions, their local evaluation and scientific review are external inputs. Signing proves key possession, not correct data or execution. No live network, federation or patient-row exchange is enabled. |
| Dynamic twin candidate | Fits a nonnegative first-order kidney-volume relaxation model using calibration observations only; reserves at least two chronological observations; evaluates against persistence; inspectable parameters, errors and plot | This is an empirical series model, not a validated physiological twin. Holdout observations share a patient with calibration. No future forecast, organ deformation or treatment simulation is enabled. |
| Causal scenario research | Frozen target-trial specification; complete fixed-horizon binary cohort import; time-zero/baseline attestations; overlap refusal; normalized inverse propensity weighted group risks, risk difference and effective sample sizes | Supplied propensities, unmeasured confounding, covariate balance, sampling uncertainty and causal identification require further work. No causal-effect certification or treatment recommendation. |

## Architecture and access

New code is separated into `research_lab_core`, `research_lab_analysis`, `research_lab_experiments`, and `research_lab_jobs`, with bounded Pydantic contracts and one case-scoped router. The frontend adds a lazy Research Lab route, nine workstreams, structured forms, bounded local JSON imports, histories, independent review controls and exports.

Three additive SQLAlchemy tables persist artifacts, decisions and uniqueness reservations. They are registered with the canonical application's metadata and created by its existing startup `Base.metadata.create_all` under the existing schema lock. Restart a backend that does not reload Python modules automatically. No application-data reset or manual database replacement is required.

All reads authorize the selected case. Research writes require case write access and a verified researcher, clinician or administrator. Report export registration uses the existing case access policy. Referenced uploads, findings, measurements and parent records are rebound to the same case. The original data and approved effective corrections remain separate. Rejected or stale parents cannot become new research inputs.

Artifacts are append-only through the API. A second verified account may approve/reject once; the author cannot approve their own record. That decision is research review, not scientific or clinical approval. Database uniqueness guards partition/version locks, shadow subject/outcome replay, site submissions and test-use reservations. New record writes use savepoints so a rejected request cannot discard unrelated state.

Bounds: 200 sources per case fingerprint; 500 Research Lab records per case; 20 explicit parents; 2,000 imported rows per batch; 512 KB request payload; 10,000 rows per evidence kind in the version fingerprint. The graph's existing stricter bounds also apply; truncated graphs fail closed rather than claiming complete impact coverage.

## Shadow execution

1. Freeze the registered model ID, exact checkpoint hash, protocol hash, positive class, decision threshold, supported modality, endpoint and enrollment start.
2. Have another verified professional approve the study.
3. Select **Queue an isolated shadow prediction**, an active source and a unique study subject pseudonym.
4. The existing durable job queue schedules `RESEARCH_SHADOW_PREDICTION` in a GPU slot. It rechecks actor permissions, source version, active-source state and checkpoint identity. The normal raster, photographed-document and distribution gates run before prediction.
5. Only a Research Lab artifact is created. No Finding or InferenceRun enters the ordinary evidence tables. Completed products are idempotent by job identity, and the persistence transaction fences lease ownership/cancellation.
6. Another verified professional appends a pending outcome through **Adjudicate pending outcomes**. Original predictions and original null outcomes remain unchanged; the dashboard derives the latest effective study view.

Job status, cancellation and explicit retry use the existing processing diagnostics. An inactive source or changed checkpoint is refused. The first adapter supports two-class 2-D image models without additional clinical metadata; volume, ECG, video and multi-class shadow adapters are not silently inferred.

## Local experiment factory

`scripts/research_lab_experiment.py --help` documents the local runner. Its default action only prints a plan. Supply an exported approved protocol, the exact dataset manifest, separate split manifest, preprocessing artifact and JSON recipe.

The split file maps each manifest case ID to `{ "patient_id": "...", "split": "train|val|test" }`. The runner checks equality against the actual manifest, patient separation and the presence of all partitions. Hashes must match the frozen protocol, including the canonical recipe hash. Canonical JSON uses sorted keys and separators `(',', ':')` without whitespace, encoded as UTF-8.

Allowed recipe fields are `epochs`, `iterations_per_epoch`, `init_filters`, `batch_size`, `learning_rate`, `foreground_probability`, `validate_every`, `channel_names`, `class_weights`, `patch_size`, `intensity`, and `selection`. Bounds are checked before launch. Tumour experiments require `minimum_structure` selection.

Execution additionally requires `--execute --rights-reviewed-and-training-authorized`. The command is an argument array, with `shell=False`, the fixed local trainer module and `--development-only`. It does not accept arbitrary executables or shell fragments. A new output directory is mandatory.

The supervisor checks wall duration and sampled combined process-tree RSS every 200 ms and terminates its own process tree if a budget is exceeded. These are wall-time/RSS limits, not GPU utilization or VRAM metering. Interrupted or failed attempts retain their log and receipt. Successful development runs seal their actual `best.pt` and validation execution file with the frozen preprocessing/split artifacts, labels, an explicit uncalibrated threshold/calibration status and a development model card. The eight-role bundle uses the existing candidate integrity verifier and never updates the canonical model registry. Test labels are not evaluated by this runner.

Recorded run receipts remain declarations until checked against their local artifacts. The factory does not claim an imported score is verified merely because its hash has the right length. An approved validation candidate with the same checkpoint is required before a single recorded final-test evaluation; after test exposure, that protocol cannot accept new development runs. Independent holdout selection and outside-case leakage audits remain essential.

## Signed offline site exchange

Set `MEDTWIN_RESEARCH_SIGNING_KEY_FILE` in the backend environment to an existing approved **32-byte raw Ed25519 private key** outside the repository. It is unrelated to JWT/session or upload encryption keys. No key produces an explicit `RESEARCH_PACKAGE_SIGNING_KEY_NOT_CONFIGURED` refusal. This implementation does not provision keys or change access settings.

After a second reviewer approves the network trust set, export its signed evaluation package. It contains model/protocol hashes, a random network ID, site pseudonyms and the aggregate contract, without case IDs or patient rows. Sites obtain the coordinator public key independently; a public key supplied by the package is never accepted as its own trust anchor.

```powershell
.venv\Scripts\python.exe scripts/research_lab_exchange.py --help
```

The site runner takes `--package`, `--coordinator-public-key`, `--site-private-key`, `--site-id`, `--predictions`, `--authorized-deidentified-input` and a new `--output` path. It validates the coordinator signature and digest, rejects duplicate subjects/pending accepted outcomes, computes binary confusion/refusal counts locally, refuses small cells, and signs the aggregate. It does not download weights, execute remote instructions or transmit anything. The site separately runs the frozen model locally.

The output contains `aggregate` and `signature`. Upload the aggregate object and paste its signature in **Import a signed site result**. The coordinator verifies against the independently reviewed pinned site key, checkpoint and protocol. Only one immutable submission per site/network is accepted, preventing repeated differencing queries. Corrections require a new reviewed network version.

These controls reduce simple disclosure and replay risks; they do not constitute a formal privacy guarantee. Site governance, consent, purpose rights, de-identification and execution assurance remain institution responsibilities.

## Verification

Final acceptance checks cover 30 new backend/runner controls and 12 existing human-review/longitudinal regressions. They include source withdrawal and correction freshness, cross-case refusal, independent approvals, partition/holdout controls, interval arithmetic, calibration/holdout separation, rejected-measurement refusal, pending outcomes, isolated/idempotent shadow inference, explicit unavailable-model refusal, subject/source idempotency, signed-package tampering, aggregate cell suppression, IPW arithmetic, candidate sealing and an actual over-budget child-process termination. Mocked/synthetic model outputs in software controls are not new model-accuracy evidence. Exact final counts and JUnit hashes are in the execution receipt.

Browser checks: **4 passed** in installed Edge, on an isolated encrypted application state with the real worker. Coverage includes all nine workstreams, target-trial save/reload, source impact and withdrawal warnings, malformed file recovery, 375-pixel layout/accessibility, and the existing synthetic report review/JSON/PDF export flow. Desktop/mobile screenshots were visually inspected. An initial accessible-label failure was corrected; failed run artifacts were retained in the disposable QA output.

The full Python baseline run passed **1,483 tests**, with **5 skips**, **0 failures** and **11 existing dependency warnings**, in 475.11 seconds. Later hardening changed only Research Lab backend/runner code and report/frontend code; the final acceptance run covers the changed backend/runner behavior and existing human-review/longitudinal regressions. The five optional integration skips belong to the ordinary test environment; the earlier required-integration milestone remains separate historical evidence. Test counts overlap and must not be added together.

Final type checking and production-check build passed. Lint reports 24 existing React warnings and no warnings in the new Research Lab code. The working-tree privacy scan passed; this does not clear the existing Git-history release blocker. Source and artifact hashes, the final acceptance count and browser log are recorded in [RESEARCH_LAB_EXECUTION.json](RESEARCH_LAB_EXECUTION.json).

## External work still required

Permitted independent reference cohorts and reviewers; meaningful prospective enrollment; source-reviewed lesion correspondence and registration; independent physiology/prediction evaluation; institution participation and key custody; causal identification, balance and uncertainty analysis; reviewed training permissions; and deployment/release approval cannot be created by implementing software. The relevant outputs remain visibly experimental or unavailable until that evidence exists.
