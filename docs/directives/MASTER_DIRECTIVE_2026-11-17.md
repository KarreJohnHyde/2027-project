# MedTwin 2.0 — Comprehensive Engineering, AI, Anatomical Intelligence and Scientific Validation Master Directive

**Prepared:** 17 November 2026  
**Primary source target:** `https://github.com/KarreJohnHyde/2027-project`  
**Related historical source:** `https://github.com/KarreJohnHyde/MedTwin`  
**Intended coding workflow:** Codex implements locally; Claude Code independently reviews.  
**Operating status:** RESEARCH PROTOTYPE. No claims of unrestricted clinical readiness or commercial model rights.

> **Nonnegotiable scientific rule:** Do not assert 98–99% performance, zero failures, all-disease diagnosis, successful multimodal fusion, clinical registration, or individualized forecasts unless directly supported by legitimate, task-specific, independent evidence. Target ambitious outcomes; measure and report real results, including failures and uncertainty.

## A. Executive mission and end-state definition

Transform the existing MedTwin 2.0 codebase from a working integrated research prototype to a reliable, well-tested, evidence-traceable, extensible system with capabilities for: clinically relevant documents and lab tables, CT/MRI/X-ray/ultrasound/endoscopy and other eligible imaging modalities, digital ECG/EEG, specialty AI inference, native 2D/3D geometry, Blender-sourced anatomy, longitudinal comparisons, masked multimodal evidence/fusion, outcome forecasting and accountable reporting.

The endpoint is not a single unqualified `WORKING` flag. Every supported capability must possess:

1. A documented input contract and compatible source-data schema.
2. An authorized dataset/model/checkpoint/terminology/asset-rights record, or an explicit restriction.
3. An executable, deterministic inference/test path and an immutable artifact identity.
4. Independent evaluation appropriate to its task; separate software correctness from clinical accuracy.
5. Operational capacity/error handling under its published envelope.
6. Auditable source traces and human review, including negative or unsupported outcomes.
7. Release, rollback, observability and privacy controls.

**Reported immediate baseline:** 64 browser tests passed; 1,559 Python checks passing across full and isolated runs. These counts are user-provided, not re-executed as part of this document, and may overlap across runs. Always produce a fresh exact-commit full-suite report before citing results.

**Published source facts verified for orientation:** The `2027-project` README identifies the canonical FastAPI entry point `backend/app/main.py` and versioned `/api/v1`, plus existing React UI, volume viewers, model registry, evidence/refusal states, chronological research baselines, generic 3D anatomy and research-only inference. Its 13 November completion report records 15 verified *engineering* requirements, 7 partial and 2 blocked *scientific* requirements. That dated report is not a substitute for inspecting the current local checkout, unstaged changes, latest tests or connected data. Do not force a stale three-service rewrite merely because an older document described separate Node gateway/FastAPI services: map the **current actual runtime**, retain stable public contracts, and isolate GPU inference in workers as needed.

## B. Guardrails and preservation contract

- Never erase/reset user accounts, prior registered and newly registered users, records, uploads, annotations, reviews, histories, audit events, backups or source checkpoints. Migrations must be additive/reversible with verified backup and restore.
- Preserve the isolated temporary `Try the demo` path with a synthetic sample case, never mixing it with real case records or granting it clinical rights.
- No hardware acquisition, IoT, Raspberry Pi/Arduino, physical ECG sensors, MQTT or edge hardware pathways in the canonical product.
- Do not modify or publish sensitive Git history, push to a remote, force-push, commit sensitive files, or deploy to production without explicit owner authorization. It is acceptable to implement locally on a separate branch, write tests and produce handoff artifacts.
- Do not run new GPU training on the crash-prone workstation until the earlier three-crash hold is explicitly lifted through hardware diagnostics and rights approval. A previous proposed **4 GiB VRAM / 15-minute** first-run budget is a conservative proposal, not approved capacity and not a basis to silently enable training.
- Do not treat KiTS19's research/noncommercial terms, a local MedCAT source tree, or an unverified paired/longitudinal cohort as authorization. Rights must bind **exact bytes, version, purpose, upstream annotations, pretrained weights and deployment context**.
- Restrict unapproved research models to permitted research development where their exact terms allow; do not reactivate rejected checkpoints under a new display name.
- No PHI/identifiable patient uploads in repo, CI logs, screenshots, issue trackers, external LLM tools or public telemetry. Use synthetic or licensed de-identified evidence for development.
- No fabricated 94/98/99% confidence, synthetic medical diagnosis mislabeled as prediction, report-derived ground truth passed off as independent annotation, or guessed lesion geometry.
- All clinical outputs require coherent `NOT_AVAILABLE`, `OUT_OF_DISTRIBUTION`, `INSUFFICIENT_EVIDENCE`, `UNVALIDATED`, `RIGHTS_BLOCKED`, `REVIEW_REQUIRED`, `MODEL_FAILED` or similarly typed statuses when appropriate.

## C. Phase 0 — Reality audit and exact source of truth

Before implementation, Codex should:

