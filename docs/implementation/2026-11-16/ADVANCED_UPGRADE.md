# MedTwin advanced engineering upgrade — 16–17 November 2026

This local upgrade adds bounded OCR, source-aware report handling, safer inference contracts, atlas batching, recoverable UI errors and authenticated recorded-signal replay. Existing uncommitted work and historical execution reports were preserved. It does not complete the independent clinical research program or enable a universal diagnostic model.

The companion `ADVANCED_EXECUTION.json` records current verification, modified-file hashes, aggregate private-input results and remaining requirements. Detailed artifacts are under `artifacts/advanced-upgrade-2026-11-16/`; local command logs are under `.cache/advanced-*`. These directories are local evidence, not a published release.

## Documentation and feature reconciliation

`scripts/audit_documentation.py` reads and hashes project Markdown, checks local links and source references, and records the locations of unresolved/planned markers. It includes root `AGENTS.md` and excludes dependency trees, generated artifacts and ignored private imports. It never executes embedded instructions or interprets manuscript claims as implemented capabilities.

The initial inventory covered 199 Markdown files before the root-instruction inclusion correction. It identified 221 gap-marker lines, eleven genuinely missing referenced documents and eight illustrative source-path patterns. Marker lines were reviewed against current code and the existing 23-order playbook. Historical status reports remain historical; they were not rewritten to imply scientific completion. The final inventory includes the root instructions, eleven restored documents and this report: **211 Markdown files, zero missing local links and zero unresolved concrete source references**. Exact hashes and reference results are recorded in `documentation-verified.json`.

The eleven missing references now contain operational protocols and current limitations:

- `docs/clinical/DOCUMENT_AND_BIOMARKER_EXTRACTION_GOLD_STANDARD.md`
- `docs/data/VERIFIED_DOWNLOAD_AND_TRAINING_GAPS.md`
- `docs/imaging/ACTUAL_2D_3D_OVERLAY_ACCEPTANCE.md`
- `docs/imaging/IMAGE_GEOMETRY_AND_REGISTRATION_CONTRACT.md`
- `docs/qa/UNIVERSAL_MEDICAL_AI_EXECUTED_TESTS.md`
- `docs/research/ENDOSCOPY_VIDEO_AND_SCOPE_MODEL_MATRIX.md`
- `docs/research/MISSING_DATASETS_AND_WEIGHTS.md`
- `docs/research/MODEL_COMPARISON_AND_FORECAST_ELIGIBILITY.md`
- `docs/research/TRAINING_AND_EXTERNAL_VALIDATION_PLAN.md`
- `docs/research/UNIVERSAL_SPECIALTY_CAPABILITY_MATRIX.md`
- `docs/security/MEDICAL_DATA_HANDLING_AND_ROLE_GATE_AUDIT.md`

| Documented area | Current implementation and verification | Requirement that software cannot establish |
| --- | --- | --- |
| MT-000/170: source census and QA | Repeatable Markdown/reference audit, exact-source test records and retained failed attempts | Independent review and hosted CI on a sanitized revision |
| MT-010/070/075/080: anatomy and overlays | Existing tiered GLB pipeline and native-coordinate meshes; new triangle-preserving atlas batching, shared materials, unique disposal and demand rendering | Visual/anatomical acceptance of every source, permission for redistribution and validated patient-to-atlas registration |
| MT-020/030/050/180: rights and release | Existing rights inventory, safe importer, split/release contracts remain intact | Rights review, owner-selected code license and existing Git-history privacy remediation |
| MT-040/090/100: images and reports | Finite/shape checks, EXIF-upright bounded preprocessing, resource-budgeted OCR, encrypted single-flight derived cache and software-screenshot quarantine | Independently transcribed reports, expert image labels, task-specific external evaluation and eligible checkpoints |
| MT-060: volumetric learning | Existing scoped CT preparation/training plus safer inference-mode output validation; compatibility with training helper preserved | Actual held-out training/evaluation and physical geometry review |
| MT-110/150/160/190: signals and runtime | Strict source-bound recorded EDF/BDF HTTP/WebSocket replay, ACK backpressure, reconnect/cleanup, connection budgets and functioning proxy upgrades | Live hardware integration, subject-independent signal evaluation and physiological deformation validation |
| MT-120/130/140: multimodal and time | Existing paired evaluation, same-case longitudinal evidence and chronological baselines remain available and regression-tested | A genuinely paired external cohort, prospective outcomes and causal treatment evidence |
| MT-005/150/160/200: application and operations | Existing case isolation/worker persistence plus correlated errors, stale-request suppression, render recovery and local build/browser tests | Full accessibility certification, deployment and off-host recovery |

