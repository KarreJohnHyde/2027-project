# Development phases: implementation and reproduction

Date: 2026-11-17. This packet extends the [previous upgrade](../2026-11-16/ADVANCED_UPGRADE.md); it does not replace its evidence or historical reports. Read the [measured results and execution notes](MEASURED_RESULTS.md) and [machine receipt](EXECUTION.json) for verification.

## Delivered software

| Phase | Implementation | Boundary |
| --- | --- | --- |
| Performance and recovery | Bounded process-local stage/API p50/p95 timings, durable per-attempt job diagnostics, processing page, source-aware manual retries, separate document/inference worker profiles | Inclusive nested stage durations must not be added together. Recent process samples are not a deployment SLA. One inference consumer per GPU is the supported split-worker configuration. |
| Document validation | Original-versus-effective evidence inspector, source/page/coordinate deep links, strict gold-versus-prediction field evaluator, downloadable and persisted Validation Center results | Supplied personal reports are development regression inputs. Independent gold annotations have not been obtained. Synthetic perfect-score controls are arithmetic tests only. |
| Model candidates | Target-only model lookup while preserving activation checks, closed raster resources, bounded real-checkpoint benchmark, eight-role immutable candidate bundle with expected-manifest SHA verification | No new training, precision change, quantization, model promotion or clinical activation. Integrity checks do not validate a model's scientific claims. |
| Blender derivatives | Native Blender export, optional static PBR atlas baking, sampled bidirectional surface error, preview decimation, glTF validation, name/topology/source-bounds checks | Derivatives remain nonpublic. Morph/skin inputs refuse automatic LOD. Technical acceptance is not anatomical approval. |
| Device transport | Authenticated, case-scoped producer WebSocket, ACK pacing and bounded reconnecting NDJSON/optional serial bridge; finite samples, units, quality, sequence/clock/stale flags; bounded monitor | Opt-in, ephemeral, single API process. No connected manufacturer hardware, diagnostic ECG model, patient-specific deformation or durable physiological archive is asserted. |
| Deployment verification | Disposable PostgreSQL CI service, worker-backed Compose/proxy/WebSocket smoke, hosted-gate requirement | Current local Docker Linux engine and PostgreSQL test service were unavailable. Configuration is implemented; runtime execution remains unverified for this revision. |

## Processing and resource isolation

The `/processing` workspace shows case-scoped job state and inclusive attempt timings. `GET /api/v1/jobs/{id}/diagnostics` requires access to that case. `POST /api/v1/jobs/{id}/retry` requires write access, a failed/cancelled parent and a still-active same-case source. A repeated retry request returns the same child; retry that child explicitly for another attempt. Original attempts and evidence are retained. Diagnostics are fenced by attempt/lease ownership and cannot turn a successfully persisted computation into a failed job when optional timing storage fails.

Administrator Settings exposes `GET /api/v1/system/performance`. This uses at most 256 series and 256 recent samples per series; collection includes route templates, methods and status classes, never request bodies, concrete URLs or query strings. `Server-Timing` describes time to the response headers; middleware samples include response completion.

Select the ordinary worker profile **or** the split profile, according to available hardware:

```powershell
docker compose --profile split-workers config --quiet
docker compose --profile split-workers up --build
```

The document worker hides CUDA and defaults native thread pools to one thread. The inference worker accepts registered non-document jobs. The profiles set separate CPU/memory budgets. Do not run extra inference consumers against one GPU: the existing queue quota is not a distributed GPU resource allocator. Production keys, encrypted storage configuration and required release reviews remain necessary.

## Independent document-field benchmark

The Validation Center accepts the `medtwin.document-fields.v1` schema. The [gold](../../fixtures/document-fields-gold-v1.json) and [prediction](../../fixtures/document-fields-prediction-v1.json) examples contain synthetic controls only. POST multipart `gold` and `predictions` files to `/api/v1/evaluation/document-fields`, with `deidentified=true` and `independently_annotated=true`; attestations are declarations, not independently verified facts. Real references require declared reviewers distinct from the prediction producer.

Manifest source hashes, document pages, subject groups, sites and partitions must agree. Duplicate source bytes/field identities and subject leakage are rejected. External-test sites are separated from other partitions. Evaluation uses test/external-test documents only. Software screenshots cannot supply primary gold fields; predicted screenshot fields count as false positives. Values must be finite bounded decimal strings, pages strict integers, and optional boxes normalized and ordered.

Outputs include presence precision/recall, joint value/unit/operator/assertion/temporality precision/recall, matched-field accuracies, missed/extra fields and optional mean box IoU. Exact decimal comparison and unit spelling normalization do not invent medical unit conversions. Saved results contain aggregates and a manifest digest rather than patient prose or field values. Independence and clinical activation remain false in exported results. Confidence intervals and diagnostic accuracy are not fabricated from a small convenience sample.

```powershell
.venv\Scripts\python.exe scripts/evaluate_document_fields.py --gold docs/fixtures/document-fields-gold-v1.json --predictions docs/fixtures/document-fields-prediction-v1.json --output artifacts/NEW-document-field-control.json
```

Use a fresh output path. A clinician-approved, independently double-annotated, subject/site-disjoint corpus is the next external input. The provided files have already been inspected during development and cannot now be represented as an untouched holdout.

