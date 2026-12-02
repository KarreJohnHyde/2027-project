# Training recovery, detached execution and cleanup, 21 November 2026

Owner instruction, 21 November: "Ensure all training jobs support checkpoint recovery, detached execution, interruption logging, and safe process cleanup."

The trigger was a Windows Update restart at 23:46 on 20 November. It stopped every job. The volumetric trainer resumed from its epoch checkpoint, but the 2-D segmenter (polyp v2) and the classifier could only restart from scratch, and so could `research_2d`, which runs the queued TB, small-bowel, muscle and nerve jobs.

## Where each property comes from

| Trainer (jobs) | Checkpoint recovery | Detached execution | Interruption record | Safe cleanup |
| --- | --- | --- | --- | --- |
| `ml_training/volumetric_multichannel.py` (liver, pancreas, kidney) | `resume.pt` every epoch, before this work | Queue `.cmd` started through WMI, below-normal priority | Queue log (start and exit code) and the per-job log | Each job is a single process; the queue moves to the next job |
| `ml_training/segment.py` (polyp; GPU) | **New:** `resume.pt` every epoch (model, optimiser, scheduler, best state, history, random states). `--resume` continues in the same folder through `DevelopmentRun.reopen` | `.cmd` in `artifacts/training/resumable/` started through WMI (for example `gpu_polyp_v2_rerun1_2026-11-21.cmd`) | `events.jsonl` logs `resumed` with the epoch; the guard writes `session.json` | An unhandled error prints the explicit `MEDTWIN_TRAINER_FATAL_ERROR` marker and ends the process at once (`ml_training/process_exit.py`). The GPU guard tracks confirmed per-process suspensions, so a refused resume is retried. Cleanup stages are isolated and bounded. Paused time is not counted as running, and the guard stops a job only on the explicit fatal marker. General stall detection is opt-in. These are Codex round-2 fixes R2-G1 to R2-G4 |
| `ml_training/classification_development.py` (malaria; GPU) | **New:** as `segment.py`, and finished architectures are restored rather than retrained | As above | As above | As above |
| `ml_training/research_2d.py` (TB, small bowel, muscle, nerve; CPU queue 2) | **New:** `resume.pt` with finished folds and the fold in progress. It resumes automatically when the output folder holds an unfinished run's `resume.pt`; the queue scripts cannot be edited while their queue is running | Queue `.cmd` started through WMI | `epochs.jsonl` logs `run_resumed` and `resumed`; `execution.json` records `resumed_at` | Each job is a single process |

## Rules that keep the evidence sound

- **Same run only.** A resume must present the identical identity: configuration, protocol hash, split-manifest hash and trainer source hash. Anything else is refused (`load_resume`). A trainer edited mid-run cannot silently continue an older run.
- **The test split is never looked at twice.** `test-started.json` (per fold for `research_2d`) is written immediately before the one permitted test pass. A run interrupted after that point is refused with `RESUME_REFUSED_TEST_ALREADY_STARTED`, and continuing needs the owner's decision.
- **Finished runs are not reopened.** `model.pt` or `candidate.json` for development runs, and `execution.json` for `research_2d`.
- **Disclosure.** A resumed run's data order differs from an uninterrupted run. Every resume is logged with the epoch it resumed after.

## Found while testing

`research_2d.class_metrics` crashed when a bootstrap resample contained no image of an evaluable class: `None` went into the sensitivity list. On real data this could happen for rare small-bowel classes, whose groups are whole videos. It would have struck *after* the one permitted test pass, losing the run. Such resamples now give undefined macro metrics, which the bootstrap already skips (and flags `UNSTABLE` when frequent). Full-test-set point estimates are unchanged.

## Tests

- `scripts/tests/test_training_resume.py`:
  - `research_2d` interrupted after epoch 2 resumes and trains epoch 3 only, with one test pass;
  - a run interrupted during its test pass is refused;
  - changed settings are refused;
  - the classifier continues from a saved epoch;
  - `DevelopmentRun.reopen` refuses changed settings, a started test and a finished run;
  - the bootstrap regression above.
- `segment.py` has no end-to-end resume test, because that needs a registered segmentation dataset. Its resume uses the same helpers and `reopen` tested above.

## Not covered

- **Runs started before these changes**, including the current polyp v2 rerun and the pancreas job:
  - polyp v2 runs the old trainer and cannot resume;
  - pancreas resumes as before.
- **The development app** is not a training job. It restarts with `restart_for_code.py`, which checks every database row.
- **The disposable PostgreSQL test container** does not restart with Docker after a Windows restart. The verification runner now checks it before starting (`PREFLIGHT_POSTGRES_UNREACHABLE`).
