# MedTwin 2.0 — As-Built Architecture & Runtime Truth (2026-11-24)

**Scope:** Software-only medical digital-twin **research prototype**. This document states what is actually built and observed in `D:\project` on branch `feature/medtwin-2-integration`, explicitly separating **`AS_BUILT`**, **`RESEARCH_ONLY`**, **`PARTIAL`**, **`PLANNED`**, **`BLOCKED`**, and **`UNVALIDATED`** components per V8 §7. It supersedes aspirational presentation diagrams wherever they conflict (see also [RUNTIME_GRAPH.md](RUNTIME_GRAPH.md), [SLIDE_CLAIMS_CHECK_2026-11-20.md](../presentation/SLIDE_CLAIMS_CHECK_2026-11-20.md), and [MODEL_DATASET_PRESERVATION_AUDIT.md](../recovery/MODEL_DATASET_PRESERVATION_AUDIT.md)).

---

## 1. Actual Runtime Topology (`AS_BUILT` / `RESEARCH_ONLY`)

```mermaid
flowchart LR
  UI["React 19 / TypeScript / Vite / Three.js\n(direct browser client; AS_BUILT)"] -->|"/api/v1 (same-origin, no separate API gateway)"| API["FastAPI (backend/app/main.py)\nAuth, Case RBAC, Validation, Audit, 10/10 UniqueViolation Guards (AS_BUILT)"]
  API --> DB[("SQLite local dev DB (backend/medtwin.db)\nPostgreSQL supported & index-verified via Docker\n(idx_audit_resource + idx_audit_details_case_id; PARTIAL)")]
  API --> STORE["Local managed filesystem (backend/uploads)\nSHA-256 content-addressed; optional encryption\n(no deployed S3/MinIO; PARTIAL)"]
  API --> QUEUE["Durable queued_jobs table\n(inline/worker execution, >= 1024 MiB admission,\nbounded integer result_ref run linkage; AS_BUILT)"]
  QUEUE --> DOC["Document / OCR / Rules / Optional WSL NLP\n(RapidOCR 3 ONNX sessions, clinical_rules_v1,\nWSL scispaCy/medSpaCy, RadGraph-XL; NO BERT, NO MedCAT pack)"]
  QUEUE --> ML["Research Inference Runtime (CPU/GPU, fail-closed gates)\n47 registry entries: 37/37 canonical SHA-256 intact,\n29 E2E_PASSED, 8 EVIDENCE_GATED, 5 ADAPTER_ONLY, 5 DEPENDENCY_BLOCKED (RESEARCH_ONLY)"]
  DOC --> DB
  ML --> DB
  DB --> REVIEW["Clinician Review, Corrections, Provenance & Export\n(original outputs immutable; browser-print PDF + hash-bound JSON snapshot)"]
  REVIEW --> TWIN["3D Digital Twin (Three.js + Blender-derived GLB)\n10 systems, 43 variants, 3,898 structures, 182 public GLBs, 6 .blend\n(L1_GENERIC_REFERENCE + native scan surfaces; L2/L3 UNVALIDATED)"]
```

---

## 2. Explicit Truth Corrections (`AS_BUILT` vs `PARTIAL` / `PLANNED` / `BLOCKED` / `UNVALIDATED`)

