# MedTwin 2.0 — Architecture & Failure Intelligence | Six Diagrams

**Source:** native FigJam export `MedTwin 2.0 — Architecture & Failure Intelligence _ Six Diagrams.jam`, exported 2026-12-05T05:09:34.161Z. [Board](https://www.figma.com/board/6hQENpIqPz6pl4TCPgSOr2). [Repository](https://github.com/KarreJohnHyde/2027-project).

This text reference reconstructs the six sections from decoded canvas labels and the previously authored board specification. It is not a lossless conversion of the editable canvas or independent verification of the code. Use the current repository, AGENTS.md, the engineering pack and approved protocols as authoritative execution constraints.

## 01 — Engineering review agenda

| Minutes | Topic | Output |
|---:|---|---|
| 10 | Scope and baseline | Commit, environment, research limits |
| 15 | Architecture walk-through | Inputs, runtime, AI, anatomy |
| 15 | Evidence review | CI, logs, registry, deleted files |
| 20 | Failure triage | Reproduction, impact, root cause |
| 20 | Remediation brainstorm | Prioritized fixes and validation |
| 10 | Decision and handoff | Owners, acceptance, retest |

Exit criteria: verified issue IDs, source references, next experiments, no unsupported clinical claims.

## 02 — Complete system flowchart

Original overview: 24 nodes, 320 × 160 px; coordinates local to the overview grid.

| ID | X | Y | Node |
|---|---:|---:|---|
| N-01 | 128 | 300 | External Research Resources |
| N-02 | 608 | 300 | Dataset Acquisition |
| N-03 | 1088 | 300 | Dataset Engineering |
| N-04 | 1568 | 300 | Model Training |
| N-05 | 2048 | 300 | Scientific Evaluation |
| N-06 | 2528 | 300 | Model Registry |
| N-07 | 128 | 560 | Medical File Inputs |
| N-08 | 608 | 560 | React Frontend |
| N-09 | 1088 | 560 | FastAPI and Security |
| N-10 | 1568 | 560 | Durable Job Queue |
| N-11 | 2048 | 560 | Worker and Model Dispatch |
| N-12 | 2528 | 560 | Medical AI Inference |
| N-13 | 128 | 820 | Blender and Anatomy Assets |
| N-14 | 608 | 820 | GLB and Three.js Studio |
| N-15 | 1088 | 820 | Laboratory and Historical Data |
| N-16 | 1568 | 820 | Multimodal Intelligence |
| N-17 | 2048 | 820 | Evidence and Findings |
| N-18 | 2528 | 820 | Human Review |
| N-19 | 128 | 1080 | Database and File Storage |
| N-20 | 608 | 1080 | Security and Governance |
| N-21 | 1088 | 1080 | Testing and DevOps |
| N-22 | 1568 | 1080 | Predictive Research |
| N-23 | 2048 | 1080 | Reports and Visualization |
| N-24 | 2528 | 1080 | Future Research Roadmap |

```mermaid
flowchart LR
 N01[External resources] --> N02[Acquire] --> N03[Engineer datasets] --> N04[Train] --> N05[Evaluate] --> N06[Registry]
 N07[Medical files] --> N08[React] --> N09[FastAPI + security] --> N10[Durable queue] --> N11[Dispatch] --> N12[Inference]
 N06 --> N11
 N12 --> N17[Evidence and findings]
 N13[Blender assets] --> N14[GLB + Three.js]
 N17 -->|association| N14
 N15[Lab and history] --> N16[Multimodal]
 N17 --> N16
 N16 --> N18[Human review]
 N17 --> N18
 N18 --> N23[Reports and visualization]
 N14 --> N23
 N15 -. research .-> N22[Predictive research]
 N22 -. conditional .-> N18
 N09 --> N19[(Database and storage)]
 N10 --> N19
 N17 --> N19
 N20[Governance] --> N09
 N21[Testing and DevOps] --> N05
 N05 -. target gaps .-> N24[Future roadmap]
```

### Expanded runtime gates

```mermaid
flowchart TD
 A{Input valid and case authorized?} -->|No| R[Structured refusal]
 A -->|Yes| B[Modality router]
 B --> C[CT MRI X-ray endoscopy angiography]
 B --> D[ECG EDF preview OCR rules lab CSV]
 C --> E{Checkpoint task and resources eligible?}
 D --> E
 E -->|No| F[Blocked deferred or refusal]
 E -->|Yes| G[Inference and postprocessing]
 G --> H[Source-linked evidence]
 H --> I[Human review]
 I --> J[2D L1 3D report]
```

### Failure intelligence loop

CI/runtime/test evidence → classify crash, bug, failed, missing, deleted, flagged → trace dependency impact → reproduce and isolate root cause → prioritize fix → targeted and regression verification → update ledger or reopen on failure.

Legend: blue input; violet data/registry; orange runtime; pink research AI; teal anatomy; yellow gates; red refusal; dashed gray proposed/unvalidated. Operational status requires current evidence.

## 03 — Architecture basics

Medical files and reports → validate, route, run eligible AI → source-linked findings → human correction and review → 2D overlays, L1 reference 3D, reports. Software-only research prototype, not an autonomous clinical diagnostic system. Reference anatomy is not patient-specific registration. Historical comparison is not validated forecasting. >98% is a research target.

## 04 — UML architecture (conceptual)

Component dependencies: research user uses React/Vite case workspace; frontend calls FastAPI `/api/v1`; API schedules durable queue and accesses DB/file store; queue dispatches worker; model/dataset/rights registry controls eligibility; worker supplies evidence service; evidence service persists results, supports anatomical association in Three.js and review/export. Three.js supplies visual context to review/export.

Domain relationships: user/identity owns case; case contains uploads; uploads are job inputs; jobs link to inference runs; model versions identify checkpoint and contract; runs produce findings/reviews; findings retain source references; audit events record review and case provenance. Extract exact table names, fields, class signatures and cardinalities from actual code and migrations; this is not an extracted schema.

## 05 — System intelligence mind map

- Data and rights: Kaggle, GitHub, manifests, leakage.
- Medical AI: CNN, U-Net, ECG, OCR, tabular.
- 3D anatomy: Blender, GLB, Three.js, L1/L2/L3.
- Full stack: React, API, DB, jobs, workers.
- Scientific assurance: Dice, F1, AP50, AUROC, calibration.
- System reliability: CI, crashes, bugs, missing/deleted code.
- Future research: fusion, registration, forecasting.

These are audit targets, not confirmed defects.

## 06 — Failure investigation brainstorm

| Observe | Investigate | Improve | Verify |
|---|---|---|---|
| Capture exception and stack trace | Check deleted/renamed files | Add negative input and recovery tests | Reproduce and retest on same baseline |
| Compare failed and last passing commit | Trace dependency and registry mismatch | Propose checkpoint and asset integrity gates | Record metric, CI result and reviewer |

Decision path: evidence → P0–P4 triage → issue ID → owner decision → authorized fix → targeted tests → full regression → verified closure. Unknown is not operational; intentional refusals are not automatically bugs. Do not infer live monitoring from a diagram.

## Claude Code usage

Read `AGENTS.md`, `CLAUDE.md` and `docs/claude-engineering/00_MASTER_DIRECTIVE.md`. Map each N-ID to actual source paths and tests, record gaps in the shared execution ledger, preserve existing work and execute eligible remediation. Never modify the registry to manufacture passing metrics or restore intentionally retired hardware functionality. Verify each conclusion against current code and approved evidence.
