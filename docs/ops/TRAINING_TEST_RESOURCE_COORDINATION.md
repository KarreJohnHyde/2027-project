# Training and verification resource coordination

**Status:** measured on 22 November 2026. It works with the existing GPU guard (`ml_training/gpu_guard.py`) and the detached `.cmd` launchers in `artifacts/training/resumable/`. It does not add a second supervisor.

## Host

| Resource | Value |
|---|---|
| CPU | 16 logical processors |
| RAM | 23.4 GiB |
| Pagefile | System-managed on C:; grew from 23.4 to 27.2 GiB on 22 November under commit pressure. Commit charge reached 41.3 of 46.8 GiB before it grew. |
| GPU | RTX 5060 Laptop, 8,151 MiB; driver reported by `nvidia-smi` as 617.14. GPU work runs only under `ml_training.gpu_guard`. |
| Docker Desktop (WSL 2) | About 5 GiB commit (`vmmemWSL`) with the PostgreSQL test container and the `medtwin-completion-20261113` dev stack running. No `.wslconfig` cap. |

## Measured memory per workload (22 November)

| Workload | Commit or working set |
|---|---|
| Polyp v2 rerun2 trainer (GPU, 2 data-loader workers) | Trainer 6.1 GiB commit. Each spawned worker about 2.1 GiB commit, because Windows workers re-import PyTorch. Workers are re-created each epoch, so 2–4 exist at once: about 10–12 GiB in total. |
| Pancreas SegResNet trainer (CPU) | 0.9–1.9 GiB |
| Docker VM plus dev stack plus test database | About 5 GiB commit; containers about 0.5 GiB inside the VM |
| Full verification run (pytest core suite, then Playwright with live backend servers) | Several GiB at peaks |
| Backend memory admission (`backend/app/services/memory_admission.py`) | Refuses claims below 1,024 MiB available (`MEDTWIN_MIN_AVAILABLE_MEMORY_MIB`) |

**What happened when everything ran together.** Available RAM fell to 0.1–0.7 GiB at times. Nine core-python tests failed with `RESOURCE_ADMISSION_DEFERRED`, "model runtime is busy", or a job left `QUEUED`. The same nine tests, rerun alone with the runner's environment and the default 1 GiB admission floor, all **passed**: 9/9 in 118 s, available memory median 3.2 GiB, minimum 0.46 GiB. These were resource failures, not code regressions. Evidence:
- `artifacts/evidence/p0-round3-verification-2026-11-22-d1e58829c2/run/core-python-junit.xml`;
- the isolation run in `artifacts/ops-staging/isolation-2026-11-22/`.

## Rules

1. **A full verification run starts only when admission says ADMIT.** A full run means core pytest, Playwright, build and compose. `admission_decision` in `scripts/run_verification_package.py` is a pure function, tested in `scripts/tests/test_run_verification_package.py`.

   **Outcomes:** `ADMIT`, `DEFER_LOW_RAM`, `DEFER_LOW_DISK`, `DEFER_ACTIVE_SUITE`, `ERROR_TELEMETRY` (a failed measurement fails closed) and `ERROR_CONFIGURATION`.

   **Defaults:**
   - at least 6 GiB of available RAM;
   - at least 5 GiB free at the output and at the temp volume;
   - no other verification run active.

   A deferred run writes nothing, and its message lists the running trainers.

   **Calibration of the 6 GiB floor:** the backend's 1 GiB admission floor, plus about 3 GiB of suite peak (the 22 November run fell from roughly 2–4 GiB available to 0.1–0.7 GiB), plus about 2 GiB for trainer data-loader churn. It rests on one observed run, so it is provisional: recalibrate it from `resources.jsonl` of the next admitted run.

   Admission checks resources at the start only; it cannot foresee a later spike.

   **Scheduling policy on top of the gate:** prefer to run the full suite when the GPU polyp job is not running. On 22 November the suite slowed polyp from about 90 s to 6–7 minutes per epoch.
2. **Run targeted test files freely.** A single module or a list of failing IDs needs well under 1 GiB.
3. **Isolate failures before blaming code.** Rerun the failing IDs alone, with the runner's environment, with memory telemetry, at the default admission floor. Never disable admission in an evidence run. Never weaken an assertion or turn a failure into a skip.
4. **Never kill or restart a trainer to free memory.** Trainers resume only at epoch boundaries, from `resume.pt`. The GPU guard runs the trainer in a Windows Job Object with kill-on-close: if the guard dies, the trainer dies too, so never stop the guard either.
5. **Keep Docker running while a verification run uses the test database.** Compaction of Docker's disk is a separate, owner-approved maintenance window.
6. **One new experiment at a time.** Expand training only after the current polyp and pancreas runs finish, or when their resource use leaves the floors above intact.

## Active jobs (2026-11-22, about 10:10 UTC)

| Job | State | Last checkpoint | Metrics so far |
|---|---|---|---|
| Pancreas `ct_pancreas_tumour_segresnet_cpu_r1` (queue 1, CPU) | Resumed from `resume.pt` at epoch 22 (`"resumed_from_epoch": 22`); epoch 24 of 50 finished | `resume.pt` SHA-256 `5fa105fbc610aa82…` (15:27 IST); `best.pt` `1337d7f29df4e1f2…` from epoch 20 | Validation (epoch 20): case macro Dice 0.333; pancreas 0.489, tumour 0.177. Selection score is tumour Dice. |
| Polyp `kvasir-seg-resnet18-unet-gpu-v2-rerun2` (GPU, under the guard) | Epoch 21 of 150 | `run/resume.pt` SHA-256 `d2935920dab1bf7c…` (15:31 IST) | Validation mean Dice 0.823 at epoch 21. The test split has not been opened. |
| GPU guard session `guard-20261122T143215` | RUNNING | | 1,821 telemetry rows: RUNNING 1,399, PAUSED_DUTY 422, no heat pause. Peak 59 °C (mean 49.8 °C); peak VRAM 2,571 of 8,151 MiB; no events recorded. |
| Queue 1 next | Kidney `ct_kidney_tumour_segresnet_cpu_r2` (CPU only, KiTS19 tumour-replacement protocol) after pancreas | | |
| Queues 2 and 3 | Waiting: TB, small bowel and muscle, then nerve | | |
| Malaria | ON HOLD pending the independent GPU-memory investigation | | |

Polyp epochs took about 90 s alone, but 6–7 minutes while the full verification suite ran. That contention cost is the reason for rule 1.
