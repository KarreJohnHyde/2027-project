# V9 replacement GPU queue: proposal for the owner (11 December 2026)

**Status:** proposal. The queue stays paused (`v9_gpu_queue.txt.stop` present, no runnable launcher) until the owner
approves a replacement. Nothing here was launched, and no protocol state was changed.

The owner's 11 December decisions removed Kvasir, ACDC, EchoNet-Dynamic and MURA and stopped ISLES; they stay out.
The strict open release also refuses ImageNet, COCO and Kinetics starting weights unless each artifact's rights are
verified, which none are yet.

## Eligibility of every V9 protocol

| Protocol | Dataset (licence, status) | Starting weights | Est. GPU h | Eligible for the strict open queue? |
| --- | --- | --- | ---: | --- |
| `msd-glioma-gpu-v9` | MSD Task01 (CC BY-SA 4.0, verified) | random | 8.0 | **Yes**, after the prerequisites below |
| `msd-hippocampus-gpu-v9` | MSD Task04 (CC BY-SA 4.0, verified) | random | 2.5 (run done) | **Yes**, as the [improvement amendment](../validation/protocols/evidence/hippocampus-v9-improvement-analysis-2026-12-11.md) (about 3 h) |
| `hc18-fetal-head-highres-v9` | HC18 (CC BY 4.0, verified) | ImageNet ResNet-34 / ConvNeXt-Tiny | 2.0 | Only with a from-scratch amendment or verified open weights |
| `fetal-planes-highres-v9` | FETAL_PLANES_DB (CC BY 4.0, verified) | ImageNet ConvNeXt-Tiny | 3.0 | Same; its code receipt also needs a refresh |
| `gastrovision-convnext-v9` | GastroVision (CC BY 4.0, verified) | ImageNet ConvNeXt-Tiny | 3.0 | Same |
| `pad-ufes-multimodal-v9` | PAD-UFES-20 (CC BY 4.0, verified) | ImageNet ConvNeXt-Tiny | 2.0 | Same |
| `cnmc-all-convnext-v9` | C-NMC 2019 (CC BY 3.0, verified) | ImageNet ConvNeXt-Tiny | 2.5 | Same |
| `arcade-stenosis-highres-v9` (RetinaNet arm) | ARCADE (CC0, verified) | COCO RetinaNet | about 2.0 left | Same, plus a decision on the validation halves (finding F6) |
| `isles22-stroke-gpu-v9` | ISLES 2022 (no redistribution) | random | 5.5 | No: quarantined |
| `acdc-cardiac-gpu-v9` | ACDC (licence unknown) | random | 4.5 | No: quarantined |
| `echonet-ood-recal-v9` | EchoNet-Dynamic (non-commercial) | Kinetics R(2+1)D-18 | 3.5 | No: quarantined |
| `kvasir-v2-convnext-v9` | Kvasir v2 (commercial use restricted) | ImageNet | 2.5 | No: quarantined |
| `mura-study-convnext-v9` | MURA (non-commercial) | ImageNet | 6.0 | No: quarantined |
| `msd-liver-cascaded-gpu-v9`, `msd-pancreas-cascaded-gpu-v9` | MSD Task03 verified; pancreas not verified | not set | 8.0 each | No: not approved, not prepared |

## Proposed order

1. **Glioma** (8.0 h). Before launch: a CPU smoke of the exact command and a refreshed code receipt (Codex's
   changes to `volumetric_multichannel.py` and `volume_inference.py` do not affect training, see
   [the reconciliation record](../validation/protocols/evidence/v9-trainer-hash-reconciliation-2026-12-11.md));
   remove the launcher's wait on the ACDC log; rebuild the preprocessing cache (about 9.2 GB; D: has 9.1 GB free
   after today's cleanup, so either place the cache on C:, which changes `launch_settings` and is part of the receipt,
   or free more space on D:); apply the out-of-memory mitigations below.
2. **Hippocampus improvement** (about 3 h): longer schedule, boundary term, three seeds.
3. **Then, if the owner approves from-scratch amendments:** HC18, fetal planes, GastroVision, PAD-UFES, C-NMC, in
   order of distance to the strict target. Training ConvNeXt or ResNet encoders from scratch on datasets of this size
   is expected to score lower than the ImageNet-initialized runs; each amendment would say so, and the results would
   be compared with the existing baselines on the same validation split.

## Safeguards that apply to every run

- One trainer at a time through `ml_training/gpu_guard.py`, launched detached; the 7 GiB memory floor; mains power.
- Each launcher first runs `python -I scripts/verify_protocol_code_hashes.py --protocol <file>` (and `--arm` where the
  protocol has arms) and stops on any exit code other than 0.
- Out-of-memory mitigations for volumetric runs, from the ISLES stop: compute the softmax once for the Dice-CE and
  focal-Tversky terms, release the CUDA cache after each validation pass, and lower the sliding-window batch during
  validation. These are trainer changes, so they need their own review and a receipt refresh.
- Validation-only selection; test splits stay sealed; nothing is promoted.

## Budget

The aggregate ceiling is 70 GPU hours (owner, 9 December). The two eligible items above total about 11 hours. The GPU
hours already consumed by the earlier V9 runs were not re-totalled in this session; that sum is needed before the
from-scratch amendments are costed.

## Decisions needed from the owner

1. Approve glioma and the hippocampus amendment for the queue (about 11 GPU hours).
2. Where the glioma preprocessing cache may live (C:, or more space freed on D:).
3. Whether to write from-scratch amendments for HC18, fetal planes, GastroVision, PAD-UFES and C-NMC, or to wait for
   verified open pretrained weights.
4. ARCADE: re-key the validation halves by `audit_component` (101 and 167 rows), or another split decision.
