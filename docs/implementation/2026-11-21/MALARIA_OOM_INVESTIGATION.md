# Malaria GPU run: out-of-memory crash and hang, investigation, 21 November 2026

This record answers owner decision 6: investigate before restarting malaria, add bounded resource monitoring, and add a safe way to end a genuinely stalled training process. The crash record (`artifacts/development/malaria-imagenet-gpu-v1/crash-record.json`) and its addendum are unchanged. **The malaria restart stays on hold.** Owner instruction of 21 November: keep it on hold until the GPU memory investigation is completed and independently verified.

**Revision 1 (after Codex round 2).** The first version stated as fact some things the evidence does not establish. They are now hypotheses, and the measurement plan is stricter. Codex's review is in `CODEX_REVIEW_ROUND2.md`, item 9.

## Observed facts

- **The run.** It ran under `malaria-imagenet-gpu-v1`: EfficientNet-B0 then ResNet-18, 160 px, batch 64, bfloat16 autocast. Five epochs completed (`run/events.jsonl`).
- **The error.** During epoch 6, the guard's job log records a traceback in the forward pass (`classification_development.py`, line 158), ending `torch.AcceleratorError: CUDA error: out of memory`, at about 21:08 on 20 November.
- **The error type.** It is an `AcceleratorError` naming `cudaErrorMemoryAllocation`, not PyTorch's `torch.OutOfMemoryError`. The message alone does not say which allocation failed or why.
- **What the crash record says about the aftermath** (Claude Code's observation; the reviewer did not observe it):
  - the process did not exit for over two hours after the traceback;
  - it used about 0.7–1 CPU core, with GPU utilisation at 0 %;
  - no DataLoader worker child was present when it was stopped at 23:23;
  - the polyp v2 job queued behind it never started.
- **The training loop as inspected.** Each loss is converted to a Python float, validation logits are returned to the CPU, and the best weights are copied to the CPU. That rules out *those* ways of retaining GPU memory. It does not rule out allocator or cache growth, library allocations, or other live device memory.

## Hypotheses (none established)

1. **Outside pressure on the 8 GB card.** Under Windows' display driver model, the desktop, the browser, the IDE and the Codex app share the card. `nvidia-smi` cannot attribute memory per process here; it reported a constant 1,836 MiB. *Not tested.* The error text alone is not evidence for this over the others.
2. **Memory eviction while suspended.** The guard suspended the process for heat about two-thirds of the time, and for its duty cycle. The display driver may evict a suspended process's memory, and a failure to restore it could surface as an allocation error. *Not tested.*
3. **Real memory need near the limit.** Growth across epochs (allocator fragmentation, cached blocks) or a phase with a higher peak (validation, a cuDNN workspace request) could exceed what was free at that moment. *Testable* (below).
4. **Where the process waited after the error.** Interpreter or CUDA teardown, or parent-side DataLoader queue or thread cleanup, are all possible. That the worker processes had exited does not exclude a parent-side wait. No stack or wait diagnosis was taken, so this is not established.

## Changes made

| Change | File | Tests |
| --- | --- | --- |
| A failed trainer exits at once: traceback, then the explicit marker `MEDTWIN_TRAINER_FATAL_ERROR`, flushed streams, `os._exit(1)`. Normal completion and deliberate `SystemExit` refusals are unchanged. Used by the classification and segmentation trainers | `ml_training/process_exit.py`; `classification_development.py`, `segment.py` entry points | `scripts/tests/test_process_exit.py` |
| The GPU guard ends a trainer that declared a fatal error but is still alive. This uses the explicit marker, not any traceback (round-2 R2-G4). Quiet time is counted only for intervals the job actually spent running (R2-G3). Suspension comes from confirmed per-process outcomes (R2-G1), and every cleanup stage is isolated and bounded (R2-G2). General stall detection is opt-in | `ml_training/gpu_guard.py` | `scripts/tests/test_gpu_guard.py` |
| Each training epoch records PyTorch's peak allocated and reserved CUDA memory, reset per epoch | `ml_training/cuda_memory.py`; both trainers | `scripts/tests/test_cuda_memory.py` |

The per-epoch counters cannot report the peak of an epoch that crashes before it is logged. Recording counters at a fatal error is a possible addition, but only where it is safe after a CUDA error.

## Measurement before any malaria restart

The measurement needs the GPU, so it runs only after polyp v2 has finished, one GPU job at a time. Before it starts, the plan is written as a protocol, `malaria-memory-measurement-v1`. It never opens the test split and writes only under `artifacts/development/`.

1. **Representative coverage.** Run the exact configuration for a warm-up epoch plus at least **six** further epochs, past the epoch at which the failure occurred. Do this for **each** architecture in turn, through the validation passes and the temperature-fitting phase. Training data only; no test images.
2. **Two kinds of readings, synchronised.**
   - PyTorch's per-epoch peak allocated and reserved memory, from the new fields.
   - The guard's whole-card telemetry: memory used and total, every 2 seconds.

   Allocator-reserved memory is not whole-card usage, so both are recorded.
3. **Headroom and abort rule, declared before the run.**
   - The run aborts and is recorded if whole-card use passes 75 %: the guard's existing stop.
   - The configuration is accepted only if the highest observed whole-card use, plus a margin of **1 GB**, stays under 75 % of the card in every phase.
4. **Thermal protection stays on.** Hypothesis 2 is tested by varying only the duty cycle: a run with the duty cycle off, in conditions where heat pauses do not trigger, against a run with it on. The heat guard is never disabled on this crash-prone machine.
5. **Decision.**
   - If the declared headroom rule holds, the identical protocol run may be proposed for restart. That needs the owner's approval and an independent review of the measurement.
   - If it does not hold, any change (smaller batch, gradient accumulation, cuDNN settings) is a newly versioned protocol, `malaria-imagenet-gpu-v2`, declared before it runs. It is not an identical rerun.
   - A short measurement is preliminary evidence. It does not prove the full rerun will fit, and the guard's limits stay in force during any rerun.