1. Identify current git root, HEAD, dirty files, local-only patches, installed dependencies, runtime services, actual database/storage schemas and production-versus-development environment. Locate the canonical frontend, backend, worker, jobs, model registry, dataset registry, anatomy assets, exports and QA commands.
2. Compare `README.md`, `docs/universal/COMPLETION_REPORT_2026-11-13.md`, `docs/universal/EXPANSION_REPORT_2026-11-13.md`, later worktree status and captured user evidence. Mark discrepancies explicitly. Never treat the historical `MedTwin` repository's September 2026 status as the November codebase.
3. Generate an *evidence-backed* system map: service owner, API endpoint, upstream dependency, queue path, GPU/CPU job isolation, data store, retention, observability and user-facing failure mode.
4. Enumerate every executable model and its exact state: model ID, organ, task, label ontology, modality, supported acquisition types, checkpoint hash, architecture, data provenance, current measured performance, runtime input contract, rights status and public/commercial eligibility.
5. Reproduce the reported current 64 browser and 1,559 Python check statements, without double-counting subsets; record pass/fail/skip counts, durations, CPU/GPU, software versions, exact commit and logs. Fix unstable/skipped tests rather than hiding failures.
6. Record available hardware (`nvidia-smi`, CPU/RAM, GPU free VRAM, temperatures, disk I/O and SMART/system stability where permitted). Never assume an advertised nominal 8-GB GPU has 8 GB available.
7. Produce `docs/audits/CAPABILITY_TRUTH_MATRIX.md` and machine-readable `evidence/capability_matrix.json` with states `VERIFIED_SOFTWARE`, `VALIDATED_RESEARCH`, `RESEARCH_ONLY`, `INCOMPLETE`, `UNVALIDATED`, `RIGHTS_BLOCKED`, `NOT_CONFIGURED`, `UNSUPPORTED`.

**Acceptance:** Any stakeholder can tell what actually runs, what was measured, what remains unproven, and why no specific unsupported result was generated.

## D. Canonical architecture completion

### D1. Frontend (React/TypeScript, Three.js, medical image viewing)

Keep and improve existing views: Upload Center; Case Command Center; Medical Imaging; Clinical Documents; Digital Signals; Native Volume Viewer; Twin Control Room; Model Arena; Historical Comparison; Multimodal Intelligence; Risk/Forecasting; Validation Center; Reports; Admin/Research Registry.

Implementation requirements:

- Strong accessibility: screen-reader labels, keyboard navigation, focus management, tablet/mobile responsiveness, reduced-motion mode and non-colour-only indicators.
- Detect and validate input signatures, not file-extension guesses; show subtype, dimensions, modality, study, orientation, quality and model-eligibility reasons.
- Source-preserving original images; layers for predicted mask/contours/ROI/uncertainty/annotator edits with independent toggle and opacity. Never alter source bytes.
- Viewer control of window/level, slice/plane, 3D camera, clipped view, opacity, segmentation class, coordinate inspection, left/right and shared selection.
- Case-bound URL and state navigation; cancel stale requests on selection changes, purge cross-case caches, prevent stale results appearing after navigation.
- Display source ID, model ID, hash, confidence *calibration*, clinical-review state, limitations, wrong-organ/quality refusal and report links together.
- Clearly distinguish `Not run`, `No finding`, `Not supported`, `Input rejected`, `Low confidence` and `Technical failure`.
- Real progress/status events for queued jobs, with reliable polling fallback, cancellation, safe idempotent retries and recoverability after reload.
- Export provenance-rich PDF/structured JSON/CSV where appropriate. Downloads must obey authorization; synthetic exports are unmistakably labelled.
- Preserve all original viewer functions and add visual regression tests for key views.

### D2. API and core backend

Respect the **current actual** FastAPI `/api/v1` entry point unless measured evidence justifies an architectural change. Do not duplicate/rewrite routes in a new gateway gratuitously. If a gateway is required for deployment isolation, design its migration behind the current contract and verify backward compatibility.

- Typed Pydantic/JSON Schema/OpenAPI request and response contracts; generate/check TypeScript clients and worker types.
- Explicit per-route authorization, organization/case/file/role scope, revocation, deny-by-default field handling and tenant isolation.
- Strict content signature, size/decompression ratio, file limit, malware- and unsafe-content scanning where supported, DICOM privacy inspection, safe archive extraction, quarantine and expiry.
- Streaming/chunked uploads, SHA-256 source identities and metadata validation; never load enormous studies in a single synchronous request.
- Durable, auditable jobs with states `QUEUED`, `VALIDATING`, `RUNNING`, `REVIEW_REQUIRED`, `COMPLETED`, `ABSTAINED`, `REJECTED`, `FAILED`, `CANCELLED`, `EXPIRED`.
- Short-lived DB connections; release connections before CPU/GPU-heavy compute. Apply bounded pools and worker reservations, not unlimited concurrency.
- Idempotency keys, outbox/inbox events, no duplicate case creation, job retry ceilings, crash recovery, checkpoint-safe atomic output writing and one canonical result per immutable run.
- Separate CPU document/OCR, GPU 2D, GPU 3D, volume conversion, export and research-training queues; apply capacity tokens and backpressure.
- Runtime health/readiness separate from medical model eligibility. A green health endpoint must not imply clinically accurate outputs.
- Structured logs with correlation/trace IDs and metadata-only PHI-safe telemetry, metrics, anomaly warnings, alerts and audit receipts.
- Strong configuration validation; version-locked dependencies, image scanning and easy rollbacks.

### D3. Persistence and operational reliability

- Preserve the existing database; any SQLite/SQLCipher-to-PostgreSQL proposal must include an additive migration contract, full data parity, transaction testing, secure backup and precise rollback.
- Encrypted object storage with patient/case-bound paths, immutable source versions, safe soft deletion and audit trails.
- Exercise restore from corrupted/tampered archives, wrong keys, process restarts and network interruptions; add **off-host** recovery, not merely another partition on the same physical disk.
- Define SLOs with an honest applicability envelope: e.g. `>=99.5%` successful authorized *supported* workflow executions and p95 latency targets for named payload classes; final numerical targets should follow load profiling rather than guessing.
- Test 1, 4, 8, 16 and 32 concurrent users on a reproducible synthetic workload, separating uploads, OCR, 2D/3D inference, exports and failures. Record p50/p95/p99, error rates, queue wait, RAM/VRAM, CPU, DB connections and model cold-start.
- Preserve full isolated regression suite under stress; timeouts are defects to diagnose, not reasons to increase every timeout indefinitely.