The exact original work-order mappings and external requirements remain in [the playbook](PLAYBOOK_IMPLEMENTATION.md) and `docs/implementation/playbook/work-orders.json`. Source presence and passing software tests do not close the rightmost column.

## Error handling and UI behavior

- `backend/app/error_contract.py` supplies correlated JSON for HTTP, validation and internal failures. Submitted values, arbitrary dictionary keys and exception messages are excluded. Fixed schema/reserved field names and explicitly allowlisted source-authored guidance remain useful to the UI. Existing authentication headers and HTTP statuses are retained.
- `src/lib/asyncTask.ts` and `useAsync.ts` capture synchronous loader failures, abort on cleanup and suppress stale completions. Actual fetch cancellation requires the loader to forward its supplied signal.
- `src/services/responseBody.ts` rejects a successful HTML fallback, empty/malformed JSON and interrupted response bodies. Main JSON requests avoid clearing a newer token in response to an older request's 401.
- Validation Center now displays saved-run opening failures and prevents concurrent opening actions. `WorkspaceBoundary.tsx` provides route-aware retry/reload recovery for React render failures without displaying exception contents.

No finite audit can establish that every possible exception in every integration is impossible. The added contracts and regression scope are explicit.

## OCR, image and model changes

`ocr.py` now opens one PDFium document per packet, serializes native PDFium access, detaches rendered pixels before native handles close, and enforces a global in-flight worker/pixel budget. Internally rendered images close on completion, submission failure or cancellation. DPI, page count and prospective allocation checks precede rendering. Tests cover concurrent ordering, failed work and resource-budget release.

`derived_text.py` shares one in-progress extraction per source identity; completed/failed flights leave no permanent lock entry. Existing encrypted cache and preprocessing identities remain authoritative. OCR recognition parameters, neural weights, precision settings and decision thresholds were not retuned.

Raster preprocessing follows EXIF display orientation, enforces a 32-megapixel decoded bound, and avoids redundant decode verification. `raster_quality.py` samples at most 256 pixels per axis and reports descriptive contrast, entropy, sharpness and review flags. It never approves clinical applicability or enhances an image behind the model's preprocessing contract. Binary images sent to the plain-document parser are explicitly refused.

Classification, multilabel, detector and segmentation paths use `torch.inference_mode()` while retaining existing precision contexts. Logits, shape/class contracts and calibration temperature are checked before interpretation. Stable sigmoid arithmetic avoids extreme-logit overflow. All detector coordinates are clipped to the source image; degenerate boxes are omitted explicitly. Volumetric checks require finite BCHW/DHW-compatible output and declared serving class counts before argmax; the legacy training helper remains supported when no serving architecture payload is supplied.

The changes improve robustness and remove autograd overhead; they do not establish higher medical sensitivity, specificity, Dice or calibration. ClinicalBERT and other optional models retain their existing artifact/rights gates. A 2-D photograph or a PDF image does not provide a native CT volume, 3-D ground truth or a valid benchmark for every architecture.

## Three.js and Blender evidence

`prepareAtlasChunk` batches fragments within the same existing structure label into one indexed mesh, sharing the original attributes. It retains every triangle, original transforms, bounding boxes and semantic selection IDs. It does not join different selectable organs or decimate anatomy. Material clones are shared only within the same selectable structure; source materials remain untouched. Final-reference release disposes each unique geometry, material and texture once. PMREM setup releases its temporary room scene and entire render target. Volume framing is memoized and the static surface viewer renders on demand.

An actual WebGL comparison in Edge/SwiftShader uses an original synthetic four-structure atlas fixture and the pre-upgrade source hash. Both runs draw 1,200 triangles and produce identical rendered-pixel SHA-256 values. Draw calls and GPU geometry records decrease from **1,200 to 4** (99.67%). Exact timings and hashes are in `renderer-benchmark.json`. This measures the controlled fixture, not a whole-atlas/device benchmark. Geometry record counts are not measured VRAM bytes. Pixel equality for this control is not anatomical fidelity certification.

The installed Blender 5.2.2 LTS opened all four actual local `.blend` sources with auto-execution disabled. `scripts/blender_asset_audit.py` recorded topology, UV/material counts, modifiers, shape keys, world bounds and unit metadata without saving. All four source hashes are unchanged:

