# Measured results and execution notes

Date: 2026-11-17. See [implementation and commands](DEVELOPMENT_PHASES.md) and the final [machine receipt](EXECUTION.json) for test counts, exact source/artifact hashes and remaining gates. Earlier evidence is retained rather than overwritten.

## Runtime experiment

The existing registered `blood_smear_malaria_cell_classifier` ran against one applicable public NIH malaria development image, offline, without changing weights, precision, thresholds or activation rules. Hardware: Windows 11, NVIDIA GeForce RTX 5060 Laptop GPU, 16 logical CPUs; Python 3.12.10, PyTorch 2.14.1+cu130, one inference thread.

| Observation | Measured value |
| --- | ---: |
| Checkpoint verification | 45.0 ms |
| Initialization plus applicability check | 2,053.3 ms |
| First prediction after applicability | 7.28 ms |
| Warm prediction median, 20 samples after 3 warmups | 7.60 ms |
| Warm prediction p95 / maximum | 14.03 / 14.16 ms |
| RSS observed peak during warm sampling | 1,499,541,504 bytes |
| CUDA peak allocated | 53,447,680 bytes |

The input had already been inspected during development. This experiment measures single-image latency, not independent model accuracy, batch throughput or a speedup over a prior model. Initialization includes an applicability prediction, so the separately reported first prediction is not a fully cold process prediction. RSS sampling at 50 ms can miss short-lived allocations. An eight-role candidate bundle was copied, sealed and verified against a retained expected manifest hash; independent scientific review and automatic promotion remain false.

A separate same-process registry comparison alternated ten executions of the previous describe-all-then-select algorithm with target-only lookup. The returned model descriptions were identical. Median lookup was 1,934.4 ms versus 38.47 ms; observed p95 was 2,458.8 versus 72.18 ms. This removes unrelated checkpoint verification from a source-specific lookup; the selected checkpoint's checks remain uncached and unchanged. These timings include local I/O/cache and concurrent-machine conditions and do not establish an end-to-end clinical workflow speedup.

## Exact supplied-file regression

The four original PDFs and the original JPEG were copied into isolated encrypted local application storage and passed through the canonical ingestion and analysis services. Originals were rehashed and unchanged. Private source names, hashes, extracted patient prose and rendered pages remain outside the repository. Repository artifacts contain technical aggregates only.

| Development asset | Pages / embedded images checked | Analysis seconds | Cached preparation seconds | Result |
| --- | ---: | ---: | ---: | --- |
| provided-01 PDF | 16 / 16 | 56.81 | 0.00120 | Source-bound ingestion; access isolation passed |
| provided-02 PDF | 19 / 19 | 95.92 | 0.00268 | Source-bound ingestion; access isolation passed |
| provided-03 PDF | 8 / 8 | 43.67 | 0.00096 | Software-screenshot packet; zero primary measurements persisted |
| provided-04 PDF | 5 / 5 | 22.15 | 0.00077 | Source-bound ingestion; access isolation passed |
| provided-05 JPEG | 1 / 0 | 0.025 | Not applicable | Descriptive raster processing; `MODEL_UNAVAILABLE`, no diagnostic prediction |

All 48 embedded PDF images produced finite, correctly shaped preprocessing outputs. Public false-deidentification attestations were refused; this was an authorized isolated private regression, not a public upload. Source/case/page binding and cross-account refusals were checked. The screenshot packet remains excluded even where page classification alone does not flag every page. No accuracy rate is inferred from extraction counts, and these supplied assets were not used to train a model or represented as independent gold data.

The document-field evaluator separately passed a two-document **synthetic** arithmetic control with joint precision/recall 1.0. This demonstrates evaluator behavior only. Real benchmark annotations, reference adjudication and an independent test population are still required.

## Blender results

All four local `.blend` originals were processed with Blender 5.2.2 LTS and remain unchanged. Exports are isolated nonpublic derivatives. No canonical anatomy manifest or public asset was changed.