## Candidate model experiment

`scripts/benchmark_registered_model.py --help` documents the eligible two-dimensional research-model benchmark. It preserves rights/research activation and applicability gates, works offline, requires explicitly authorized applicable de-identified input, synchronizes CUDA, and reports verification, initialization/applicability, first prediction, warm p50/p95, observed RSS and CUDA allocation separately. The RSS sampler observes warm samples every 50 ms; this is not a system-wide continuous peak measurement. A single-image timing experiment cannot establish clinical accuracy or general model throughput.

`scripts/seal_model_candidate.py --help` seals weights, preprocessing, labels, thresholds, calibration, evaluation, split manifest and model card into a new nonpublic folder. Fixed relative artifact paths, before/after hashes and an externally retained expected bundle hash support reproducibility. Verification never edits the canonical registry or approves the artifact contents. Keep the expected hash separately from the bundle if tamper detection is needed. No cryptographic signer or independent reviewer is implied.

FP16/INT8/ONNX alternatives should be separate candidates with numerical parity, full holdout metrics and memory/latency evidence before any serving change. Those backend/precision experiments and new model training have not been executed in this phase.

## Native Blender derivative factory

```powershell
& 'C:\Program Files\Blender Foundation\Blender 5.2\blender.exe' --background --disable-autoexec --python-exit-code 1 --threads 2 SOURCE.blend --python scripts/blender_asset_build.py -- --output artifacts/NEW-derivative --local-processing-attested --preview-ratio .75 --maximum-relative-error .005
node tools/asset-pipeline/validate-derivative.mjs artifacts/NEW-derivative artifacts/NEW-acceptance.json
```

For supported opaque static, nonmetallic Principled/UV materials, add `--bake-static-pbr --atlas-size 1024`. This bakes base color, roughness and tangent normals into a shared atlas while retaining semantic mesh boundaries. Unsupported material graphs or deformable inputs refuse that operation. No draw-call improvement is inferred from material count alone.

The factory never saves source `.blend` files or writes public manifests. Standard GLBs must preserve triangle counts; preview GLBs must reduce or preserve them. Validator checks include glTF errors, mesh-name hashes, source GLTF Y-up metre bounds and sampled surface error. Sampling is not full Hausdorff analysis or anatomical validation. An anatomical reviewer must inspect external surfaces, labels, small structures and morph/skin correspondence before a derivative can be approved for publication. Source rights and clinical claims remain separate gates.

## NDJSON device bridge

Set `MEDTWIN_LIVE_SIGNAL_SINGLE_PROCESS=1` only on a single API-process deployment. Keep bearer credentials in `MEDTWIN_DEVICE_BEARER`; do not put them in URLs or shell arguments. The bridge accepts manufacturer-approved upstream NDJSON packets on standard input or, when `pyserial` is separately installed, `--serial-port`. It does not implement or certify a proprietary device protocol.

```powershell
.venv\Scripts\python.exe scripts/device_signal_bridge.py --base-url http://127.0.0.1:8000 --case-id CASE_ID --rate 250 --channels 'ECG I:mV' --maximum-packets 1000
```

Only loopback HTTP or remote HTTPS is accepted. Each NDJSON packet contains `sequence`, `device_time_s`, rectangular channel-major `samples`, and a quality declaration (`UNKNOWN`, `PASSED_DEVICE_CHECK`, `FAILED_DEVICE_CHECK`). No missing physiological values are synthesized. Use `--synthetic` for software fixtures. Packet duration is bounded to 0.1–2 seconds; each packet has at most four channels and 512 samples/channel, and the selected packet size must fit both constraints. Device sample rate is 1–1024 Hz. The CLI reports session ID and aggregate acknowledgements, never credentials or raw samples.

The transport expires sessions after five minutes, limits sessions/transports, authenticates with a one-time producer key plus bearer in the initial WebSocket frame, rechecks case permission on packets and ACKs each accepted sequence. The exact last packet can be retried idempotently after a lost ACK; conflicting/reordered sequences are rejected. Sequence gaps, clock skew and age are visible. Duplicate ACKs do not refresh sample freshness. The viewer keeps a bounded min/max envelope and marks stale data after two seconds; it does not extrapolate an ECG or drive clinical organ deformation.

Use the returned session ID in Multimodal Intelligence. Stopping monitoring and closing the producer session are separate actions. Multi-process or horizontal live transport requires a separately implemented authenticated broker and retention policy; do not enable this process-local implementation across unrelated API workers.

## Verification and remaining development

The execution receipt records actual source snapshots, test exits, supplied-file regression, native Blender outputs and measured model timing. Failed attempts remain retained. The previous report's WebGL batching measurements remain historical; current candidate Blender assets are not silently promoted into the public viewer, and new draw-call/frame-time improvements are not claimed without an actual viewport measurement.

The next gates are independent document/model labels and clinical review, connected-device protocol validation, anatomical approval for accepted static derivatives, corrective review of rejected deformable exports, and hosted PostgreSQL/Compose/recovery evidence. Repository-history PHI cleanup and owner license/rights decisions remain release blockers. No history rewrite, publication, production deployment or clinical activation was performed.