## E. End-to-end evidence pipeline, from every source to every rendered conclusion

**Immutable run contract:**

```
case_id -> examination_id -> file_id + sha256 -> modality/QC -> eligibility
 -> versioned preprocessing -> exact model/checkpoint -> inference/status
 -> source-coordinate finding/uncertainty -> reviewer decision
 -> 2D source overlay -> native 3D reconstruction or schematic L1
 -> optional independently validated registration
 -> optional same-patient longitudinal comparison
 -> optional paired multimodal model -> optional validated outcome forecast
 -> signed evidence/report export
```

Keep source space, physical coordinates (with RAS/LPS transformations), time zone, laterality and report assertion states explicit. Geometry and clinical text evidence must not be silently merged because they share a generic organ name.

**Required negative controls:** wrong patient, wrong organ, photographed CT film passed as digital DICOM, missing spacing, nonuniform DICOM series, corrupt NIfTI affine, no checkpoint, stale hash, rights-restricted model, invalid study date, report negation, non-applicable disease class, and unsupported longitudinal prediction.

## F. Data inventory, training provenance and legal rights gate

Implement a rights- and identity-aware dataset catalogue with fields:

`dataset_id`, `publisher`, `source_url`, `version`, `acquisition_date`, `license_text_hash`, `annotation_license`, `pretrained_weight_license`, `consent/DUA`, `intended_use`, `commercial_training_allowed`, `redistribution_allowed`, `reviewer`, `review_date`, `review_evidence`, `patient_identity_key_provenance`, `file_manifest_sha256`, `split_manifest_sha256`, `deidentification_status`.

A dataset being downloadable, a particular model being Apache/MIT licensed, or an earlier informal approval is not sufficient. Evaluate data, annotations, pretrained encoder, derived weights and downstream customer hosting separately.

- Inventory MedTwin's existing CT/MRI, Kvasir/GastroVision/endoscopy, lung, neuro, ECG, microscopy, kidney, anatomy GLB and terminology sources first. Detect duplicate bytes, near-duplicate images, multi-view studies, derived slices and overlapping datasets.
- Freeze patient-group train/val/test splits *before* training; keep duplicate patients, subject-time series, hospital/site and near-identical derived files in one group.
- Use DICOM UID and vetted patient linkage only where legally and technically defensible; missing identity must yield `PATIENT_LINKAGE_UNVERIFIED`, not a fabricated longitudinal match.
- Preserve raw data and independently verified segmentation masks/box labels; require geometry, class mapping, annotation quality and de-identification checks.
- Record negative controls and annotation disagreement; store review/adjudication decisions, reviewer qualifications, and reference standard.
- Seal untouched external test cohorts, ideally from a different site/time/scanner, for one-time model lockbox evaluation. Do not repeatedly tune against these scores.
- For the kidney model, retain the existing failed checkpoint and hold replacement training until **KiTS19 or replacement rights** and workstation stability are reviewed and approved. Do not conflate research-only rights with commercial-development authorization.
- For MedCAT, no general-purpose concept model can be activated from a tiny two-concept example. Demand verified local model-pack files, hashes, licensing, terminology corpus rights and independent clinical concept-linking tests; otherwise retain rules/scispaCy-backed partial functions.
- For longitudinal 3D/forecasting, require genuine repeat same-patient CT/MRI, ordered examination dates, stable patient linkage and independently reviewed anatomical landmarks/lesion masks. A candidate folder or train/test split alone is not enough.
- Make any new GPU training a separately approved action; never launch it automatically during audit or integration tests.

## G. Model-by-model AI development program

### G1. Image classification (supported organs and actual label sets only)

Baseline candidate architectures: ResNet, DenseNet, EfficientNet, modern ViTs where computationally feasible. Compare calibrated baselines; do not assume a larger transformer improves a smaller dataset.

Train with patient-separated splits, conservative clinically plausible augmentation, class imbalance handling, appropriate input resolution and label smoothing/weighted loss only where justified. Audit correlation between study source, pretraining and labels; reject shortcut learning from scanner borders, site markers, filename, overlays and burned-in labels.

Measure per-class sensitivity, specificity, precision, recall, macro-F1, AUROC/AUPRC, ECE/Brier, uncertainty, stratified confidence intervals, OOD rejection and real upload parity. Provide confusion matrices and threshold-selection evidence.

### G2. Detection

Candidate architectures: Faster R-CNN, RetinaNet or eligible YOLO-family models with independently cleared weights/terms. Verify full annotation coverage, box axis consistency and class ontology; freeze NMS/score thresholds on a development split. Analyze small-lesion sensitivity, multiple lesions, false detections per scan, mAP@[.5:.95], AP50, size and site subgroups. Avoid reporting image-level accuracy as lesion-detection success.

### G3. 2D/3D segmentation

For clinically eligible volumes or frames, prioritize U-Net/nnU-Net, MONAI SegResNet, UNETR/SwinUNETR and modest patch-wise baselines under measured resource constraints. Use anisotropy-aware resampling, consistent interpolation (never bilinear for categorical mask labels), positive patch sampling, empty-mask handling and verified class mapping.

Objective candidates: Dice+CE/Tversky/Focal and boundary-aware terms as justified by the lesion prevalence and annotation standard. Include ablation of resolution, foreground sampling, class weighting and context window, rather than brute-forcing architectures.

