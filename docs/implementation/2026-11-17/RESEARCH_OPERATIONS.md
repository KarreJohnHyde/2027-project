# Research operations expansion

Implemented on 17 November 2026. This extends the nine-workstream Research Lab with six operating workstreams. These are research tools; implementation does not supply independent clinical validation, training rights, institution participation or release approval.

## Use the application

Open **Research Lab** from the navigation with a selected case. Verified clinicians, researchers and administrators with case write access can create records. Case readers can inspect their permitted records. Source withdrawal, effective corrections and parent decisions invalidate dependent records through the existing evidence freshness system. Original source evidence, model outputs and previous research versions remain intact.

| Workstream | First implemented version | Evidence boundary |
| --- | --- | --- |
| Annotation workbench | Draw polygons on upright raster images, PDF pages or a selected native slice. Undo, clear and keyboard coordinate entry are available. Correct extracted document fields through the existing source-side verification screen. Adjudicate two contours with a third reviewer. | Exact source hash, display dimensions and frame must match. Two independent authors and a different adjudicator are required. Dice/IoU measure contour agreement on a declared 512-square grid, not model accuracy. No physical-volume conversion or validated registration is claimed. |
| Cohort builder | Editable study rows; modality/site/quality/required-field inclusion filters; minimum studies per subject; deterministic patient-group splits or supplied partitions; immutable inclusion/exclusion manifest. | Reports missingness, duplicate studies/bytes, patient split leakage, exposed holdouts and external-site leakage. Blocking issues prevent downstream evaluation. Patient/site identity remains an operator declaration. |
| Drift monitor | Compare two non-overlapping cohort windows against an independently approved baseline. Inspect acquisition, modality, site, quality, missing quality and refusal changes. | PSI uses baseline quality quantiles and 0.5-count smoothing. Thresholds are descriptive research settings; alerts do not establish declining diagnostic accuracy or trigger model updates. |
| Experiment comparison | Compare distinct completed frozen checkpoints on exact matched study coverage in the same partition. Report accepted/refused outputs, correctness and failure cases. | Both protocols must bind the same cohort and its patient split manifest. Cohort approval is required. Refusals stay in the denominator. A fixed-seed 2,000-resample subject bootstrap requires at least five declared subjects; imported predictions are not independently verified execution. |
| Hospital sandbox | Validate local numeric FHIR R4 Observation/DiagnosticReport inputs or HL7 v2 numeric results. Produce a research-tagged FHIR collection from current reviewed measurements. | Patient pseudonym mapping and deidentification declarations are required. Unsupported narratives/identifiers/resources and external or unresolved references are refused. Raw input messages are discarded; only their digest and bounded numeric results persist. No hospital connection, transmission or patient-record creation occurs. |
| Study evidence package | Select research records and their transitive dependencies, seal review state and code fingerprints, and download a ZIP. An existing custody key can provide an Ed25519 signature. | Aggregate scope withholds patient rows and unsuppressed metrics. Private scope includes stored protocols, metrics, review receipts and source-version lineage and requires controlled handling. No source file bytes or private keys are included. New review decisions or code/source changes require resealing. |

Study rows can be entered through ordinary form controls. Existing shadow-cohort and target-trial rows also use the table editor. Prepared JSON imports remain available as an optional advanced path. The renal pathway panel links source review, annotation, cohort preparation, lesion tracking/experiments, site validation and release evidence, with counts of actual saved records and explicit external gates.

Saved contours can be opened on their exact source grid. The adjudication form overlays the two selected contours with distinct colors and a legend before a reviewer selects a version. History images load on demand. Browser checks include drawing, re-opening a saved boundary, comparing two versions and refusing self-adjudication.

## Contracts and persistence

`backend/app/schemas/research_extensions.py` defines bounded discriminated request contracts. Existing `/cases/{case_id}/research-lab/records` persistence accepts `region_annotation`, `annotation_adjudication`, `cohort_definition`, `drift_evaluation`, `experiment_comparison`, `hospital_sandbox`, `hospital_return` and `study_package`. Each record retains its frozen inputs, derived result, digest, parent dependencies and source versions. Database initialization creates the existing research tables without resetting cases or uploads.

Additional read endpoints:

- `GET /cases/{case_id}/research-lab/annotation-sources/{source_id}/image` returns the authorized source grid and frame metadata. Source bytes are checked against the stored hash. Native slice requests that would be clamped to a different frame are refused.
- `GET /cases/{case_id}/research-lab/packages/{artifact_id}/download` rechecks freshness, review state and code hashes before producing fixed, safe ZIP filenames.

An experiment protocol may reference an approved cohort. The UI fills its manifest hashes; the server independently checks them. Existing local experiment and signed site-exchange runners remain the execution boundaries. No model retraining, registry promotion, automatic learning or remote execution is initiated by these forms.

## Document accuracy and evaluation

The production extractor is now `rules-v2.1.2`. Changes handle valid thousands separators, printed pre-unit flags, trailing interval flags on LF/CRLF input, comma-qualified glucose labels, and a following inline analyte that previously contaminated the preceding reference block. Source spans still quote exact input characters. Evidence synthesis displays certainty and temporality beside assertions and review status.

