# Codex brief, 20 November 2026 (about 4 hours, while training runs)

Claude Code is running GPU training, a CPU training queue and private document work on this machine. Work only on the tasks below, within the hard rules. When you finish, write `docs/implementation/2026-11-20/CODEX_HANDOFF.md` listing the files you changed, the commands you ran and the exact test results. Claude Code will review the work afterwards.

## Hard rules

- **Never open** `D:\MedTwin_Private` or `C:\Users\johnn\Downloads`. They hold patient documents. Use only synthetic data and the public datasets named below.
- **No GPU, no training, low CPU:** set `CUDA_VISIBLE_DEVICES=-1`. Use at most 2 threads or workers. Do not run the full backend suite (about 30 CPU-minutes); run only the test files you touch.
- **Do not edit** these files; they are in use:
  - `ml_training/segment.py`, `ml_training/pretrained_unet.py`, `ml_training/gpu_guard.py`, `ml_training/volumetric_multichannel.py`, `ml_training/research_2d.py`;
  - `backend/app/services/nlp_processor.py`, `ocr.py`, `ocr_text.py`, `terminology.py`;
  - `model_registry/*.json`, `dataset_registry/tasks.json`, anything under `artifacts/training/` or `artifacts/development/`, and the `.cmd` queue scripts.
- **Do not** download anything, commit, push, delete files, promote a model, or stop or restart the running dev app (ports 8000/8443), Docker, or any `python.exe` you did not start.
- Report only what you measured. Never invent metrics.

## Task 1: unblock GPU training of the malaria classifier (pixel audit)

`ml_training/classification_development.py` refuses to train `blood_smear_malaria_cell_classifier` with `FULL_NATIVE_RGB_AUDIT_REQUIRED`. Produce the audit it requires. The dataset is the public NIH malaria cell images: the manifest is `_derived/datasets/nih-malaria-cell-classification/samples.csv`, with images under `C:\MedTwin_Datasets\NIH_Malaria`.

1. Run the byte audit (`scripts/medtwin_dataset_audit.py --manifest <that manifest relative to the repo root> --output artifacts/audits/malaria-byte-audit-2026-11-20.json`). Raise `--byte-budget-mib` if it needs to cover all 27,558 files, and say so in the handoff.
2. Run the pixel audit (`scripts/audit_classifier_pixels.py --manifest ... --byte-audit ... --output artifacts/audits/malaria-pixel-audit-2026-11-20 --workers 2`).
3. Prove the gate passes **without training**. Run `python -m ml_training.classification_development --task-id nih-malaria-cell-classification --model-id blood_smear_malaria_cell_classifier --display-name "Malaria audit check" --modality MICROSCOPY --anatomy blood --development-only --prepare-only --pixel-audit <the audit report> --output artifacts/audits/malaria-prepare-check-2026-11-20`. Report the `fit_blockers` it writes; the goal is an empty list. If the audit reports decode failures or identity findings, report them; do not edit the manifest.

## Task 2: serving support for the new pretrained-encoder segmenter

Claude Code is training a polyp segmenter whose checkpoint has `"kind": "semantic_segmenter"` and `"arch": "ml_training.pretrained_unet.ResNetUNet"`. Its `arch_params` are `{"spatial_dims": 2, "in_channels": 1|3, "out_channels": N, "encoder": "resnet18", "encoder_source": {...}}`. The class is `ml_training.pretrained_unet.ResNetUNet(in_channels, out_channels, pretrained=False)`; read it, do not edit it.

- In `backend/app/services/model_inference.py`, in the `semantic_segmenter` branch where the network is built, build `ResNetUNet` when `payload["arch"]` is that name. Keep the MONAI U-Net path byte-for-byte unchanged. Refuse any other unknown `arch` with a clear `InferenceNotPermitted` code. The backend already imports from `ml_training` elsewhere, so that import is acceptable.
- Add a backend test. With `pretrained=False` and a fixed seed, save a synthetic checkpoint in the training format, load it through the serving path, and assert that serving logits equal the training-side model's logits on a synthetic image (exact or within 1e-5). Also test that an unknown `arch` is refused.
- Do not register the model or change `models.json`.

## Task 3: OCR candidate comparison harness, with no download

Eleven printed values in real report photos are still unread: a dark photographed echo/ECG printout, one table value cell, and two counts printed without units. Prepare a fair comparison of a stronger OCR engine against the current RapidOCR pipeline.

1. Write `docs/validation/protocols/ocr-candidate-v1.json` with `status DECLARED_BEFORE_RUN`. A candidate is adopted only if, on the synthetic set from `scripts/document_extraction_stress.py`, it finds at least as many catalogued fields as the current engine on every path, has **zero** wrong values, and has zero assertion (negation) reversals. Claude Code will add a private real-document check under the same rule.
2. Write `scripts/ocr_candidate_compare.py`. It takes a pluggable engine adapter (a function from a PIL image to lines with boxes and confidences, matching `app.services.ocr.OcrPage`) and runs the stress set through it and through the current engine side by side. Do this without editing the app's OCR files; wrap or monkeypatch inside the script. Test it with a trivial fake engine.
3. List 2–3 candidate engines or models in the protocol: exact name, version, download URL, file size, licence, CPU/GPU needs, and whether they read rotated or low-contrast printouts. **Do not download any.** The owner approves downloads.

## Task 4 (if time remains): draft slide text for the panel

Write `docs/presentation/PHASE_II_SLIDE_TEXT_2026-11-20.md` with replacement text for the owner's PPT slides:
- 3 (Abstract);
- 4 (Objectives);
- 11 (Research gap);
- 12 (Proposed system);
- 13 (Architecture flow);
- 14–15 (Implementation and algorithms).

Use **only** facts from `docs/presentation/SLIDE_CLAIMS_CHECK_2026-11-20.md` and `docs/research/PHASE_II_ACCURACY_PLAN_2026-11-19.md`. Specifically:
- no API gateway;
- BERT is planned, not implemented;
- 9 organ systems plus a whole-body view;
- 34 internally evaluated research models, 0 clinically activated;
- 2,301 backend tests passing.

Add no new numbers and make no clinical claims.
