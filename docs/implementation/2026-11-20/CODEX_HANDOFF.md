# Codex handoff · 20 November 2026

## Malaria classifier audit

The full native-RGB audit passed. The default prepare-only run completed with `PREPARED_NOT_TRAINED` and still has a registered source-weight rights hold.

- The manifest preflight resolved all 27,558 paths under `C:\MedTwin_Datasets\NIH_Malaria` and measured 331,987,597 bytes. `--sample-per-split 27558` selected every record. The default 512 MiB budget covered all files, so I kept it.
- The byte audit hashed 27,558 files with zero missing, deferred or hash-mismatched files. It found zero cross-split byte-identical sets and zero crossing patient-group keys. [Byte audit](../../../artifacts/audits/malaria-byte-audit-2026-11-20.json)
- The pixel audit decoded 27,558 of 27,558 files with zero failures, zero native-RGB duplicate sets, zero cross-split pixel identity sets and zero identical-pixel label conflicts. The manifest hash was unchanged. [Pixel report](../../../artifacts/audits/malaria-pixel-audit-2026-11-20/report.json) · [Identity findings](../../../artifacts/audits/malaria-pixel-audit-2026-11-20/00-nih-malaria-cell-classification-identity-findings.json)
- Preparation bound the audit as `DATED_AUDIT_BOUND_NO_CURRENT_IMAGE_READ` with pixel `blockers: []`. It opened zero source images, constructed no model and ran no predictions. The registered initialization resource `blood_smear_malaria_cell_classifier:weights` reported `approval_status: REVIEW_REQUIRED` and `allowed: false`. The existing source-weight rights review is the remaining dependency for this initialization. [Preparation receipt](../../../artifacts/audits/malaria-prepare-check-2026-11-20/preparation.json) · [Source snapshot](../../../artifacts/audits/malaria-prepare-check-2026-11-20/source-snapshot.json)

Exact `fit_blockers` from the receipt:

```json
[
  "DATASET_USE_NOT_AUTHORIZED",
  "LICENSE_NOT_VERIFIED",
  "RIGHTS_EVIDENCE_MISSING",
  "WEIGHT_MODIFICATION_REVIEW_REQUIRED"
]
```

## Polyp segmenter serving

The loader builds `ml_training.pretrained_unet.ResNetUNet` with `pretrained=False` and restores the checkpoint state. Unknown segmenter architectures are refused with `UNSUPPORTED_SEMANTIC_SEGMENTER_ARCH`. The MONAI constructor branch is unchanged. The upload path also computes applicability features, so the new architecture explicitly exposes its stem and four ResNet stages to that check. Upload inference still requires the normal checkpoint-bound applicability reference and registration gates.

The CPU tests generated grayscale and RGB checkpoints, obtained the reference inputs from the trainer’s `SegmentationSet`, and captured logits from the app’s `run_model` path. Both matched exactly at `rtol=0, atol=0`. The same tests exercised applicability feature extraction. The unknown architecture test passed.

## OCR candidate comparison

The protocol was declared before the fake-engine run. The runner generates the stress set once, freezes the truth and compares both arms on the same bytes. The synthetic gate requires at least baseline catalogue coverage on each acquisition path, zero wrong numeric outputs and zero assertion reversals. Wrong numeric outputs include spurious results and mismatched units, comparators, intervals or flags. The protocol records PaddleOCR PP-OCRv5 server and EasyOCR English Generation 2 with CRAFT, including release versions, download URLs, verified archive sizes, licence sources and CPU setup. No candidate archives or packages were fetched. Real-engine and private report comparisons remain pending owner approval and review.

The deliberately failing fake adapter returned exit code 1 and status `FAIL`. RapidOCR was `rapidocr-onnxruntime 1.4.4`, the extractor was `rules-v2.1.2`, and neither arm had an extraction error. The two text controls agreed. All three scan thresholds rejected the fake.

| Path | Catalogue fields found, baseline / fake | Wrong values, baseline / fake | Assertion reversals, baseline / fake |
| --- | ---: | ---: | ---: |
| TXT | 61 / 61 | 0 / 0 | 0 / 0 |
| PDF_TEXT | 61 / 61 | 0 / 0 | 0 / 0 |
| PDF_SCAN | 60 / 2 | 1 / 7 | 0 / 1 |

