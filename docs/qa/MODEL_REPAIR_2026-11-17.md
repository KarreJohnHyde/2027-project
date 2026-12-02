# Model and visualization repairs

Follow-up: [capability enablement](CAPABILITY_ENABLEMENT_2026-11-17.md) adds explicit specialist dispatch for legacy adapter names, longitudinal intake controls, stricter landmark independence checks and CPU replacement preparation. This report records the earlier repair milestone.

The application has operational repairs, but **not every model is accurate or every proposed capability is available**. This report follows the [earlier audit](MODEL_AND_VISUAL_HEALTH_2026-11-17.md). Technical checks do not establish clinical or anatomical validity.

## Delivered changes

| Area | Result | Remaining boundary |
| --- | --- | --- |
| Local application | Restarted the owned development stack with its existing configuration and database. Backend, frontend and frontend API proxy return HTTP 200. | Loopback development runtime; research deployment preparation is separate. |
| Blender candidates | Rebuilt all four original sources. Standard and preview GLBs pass technical acceptance, including topology, semantic mesh names and bounds. The two previously failing deformable sources preserve skins and use a full fidelity preview. | Candidates remain unpublished and anatomically unapproved. This does not establish patient-specific registration. |
| Frozen PBC survival model | Added a development-only input envelope, CPU inference, authenticated API and guided research form at `/risk`. Fixed horizons are 365, 1095 and 1826 days. Actual held-out probability parity is checked without fitting. | Source-population inputs only; marginal bounds do not prove applicability. Individual uncertainty intervals, treatment effects and future anatomy are unavailable. Results are not stored as patient evidence. |
| Nine tabular models | Re-scored existing checkpoints against the original patient splits; all nine reproduce full-precision metrics with zero prediction difference. | Existing duplicate/proxy warnings remain in the audit. Parity does not establish external validity; cervical biopsy stays evaluation-only. |
| Model catalogue | Separates runnable research pathways, components, dedicated workflows, legacy placeholders, evaluation-only checkpoints and blocked models. Specialized alternatives link to their own registry entries. | Alternatives are not implementations of the missing original architectures. |
| Clinical NLP | Preserved rule extraction and independent medSpaCy/scispaCy operation. General MedCAT linking requires a reviewed pack manifest and byte-bound evidence. | Current status is `MEDCAT_MODEL_PACK_UNAVAILABLE`. The bundled two-concept example cannot enable general linking. |
| MIT-BIH beat model | Added actual CPU checkpoint construction and an explicit annotated-beat contract. New-input serving refuses the current model because of inadequate held-out class detection. | Requires a scientifically improved and independently evaluated candidate. There is no new automatic or real-time beat detector. |

The Blender repair distinguishes actual bone display widgets from anatomical surfaces. It exports the source frame with skinning preserved and validates transformed, skinned surface coordinates rather than comparing rest geometry to posed geometry. Deformable previews are intentionally full fidelity. Generic heart scene dimensions are not asserted to be calibrated patient anatomy.

## Explicit holds and unresolved work

- **Kidney replacement:** `BLOCKED_PENDING_RIGHTS_AND_HARDWARE_REVIEW`, rights reference `PENDING_RIGHTS_REVIEW`. Proposed limits of 4 GiB GPU memory and 900 seconds per run are not permission. Training entry points refuse before device allocation or new run writes. Rights approval, documented hardware stability and owner approval are required. No GPU training was run, no failed run was retried, and no replacement was promoted. Future bounded training must stop on CUDA errors, exhaustion, resets or instability and retain failures for review. The original checkpoint and results remain intact.
- **Heart failure survival:** integrated held-out Brier skill is negative; new-input prediction remains blocked despite its ranking metric. PBC's positive skill does not validate the other model.
- **MedCAT:** no eligible general model pack has been verified. Absolute path, original publisher and URL, version, SHA-256, terminology provenance, all four licence scopes, loading and representative evaluation remain required. No publisher, licence approval or model path has been fabricated.
- **Legacy generic brain/lung/GI and DeepSA entries:** original missing or unsupported architectures remain unavailable. The interface directs users to applicable specialized models without relabeling them as the original model.
- **Atlas and spatial accuracy:** 4,484 atlas hierarchy entries remain unreviewed, with 18 documented atlas issues. Classification, explanation heatmaps, detector boxes and segmentation masks have different meanings. No universal lesion-boundary accuracy or patient-to-atlas lesion registration has been established.
- **General future prediction:** no validated forecasting, image evolution or spatial progression model exists for general future 2D/3D anatomy. Retrospective comparisons and the bounded research survival form do not supply those capabilities.

## Verification evidence

The complete Python suite passed **1,533 tests**, with five optional checks skipped and 11 third-party dependency warnings. The complete browser suite passed **62 tests**. A further **two browser checks** passed after the final form change, including clearing old estimates when input values change. Final policy/registry tests passed **35 tests**, with one optional WSL test skipped in that run; the optional WSL integrations were exercised separately. These final targeted checks supplement the full runs after the last small fixes. See the [execution receipt](MODEL_REPAIR_EXECUTION_2026-11-17.json).

Frontend type checking, lint and build passed with 24 existing React lint warnings. Geometry controls passed: two skin/morph tests, three anatomy-asset tests and nine renderer/async runtime tests. The complete suite's skips cover two Postgres checks, two WSL NLP checks and one optional RadGraph execution check; WSL checks passed separately, as did six RadGraph checks including actual demo-report inference on CPU with downloads disabled. No external Postgres test service was configured.

- [Integrity receipt](../../artifacts/model-repair-2026-11-17-01/repair-integrity.json): all 173 published GLBs unchanged; all four source Blender files unchanged; all eight candidate outputs match acceptance hashes; all 37 registered checkpoint files match their registered hashes. No clinical promotion.
- [Tabular parity](../../artifacts/model-repair-2026-11-17-01/tabular-parity.json): nine checkpoint re-scores, zero patient split crossing and exact full-precision metric parity; retained data-quality warnings.
- [Kidney preparation](../../artifacts/model-repair-2026-11-17-01/kidney-held-preflight.json): cache, mask, tumour-retention and sampling controls pass; training remains explicitly blocked.
- [Blender source 01](../../artifacts/model-repair-2026-11-17-01/blender-01-posed-acceptance.json), [02](../../artifacts/model-repair-2026-11-17-01/blender-02-posed-acceptance.json), [03](../../artifacts/model-repair-2026-11-17-01/blender-03-posed-acceptance.json), [04](../../artifacts/model-repair-2026-11-17-01/blender-04-posed-acceptance.json): technical acceptance only; validator warning counts are retained.
- [Optional NLP integration checks](../../artifacts/model-repair-2026-11-17-01/nlp-integrations.log): 13 passed with the real WSL context/scispaCy environment and no unverified MedCAT pack.
- [RadGraph integration checks](../../artifacts/model-repair-2026-11-17-01/radgraph.log): six passed, including actual frozen model inference on a fictional demo report; CPU only, no model download.
- [Live API checks](../../artifacts/model-repair-2026-11-17-01/live-contracts.json): PBC research contract available; MedCAT unavailable in both catalogue and capability status; medSpaCy remains independently operational.

Existing user records, checkpoints, original Blender sources and published viewer assets were preserved. No model was retrained or clinically promoted.
