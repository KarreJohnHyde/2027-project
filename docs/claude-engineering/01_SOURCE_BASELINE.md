# Source baseline and architecture truth

## Directly inspected sources (2026-12-05)
- GitHub `main`: commit `ce41ff486f72c827fe566550510e5a47547a1eec`, tree `0ae1b640816c6ade5226f70295bb2692c449e8ea`, committer date `2026-12-04T09:13:37Z`; recursive tree returned 2,115 entries, 1,996 blobs, not truncated. This is inventory coverage, not per-file source review. [Commit](https://github.com/KarreJohnHyde/2027-project/commit/ce41ff486f72c827fe566550510e5a47547a1eec).
- Read root `CLAUDE.md` (`@AGENTS.md`), `AGENTS.md`, `package.json`, `docker-compose.yml`, `docs/architecture/AS_BUILT_ARCHITECTURE.md`, `docs/architecture/RUNTIME_GRAPH.md`, `docs/implementation/META_AI_STATUS_2026-11-27.md`, `docs/implementation/LATEST_HANDOFF.md`, `docs/reviews/STRICT_TARGET_GATE_REVIEW_2026-11-26.md`, `docs/research/V9_MODEL_IMPROVEMENT_LEDGER.md` (selected sections), plus registry IDs from `model_registry/models.json`, `dataset_registry/tasks.json`, `rights_registry/resources.json`. Read full sources locally before edits. Do not assume historical source statuses still hold.
- Both supplied `.jam` exports were opened as ZIP archives; `canvas.fig` compressed payloads decoded and readable diagram strings extracted. Text-label extraction is not full binary graph/schema decoding; do not treat it as proof of implementation or exact edge topology. Export metadata: six-diagram board `2026-12-05T05:09:34.161Z`; offline blueprint `2026-12-05T05:10:01.938Z`. Six-diagram board [FigJam](https://www.figma.com/board/6hQENpIqPz6pl4TCPgSOr2).

## Six-diagram board mapping
Agenda (baseline, architecture, evidence, triage, remediation, handoff); N-01–24 overview; runtime gates/refusal; basic input/process/evidence/review/output; conceptual UML component and domain model; mind map (data/rights, AI, 3D, full stack, science, reliability, future); brainstorming (observe, investigate, improve, verify). UML is conceptual, extract exact relationships from code/migrations.

| Node | Responsibility | Runbook |
|---|---|---|
| N-01–03 | External resources / acquisition / data engineering | 06 |
| N-04–06 | Training / scientific evaluation / model registry | 07, 08, 13 |
| N-07–12 | Inputs / React / FastAPI / queue / worker / inference | 04, 05, 08–10 |
| N-13–14 | Blender / GLB / Three.js | 11 |
| N-15–18 | Lab history / multimodal / findings / review | 10, 12 |
| N-19–21 | Database / governance / testing & DevOps | 05, 14, 15 |
| N-22–24 | Predictive research / exports / future roadmap | 12, 16 |

## Offline Training, 3D Blender & Docker board: extracted anchors
- External corpora: RSNA ICH, Kvasir, ChestX-ray14, MURA, malaria, PAD-UFES, HC18, ARCADE; ACDC, BraTS, ISLES, KiTS19, TotalSegmentator, PTB-XL, EchoNet, nine UCI tasks. PyTorch, MONAI, nnU-Net, RapidOCR, scispaCy, medSpaCy, RadGraph-XL. Grouped splits, 77°C guard, resume v2. Diagram 83 dataset / 551 rights entries agrees with registry counts; it does not prove data available/approved.
- Diagram metrics: Polyp v2 Dice .8589; CXR Grad-CAM 26.4% vs 7.5% (verify comparator, endpoint and cohort; NOT lesion segmentation accuracy); Kidney r2 .9231/.5738; ECG demographic fusion +.0013 NS; BiomedBERT Phase 1 NCBI .777 and BC5CDR .817 (verify exact metric and split). Pancreas r1 .6170/.3373. Historical `0/39` meet >=.98; no clinical activation. Do not compare task metrics without matching protocol.
- Diagram assets: six Blender sources, 182 public GLBs, 43 variants, 10 systems, 146 organ profiles; L1 generic, native surfaces separate, L2/L3 blocked without registration evidence. These are labels / historical counts, not a fresh file inventory.
- Diagram runtime: upload PDF/DICOM/NIfTI/ECG/EEG/video/FHIR-HL7; RapidOCR three ONNX sessions and PHI masking; rule NLP, optional WSL adapters and opt-in BiomedBERT; META-01 OOD; persisted ABSTAIN; META-03 confidence kind/calibration unavailable; META-04/05 evidence alignment/fusion declines; historical biomarkers; META-10 forecast abstention `LONGITUDINAL_DATASET_UNAVAILABLE`; META-11 research lab; document review, report synchronization and browser QA. Verify exact API behavior per route; not every refusal is HTTP 400 and not every 500 is a defect without investigation.
- Diagram infrastructure: FastAPI :8000, Vite :8443, Docker/hardened worker split, SQLCipher/PostgreSQL, AES-256 upload encryption, rotating cookies, >=1024 MiB admission and exact result_ref. Compose actually defaults frontend host port 5173, container 8080; Vite preview port differs. Verify deployment profile, no hardcoded secrets.

## Source-reported state at this commit
`V9_MODEL_IMPROVEMENT_LEDGER.md` generated 2026-12-04: 60 entries (47 registered, 7 unregistered candidates, 6 queued/unbuilt); 0 meet strict >.98, 0 clinically activated. Status breakdown: 36 TARGET_NOT_MET, 6 INDEPENDENT_VALIDATION_PENDING, 6 BLOCKED_BY_DATA, 6 BLOCKED_BY_DEPENDENCY, 2 BLOCKED_BY_COMPUTE, 2 BLOCKED_BY_RIGHTS, 2 METRIC_NOT_COMPARABLE. Historical 0/39 immutable ledger. Reports 37 canonical checksums, 34 serving + 3 gated bundles loadable, 29 E2E + 8 gated contracts, 5 adapter-only + 5 dependency-blocked. Not newly executed here. Dataset task registry 83 entries; V9 describes 40 present / 43 intentionally absent; local truth may differ. Rights resources 551 records, approval must be checked individually; older doc's 544 is stale count, not automatically cleared. No newly executed model test or local checkpoint inspection in this pack.

## Architecture invariants
Browser React/TS/Vite/Tailwind/Three.js uses same-origin `/api/v1` to FastAPI; no separate active Node gateway. Queue inline/worker modes, model eligibility, immutable original bytes/results, source-linked evidence, review and exports. SQLCipher/SQLite and PostgreSQL supported; configuration is not deployment proof. L1 reference/native source-space distinct from L2 registration/L3 personalized anatomy. No trained EEG classifier established by EDF parsing; no learned multimodal gain or progression forecasting claimed without validation; no hardware, live hospital feeds or automatic clinical deployment. File import is not PACS integration. Browser-print PDF vs signed/hash-bound JSON: verify actual export contract, not diagram wording. Use current source to reconcile all these claims.