The standalone CLI accepts a trusted local `OcrPage` adapter by module and function name. The test report and generated synthetic documents are in `$env:TEMP/medtwin-codex-focused-2026-11-20/test_fake_adapter_runs_beside_0/comparison/`. Protocol SHA-256 `4774230b0057557b84b269a9ea37cd22475904a8a3bb72181fd5474dd25754ed`.

## Files changed

- [backend/app/services/model_inference.py](../../../backend/app/services/model_inference.py)
- [backend/tests/test_pretrained_segmenter_inference.py](../../../backend/tests/test_pretrained_segmenter_inference.py)
- [docs/validation/protocols/ocr-candidate-v1.json](../../validation/protocols/ocr-candidate-v1.json)
- [scripts/ocr_candidate_compare.py](../../../scripts/ocr_candidate_compare.py)
- [scripts/tests/test_ocr_candidate_compare.py](../../../scripts/tests/test_ocr_candidate_compare.py)
- [docs/presentation/PHASE_II_SLIDE_TEXT_2026-11-20.md](../../presentation/PHASE_II_SLIDE_TEXT_2026-11-20.md), with replacement text for slides 3, 4 and 11–15 based on the two specified repository sources
- `docs/implementation/2026-11-20/CODEX_HANDOFF.md`
- Generated audit evidence is in the three `artifacts/audits/malaria-*-2026-11-20*` paths linked above. The prepare-only directory also contains `config.json` and the copied `split-manifest.csv`.

## Commands and exact results

The Python commands used the existing `.venv`, `CUDA_VISIBLE_DEVICES=-1` and `OMP_NUM_THREADS`, `OPENBLAS_NUM_THREADS`, `MKL_NUM_THREADS` and `NUMEXPR_NUM_THREADS` set to `1`. The inference tests used `MEDTWIN_TORCH_THREADS=1`. The pixel audit used two workers. Audit and test workloads ran sequentially.

```powershell
& .venv/Scripts/python.exe scripts/medtwin_dataset_audit.py --manifest _derived/datasets/nih-malaria-cell-classification/samples.csv --sample-per-split 27558 --output artifacts/audits/malaria-byte-audit-2026-11-20.json
& .venv/Scripts/python.exe scripts/audit_classifier_pixels.py --manifest _derived/datasets/nih-malaria-cell-classification/samples.csv --byte-audit artifacts/audits/malaria-byte-audit-2026-11-20.json --output artifacts/audits/malaria-pixel-audit-2026-11-20 --workers 2
& .venv/Scripts/python.exe -m ml_training.classification_development --task-id nih-malaria-cell-classification --model-id blood_smear_malaria_cell_classifier --display-name 'Malaria audit check' --modality MICROSCOPY --anatomy blood --development-only --prepare-only --pixel-audit artifacts/audits/malaria-pixel-audit-2026-11-20/report.json --output artifacts/audits/malaria-prepare-check-2026-11-20
$codexTestBase = Join-Path $env:TEMP 'medtwin-codex-focused-2026-11-20'
& .venv/Scripts/python.exe -m pytest -p no:cacheprovider --basetemp $codexTestBase -q backend/tests/test_pretrained_segmenter_inference.py scripts/tests/test_ocr_candidate_compare.py
git diff --check -- backend/app/services/model_inference.py
```

- Byte audit, pixel audit and prepare-only each exited `0`. The prepare-only exit confirms receipt creation. Its `fit_blockers` above govern fitting.
- Targeted pytest exited `0` with `6 passed in 55.05s`. The fake-engine test invoked `python -m scripts.ocr_candidate_compare --adapter scripts.tests.test_ocr_candidate_compare:fake_engine --output <pytest-temp>/comparison` and checked its expected exit code and report.
- `git diff --check` exited `0`. The MONAI branch matched the original source in `git show HEAD:backend/app/services/model_inference.py`.
- Used `curl.exe --head` on the three Paddle inference archives and `Invoke-RestMethod` on the EasyOCR release metadata endpoints for `v1.3` and `pre-v1.1.6`. The five byte sizes in the protocol are the measured response metadata.