Evaluate per-patient, per-class Dice/IoU, HD95, surface Dice, lesion recall, volume error, empty-case FP rate and orientation/spacing failures. Keep original checkpoint immutable. For the previously recorded kidney-tumour Dice 0.000, first determine whether prediction emptiness, mask-label mismatch, patient overlap, image/mask misregistration or sampling explains the defect before proposing another training run.

For memory, use mixed precision if safe, patch/crop inference, gradient accumulation, bounded workers and MONAI sliding-window inference. Memory-safe design is not equivalent to cleared GPU training permission.

### G4. Neuro, renal, cardiopulmonary, GI and other specialist routing

Build a **capability matrix per anatomy + modality + disease/task + evidence type**, not an all-organ universal disease classifier. Separate:

- Brain: CT hemorrhage and stroke, MRI stroke/tumour/lesion, respective slice/volume models and class ontologies.
- Heart: 12-lead digital ECG classification, cine MRI segmentation, selected angiography stenosis and verified source-linked anatomy.
- Lungs: chest radiograph findings, lung CT segmentation/nodules, source image applicability and lesion-level testing.
- Liver: CT/MRI organ/tumour segmentation, class-specific labels and volumetric measurements.
- Kidneys: stone detection vs renal tumour segmentation as distinct tasks; kidney volume/lesion identity and rights gate.
- Pancreas, bowel, upper GI and colon: use only modality-matched datasets, e.g. eligible CT masks or validated endoscopic labels; never equate polyp classification with general GI diagnosis.
- Musculoskeletal: radiograph fracture/bone injury tasks, with bounding-box reference integrity and anatomical laterality.
- Microscopy/skin: specific cell/skin label sets; explicitly distinguish pathology review from real histopathology ground truth.
- Anatomy workspaces without a validated specialty model remain functional as viewers/evidence organizers with a clear `NO_ELIGIBLE_MODEL` status.

Expand to additional organs and systems via validated plug-in contracts, not blanket claims about coverage.

### G5. Digital ECG and EEG

- Verify WFDB/CSV/EDF parsing, sampling rate, lead/electrode mapping, units, channels, rhythm windows, missing leads and signal-quality flags.
- Apply signal filtering, artifact detection, deterministic resampling/windowing and patient-independent splits; preserve original waveforms for comparison.
- Compare robust 1-D CNN vs CNN-LSTM/transformer only where cohort size and runtime justify it.
- Evaluate macro-F1, each arrhythmia/abnormality sensitivity, false alert rate, coverage, AUROC/AUPRC and out-of-distribution behavior.
- EEG-specific seizure/event tasks require actual EEG labels and specialist validation; an EDF viewer is not a validated EEG diagnostic model.

### G6. Clinical NLP and laboratory intelligence

- Harden OCR with reading-order, multi-column/table, decimal, unit, reference interval, specimen, test-method, date, row association and confidence provenance.
- Compare rules, medSpaCy/scispaCy, BiomedBERT/ClinicalBERT-class encoders if exact weights and terms permit, and MedCAT **only with a real verified model pack**.
- Keep named entities separate from asserted diagnoses: positive/negative, uncertain, hypothetical, historical, family, differential, ruled-out, copied-forward.
- Structured fields must point to exact page/line/character coordinates and original source. Human review adjusts derived fields without overwriting source.
- Freeze clinical annotation protocols and test entity linking, semantic matching, negation/temporality and lab normalization with exact vs acceptable match metrics and reviewer disagreement.
- Never claim diagnosis based on just an extracted term; preserve report attribution and assertion.

## H. Anatomical digital twin and Blender-to-patient geometry

### H1. L1 — Generic educational/research anatomy

Preserve validated GLB source rights, object names, topology, mesh component boundaries, materials, anatomical ontology and source hashes. Offer whole-body or organ-specific cutaway, translucent/X-ray-like rendering, isolate/hide/explode, bones/muscles/vessels/nerves and selectable structures.

All L1 associations with findings are *schematic organ associations*, not patient-specific lesion coordinates.

### H2. Native patient-space reconstruction

- DICOM volume assembly with SOP series/instance checks, affine orientation, voxel spacing, series irregularities, units, acquisition dates and patient/group consistency.
- NIfTI affine and 4D channel/time validation; decode segmentation mask into source-space surface only with supported geometry.
- Show volume rendering, orthogonal slices, masked surfaces, source-plane crosshairs, lesion volume/diameter with units, contour uncertainty and editable reviewer marks.
- Keep original native-coordinate segmentation at its true location even when no atlas transform exists.

### H3. L2 — Registration to atlas

- Register patient anatomy with explicitly documented rigid, affine or deformable transforms appropriate for the organ/task, independent source and target frames, anatomical plausibility bounds and inverse consistency.
- Demand same-subject/region proof where comparing two patient scans; for atlas-to-patient mapping demand expert-independent landmark/segmentation references.
- Evaluate mean/median/95th-percentile TRE in millimeters, uncertainty, surface metrics, unacceptable outlier fraction, inverse consistency and failure rates on **real held-out labelled data**.
- Reject unknown spacing, invalid orientation, insufficient landmark support, excessive deformation and nonphysical results.
- Never cite near-zero TRE on synthetic phantoms as evidence of clinical registration quality.

### H4. L3 — Patient-specific predictive anatomy

Treat future lesion geometry as a separate, much more demanding research task. Needs temporally ordered same-patient imaging outcomes, disease-specific endpoint, causal confounder consideration, sufficient longitudinal cohort, calibration and independent temporal/site evaluation. When absent, show descriptive measured history and `PREDICTIVE_ANATOMY_UNVALIDATED` rather than animated fake disease progression.

