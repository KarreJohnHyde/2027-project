# Endoscopy and video scope matrix

| Input/output | Current path | Boundary |
| --- | --- | --- |
| Uploaded raster | Registered 2-D preprocessing/model contracts | Task, checkpoint, rights and input-envelope gates apply. |
| Supported video | `backend/app/services/video_frames.py` | Sampled frames preserve source time; an accepted job is not completed inference. |
| Segmentation | `backend/app/services/model_inference.py` | Source-sized categorical masks, finite logits and declared classes required. |
| PDF containing photographs | Document/page OCR plus explicit raster extraction in private QA | A scanned page may contain text, multiple photos or software screenshots; it is not a native endoscopic video. |

No new endoscopy checkpoint, clinical polyp detection accuracy or whole-video validation is claimed by runtime optimization. Appropriate rights-cleared patient-independent data, target definitions and held-out references remain required. Preserve differing modality outputs and abstain on unsupported inputs.

See [the specialty matrix](UNIVERSAL_SPECIALTY_CAPABILITY_MATRIX.md) and [validation plan](TRAINING_AND_EXTERNAL_VALIDATION_PLAN.md).
