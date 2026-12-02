# Slide claims and organ coverage, checked against the repository (20 November 2026)

This checks the four new slides (Phase I outcome, publications, current status, Phase II plan), the revised architecture flow, and the question "does every organ have its dataset, model and source code?" against this machine. It supersedes the counts in [SLIDE_CLAIMS_CHECK_2026-11-19](SLIDE_CLAIMS_CHECK_2026-11-19.md). Sources:

- `model_registry/models.json`;
- `model_registry/validation_status.json`, regenerated today from the live gates (it lacked three newer models; the old copy is in `artifacts/implementation-2026-11-20/`);
- `docs/validation/models/*.json`;
- `_derived/datasets`;
- `public/anatomy/manifest.json`;
- the training logs.

All results are **internal held-out evaluations** on splits of public datasets. None is an independent or clinical validation.

**Registry today: 47 entries, 0 clinically activatable, 34 research-runnable.** The 34 runnable models are 23 imaging, ECG or video models and 11 tabular or survival models. One model is FAILED (kidney tumour). Two are publisher-pretrained and not runnable from uploads (TorchXRayVision chest X-ray, TotalSegmentator).

## Corrections to the new slides

| Slide text | Repository | Change to |
| --- | --- | --- |
| "11 anatomical systems and 43 reference variants" | Manifest totals: 10 entries (9 organ systems plus a whole-body "hybrid" view), 43 variants, 3,898 atlas structures | "43 reference variants across 9 organ systems plus a whole-body view" |
| "API gateway" (slides 1 and 13) | No separate gateway. The browser calls the FastAPI `/api/v1` service directly, which enforces authentication and case access | "FastAPI REST API" |
| "11 trained models"; 92.6 %, 0.768, 0.917, 0.750 | All four figures match the records | Keep as the Phase I figures. Current state: "34 research models with internal held-out results; 0 clinically activated" |
| "64 browser tests and 1,559 passing Python checks" | Outdated. 20 Nov: **2,301 backend tests pass**. 19 Nov: P0 browser matrix 65/65 in each of 4 configurations. 20 Nov: 17-route walkthrough on desktop and phone with 0 errors | Use the 20 Nov figures |
| Architecture: "Clinical NLP: OCR · BERT · Lab Extraction" | No BERT model is registered or used. NLP is OCR, transparent rules, scispaCy, medSpaCy ConText and RadGraph-XL; MedCAT is off (no approved pack) | "OCR · clinical rules + scispaCy / medSpaCy / RadGraph · lab extraction (BERT: Phase II)" |
| Architecture: "Fusion validation, risk forecasting" | Fusion is an experimental layer. The PAD-UFES pilot showed no significant gain over image-only. Forecasts abstain without a longitudinal cohort | The slide's own caveat ("subject to Phase-II validation") is correct; keep it |
| Publications (slide 2) | Not verifiable from the repository | No change |

## Organ by organ: dataset, model, source code

Source code for every project-trained model is in `ml_training/` (training) and `backend/app/services/` (inference adapters). Weights and datasets are local and excluded from Git.

| System | Datasets prepared locally | Project-trained models and internal result | Gap |
| --- | --- | --- | --- |
| Heart | ACDC, PTB-XL, EchoNet-Dynamic, ARCADE, UCI heart disease, heart-failure survival | ACDC 3D U-Net Dice 0.750. PTB-XL 1D ResNet macro-AUROC 0.917 (0.920 with age and sex). Weak: MIT-BIH beat macro-F1 0.42; EchoNet ejection fraction R² −0.07. Heart-failure Cox C-index 0.671; UCI heart AUROC 0.827 | Improve the weak ECG beat and echo models |
| Brain | RSNA ICH, ISLES 2022, MSD Brain Tumour, MSD Hippocampus | RSNA haemorrhage mean AUROC 0.978 (1,894 test patients). Stroke-lesion Dice 0.752; glioma Dice 0.752; hippocampus Dice 0.875 | Covers these tasks only, not all brain disease |
| Lungs | NLM TB chest X-ray, LIDC nodule manifest | **No project-trained lung model yet.** TB classifier queued (CPU queue 2). TorchXRayVision DenseNet-121 is publisher-pretrained and not runnable from uploads | TB result pending; no nodule model |
| Liver | MSD Liver (131 CT); ILPD, hepatitis and PBC tables | **Liver and tumour SegResNet training now** (epoch 25/50; interim validation Dice liver 0.893, tumour 0.244, not a result). Tabular: ILPD AUROC 0.748, hepatitis 0.941 (22 test cases), PBC Cox C-index 0.786 | Tumour Dice is low so far; judged against its protocol at the end |
| Pancreas | MSD Pancreas | **None yet**; training queued after liver | — |
| Kidneys | KiTS19, kidney-stone CT, UCI CKD | Stone detector AP50 0.629 (mAP 0.231). **Tumour model FAILED** (tumour Dice 0.0); a replacement is queued. CKD AUROC 0.997 (57 test cases) | KiTS rights review still open |
| Small intestine | Kvasir-Capsule | **None yet**; training queued (CPU queue 2) | — |
| Large intestine and GI | Kvasir v2, Kvasir-SEG, GastroVision | Kvasir v2 accuracy 0.926; Kvasir-SEG Dice 0.768; GastroVision 27-class accuracy 0.737, macro-F1 0.553 | Patient-level split limits for Kvasir-SEG |
| Skeletal | MURA, bone-fracture set | **MURA study baseline accuracy 0.822** (3,197 test studies; the MURA evaluation is complete). Fracture detector mAP 0.047 (weak) | Improve fracture detection |
| Muscular | Marzola muscle ultrasound, CC BY 4.0, 8,169 images, prepared 19 Nov | **None yet**; segmentation training queued (CPU queue 2) | — |
| Vascular | ARCADE coronary angiography | Weak: stenosis detector mAP 0.062; SYNTAX vessel segmentation Dice 0.307. The DeepSA adapter is unsupported | No general vascular model |
| Peripheral nerves | BiElast-CTS median nerve ultrasound, CC BY 4.0, prepared 19 Nov | **None yet**; training queued (CPU queue 3) | — |
| Whole body | TotalSegmentator v2 (publisher model) | Anatomy segmentation only; no diagnostic model | — |
| Not on the slides | Blood smears, skin, fetal ultrasound, endocrine and other tables | Malaria accuracy 0.965; leukaemia (C-NMC) 0.807; skin image+metadata macro-F1 0.615; fetal planes accuracy 0.935; HC18 fetal-head segmentation; 9 tabular models | — |

**Corrections to the organ answer the owner pasted.** MURA has been evaluated (0.822). Muscle and peripheral-nerve datasets are present and queued for training, as is the small-intestine dataset (Kvasir-Capsule). Liver training is under way. Lungs have no project-trained model yet; TB is queued. The rest of that answer agrees with the repository.

## Suggested slide wording

- "34 internally evaluated research models (held-out splits of public datasets), 0 clinically activated; liver, pancreas, kidney-tumour, TB, small-bowel, muscle and nerve models in training."
- "43 reference anatomy variants across 9 organ systems plus a whole-body view."
- "Clinical NLP: OCR, transparent clinical rules, scispaCy, medSpaCy and RadGraph today; ClinicalBERT/BiomedBERT comparison planned once an annotated corpus is available."
- "Verification: 2,301 backend tests passing; browser workflow matrix and 17-route walkthrough clean; real-document software check: 70 of 81 legible values extracted, none wrong."
