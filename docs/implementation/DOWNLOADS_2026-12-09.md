# Approved downloads · 9 December 2026

The owner approved these five downloads on 9 December 2026 (project chat, 05:11 UTC), with future free and
appropriately licensed downloads for approved protocols. Each came from the official source and was checked against
the hash its publisher declares. Nothing in `.venv`, the datasets or any checkpoint was changed.

## Pretrained weights

Saved to the local torch hub cache (`%USERPROFILE%\.cache\torch\hub\checkpoints`), from `https://download.pytorch.org/models/`.
torchvision checks the first eight hex digits of the SHA-256 in each file name; the full SHA-256 is recorded here.

| File | Size | SHA-256 | Used by |
| --- | ---: | --- | --- |
| `resnet34-b627a593.pth` | 83.3 MB | `b627a593bcbe140c234610266fe4f8ae95ea42fc881d091c9b6052e6b1d0590f` | `hc18-fetal-head-highres-v9` arm 1 encoder |
| `convnext_tiny-983f1562.pth` | 109.1 MB | `983f1562536e84ff750a1576fb08e54de751dbf2e17c0d8a4a13704341fdcd3d` | `hc18-fetal-head-highres-v9` arm 2, `fetal-planes-highres-v9` arm 1 |
| `efficientnet_b2_rwightman-c35c1473.pth` | 35.2 MB | `c35c147384e385a5bab5a8eabdabbe5a3df0487ee4a554108626ae474a5bf755` | `fetal-planes-highres-v9` arm 2 |
| `retinanet_resnet50_fpn_v2_coco-5905b1c5.pth` | 146.0 MB | `5905b1c544219215e544dbe319720397bc4e68de61a733a59350d7976645b769` | `arcade-stenosis-highres-v9` arm 2 |

Terms: torchvision code is BSD-3-Clause. The weights were trained by the torchvision project on ImageNet-1k
(classification encoders) and COCO 2017 (RetinaNet); torchvision notes that pretrained weights may carry the terms of
their training data. Use here is non-commercial research development only; no model trained from them is promoted or
redistributed without a separate rights review.

## nnU-Net v2

`nnunetv2==2.8.1` (Apache-2.0, PyPI) in its own environment, `C:\MedTwin_Envs\nnunetv2` (Python 3.12.10, created with
uv, files hard-linked from the uv cache). It has its own `torch==2.14.1+cu130` from the PyTorch index, the same build as
`.venv`, and `dynamic-network-architectures==0.4.4`. The full package list is in
`C:\MedTwin_Envs\nnunetv2\freeze-20261209.txt` (80 packages). The project `.venv` is unchanged. The environment is on
C: because D: has 17 GB free and training checkpoints need that space.