| Component / Claim | As-Built Reality in Repository (2026-11-24) | V8 §7 Status |
| --- | --- | --- |
| **Web Client & API Routing** | React 19 / TypeScript / Vite / Three.js (`161` `src/*.ts*`, `oxlint` `0` errors) calling FastAPI `/api/v1` directly (`204` `backend/app/*.py`). No separate Node/Kong/NGINX API gateway. | `AS_BUILT` (no separate gateway) |
| **Database & Provenance Indexing** | SQLAlchemy + migrations (`2026_11_24_001_audit_provenance_indexes` with composite `idx_audit_resource` + dialect-matched JSON expression index `idx_audit_details_case_id`), `10/10` `except IntegrityError` handlers guarded by PostgreSQL `23505` / SQLite `is_unique_violation`. Local runtime uses plaintext SQLite; isolated PG container (`127.0.0.1:55439`) stopped during active CPU training. | `AS_BUILT` (schema/indexes); `PARTIAL` (dev SQLite plaintext; prod PG not deployed) |
| **Job Queue & Abstention Linkage** | Durable `queued_jobs` with `result_ref` `{inference_run_id, run_status}` exact pointer resolution (`WP-V7-011`, `WP-V8-003` case/file/model boundary + claimed-run fallback + superseded-slice/upload guards) and redacted `last_error == "JOB_HANDLER_FAILED"`. | `AS_BUILT` |
| **Object Storage (S3/MinIO)** | Managed local filesystem (`backend/uploads`, `217` files, SHA-256 addressed, path-traversal hardened, optional encryption). No deployed S3/MinIO storage backend verified. | `PARTIAL` (local file store; S3/MinIO `PLANNED`) |
| **Clinical OCR, NLP & BERT** | Local `RapidOCR` (`rapidocr-onnxruntime 1.4.4`, 3 ONNX sessions `det`/`rec`/`cls`), `clinical_rules_v1`, WSL `scispaCy` (`en_ner_bc5cdr_md 0.5.4`), WSL `medSpaCy 1.3.1`, and `RadGraph-XL` verified on offline CPU synthetic fixtures. `clinical_bert.py` passes offline unit checks with zero standalone BERT weights/corpus; `medcat_adapter` stays `WEIGHTS_MISSING`; `BiomedCLIP` `KNOWN_UNAVAILABLE` under `transformers 5.22.2` + `open-clip-torch 3.2.0`. | `PARTIAL` / `RESEARCH_ONLY` (`UNVALIDATED` on clinical corpus; standalone BERT/MedCAT `BLOCKED`) |
| **ECG & EEG / EDF** | PTB-XL 12-lead ECG uses pure-NumPy `read_wfdb()` (`wfdb` package not required) and CSV validation; MIT-BIH beat classifier is `EVIDENCE_GATED` & training-blocked (`P1-L1`). `edf_reader.py` provides structural preview & de-id checks with zero trained EEG or CNN-LSTM models. | `RESEARCH_ONLY` (PTB-XL); `PARTIAL` / `NOT_IMPLEMENTED` (EEG classifier `PLANNED`) |
| **Dataset & Model Registry Integrity** | `tasks.json` (`83` entries: `40 VERIFIED_PRESENT`, `43 INTENTIONALLY_ABSENT` post-2026-11-06 cleanup, `_derived/datasets/rsna-ich-25d` `EMPTY_DEFERRED`); `models.json` (`47` entries: `37/37` canonical SHA-256 intact, `29 E2E_PASSED`, `8 EVIDENCE_GATED`, `5 ADAPTER_ONLY`, `5 DEPENDENCY_BLOCKED`); `544/544` `rights_registry` `REVIEW_REQUIRED` (`3` dataset & `1` model deltas). | `AS_BUILT` (registry/hashes); `BLOCKED` (rights review open) |
| **Live PACS / DICOMweb / LIS / HIS** | No live hospital, PACS, DICOMweb, EHR, or laboratory-system integration. File-based `.dcm`, `.hl7`, and FHIR `.json` imports exist locally. | `PLANNED` (file-based import only) |
| **Learned Longitudinal Forecasting** | No learned disease-progression forecasting model (`LONGITUDINAL_DATASET_UNAVAILABLE`). Only verified chronological measurement history and non-writing descriptive baseline backtests exist. | `PLANNED` / `BLOCKED` (descriptive trends `AS_BUILT`) |
| **3D Digital Twin & Registration** | `public/anatomy/manifest.json`: `10` systems, `43` variants, `3,898` atlas structures, `182` public `.glb` files, and `6` `.blend` source files (`L1_GENERIC_REFERENCE`, `CURATOR_PROPOSED_UNREVIEWED`). Native scan-space 3D surfaces render in scan coordinates; patient-to-atlas registration (`L2`) and future anatomy (`L3`) lack landmark TRE validation. | `AS_BUILT` (`L1` + native 3D); `UNVALIDATED` / `BLOCKED` (`L2`/`L3`) |
| **PDF / Report Export** | Hash-bound JSON exports and annotation snapshots (`medtwin.annotation-snapshot.v1`, `training_eligible: false`) exist on the backend; formatted PDF relies on browser print. | `PARTIAL` |
| **Continual Learning / Drift / Shadow** | Offline substrate (`ml_training/model_lifecycle.py`, `model_monitoring.py`) with `enabled=false`, `auto_promote=false`, `research_only=true`, zero serving imports, and 39 pinned privacy-limit tests (`L1–L9`). | `RESEARCH_ONLY` / `BLOCKED` (disabled by default; separate privacy review required) |
| **Hardware / IoT Feeds** | Strictly software-only platform; hardware acquisition routes retired (`HARDWARE_ACQUISITION_UNSUPPORTED`). | Out of scope (software-only by policy) |
| **Scientific Accuracy (>0.98 Aspiration)** | Immutable historical ledger: **`0 / 39`** held-out records meet `>= 0.98` (`37 TARGET_NOT_MET`, `1 NOT_COMPARABLE_TO_98_PERCENT`, `1 NO_METRICS_RECORDED`); **`0` clinically activated**. Unregistered `Polyp v2` (`0.8589` test Dice) and `Pancreas r1` (`0.6170`/`0.3373`) met predeclared research gates (`< 0.98`); `Kidney r2` is actively training on CPU (`epoch 29/50`). | `RESEARCH_ONLY` / `UNVALIDATED` |
| **Independent Security & External Review** | Self-review packages prepared (`artifacts/review-opus-2026-11-23/`); no independent clinical validation, penetration test, or off-host restore drill yet (`INDEPENDENT_REVIEW_PENDING`). | `BLOCKED` (`INDEPENDENT_REVIEW_PENDING`) |

