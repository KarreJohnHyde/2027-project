# Kidney r2 (`ct_kidney_tumour_segresnet_cpu_r2`): registered held-out test, 26 November 2026

**Verdict: `MET_DECLARED_RESEARCH_GATE`.**

This is a pre-declared research gate, not clinical validation. It is not comparable to, and does not meet, the strict > 98 % objective. **No promotion:** the protocol does not register the candidate, and automatic promotion is not approved. The previous kidney model stays `FAILED / FAILED_DECLARED_TARGET`.

| | |
|---|---|
| Protocol | `docs/validation/protocols/kits19-tumour-replacement-cpu-v1.json`, SHA-256 `d86d5b35fe36…`. Acceptance criteria copied unchanged from v1. |
| Data | KiTS19, unchanged split of 146 train, 32 validation and 32 test patients. Manifest dataset version `455cfd7c…`. |
| Training | CPU, 50 epochs × 200 iterations, 80³ patches, seed 20261119. |
| Selection | Validation only: minimum over structures of the validation mean case Dice. Best epoch 45, score 0.6033 (tumour); epoch 50 scored 0.6030. |
| Frozen checkpoint | `artifacts/training/ct_kidney_tumour_segresnet_cpu_r2/best.pt`, SHA-256 `bd67539d40566e5c…3cb94a52`. Its hash was recorded in `test-started.json` at 12:48:35 UTC, before the test split was opened, and it is unchanged now. |
| Test | Run once by the trainer: 32 cases from 32 patients, 602 s, serving inference path. The trainer exited with code 0 at 13:00:03 UTC; `execution_status` is `COMPLETE`. |
| Summary | `kits19-cpu-r2-registered-test-2026-11-26.json` (this folder). It is computed from the trainer's single stored evaluation with the trainer's own patient bootstrap, and repeats no inference. |

## Results

All intervals are 95 % percentile bootstrap intervals, resampling patients, 2,000 resamples, seed 20261119.

| Structure | Patients | Mean case Dice | 95 % CI | Mean IoU |
|---|---|---|---|---|
| **Kidney** | 32 | **0.923** | 0.909–0.935 | 0.859 |
| **Renal tumour** (all 32 tumour-positive) | 32 | **0.574** | 0.457–0.685 | 0.470 |
| Macro (kidney, tumour) | 32 | 0.748 | 0.687–0.805 | – |

| Safety guard (registered) | Result | Limit | Met |
|---|---|---|---|
| Tumour-positive patients with no predicted tumour voxel (missed tumours) | 2 of 32 | ≤ 3 | Yes |
| Absolute mean tumour volume bias | +34.3 ml | ≤ 50 ml | Yes |
| Kidney mean case Dice | 0.923 | ≥ 0.8 | Yes |

| Primary (registered) | Result | Requirement | Met |
|---|---|---|---|
| Tumour mean case Dice over tumour-positive patients | 0.574 | ≥ 0.5 | Yes |
| Its patient-bootstrap lower 95 % bound | 0.457 | ≥ 0.4 | Yes |

**Volume agreement** (predicted minus reference, 32 patients):

| Structure | Bias (ml) | Limits of agreement (ml) | Mean absolute error (ml) | Reference mean (ml) |
|---|---|---|---|---|
| Kidney | +15.7 | −51.2 to +82.7 | 28.2 | 406.8 |
| Renal tumour | +34.3 | −329.6 to +398.1 | 43.5 | 144.8 |

The tumour volume limits of agreement are very wide: individual tumour volumes can be badly over- or under-estimated even though the mean bias passes the guard. Lesion-level detection metrics were not part of this protocol's evaluation (the field is absent).

## Comparison with the failed predecessor

The earlier run, `artifacts/training/ct_kidney_tumour_segresnet-20261109/`, is kept unchanged. It used the same 32 test patients:
- tumour Dice 0.000 (no tumour predicted in any of the 32 patients);
- kidney Dice 0.833 [0.804, 0.858].

The same test cohort has therefore now been evaluated by two different models, each once, under declared protocols. It is no longer an untouched cohort for any later model selection.

## Validation history (selection only; not test evidence)

| Epoch | 25 | 30 | 35 | 40 | 45 | 50 |
|---|---|---|---|---|---|---|
| Kidney | 0.913 | 0.903 | 0.916 | 0.921 | 0.922 | 0.924 |
| Tumour | 0.501 | 0.555 | 0.592 | 0.548 | **0.603** | 0.603 |

## Lineage, reproducibility and checkpoint preservation

**Resumes.** The run was resumed twice:
- from epoch 33, after an interruption; epoch 34 then took 1,493 s;
- from epoch 34, at 08:23 UTC on 26 November, by the owner's approval.

Epochs 47 and 48 took 1,263 s and 1,705 s, against roughly 600–700 s for the others. The machine was slow or suspended then. This does not affect the result.

**Missing RNG state.** This run's trainer (resume schema 1) saved no random-generator state, and after each resume it drew training patches from a new stream seeded by the resume epoch. The run is therefore **not** bit-identical to an uninterrupted run of the same configuration. The trainer has since been fixed (`1f92b61d27`, resume schema 2, tested against an uninterrupted run); the fix does not apply retroactively to this run.

**Checkpoints that no longer exist:**
- the epoch-34 resume state (SHA-256 prefix `b1cfb0…`);
- the epoch-30 `best.pt` (`87fd14…`).

The trainer rewrote them at epoch 35, by design, and they were never copied. Their recorded hash prefixes are evidence that they existed. They are not recoverable and have not been reconstructed. Schema-2 runs now keep such files under `history/` with logged hashes.

**Final files**, kept in place:

| File | SHA-256 prefix |
|---|---|
| `best.pt` | `bd67539d40566e5c` |
| `resume.pt` | `b59ca8f1418a` |
| `last.pt` | `c6675e79a85b` |
| `execution.json` | `8c5fb05f994d` |

The 32 held-out prediction volumes are in `held_out_predictions/`.

## Not claimed

- Clinical validity, or suitability for any patient use.
- Generalisation beyond KiTS19 (single public dataset of late-arterial-phase CT, 32 test patients).
- Any > 98 % target: kidney Dice 0.923 and tumour Dice 0.574 are both far below it.
