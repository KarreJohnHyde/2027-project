# Model card: Colorectal polyp segmenter, endoscopy (research), pretrained-encoder version

- **Model id:** `gi_kvasir_seg_polyp_segmenter` (registry status `READY_UNVALIDATED`; research-only). Adopted 2026-11-20 by owner decision.
- **Architecture:** U-Net decoder over an ImageNet-pretrained ResNet-18 encoder; RGB 352 x 352, per-channel standardisation.
- **Checkpoint:** `artifacts/training/gi_kvasir_seg_polyp_segmenter-20261120-resnet18unet/model.pt`, SHA-256 `c15e99e887a247fa79d1892ddac56561b55d21c00856cb402acb4bead6c98e06`.
- **Protocol:** `docs/validation/protocols/kvasir-seg-resnet18-unet-gpu-v1.json` (declared before training); verdict **IMPROVED_BUT_BELOW_TARGET**.

## Held-out test (120 images, scored once)

- Mean foreground Dice **0.8494** (95 % interval 0.8157 to 0.8853); IoU 0.7785.
- Previous model on the same images: 0.7679.
- Declared target 0.85: not met.

## Limitations

- Internal held-out test (the publisher's 120-image validation list); the same 120 images also scored the previous model.
- Declared target 0.85 not met (test Dice 0.8494); improvement over the previous model is established.
- Kvasir-SEG has no patient identifiers; intervals resample recorded near-duplicate groups.
- Research-only output; not validated for clinical use.

Full report: `docs/validation/models/gi_kvasir_seg_polyp_segmenter.resnet18unet-2026-11-20.json`.
