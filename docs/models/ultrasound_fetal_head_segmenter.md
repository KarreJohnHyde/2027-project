# Model card: Fetal head segmenter and circumference, 2-D ultrasound (HC18, research)

- **Model id:** `ultrasound_fetal_head_segmenter` (registry status `READY_UNVALIDATED`; research-only)
- **Task:** fetal head (filled sonographer ellipse) (1 segment classes + background)
- **Data:** HC18 fetal head circumference (2-D ultrasound) (CC BY 4.0; https://zenodo.org/api/records/1327317); dataset version `72af20128b506949`; subject groups (image-name number) 70/15/15, seed 20261024.
- **Architecture:** MONAI 2D U-Net (32-512 channels, residual units), trained from scratch; best validation epoch 30.
- **Checkpoint:** `artifacts/training/ultrasound_fetal_head_segmenter-20261115T153811Z/model.pt`, SHA-256 `5f529e387444d8c384727f74cc80565013e323c662d85953ef4279fff293d060`.

## Held-out test results (internal, evaluated once)

- Mean foreground Dice per image 0.976 (95% CI 0.974-0.978); macro segment Dice 0.976.
- Whole-vessel Dice 0.976 (95% CI 0.974-0.978), IoU 0.954, HD95 4.6 px at 256 px.
- Without test images that have a near-duplicate in another split (n = 155): mean Dice 0.976.

## Limitations

- Evaluated at the model's 256x256 working resolution; distances are in those pixels, not millimetres.
- The registry found no identifiers in sampled metadata, but source patient IDs are unavailable; patient-level independence cannot be verified. The recorded split and near-duplicate audit are reported above.
- Internal test split from the same source; no external validation.
- Research-only output; not validated for clinical use.

Full report: `docs/validation/models/ultrasound_fetal_head_segmenter.json`.
