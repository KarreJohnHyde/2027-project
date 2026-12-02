# Current runtime and service ownership

Source: the dirty local feature checkout at HEAD `df8e8054b2fdac2687df85d5fe1acffe8d1993df`, updated 2026-11-18. This describes the existing application, not a proposed replacement gateway. Current local API/worker/web health and preservation are recorded in `docs/implementation/2026-11-18/CPU_MEMORY_ADMISSION.md`.

```mermaid
flowchart LR
  UI[React / Vite / Three.js] -->|same-origin /api/v1| API[FastAPI app.main]
  API --> AUTH[Session and case authorization]
  API --> DB[(SQLCipher SQLite or PostgreSQL)]
  API --> STORE[Encrypted original uploads and derived artifacts]
  API --> Q[Durable queued_jobs]
  Q --> DOC[Document worker selection]
  Q --> ML[Inference worker selection]
  DOC --> RULES[Signature checks / OCR / bounded rules / eligible NLP]
  ML --> GATE[Usage / source / task / checkpoint / quality gates]
  GATE --> MODEL[Existing local frozen models]
  DOC --> DB
  MODEL --> DB
  DB --> REVIEW[Evidence / corrections / review / exports]
  REVIEW --> UI
  UI --> L1[Generic anatomy and native source-space viewers]
```

| Boundary | Owner / implementation | Contract and failure behavior |
| --- | --- | --- |
| Browser | `src/App.tsx`, page/components, `src/lib` | Case-bound selection, upload/review/view/export; unsupported or unavailable outputs must remain explicit. Browser tests use disposable encrypted storage. |
| API | `backend/app/main.py`, `backend/app/routers` | Canonical `/api/v1`; validation, session/case authorization, audit and readiness. Local workspace-sharing configuration must be distinguished from a tenant-isolated deployment. |
| Durable jobs | `services/job_queue.py`, `app/worker.py`, `services/job_handlers.py` | Persisted queue, leases/heartbeats, cancellation, idempotency, retry ceilings and diagnostics. Inline and worker modes share atomic CPU/GPU quotas and dispatch-time memory admission. Deferrals retain queued jobs and attempts; authorized inline resume uses the same gates. Full mixed-workload capacity and physical process supervision remain unverified. |
| Document worker | `app.worker --workload documents` | Restricts job kinds and hides CUDA. Existing digital source ingestion is preserved. Native startup defaults and dispatch-time headroom checks are implemented; neither supplies a hard memory ceiling or OOM guarantee. Standard dev startup uses the durable worker; explicit `-NoWorker` selects inline mode. |
| Inference worker | `app.worker --workload inference` | Registered model handlers and source applicability gates; missing, rejected or failed-quality models must not silently substitute predictions. |
| Database | `app/database.py`, `app/migrations.py` | Configured SQLCipher/SQLite or PostgreSQL; bounded connection pools and additive migrations. The local development DB is currently plaintext SQLite, a release limitation. Real PostgreSQL smoke/concurrency/migration tests use an owned loopback-only disposable container. An encrypted local backup/restore rehearsal preserves original database values; off-host recovery remains open. |
| Source/artifact storage | `services/upload_store.py` and source-specific services | Original byte identity, encryption and derived layers. No real patient records are copied into this audit. Retention and independent off-host recovery remain release requirements. |
| Registry and rights | `model_registry/`, `dataset_registry/`, `rights_registry/` | Checkpoint bytes, declared inputs, original evaluations, rights restrictions and refusal states. A download or licence label alone cannot clear the master's exact-purpose rights review. |
| 2D/native 3D | Source viewers and native imaging routes | Predictions/corrections remain layers beside source bytes. Native patient masks are distinct from atlas registration. |
| Generic and registered anatomy | `services/registration_service.py`, `services/registration_authority.py`, `routers/anatomy.py` | Generic L1 preserved. M7 source blocks patient-to-atlas promotion without real independent references, separates bounded coordinate mathematics, retains case-scoped evaluation history and projects legacy L2/L3 claims as unvalidated L1. Source-native masks/surfaces stay separate. L3/future anatomy remains unvalidated. Development runtime activation is tracked in the M7 handoff. |
| Observability | Request context, job diagnostics, performance and DB-pool instrumentation | Request/run identities and duration/connection metrics; no PHI, source text, credentials or patient identifiers in external telemetry. |

The former device-producer router and UI have been removed from the canonical app; the old bridge command now refuses with `HARDWARE_ACQUISITION_UNSUPPORTED` before opening transport. Original implementation sources were preserved for rollback/audit. Uploaded digital ECG/EEG, recorded software replay and historical records remain available; the disposable browser suite verified digital playback and route retirement. No duplicate Base44/Floot application, cloud inference service or new Node gateway has been created.

Release remains a research prototype. Full resource envelopes, privacy/security approval and off-host recovery are not established by this diagram.