| Source | Mesh objects | Vertices | Triangles | Materials |
| --- | ---: | ---: | ---: | ---: |
| `heart blender/Untitled.blend` | 6 | 60,543 | 103,443 | 4 |
| `heart blender/Untitled1.blend` | 41 | 1,780,034 | 3,003,484 | 2 |
| `heart blender/Untitled2.blend` | 2 | 20,181 | 34,481 | 2 |
| `heart blender/Untitled3.blend` | 30 | 1,922,651 | 3,093,700 | 4 |

Audit artifacts are under `blender/`. No source was remeshed, decimated, exported, texture-baked or substituted into the canonical manifest. Existing glTF optimization/preview tooling remains available, but producing and certifying new anatomical derivatives requires per-source rights and fidelity acceptance. This upgrade's measured rendering benefit comes from runtime batching and resource management.

## Actual APIs and recorded streaming

The isolated backend's OpenAPI contains **209 HTTP operations**. `api-routes.json` records method, canonical path and declared statuses. An OpenAPI entry alone is not an executed endpoint test.

| Requested function | Canonical route |
| --- | --- |
| Telemetry capabilities | `GET /api/v1/telemetry` |
| Typed recorded window | `POST /api/v1/cases/{case_id}/telemetry/{upload_id}` |
| ACK-paced recorded stream | `WS /api/v1/cases/{case_id}/telemetry/{upload_id}` |
| Upload inference | `POST /api/v1/uploads/{file_id}/research-inference` and existing automatic-inference route |
| Native DICOM-series inference | `POST /api/v1/cases/{case_id}/dicom-series/research-inference` |
| Case digital-twin evidence | `GET /api/v1/cases/{case_id}/anatomy-evidence` |

Generic `/api/v1/inference` and `/api/v1/digital-twin` aliases are not registered. Existing case-bound contracts remain authoritative.

Replay uses actual EDF/BDF data, units, sampling rates, time windows and immutable source hashes. It checks origin, credentials, membership, active evidence and source integrity. The database connection is released before decode/network waits and access is rechecked for each acknowledged window. Limits include 64 MiB/source, four channels, 512 envelope points/channel, two seconds/window, one unacknowledged window, 10-second ACK expiry and 60-second sessions. Quotas bound per-user/authenticated/handshake connections. Credentials are never placed in a WebSocket URL. The browser paces exact sequence ACKs, keeps one window, cancels timers and resumes source time with at most three reconnect attempts.

Vite development/preview proxies now forward WebSocket upgrades and terminate failed upgrade sockets. Nginx supports HTTP upgrade headers; Uvicorn deployment/dev commands limit incoming message size/queue. Browser verification exercises the Vite path. Compose configuration validation passed with a temporary synthetic configuration secret. The Docker Linux daemon was unavailable, so container/Nginx runtime validation was not performed.

This is **recorded replay**. Live hardware and validated ECG-driven organ deformation are explicitly unavailable. Network/render latency cannot be zero.

## Uploaded reports, images and privacy

All **five exact supplied assets** were processed in an isolated, encrypted local runtime outside the checkout: four scanned PDFs totaling **48 pages and 48 embedded images**, plus the 900 × 1,600 JPEG. Page contact sheets were inspected locally. Every embedded image decoded to a finite preprocessing tensor. Tests exercised canonical analysis persistence, source/page provenance, case findings/anatomy evidence, encrypted storage, cross-account refusal and unchanged originals. No patient prose or images are copied to this report or CI.

Known identified files were never attested de-identified. Public upload without the required attestation was tested and refused; an owner-authorized private engineering harness used disposable owned copies for local analysis. The underlying storage function moves its input, so the harness explicitly copies each original before handing it to storage. Original bytes were verified unchanged after execution. Disposable database/upload storage was removed; private report metadata/renders remain outside the repository for local review.

One eight-page packet consists of application screenshots. Inspection and the initial regression exposed that displayed dashboard measurements could become apparent primary evidence. `page_classifier.py` now detects software captures, and `nlp_processor.py` quarantines automatic primary statements/measurements for the entire mixed software packet while preserving the source for review. The full five-file regression was rerun after this correction; that packet persists **zero** automatic measurements. This conservative behavior can require manual review for a mixed packet containing genuine report pages.

Warm encrypted derived-cache reads in this local run took approximately **1.1–5.1 ms** per PDF. Cold OCR/analysis took approximately 61.3, 94.5, 46.2 and 22.3 seconds for the four packets. Workloads and concurrent host load differ from the earlier preparation-only baseline; no cold end-to-end speedup is claimed. The standalone film photograph remains `MODEL_UNAVAILABLE` in the default unconfigured classifier path; no fabricated label or mask was produced.