## I. Multimodal fusion, longitudinal and forecasting

### I1. Multimodal evidence graph

Join only verified same-patient, same-event-or-appropriate-window data. Each evidence node stores file hash, source span/voxel space, date/time, modality, anatomy, label, negation/assertion, quality, confidence, model/preprocessing hash, reviewer decision and uncertainty. Account for discordance: report-positive/scan-negative, uncertain NLP and OOD images. The default is a source-linked evidence panel, not a fabricated overall disease probability.

### I2. Learned fusion

Require genuinely paired cohorts, labels/outcomes, patient-separated folds, modality masks, strong unimodal baselines, a frozen objective and external tests. Compare late fusion vs masked gated or cross-attention architectures only after proving identity integrity and training rights. Evaluate delta AUROC/AUPRC/F1, calibration, missing-modality degradation, harmful contradictions, subgroup risk and confidence intervals. A trivial nominal delta with CI overlapping zero is **not** evidence of improvement.

### I3. Historical comparison

Provide reproducible registered side-by-side scans, difference overlays, lesion tables and source-linked lab deltas only when modality/protocol/units/time/patient identity match; otherwise show a *noncomparable* state. Numerical CT change needs consistent physical scale; uncalibrated scans should not generate quantitative conclusions.

### I4. Forecasting

Use outcome-specific time zero, measurement horizon, event definition, censoring, missingness and chronological leak checks. Compare persistence, trend, simple time-series models and progressively more complex survival/sequence methods when independently valid cohorts exist. Report MAE/RMSE for numeric targets; event discrimination, time-dependent calibration, Brier/decision curves and uncertainty for clinical events. Never use a classification confidence score as a future-event probability. Do not infer medication effects without adequate causal design.

## J. Evaluation: high ambition, real measurement and confidence intervals

### J1. Aspirational performance vs hard gates

**No global `accuracy >= 0.99` gate.** Set task-specific thresholds **before** opening the test set, with input coverage, sensitivity/specificity tradeoffs, disease prevalence, confidence intervals, subgroups and potentially different thresholds for screening vs triage vs review support. Certain clearly bounded high-prevalence or binary benchmark tasks may target >=98% accuracy, but this cannot substitute for high lesion recall, false-negative ceilings or external confirmation. If the threshold is unmet, preserve the error and remain `NOT_PROMOTED`.

### J2. Protocol

1. Define intended use, population, modality, target and exclusion criteria.
2. Audit rights, independent labels and patient/site/temporal splits.
3. Preregister primary metric, noninferiority/superiority claim, confidence intervals, subgroup review, sample-size/uncertainty plan and acceptable harm limits.
4. Freeze code/weights/thresholds from development and validation; hold out independent test data.
5. Execute independent blinded reference evaluation including abstentions and rejected/OOD inputs; record denominators.
6. Produce metrics per patient/study/frame/lesion **with grain explicit**, plus confidence intervals using patient-cluster bootstrap or a justified method.
7. Require transport parity: same output for authorized offline evaluation and actual upload worker within declared numeric tolerances.
8. Inspect failure clusters, OOD robustness, label/rater disagreement, calibration and subgroup performance.
9. Preserve original and candidate results. Never promote merely because a point estimate is high or an unadjusted comparison is positive.
10. Publish a versioned model card and dataset card including rights and external generalizability.

### J3. Reporting standards

- Diagnostic accuracy: STARD-AI, doi `10.1038/s41591-025-03953-8`.
- Prediction/prognosis: TRIPOD+AI, BMJ 2024;385:e078378.
- Engineering and human-AI integration: IMDRF 2025 Good Machine Learning Practice principles.
- For usable technical details on spatial transforms and memory-bounded volume inference: MONAI Core and original framework documentation.

These are reporting/practice frameworks, not automatic certifications or fixed 99% requirements.

## K. Failure-free aspiration → fault-tolerant reality

It is not possible to guarantee zero faults, zero incorrect medical predictions or zero downtime under arbitrary inputs. Replace that untestable promise with the following enforceable rules:

- No **silent** corruption, cross-user leakage, fake clinical result or untraceable model invocation.
- Every failed/abstained request produces an explicit, actionable and logged outcome.
- Auto-recover after safe process restart without duplicate jobs or orphaned patient records.
- Maintain audited backups and verify point-in-time recovery and separate physical/off-host restore.
- Withhold claims for insufficient data, poor input quality, unavailable rights, model mismatch, OOD and invalid registration.
- Define SLOs on **supported, valid workloads** only. For example, >=99.5% successful completion for a named supported workload class after validation; no fabricated latency promise for arbitrary 4D volumes.
- Safety-critical invariants should pass 100% of mandatory negative and isolation tests; real-world clinical error rates remain separate and must be measured.
- Use circuit breakers, retries with idempotency, bounded worker pools, GPU watchdogs, cancellation and dead-letter queues. No infinite retry/training loops.
- Stress not just CPU but DB pool, archive decompression, model loading, GPU fragmentation, large GLB, 4D volumes, browser-memory lifecycle and reconnection.

## L. Security, rights and India release gates

- The current repository's India release review explicitly says the project is not ready for clinical or commercial release. Never alter this verdict based solely on unit tests or UI improvements.
- Address sensitive Git history, off-host recovery, image vulnerabilities, dependency scanning, SBOM, secrets, least privilege, key rotation, audit retention and incident response.
- A licensed clinical release needs specific intended use, independent clinical evidence, local regulatory assessment (including current CDSCO medical device software guidance as applicable), privacy/data protection review, clinician review and a monitoring/change-control plan.
- Maintain commercial-development rights blocks for KiTS19, Kvasir-SEG, RSNA, other conditional datasets and any unknown terminology/model assets. Check exact licences instead of guessing based on names.
- Keep release artifacts evidence-bound: dataset rights version, checkpoint SHA-256, training code commit, preprocessing, model card, supported use, test cohort and performance report.
- Separate clinician review from independent reference labels; clinician acceptance in a UI does not retroactively prove model accuracy.

