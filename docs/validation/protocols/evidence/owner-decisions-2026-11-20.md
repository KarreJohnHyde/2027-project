# Owner decisions, 2026-11-20 (recorded verbatim from the chat by Claude Code)

1. **Training device.** Claude Code asked: "CPU only, or try the GPU again? Staying on CPU is safe but slow. If you want the GPU, I'd start with one short test run under a reduced power limit, checking temperatures, before anything long." The owner answered: "use both cpu+gpu".
2. **Accuracy goal.** The owner wrote: "i want everything to be present and working properly and i want eveything to be having >98% accuracy." Claude Code replied that for most tasks the best published results are below 98%. Each model is now aimed at the best published result for its task, with a target written before training and measured once on held-out data. No number is claimed without measurement.

3. **Polyp segmenter.** Claude Code asked what to do with the pretrained-encoder polyp model. It scored test Dice 0.849 [0.816, 0.885] against the registered 0.768, with verdict `IMPROVED_BUT_BELOW_TARGET` (target 0.85). The owner answered: "Adopt it and try again (Recommended)". The improved model replaces the registered one as a research model. It is still not clinically validated. One further attempt follows under a new protocol, declared before it runs, that states the reuse of the same 120 test images.
4. **Restored lab cells.** Three cells were restored from the 2026-11-15 over-redaction (`D:\MedTwin_Private\redaction-2026-11-20-restore-r2`). Asked whether the review images showed only test names, values and specimen/method lines, the owner answered: "Yes, they're fine". The `_v2` copies may be processed privately.

5. **Crashed malaria GPU run (23:20).** The run under `malaria-imagenet-gpu-v1` stopped at about 21:08, in EfficientNet-B0 epoch 6 of 20, with `torch.AcceleratorError: CUDA error: out of memory`. Its Python process printed the traceback but never exited: it used one CPU core and did no GPU work, which blocked the GPU queue. No checkpoint was saved and the test split was never opened. Claude Code asked: "may I stop the hung malaria process?" The owner chose: "Stop it; polyp v2 next (Recommended)". Claude Code then:
   - stopped only the trainer's process tree at 23:23, after matching its command line;
   - let the guard record exit code 1 and close normally;
   - confirmed that polyp v2 (`kvasir-seg-resnet18-unet-gpu-v2`) started automatically at 23:23:45.

   Malaria reruns afterwards from scratch, under the same protocol, in `artifacts/development/malaria-imagenet-gpu-v1-rerun1`. The crashed run folder, its guard log and its telemetry are kept unchanged.

6. **P0-1 completion and next instructions (about 23:40).** The owner forwarded a written decision, summarised here:
   - **P0-1:** accepted as complete within its recorded scope, pending independent Codex review. The verified baseline is commit `a8d475e2ff`, and its evidence is preserved unchanged.
   - **Codex review:** Codex reviews independently using `docs/implementation/2026-11-20/CODEX_REVIEW_BRIEF_P0-1.md` and gives a written verdict: APPROVED, APPROVED_WITH_CONDITIONS or CHANGES_REQUIRED. Codex must not modify the frozen evidence, access private patient folders, alter checkpoints or the database, or promote the modality gate. The review is not claimed complete until Codex has run its checks.
   - **Docs commit:** one separate local documentation-only commit is approved. It holds the P0-1 report, the Codex brief, the P0-2 proposal, the updated P0 plan, this decision record and the ledger. The staged list is checked and the privacy and secret scan run first. The commit is documentation produced after the frozen verification and is not part of the verified source state. No push or deployment.
   - **Package date defect:** the hard-coded 15 November evidence label is a tooling defect. It is fixed separately, with regression tests, without rewriting frozen or historical packages.
   - **Malaria recovery:** the out-of-memory crash record is preserved. Before malaria restarts:
     - GPU memory needs, batch size, accumulation, cached tensors and cleanup are investigated;
     - bounded resource monitoring is added;
     - a mechanism is added that detects a genuinely stalled training process and ends it safely.

     The cause is not assumed known. If the original configuration cannot fit, a changed configuration is a separately versioned experiment, not an identical rerun. The active polyp and pancreas runs are not interrupted. Claude Code therefore cancelled the automatic rerun it had queued after polyp v2; that rerun had not started.
   - **P0-2:** stays the next priority. The gate is not promoted before Codex's review is resolved, and the stated research criteria apply. They are not a clinical safety certification.

## How the GPU is used after this decision

- The CPU training queue (liver, pancreas, kidney replacement, TB, small bowel, muscle, nerve) continues unchanged.
- **Kidney-tumour training stays CPU-only.** `ml_training/authorization.py` keeps its GPU hold until a hardware-stability review exists; this decision does not supply that review.
- The three earlier system crashes happened during GPU training: 0x101 CLOCK_WATCHDOG_TIMEOUT, a hard hang, and 0x20001 HYPERVISOR_ERROR at 100 % GPU load with 7.9/8 GB VRAM, at 54 °C. The driver (617.14) and VBS settings are unchanged, so GPU work starts guarded:
  - `ml_training/gpu_guard.py` writes GPU telemetry to disk every 2 s.
  - It pauses the job above 80 °C.
  - It stops the job if VRAM passes 75 % of the card.
  - It duty-cycles the job so the load is not a sustained 100 %.
  - A short smoke test runs first. Longer GPU jobs follow only if the smoke test completes without a system fault.
- BIOS, driver, VBS and power settings are not changed by Claude Code.