| Source | Standard triangles | Preview triangles | Standard / preview GLB bytes | Technical result |
| --- | ---: | ---: | ---: | --- |
| Source 02 | 3,003,484 | 2,252,577 | 111,926,804 / 75,386,744 | Passed; independent anatomical review required |
| Source 04 | 3,093,700 | 2,320,245 | 112,105,860 / 78,426,084 | Passed; 30 glTF warnings retained for review |
| Source 01, deformable | 103,443 source triangles | Refused | 15,966,076 standard bytes | Rejected: exported topology/name/bounds contract differs |
| Source 03, deformable | 34,481 source triangles | Refused | 12,225,124 standard bytes | Rejected: exported topology/name/bounds contract differs |

The accepted static previews reduce triangles by approximately 25% and GLB bytes by 32.6% and 30.0%. Sampled bidirectional relative surface errors were 0.00006398 and 0.00003045, below the declared 0.005 budget; this is sampled geometric evidence, not anatomical equivalence. Standard bounds deviations were below 0.000001 metre, semantic mesh names were preserved and the glTF validator reported zero errors. The two rejected morph-bearing exports must not enter the public anatomy catalogue. Their failures are recorded rather than bypassed by weakening acceptance thresholds.

A separate rotated, nonuniformly scaled synthetic two-material fixture exercised actual base-color, roughness and tangent-normal baking into three 256×256 PNGs and a shared material. Materials changed from two to one, standard geometry stayed at 1,056 triangles and the preview has 528 triangles. This control also verifies tight world-space bounds rather than transformed local bounding-box corners. Actual draw-call savings and anatomical texture fidelity were not measured; this fixture is not an anatomical model.

## Verification boundaries

The full Python suite passed 1,445 tests, with six optional integrations skipped and 11 warnings. After a subsequent UI-only memo dependency correction, a fresh source-bound acceptance/feature suite passed 85 tests; all Python/backend source hashes still match the full-suite run. All 50 browser tests passed, including the five new phase tests, real registered-model workflows, worker completion and native head-CT slice inference. Frontend type checking and production-check build passed; 25 existing React lint warning lines remain visible. Runtime and asset checks passed eight and three tests respectively. Individual skip reasons are recorded in the final receipt. No zero-warning or universal zero-error claim is made.

The playbook matrix accepted the final 85-test and 50-browser evidence records, with unchanged source snapshots and no skips in either record. It marks 22 of 23 work orders locally verified for software acceptance. MT-000 has no executable acceptance test and remains implemented/unverified. All 23 full work orders remain blocked by their retained independent/external gates; `programme_complete` is false. The matrix verifier's exit code 2 is the expected refusal to declare the entire programme complete, not a failed application test.

The proxy smoke exercises an actual HTTP upload, durable worker completion and recorded WebSocket acknowledgements through the local preview proxy. Device-stream tests use an explicitly synthetic producer, including the real Python NDJSON CLI. They verify transport/software behavior, not a connected medical device or ECG interpretation. The optional serial path has no physically connected-device validation.

The current local Docker Linux engine is unavailable, and no disposable PostgreSQL URL was configured. CI now provisions PostgreSQL and worker-backed Compose smoke checks, but no hosted run or current-revision container recovery result is claimed. Existing history PHI, owner code-license choice, resource rights, independent scientific review and publication/clinical approval remain external release gates.

## Corrections during execution

Retained intermediate failures include a diagnostics fixture missing its required mapping status, a WebSocket test database-session mismatch, a device panel initially hidden behind an unrelated file-presence condition, an asset-validator import mismatch, and an overly loose rotated-bounds computation. These were corrected and relevant checks rerun. The bounds checker now compares transformed referenced vertices. A final CLI review also replaced exception tracebacks with fixed metadata so invalid samples cannot leak through a Pydantic error string. The early full Python run was interrupted before completion to freeze these corrections; only the later completed full run counts as full-suite evidence. Its sole subsequent source difference is the UI memo correction, covered by a new frontend build and the browser run; the 85-test acceptance run is bound to the final combined source snapshot.