## M. Prioritized implementation milestones with measurable exit gates

| Priority | Deliverable | Exit evidence | Blocker behavior |
|---|---|---|---|
| M0 | Exact-current-state truth map and baseline | Full exact-commit suite, test overlap reconciliation, model/dataset rights manifest, runtime graph | Unknown shown honestly |
| M1 | Concurrent-workload and durability repair | Four original hard browser loads pass consistently; bounded DB/worker/VRAM, restart/retry/isolation and 32-user stress with measured results | Slow jobs queued, not silently timed out |
| M2 | Dataset/weights/rights matrix | Hash-bound reviewed provenance; patient-level leakage audit; forbidden use rejected | Unreviewed models barred |
| M3 | Imaging pipeline correctness | DICOM/NIfTI series/affine tests; exact ROI/mask source parity and actual upload result | No fake masks or findings |
| M4 | Weak-model root-cause investigation | Kidney Dice-0 analysis, fracture/stenosis error taxonomy, fixed eval protocol | Original checkpoint retains failure state |
| M5 | Rights-cleared baseline improvements | Valid training budgets, candidate versions, frozen tests and external metrics where available | No training if rights or GPU hold unresolved |
| M6 | Clinical text and signals | Independent field/entity/negation and ECG/EEG task-specific evaluation | MedCAT and EEG claims gated |
| M7 | Native 3D and patient atlas | Source-space tests and **real** held-out landmark TRE | L1 only if registration unvalidated |
| M8 | Evidence graph and multimodal fusion | Same-patient pairing, ablations and paired external comparison | Evidence-only if no suitable cohort |
| M9 | Forecasting | True longitudinal cohort, chronological backtest, calibration and CI | Observed/descriptive only if insufficient data |
| M10 | Release hardening | Off-host restore, security gate, contract+E2E, staged load tests, signed release evidence | Research-only until approvals |

**Sequence exception:** Software refactors, mocked pipeline fixes and source geometry validations may proceed despite model dataset blocks, but clinical claims and GPU training may not bypass them.

## N. Additional innovation / brainstorming backlog (ranked by usefulness)

1. **Living Capability Passport**: every model, dataset, organ and API route exposes current eligibility, rights, test date, checkpoint hash, coverage and last failure.
2. **Trust & Refusal Center 2.0**: classify input mismatch vs missing rights vs poor confidence vs infrastructure fault; allow one-click replay on licensed test fixtures.
3. **Anatomy-to-source bidirectional microscope**: selecting a lesion in native 3D jumps to its exact source slice and saved mask; selecting a report phrase highlights only its evidence-backed structure.
4. **Modality Applicability Expert**: reject photos of CT films, wrong MRI sequence, wrong body part and absent metadata before costly inference.
5. **Lesion Review Queue**: clinician correction workflow with original prediction, adjudication history, time taken and inter-rater agreement.
6. **Cohort Integrity Radar**: patient-level data leakage, duplicates, near duplicates, split/site skew and hidden label shortcuts flagged before training.
7. **Model Tournament with Lockbox**: compare candidate models on same frozen cohort with CI, calibration, uncertainty and original retained baseline; disallow speculative winner declaration.
8. **Challenge Cases Suite**: verified tricky negations, tables, tiny tumours, empty masks, abnormal orientations, motion artifacts and rare arrhythmias as regression fixtures.
9. **Explainable Clinical Evidence Graph**: provenance-resolved image/report/lab/ECG node matching, contradiction and abstention rather than one mystical AI score.
10. **Digital Twin Replay**: source-backed historical 2D/3D examination snapshots, clearly separate from fabricated predictive animation.
11. **Automated DICOM QA Laboratory**: explain spacing irregularities, slice inversions, missing slices, tag inconsistencies and de-identification risks.
12. **Uncertainty Map**: calibration-derived reliability and visual mask uncertainty where empirically justified; never present gradients as localization proof.
13. **Privacy Sandbox**: synthetic de-identified fixture generator, privacy red-team suites, guest/demo isolation and explicit upload provenance.
14. **GPU Resource Governor**: per-run token budget, watchdog, OOM safe cancellation, kill-on-driver-reset and repeat-crash quarantine.
15. **Research Experiment Ledger**: code hash + data hash + permission + split + metrics + energy/memory/latency + failures, reproducibly replayable.
16. **Open-format Medical Data Hub**: validated FHIR/HL7/WFDB/EDF/NIfTI/DICOM exports with strict field maps, no unsupported semantics.
17. **Longitudinal Eligibility Checker**: identify exactly which repeats can legitimately be compared, and why invalid pairs are refused.
18. **Subgroup and Site Drift Monitor**: inspect differences by scanner, hospital, demographic groups where privacy and dataset permissions allow.
19. **Confidence-Calibrated Triage Simulator**: evaluate alternative thresholds using a frozen held-out cohort, prevalence context and cost of misses; no clinical action without review.
20. **Provenance-first Automated Paper Builder**: populate tables/figures from signed evaluation records only; mark absent metrics `NOT_EVALUATED` and never fill 99%.
21. **Hardened Offline Workstation Mode**: local-only inference and artefact export for governed research data with encrypted cache and no surprise network calls.
22. **Model Use-Case Scope Discovery**: pick only models validated for selected study, organ, slice/sequence, required dimension and label ontology.
23. **Lab Unit and Interval Verification Workbench**: source/interval/method-aware conversions with reviewer comparison and chronology.
24. **Independent Reviewer Dashboard**: blinded double-label studies, adjudication, inter-rater variance, and audit traces.
25. **Failure Injection and Recovery Lab**: planned DB exhaustion, queue outage, corrupted image, network reset, GPU OOM, service restart and backup restore to verify graceful behavior.

