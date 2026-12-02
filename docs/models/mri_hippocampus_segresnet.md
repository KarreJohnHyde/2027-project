# Model card: MRI hippocampus head and body segmenter, 3-D (research)

- **Model id:** `mri_hippocampus_segresnet` (registry status `READY_UNVALIDATED`; research evidence only when FAILED; no clinical authorization)
- **Task:** Patient-split segmentation of the anterior (head) and posterior (body and tail) hippocampus on cropped T1 MRI.
- **Data:** CC BY-SA 4.0 (Medical Segmentation Decathlon Task04 Hippocampus); dataset version `f7c55f66c6736864`; patients split {'train': 182, 'val': 39, 'test': 39} (train/val/test) by `sha256(seed:patient_id)`. Citation: Antonelli M, Reinke A, Bakas S, et al. The Medical Segmentation Decathlon. Nat Commun 13:4128 (2022).
- **Input:** channels MRI; in-plane spacing 1-1 mm, slice spacing 1-1 mm; voxel axes RAS; non-zero voxel share 99.9%-100.0% (221 of 221 development cases have more than half their voxels non-zero, i.e. are probably not skull-stripped, so this range does not separate heads with skull from skull-stripped brains). Held-out cases accepted by the gate: 39 of 39.
- **Preprocessing:** crop to the non-zero box, per-channel z-score, resampling to 1 x 1 x 1 mm and back (trilinear); sliding window [32, 48, 32] with overlap 0.5 (gaussian).
- **Architecture:** MONAI SegResNet (init filters 16, blocks [1, 2, 2, 4]/[1, 1, 1]), trained from scratch; best validation epoch 55 of 60 (validation mean case Dice 0.879).
- **Checkpoint:** `artifacts/training/mri_hippocampus_segresnet-run/best.pt`, SHA-256 `166d343db00521d194cac06699972a5a171ec71016fd8ba73d24005fff604bbb`.

## Held-out test results (39 patients, evaluated once through the serving function)

- Mean case macro Dice 0.875 (95% CI 0.864-0.886).
- anterior: Dice 0.883 (95% CI 0.872-0.894) over 39 cases (0 with neither reference nor prediction excluded).
- posterior: Dice 0.867 (95% CI 0.855-0.879) over 39 cases (0 with neither reference nor prediction excluded).
- hippocampus (labels [1, 2]): Dice 0.901 (95% CI 0.893-0.908).
- anterior volume ml vs reference: bias -0.03 mL, limits of agreement -0.45 to 0.38 mL, MAE 0.14 (n = 39).
- posterior volume ml vs reference: bias +0.07 mL, limits of agreement -0.23 to 0.37 mL, MAE 0.14 (n = 39).
- hippocampus volume ml vs reference: bias +0.04 mL, limits of agreement -0.41 to 0.48 mL, MAE 0.18 (n = 39).

## Limitations

- Input is a small T1 MRI crop around one hippocampus as in the Decathlon release; whole-brain scans are outside its envelope.
- Cohort of healthy adults and adults with a psychotic disorder; hippocampal volume here is a research measurement, not a dementia or epilepsy diagnosis.
- Internal held-out test only; no external or clinical validation.
- Research-only output; not clinically validated and not for diagnosis or treatment decisions.
- Trained and evaluated on CPU in float32 (GPU training on hold); serving on a CUDA device uses float16 autocast and can differ slightly.

Full report: `docs/validation/models/mri_hippocampus_segresnet.json`; input envelope: `docs/validation/models/mri_hippocampus_segresnet_input_envelope.json`.
