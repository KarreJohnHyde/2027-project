# MedTwin 2.0 — Offline Training, 3D Blender & Docker Blueprint

**Source:** native FigJam export `MedTwin 2.0 — Offline Training, 3D Blender & Docker Blueprint.jam`, exported 2026-12-05T05:10:01.938Z. [Repository](https://github.com/KarreJohnHyde/2027-project).

This is a readable transcription and grouping of the decoded diagram labels, not a lossless native-canvas export. Exact graph edge topology was not decoded. All counts, results, versions, feature labels and claims below describe the board snapshot, not a fresh test of the system. Resolve discrepancies using actual current code, registries, handoffs and approved protocols before changing anything.

## 1 — Kaggle, public datasets and GitHub stack

- Public 2D: RSNA ICH, Kvasir, ChestX-ray14, MURA, Malaria, PAD-UFES, HC18, ARCADE.
- 3D, echo, ECG and tabular: ACDC, BraTS, ISLES, KiTS19, TotalSegmentator, PTB-XL, EchoNet, nine UCI corpora.
- Diagram adapter labels: PyTorch 2.14, MONAI 1.6.1, nnU-Net v2, RapidOCR, scispaCy, medSpaCy, RadGraph-XL. Verify actual installed versions and eligibility.
- Dataset registry: 83 entries; rights registry: 551 entries. Counts are not acquisition or permission receipts.

## 2 — 2D and 3D training, held-out test and findings

Grouped splits, 77°C GPU guard and resume v2; use actual approved guard settings and experiment budgets. Authorized development split → candidate training → held-out evaluation only when approved → strict gate (>0.98) and META-09 governance snapshot.

| Diagram result | Recorded value | Caution |
|---|---|---|
| Polyp v2 Dice | 0.8589 | Candidate, verify split and checkpoint |
| CXR Grad-CAM comparison | 26.4% vs 7.5% | Verify endpoint; not lesion-mask accuracy |
| Kidney r2 | 0.9231 kidney / 0.5738 tumour Dice | Candidate, verify cohort and protocol |
| Pancreas r1 | 0.6170 / 0.3373 Dice | Candidate, verify cohort and protocol |
| ECG demographic fusion | +0.0013, NS | No demonstrated significant gain |
| BiomedBERT Phase 1 | NCBI 0.777; BC5CDR 0.817 | Verify metric, partition and provenance |
| Historical ledger | 0 of 39 meet >=0.98; 0 clinically activated | Historical snapshot, not latest strict ledger |

## 3 — 3D Blender to WebGL assets

Diagram labels: six Blender sources, `inspect_blend.py`, `export_blend_to_glb.py`; 182 public GLBs, 43 variants, 10 systems and 146 organ profiles. Verify local assets, licenses, hashes and manifest counts. L1 generic active; L2/L3 patient registration blocked absent appropriate independent evidence. Native scan-space surfaces remain distinct from atlas registration. Proposed pipeline: approved source → Blender preparation → geometry validation → GLB export → manifest → Three.js → reviewed anatomical association.

## 4 — Docker and security infrastructure

Docker Compose / hardened stack; FastAPI :8000, Vite :8443 (diagram preview label, verify actual port for each profile); worker split. SQLCipher/PostgreSQL (diagram label 553 tests, verify exact suite and revision); AES-256 vault, rotating cookies. Durable `queued_jobs`, >=1024 MiB admission, `result_ref` linkage. Do not equate configured encryption, test results or Docker profiles with deployed production security. Verify current compose defaults and resource guard before execution.

## 5 — Case upload, RapidOCR, privacy and clinical NLP

Multimodal file upload: PDF, DICOM, NIfTI, ECG, EEG, video, FHIR/HL7. RapidOCR (three ONNX sessions) and `PHI_PATTERNS` masking (`REDACTED_NAME`, `REDACTED_DOB`). `clinical_rules_v1`, WSL scispaCy/medSpaCy, RadGraph-XL and opt-in BiomedBERT. Verify actual format support, dependencies and extraction accuracy. EDF preview is not trained EEG classification. Never export private medical records or credentials.

## 6 — Model router, OOD gates and multimodal inference

META-01 router and OOD gate → eligible input → eligible model; OOD/corrupt input → persisted ABSTAIN InferenceRun. Board states "HTTP 400, Never 500" for its refusal branch; verify route-specific status contracts, distinguish intentional refusals from genuine server failures.

2D classifiers/detectors/Grad-CAM, video temporal smoothing, TotalSegmentator 117, ECG/UCI. META-03 confidence contract: raw score kind; calibration unavailable according to board. Verify approved model-specific calibration artifacts before claiming calibrated serving.

## 7 — Evidence graph, biomarkers and future forecasting

META-04/05 evidence graph and concordant/conflicting alignment; fusion declines when unsupported. Longitudinal biomarkers: CKD-EPI eGFR, OLS 95% CI, Theil-Sen, Mann-Kendall. META-10 forecasting gate; `LONGITUDINAL_DATASET_UNAVAILABLE` abstention, no invented curves. META-11 research lab: adjudicated contours, absolute SMD <0.1, signed ZIPs, trial diagnostics, withheld disclosure. Verify the implemented calculation and assumptions, cohort eligibility and privacy boundaries; balance alone does not establish causality. No validated cohort means no unsupported forecasting claims.

## 8 — 3D digital twin, clinician review and live QA

Interactive 3D Anatomy Studio (10 systems, clipping planes, native surfaces); clinician verification (`/documents/verify`) and immutable review overlays; ReportsPage live sync (10s), signed JSON/PDF and 18-route Playwright QA are diagram labels. Reconcile actual export format (browser-print PDF vs hash-bound JSON), polling and current browser coverage. Do not invent clinical approval.

## Model group inventory from diagram

| Group | Diagram labels |
|---|---|
| A — 16 2D vision models + Polyp v2 | 8 image classifiers: Kvasir-v2, GastroVision, C-NMC, MURA, PAD-UFES ×2, Malaria, Fetal Planes; 2 multilabel: CXR DenseNet-121 18-class, RSNA ICH 5-subtype; 3 Faster R-CNN: coronary stenosis, kidney stone CT, bone fracture; 3 segmenters: SYNTAX, HC18, Kvasir-SEG |
| B — 10 3D, video and ECG models + candidates | 6 segmenters: ACDC, TotalSegmentator 117, Stroke, Glioma, KiTS19, Hippocampus; kidney r2 and pancreas r1 candidates; EchoNet r2plus1d EF, PTB-XL baseline/fusion, MIT-BIH 1D-CNN |
| C — 21 tabular, survival, NLP/adapters + BiomedBERT | 9 UCI tabular, 2 Cox survival (heart failure, Mayo PBC), board's 6 clinical NLP and 4 frameworks/adapters, 4 BiomedBERT Phase 1 probes (NCBI, BC5CDR, BioScope cues/scope) |

The group labels are not authoritative serving counts. Reconcile all 47 registered IDs and the 60-entry V9 ledger, including unavailable and experimental candidates; see `docs/claude-engineering/17_REGISTRY_INVENTORIES.md`.

## META-AI runtime and strict gate

Board labels: live META-01 Router, 03 Confidence, 04/05 Alignment, 06 Copilot, 10 Forecast Abstain, 11 Balance; read-only/opt-in META-08 BiomedBERT (off), META-09 governance snapshot (auto-promote false). META-01–14 coverage must be audited across code, tests, runtime, API, UI, independent scientific evidence and approvals. Do not assume a diagram's "live" label proves integration. The strict target is >0.98 for applicable higher-is-better metrics; task-specific thresholds for errors and coverage apply. Refer to the approved protocols, not a blanket accuracy claim.

## Claude Code execution reference

Use the existing engineering pack, particularly runbooks 06–13 and 15. Reconcile datasets, checkpoint hashes, rights and approved training protocols; verify active processes, host headroom and resume state; preserve canonical artifacts; implement authorized fixes and eligible training work; record independent evaluation and regressions; update evidence and architecture. Do not launch unapproved training, open sealed cohorts, promote unvalidated models or publish restricted data. The diagram is a requirements and investigation reference, not permission to bypass any gate.