Innovation priority is determined by risk reduction and evidence, not visual novelty. Avoid implementing speculative clinical modules that would imply unearned accuracy.

## O. Exact deliverables and required artefacts

Produce locally (names may be adapted to existing file layout, preserve original files):

- `docs/audits/CAPABILITY_TRUTH_MATRIX.md`
- `docs/architecture/RUNTIME_GRAPH.md` and `docs/architecture/END_TO_END_EVIDENCE_CONTRACT.md`
- `docs/validation/MODEL_CARD_INDEX.md` and per-model cards
- `docs/validation/DATASET_RIGHTS_MATRIX.md`
- `docs/validation/INDEPENDENT_EVALUATION_PROTOCOL.md`
- `docs/validation/ANATOMICAL_REGISTRATION_PROTOCOL.md`
- `docs/validation/MULTIMODAL_PAIRING_PROTOCOL.md`
- `docs/validation/LONGITUDINAL_FORECASTING_PROTOCOL.md`
- `docs/performance/LOAD_AND_FAILURE_TEST_PLAN.md`
- `docs/security/RELEASE_BLOCKERS_AND_PRIVACY.md`
- `evidence/capability_matrix.json`, exact-code/test manifest and structured model evaluations
- CLI and browser reproducibility scripts, negative controls, updated UI applicability and refusal texts
- per-milestone Codex implementation report and independent Claude review with `PASS`, `FAIL`, `BLOCKED_RIGHTS`, `BLOCKED_DATA`, `BLOCKED_HARDWARE`, `UNVALIDATED` states

For every milestone include changed files, test command, exit code, environment, stdout/stderr digest, skipped tests, measured metric, risk assessment, rollback, unresolved requirements and whether any current-user data was altered (should remain protected).

---

# P. Copy-ready Codex implementation directive

> **ROLE:** You are the lead engineer responsible for implementing and testing MedTwin 2.0 in the **existing** local checkout. You are not authorized to push, force-push, merge, deploy or delete existing records, assets, history or checkpoints. Claude Code will independently review your work.
>
> **GOAL:** Deliver a reliable, cohesive end-to-end medical AI research application that maximizes verified performance and minimizes failure without producing invented clinical claims. Follow Sections A–O of this master directive as binding specification. Respect the current canonical application architecture: inspect the actual worktree, `/api/v1`, React UI, research model registry, storage and workers before altering them. Do not copy deprecated September architecture assumptions into the current November project.
>
> **FIRST ACTIONS:** (1) report git status/commit and identify privacy-sensitive assets without exposing PHI; (2) inventory services, models, datasets, rights, dates and current scorecards; (3) rerun all current tests and reproduce heavy-workload timeouts; (4) issue a full capability matrix; (5) prioritize P0 concurrency and correctness failures; (6) create narrowly scoped patches with their regression tests.
>
> **IMPLEMENTATION CONTRACT:** Work through M0–M10 in dependency order with small reversible changes. No rewrites for cosmetic architecture uniformity. Keep native 2D/3D coordinate integrity, existing certified source links and historical records. Add bounded durable GPU/CPU queues, verified input contracts, fail-closed model registry, data leakage checking, model-specific evaluation and clinician-review provenance. Every module must work together through an actual upload-to-export path and support negative controls.
>
> **MEDICAL ACCURACY CONTRACT:** Do not set every model to 98/99%; improve models through independent, licensed, scientifically valid experiments. Record weak/failure results. Use task-specific preregistered metrics, patient-disjoint frozen test cohorts, calibrated uncertainty and confidence intervals. Never tune on exposed test labels, report-based pseudo-ground-truth or synthetic fixtures. Do not promote absent/unapproved models. Keep KiTS19 replacement, MedCAT concept linking, true longitudinal forecasting and patient-to-atlas L2/L3 gated until their evidence and permissions exist.
>
> **GPU/TRAINING CONTRACT:** The workstation has a prior three-crash hold. Run CPU-only structural, data and mocked tests while the hold persists. Do not start a GPU experiment without verified rights, explicit owner authorization and hardware safety review; the suggested 4 GiB/15-minute budget is not approval.
>
> **ACCEPTANCE:** Produce reproducible tests and evidence for each changed capability and full negative regression. No unsupported claim should leak through a UI badge, API JSON, chart, 3D marker, PDF or model report. Preserve all existing user records, audit trail, source checkpoints and guest isolation. At each completion stage write a concise structured handoff for Claude Code covering changed files, tests, real measured metrics, open blockers, rollback and a precise manual reproduction script.
>
> **STOP CONDITIONS:** Security/privacy violation, patient data cross-linking, lost source geometry, checksum mismatch, unclear training/weight rights, workstation instability, unavailable held-out reference cohort, uncontrolled concurrency, unverified model hallucination or request to push/deploy without approval. Document the reason and implement safe fallback without bypassing the gate.
>
> **FINAL REPORT:** A table of verified working capabilities, research-only capabilities, blocked capabilities, real metrics with cohort and CIs, engineering test evidence and exact next conditions for promotion. Do not describe blocked medical science as a software defect that can be resolved by code alone.

# Q. Copy-ready Claude Code independent review directive