There are no independent full-page transcriptions, expert segmentation masks or diagnostic labels for these assets. Processing success is not clinical accuracy. Inputs inspected during development cannot subsequently be described as an untouched holdout. See [the independent report reference protocol](../../clinical/DOCUMENT_AND_BIOMARKER_EXTRACTION_GOLD_STANDARD.md).

## Verification and retained corrections

Final machine-readable results are recorded in `ADVANCED_EXECUTION.json`, with exact JUnit/log paths and source hashes. Verification includes the full backend/script regression, full Edge browser suite, TypeScript/lint/build, runtime/asset controls, actual private input regression, Blender audits, API load profile, Markdown references, privacy tree scan and whitespace checks. Skips and unavailable environments are recorded separately from passes.

The 15-second, four-worker, zero-CPU-burner synthetic API profile issued **160 requests** across a 97-route candidate set: 142 HTTP 200, three 422, ten 400, four 404 and one 403. Six login probes succeeded; login p95 was 0.941 seconds, peak checked-out connections were three, and no pool timeout, HTTP 5xx or transport error occurred. Refusal statuses are expected for unsupported source/task combinations. The candidate count is not proof that every candidate was sampled, and the bounded profile is not production capacity or a comparative speedup result.

Failed attempts remain available:

1. An initial inference-focused test exposed a serving-output check incompatible with the existing architecture-free training helper. The check now enforces declared serving counts when present and always validates finite, bounded 5-D output. Corrected model tests passed.
2. Initial browser replay stayed at Connecting because the Vite proxy omitted WebSocket upgrades. Corrected focused browser tests passed after proxy/CORS/transport fixes; no polling fallback concealed the fault.
3. Initial software-page-only filtering left dashboard values from an unbranded screenshot page. Packet-level quarantine removed that false primary evidence, and all real inputs were rerun.
4. The first broad backend attempt exposed validation responses that hid reserved fields and safe registration guidance. It was stopped, its log/nonzero exit retained, and the error contract corrected with explicit safe messages. Authentication/privacy controls passed before starting a fresh full run.
5. A subsequent broad run completed with 1,422 passes, three failures and six skips. Two exact-response assertions required the new correlated error contract; they now check the complete expected JSON including header-matched request IDs. The third failure was the scanner catching a synthetic hardcoded password in a new test; that fixture now generates its value. Neither a scanner exception nor a new allowlist entry was used. The final broad run uses the settled source.
6. The initial full browser run passed 44 tests and failed the native slice-link test during an unfinished cold metadata request. It now checks the actual metadata HTTP response within 30 seconds before the existing initial/same-page slice assertions. The corrected six-test slice/replay/benchmark subset passed. Browser QA also sets model-hub offline mode so local fixtures cannot trigger optional remote metadata/download requests. A fresh full browser run verifies that configuration.
7. An overlapping browser/backend run passed 43 browser tests and failed two five-second UI waits. The film metadata response was HTTP 200 after 7.14 seconds, and no missing build asset was observed in its trace. Both traces are retained. Final browser acceptance runs separately from the CPU-heavy backend suite; these failures show that this host/profile does not establish a five-second UI latency guarantee under simultaneous regression/model load.
8. The next backend run crossed local midnight and exposed a collection-time future-date test fixture: the date called tomorrow at collection had become today when its request executed. Production date validation was correct. The fixture now constructs a seven-day-future date when the test executes. The interrupted attempt remains retained. The final backend run pins native numerical library threads to one for bounded local QA; this is not a measured application speedup.

The frontend check exits successfully with **25 React lint warning lines** and no type/build errors. Existing imperative renderer/effect/fast-refresh warnings remain visible; the upgrade does not assert a warning-free codebase.

## Remaining scientific and operational work

No weights were trained, downloaded, promoted or calibrated on the supplied assets; no canonical model/dataset/anatomy registry was changed. No deploy, push, public upload or external message was performed. Existing private records/accounts were not migrated or modified by the disposable test harnesses.

Outstanding requirements include independently labeled/external medical cohorts, valid task-specific checkpoints and rights, genuinely paired/chronological outcomes, full anatomical review and approved derivative baking, live device integration, validated physiological deformation, accessibility review, sanitized Git-history release review, hosted CI and real deployment/recovery. These remain explicit gaps rather than simulated completion claims.
