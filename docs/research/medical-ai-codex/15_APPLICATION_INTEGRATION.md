# Frontend, backend, research UI and full-stack integration

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Execute
Wire qualified capabilities through React/TypeScript/Vite/Three.js and FastAPI using existing typed contracts. Preserve upload validation, case RBAC, versioning, source evidence, review and export. Expose available, partial, gated, unsupported and unvalidated states; no mock success. Test UI/UX, accessibility, responsiveness, keyboard interaction, error states, stale requests and cross-guest isolation. Maintain clinical-research disclaimers and visible data provenance. Use existing components rather than unnecessary redesign. Run focused browser workflows after backend tests.

## Done when
Each changed capability is exercised via actual API and browser paths, including missing models/rights and failure cases. Exact commit and environment recorded. Public readiness is independently gated.

## Source directive scope (transcript lines 1036–1074)

### WORK PACKAGE 09 — COMPLETE FRONTEND AND BACKEND INTEGRATION

Ensure each qualified capability is integrated into the actual application, not merely implemented as an isolated Python script.

Connect:

- Upload and validation.

- Model routing.

- Medical report reader.

- Model inference.

- Findings and source evidence.

- 2D scan viewer.

- 3D anatomical viewer.

- Evidence alignment.

- Historical Comparison.

- Forecast supervision.

- Research forecasting.

- Model evaluation dashboard.

- Research Lab.

- Report export.

- Clearly expose implemented, experimental, blocked, unsupported and unvalidated states.

- Preserve secure guest and registered-user isolation.

- Never allow unavailable functionality to appear successful through mock results.

## Source directive scope (transcript lines 2435–2469)

### 14. FULL MEDTWIN INTEGRATION

Integrate only scientifically qualified models into their correct frontend and backend pathways.

Connect datasets and models to:

- Medical report analysis.

- Organ recognition.

- 2D scan findings.

- Lesion overlays and bounding boxes.

- Segmentation masks.

- 3D Blender and Three.js visualization.

- Anatomical registration.

- Multimodal fusion.

- META-AI orchestration.

- Historical Comparison.

- Forecast supervision.

- Research forecasting.

- Evaluation dashboards.

- Do not promote models merely because training completed successfully.

- Maintain research-only restrictions and fail-closed behaviour.
