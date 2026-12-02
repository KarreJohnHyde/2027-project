# GPU power state and training numerics: battery versus mains (27 November 2026)

**Question:** does running on battery change GPU training numerics?

The SYNTAX A3 replacement run trained on battery after a resume from hibernate. The GPU was power-limited to about 1.1 GHz and 32 W, against about 2.4 GHz and 81 W for A1 and A2 on mains.

## Method

`scripts/gpu_power_state_numerics.py` was run twice in each power state, under `ml_training.gpu_guard`:
- on battery at 45 % charge;
- on mains, after BiomedBERT had finished, with no other workload.

Each run trains a small convolutional network for 60 steps on fixed synthetic tensors, recording every loss and the SHA-256 of the final weights. Two modes:
- **strict:** `torch.use_deterministic_algorithms(True)`, with deterministic kernels only. The 2-D cross-entropy is written elementwise, because `nll_loss2d` has no deterministic CUDA kernel.
- **trainer:** the settings of `ml_training.common.set_seed` as used by the SYNTAX trainer (cuDNN deterministic, benchmark off, deterministic algorithms not enforced), with weighted 2-D cross-entropy and bilinear upsampling.

The raw outputs and comparison are in `artifacts/development/gpu-power-numerics/`.

## Results

| Mode | Repeatable within the battery state | Repeatable within the mains state | Battery versus mains |
|---|---|---|---|
| strict | yes (identical weights) | yes | **weights bit-identical; maximum loss difference 0.0** |
| trainer | no (differs from step 0; max loss difference 2.6e-6 on battery) | no | weights differ; max loss difference 7.4e-6, the same order as within one state |

## Conclusions, and what they do not show

**Shown:**
- **Strict mode:** the power state did not change GPU arithmetic for these kernels on this GPU (RTX 5060 Laptop) and driver. Battery and mains runs are bit-identical.
- **Trainer settings:** runs differ even within one power state, because some CUDA kernels (2-D cross-entropy, bilinear upsampling backward) use non-deterministic atomic additions. The battery-to-mains difference is no larger than this ordinary nondeterminism.

**Not shown:**
- This does **not** make any historical SYNTAX run bit-reproducible. A0 to A3 used the trainer settings, so a rerun on any power state would differ in the last bits.
- A3 is **not** claimed numerically equivalent to a mains-powered run. The finding is that power state is not a plausible source of a difference beyond the nondeterminism every run already has.
- This was a small synthetic probe, not the SYNTAX model. Equivalence for other kernels or larger models is not tested.

**For future protocols:** a registered experiment can choose bit-reproducibility, by enforcing deterministic algorithms and avoiding kernels that lack them. It can instead declare numerical or statistical reproducibility within stated tolerances. Bitwise, numerical and statistical reproducibility, and scientific replication, are different claims.