The independent full-report evaluator now uses `analyze_clinical_report` for its default document predictions after every source/reference/permission gate has passed. This preserves page classification, mixed software-packet quarantine, deidentification, context and date assignment. Optional secondary NLP is disabled for this declared baseline. Its temporary cache is removed and the operator's existing cache is not modified. Unique exact embedded-PDF quotes can be localized with PDFium character geometry; ambiguous or rotated text is left unlocalized rather than assigned invented boxes. OCR coordinates are scaled to the independently verified evaluation raster.

Noncommercial local research permission is accepted only with an explicitly reviewed `LOCAL_NONCOMMERCIAL_RESEARCH_EVALUATION` record, `research_evaluation_allowed: true`, and the research usage profile. This does not confer commercial or publication rights. Existing permission evidence hashes, annotation bindings and separate publication declarations still apply.

The document-fields evaluator preserves the historical v1 policy. Version `medtwin.document-fields.v2` adds an opt-in `analyte_source_geometry` policy, analyte identifiers, interval endpoints, flags, specimen and collection date scoring. Repeated analytes require source boxes and use one-to-one geometry assignment, never measured-value agreement. Missing or ambiguous geometry is refused. Unit normalization uses the production terminology rules; medical unit conversions are not inferred. Scores from different policy versions must not be pooled as comparable historical measurements.

Synthetic development stress inputs now pass **53/53** complete numeric checks for TXT and born-digital PDF, and **49/53** for scanned PDF with four omissions and no incorrect/spurious numeric outputs. These are known generated layouts, not an estimate of performance on independently annotated real reports. The frozen generator truth hash is unchanged from the before-fix run. Source-level outcomes and code hashes are retained in the ignored execution artifacts.

## Stability and operations

An assembled DICOM series can restore its saved result after browser refresh without another model run. Restoration checks exact ordered upload IDs, source hashes and cardiac phase. Native head CT inference on the existing public 36-slice control was rerun twice while 12 busy-loop processes loaded the CPU: **4.89 s** and **4.33 s**, with 33 analyzed slices and three applicability refusals per run. These are execution measurements, not accuracy measurements.

The disposable recovery demonstration was rerun with synthetic reports and separate encrypted state. It verified ten checks: queue completion; a killed worker's job reclaimed once; idempotent retry after cancellation; hash-linked exports; restart persistence; encrypted backup creation; checksum-verified restoration to a new directory; identical evidence after restoration; and acceptance of new work. Its temporary database, uploads and keys were deleted. This is local recovery evidence, not an off-host recovery exercise.

The normal operator runtime was not relaunched: the earlier launch attempt was rejected by automatic approval review. Isolated test stacks successfully exercised API startup, the real worker and browser flows. No alternative launch was used to bypass that rejection.

## Phase completion boundaries

| Requested phase | Engineering delivered here | Remaining completion evidence |
| --- | --- | --- |
| Stabilize | Combined regression checks, real-worker browser acceptance, head-CT contention timing, refresh restoration and disposable crash/restart/backup verification. | Operator runtime launch; any host-specific acceptance requirements. |
| Document accuracy | Targeted extraction repairs, production-pipeline evaluator, v2 repeated-field matching and context scoring. | Permitted, independently annotated real documents and a recorded held-out evaluation. Four synthetic scan omissions remain documented. |
| Operate Research Lab | Guided tables, drawing/adjudication tools, source-side document verification, cohort checks, actionable history and renal pathway gates. | Representative researcher usability assessment with independent users. |
| Renal workflow | Connected source/measurement review, contours, cohort manifests, existing lesion tracks, frozen experiment protocols, matched comparisons and failure receipts. | Actual reviewed renal cohort; rights/compute/training authorization and execution of the kidney replacement experiment. No training was executed here. |
| External validation | Existing signed offline packages plus cohort/monitoring/comparison tools and study packaging. | Participating institutions, pinned custody keys, independently obtained site results and prospective adjudicated outcomes. No site outcomes were fabricated. |
| Research deployment | Existing hosted CI definitions, source review manifest, privacy/release audit and recovery tooling exercised locally. | Ownership/licence and rights records, committed sanitized source, successful hosted CI on that SHA, completed history privacy scan, access/key-custody/retention review and genuine off-host recovery. No publication or deployment was performed. |

## Verification receipt

The complete final Python suite passed **1,519 tests**, with **five optional integration skips**, **zero failures** and **11 existing dependency warnings**, in 496.33 seconds. Skips cover unconfigured disposable PostgreSQL and optional WSL/scispaCy/clinical-NLP/RadGraph integrations; they are listed individually in the receipt. The complete final browser suite passed **60 tests** in installed Edge against isolated encrypted state and the real worker. This includes the original document, signal, imaging, identity, atlas, recovery and model workflows alongside the new research screens.

Final type checking, lint and the production-check build passed, with 24 existing React warnings. All nine frontend runtime tests passed. The final disposable recovery run passed all ten checks and removed its temporary state. The working-tree privacy scan passed. Release remains blocked by missing ownership/licence and rights records, untracked/uncommitted source, hosted CI not verified on the selected source SHA, and the history scan being unavailable within its bounded run. No publication was attempted.

The final source/artifact hashes, Python and browser results, recovery proof, extraction results, privacy result and release audit are recorded in [RESEARCH_OPERATIONS_EXECUTION.json](RESEARCH_OPERATIONS_EXECUTION.json). Historical failed attempts are retained in ignored local artifacts. The final receipt distinguishes accepted results from earlier diagnostic runs and does not add overlapping test counts together.

Local artifacts: `artifacts/research-operations-2026-11-17/`. Neither synthetic software controls nor a passed build establish clinical use eligibility.