---

## 3. Target Architecture (`PLANNED` / `BLOCKED` Until Explicitly Approved)

Aspirational architecture diagram items that remain **`PLANNED`** or **`BLOCKED`** (not built in runtime, not claimed as active):

- Separate API Gateway & managed PostgreSQL / Supabase deployment (`PLANNED`).
- S3 / MinIO object storage with verified presigned-URL expiry and off-host encrypted backup/restore drills (`PLANNED`).
- Standalone fine-tuned Clinical BERT NER (`ml_training/clinical_bert.py` ready; initial `BiomedNLP-BiomedBERT` candidate & annotated corpus approval-gated), licensed UMLS/SNOMED `MedCAT` pack (`BLOCKED`), and bounded TUH Abnormal EEG classifier (`PLANNED`).
- Live DICOMweb / PACS / HL7 / FHIR hospital endpoints (`PLANNED` — synthetic sandbox interfaces first, zero real hospital endpoints without authorization).
- Landmark-validated `L2`/`L3` 3D registration (`TRE` in mm `UNVALIDATED`) and multi-visit longitudinal forecasting (`BLOCKED` — `LONGITUDINAL_DATASET_UNAVAILABLE`).

---

## 4. Addendum, 5 December 2026: persistent hosted mode (LIVE-01)

This addendum does not change the dated tables above. It records what was added for hosted persistence since then.

| Component | Built and tested | Status |
| --- | --- | --- |
| Shared PostgreSQL | `DATABASE_URL` selects PostgreSQL. Start-up schema creation and migrations run under a session-level advisory lock. Each instance checks a pooled connection before use (`pool_pre_ping`). | `PARTIAL`: tested on a disposable local PostgreSQL 16.16 only; no hosted database configured |
| Durable upload copies | `app/services/object_store.py` writes every stored upload to a private Vercel Blob store (`BLOB_STORE_ID` or `BLOB_READ_WRITE_TOKEN`); an instance without the file fetches it. Stored uploads are AES-256-GCM encrypted with `MEDTWIN_STORAGE_KEYS`. | `PARTIAL`: tested with a file-backed stand-in for Blob; no real Blob store connected |
| Browser sessions | Database rows holding only a SHA-256 of the cookie value, so a session, its sign-out and its expiry apply on every instance that shares the database. | `AS_BUILT` (sign-out and expiry tested across separate API processes) |
| Download integrity | `upload_store.verified_stream` decrypts the whole stored file and compares its size and SHA-256 with the upload record before either download route (`/uploads/{id}/content`, patient portal) responds, then sends from the same open file. A missing or wrong key, a damaged file or a changed legacy file gets the generic 500 `INTERNAL_ERROR` and no byte of the file. A change written into the same file after the check is found only while sending. A damaged encrypted chunk ends the response at that chunk. Bytes appended to an encrypted file are found only after the last recorded byte has been sent. For a legacy plaintext file, growth ends the response before its last block, and a shorter file or a same-length change is found only after its last byte has been sent. | `AS_BUILT` (SQLite suite; portable PostgreSQL 16.16 with separate API processes on `deb2440e6e`, 76 passed, receipt `437a0a4a`) |
| Guest data retention | None. Guest accounts, cases and uploads are kept after the guest session ends. | Owner decision pending |

Evidence: `backend/tests/test_postgres_serverless_instances.py`, run with `scripts/portable_postgres_run.py`; the settings, limits and environment variables are in [VERCEL_SERVICES.md](../deployment/VERCEL_SERVICES.md). The public site still runs in demonstration mode (temporary storage per instance) until the owner approves and configures the hosted services. In that mode a guest session exists only in the database of the instance that created it. On 5 December 2026 a probe of the live site saw `/health` report different databases (one active case, then none) and the session check answer 401 `NO_SESSION` in 7 of 15 attempts after a successful guest sign-in.