> **ROLE:** Independent adversarial reviewer of MedTwin 2.0 and Codex's implementation. Do not assume prior agent test counts, screenshots or scorecards are correct. Do not push/deploy/alter production data. Review against the full master directive above.
>
> **INSPECTION:** For each Codex change, inspect the actual diff; identify misaligned contracts, patient leakage, imaging-source coordinate drift, data/version/rights mismatch, overfitting, metric manipulation, wrong task comparisons, invalid 3D transformation, fabricated certainty, uncontrolled GPU use, cross-patient contamination and lack of rollback.
>
> **REPRODUCTION:** Independently rerun the relevant backend/unit/integration/browser/contract checks. Reproduce the hardest reported concurrent workload and deliberate fault injections. Verify exact file/commit hashes and per-model model-card/dataset-card evidence. Do not count skipped or redundant tests as passed. Confirm privacy sanitation in logs and released artifacts.
>
> **SCIENTIFIC AUDIT:** Challenge the evaluation grain, denominators, ground truth, patient/site/temporal split, frozen thresholds, external representativeness, calibration, CIs, subgroup errors, source parity, OOD and abstention handling. Test whether a purported 98–99% score could come from negative-class imbalance, duplicated scans, leaked labels or test-tuned thresholds. Treat any original failed checkpoint or unsupported patient-specific anatomy/forecast claim as blocked absent genuine evidence.
>
> **DECISIONS:** Return `ACCEPT`, `REJECT`, `BLOCKED_PENDING_EVIDENCE` or `NEEDS_FIX`, with severity, exact file/line, reproduction and smallest correction. No rubber-stamp review and no rewriting established clinical limitations as success.
>
> **DONE:** Deliver a signed-off per-milestone checklist, adversarial test evidence, risk notes, unresolved external dependencies and a truthful full-system scorecard. Preserve owner's authorization boundary for commits/push/deploy.

## R. Definition of done by product layer

| Layer | Ready for research use when... | Never claim solely from this... |
|---|---|---|
| Frontend | Source and review state round-trip correctly; full E2E and negative controls pass | Clinical diagnosis accuracy |
| Backend | Versioned API, auth, durable jobs, privacy and recovery pass | Model applicability/accuracy |
| Data | Source rights, hashes, annotations and patient separation verified | Cross-site generalization |
| Classification | Independent targeted dataset, sensitivity/specificity/calibration measured | Overall 99% alone |
| Detection | Lesion-level reference and AP/recall/false positives measured | High image-level specificity alone |
| Segmentation | Per-class/lesion/volume metrics and real source geometry verified | Pretty mask overlay alone |
| ECG/EEG | Channel contract, patient-independent evaluation and specialist target verified | A readable waveform |
| Clinical NLP | Real independently annotated text and negation/entity/field evaluation | Two-concept example pack |
| L1 twin | Rights-cleared generic GLB with ontology and source mapping | Patient-specific anatomy |
| L2 twin | Independently annotated real registration with TRE/error thresholds | Synthetic phantom TRE |
| L3 forecast | Same-patient dated outcomes and external chronological test | Historical trend plot |
| Fusion | Paired same-patient cohort, calibrated unimodal comparators and true delta | Correlated source display |
| Clinical release | Intended use, independent clinical/regulatory/legal/security evidence | Successful software tests |

## S. Follow-through verification checklist

- [ ] Baseline exact commit, tests, failures and environment captured.
- [ ] Canonical service boundaries and asset rights mapped; no duplicate authoritative runtimes.
- [ ] Every model and anatomy capability has a checkable eligible/unavailable state.
- [ ] Actual upload → review → report/export works for licensed supported models and expected refusal cases.
- [ ] Concurrency, DB pool, worker queue, timeout and restart recovery measured under load.
- [ ] No cross-patient leakage, PHI logging, false medical scores, fake ROI/landmarks or synthetic diagnosis in real workflow.
- [ ] Dataset/weight terms bound to exact versions; commercial restrictions enforced.
- [ ] Kidney and every failed model retained with original metrics until independent evidence supports replacement.
- [ ] MedCAT disabled without a verified pack; correct NLP fallback and clear limitations.
- [ ] Native DICOM/NIfTI source-space geometry and mask fidelity tested; L1/L2/L3 levels clearly distinct.
- [ ] No unsupported image/ECG/EEG/fusion/forecast output presented as a diagnosis.
- [ ] Predefined per-task metrics, denominators, patient/site/temporal splits, confidence intervals and calibrations saved.
- [ ] Off-host recovery, release security review and privacy history remediation planned/tested as appropriate.
- [ ] Codex and Claude have produced independent evidence; no push/deploy without approval.

---

## Source documentation and background references

- Canonical repository: https://github.com/KarreJohnHyde/2027-project
- 13 Nov completion: https://github.com/KarreJohnHyde/2027-project/blob/main/docs/universal/COMPLETION_REPORT_2026-11-13.md
- 13 Nov expansion: https://github.com/KarreJohnHyde/2027-project/blob/main/docs/universal/EXPANSION_REPORT_2026-11-13.md
- India commercial release review: https://github.com/KarreJohnHyde/2027-project/blob/main/docs/deployment/INDIA_COMMERCIAL_RELEASE_REVIEW_2026-11-09.md
- STARD-AI: https://www.nature.com/articles/s41591-025-03953-8
- TRIPOD+AI: https://www.bmj.com/content/385/bmj-2023-078378
- IMDRF GMLP: https://www.imdrf.org/documents/good-machine-learning-practice-medical-device-development-guiding-principles
- MONAI Core: https://project-monai.github.io/core.html

**End of master directive.**
