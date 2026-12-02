# GPU thermal pauses during polyp training: read-only analysis (22 November 2026)

**Scope:** read-only. No guard limit, driver, power setting or trainer was changed, and nothing was restarted.

**Sources:**
- guard telemetry, one reading every 2 s: `artifacts/development/kvasir-seg-resnet18-unet-gpu-v2-rerun2/guard-*/telemetry.csv`;
- guard pause and resume events: `session.json`;
- trainer epoch lines: `job.log`;
- one `nvidia-smi -q` read;
- Windows power-source events (Kernel-Power 105).

**Output:** `artifacts/ops-staging/polyp-thermal-analysis-20261122.json`.

**GPU and guard:**
- GPU: RTX 5060 Laptop.
- Guard limits, unchanged all day:
  - pause at ≥ 77 °C, resume at ≤ 70 °C;
  - duty cycle of 20 s on, 5 s off;
  - VRAM fraction 0.75.

## What happened

| Period (UTC) | Power | Loaded GPU power, median | Loaded SM clock | Heat pauses | Median cooling | Median epoch |
|---|---|---|---|---|---|---|
| 09:02–10:11 | battery (unplugged 08:42; about 7 % left at 10:11) | 23 W | 416 MHz | 0 | n/a | 137 s (21 epochs) |
| 10:11–11:05 | AC | 79 W | 2,175 MHz | 75 (about 83 per hour) | 2 s | **74 s** (41 epochs) |
| 15:40–16:47 | AC | 73 W | 2,096 MHz | 188 (170 per hour) | 8 s (p90 13 s) | 123 s (28 epochs) |

"Loaded" means the guard state is RUNNING and GPU utilisation is at least 50 %. The owner shutdown separates the two AC periods.

**Evening wall time:** running 44 %, paused for heat 43 %, paused for the duty cycle 13 %. In the morning on AC, heat pauses took 2 % of the session.

## Mechanism

1. **The temperature rises in one step.** Under load, the GPU temperature rises 7–13 °C between two 2-second polls (p95 11 °C; 189 such jumps in the evening). That step is larger than the guard's 7 °C band (77 → 70 °C).
2. **So the guard pauses almost immediately after each resume.** It pauses at the first poll after resuming (median 2 s of running before a pause), then waits for 70 °C.
3. **Every excursion was a single reading.** In all 263 heat pauses, at most one reading was above 77 °C. The peaks were 79 °C (median) and 83 °C (maximum).
4. **Cooling was slower in the evening.** A pause took 8 s to cool in the evening, against 2 s in the late morning, at similar power. This points to a warmer heat sink, chassis or room. The CPU pancreas trainer ran in both periods (`artifacts/training/resumable/cpu_queue_2026-11-19.log`: 14:32–16:35 IST, and again from 21:10 IST), so it does not explain the difference. Room temperature was not measured.
5. **The GPU's own protection never engaged.**
   - GPU target temperature: 87 °C.
   - Hardware thermal slowdown: 0 s.
   - Software thermal slowdown: 34 s, cumulative since boot.
   - Software power capping: active. The current power limit is 109.9 W; the default is 80 W and the maximum 115 W.

   The guard's 77 °C is a conservative project limit, not a hardware limit.
6. **Lower power alone is not the answer.** On battery the GPU was capped near 23 W. It never reached the limit, but epochs took 85 % longer than in the late morning on AC (137 s against 74 s).

**Cost at the evening rate:** 56 epochs remain (94 of 150 done), about 1.9 h at 123 s each, against about 1.15 h at the late-morning rate.

The trainer already uses bf16 autocast. The guard is doing its job; the cost is throughput, not safety.

## Options for the owner (none applied)

| # | Option | Can be done during training? | Expected effect | Evidence and risk |
|---|---|---|---|---|
| 1 | Better airflow: raise the laptop's rear or use a cooling pad, clear the vents, use a hard surface, cool the room | **Yes**: no software change and no restart | Shorter cooling waits and fewer pauses. The evening's 4× longer cooling is the clearest sign of a heat-soaked system. | None |
| 2 | Vendor fan or performance mode | Owner's choice. It is a system setting, not changed here. | Faster cooling | Louder; vendor-specific |
| 3 | A moderate GPU power cap, for example 60–80 W, between battery's 23 W and AC's 73–79 W | Only between runs, by the owner; needs administrator rights, and laptop drivers may refuse it | Smaller temperature steps and fewer pauses, while keeping most of AC speed | Untested: needs a short measured run. A hard cap (battery) was slower. |
| 4 | Guard change, for example resume at 65 °C (longer, fewer pauses), require two readings over the limit, or a shorter duty-on | Only after polyp finishes, with owner approval (the instruction is to keep the guard unchanged while training is active) | Fewer pause–resume cycles | Needs a replay or measured run first. Without a measurement, it is unknown what the temperature would have done had the guard not paused. |

**Recommendation:** option 1 now, because it is free and changes no setting. Revisit option 3 or 4 only after polyp v2 finishes, with a short measured comparison run that the owner approves.
