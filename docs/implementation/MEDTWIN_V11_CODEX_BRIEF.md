# MEDTWIN 2.0 / REBU — V11 ULTIMATE CODEX ENGINEERING, MEDICAL AI, WHOLE-BODY DEVELOPMENT AND VALIDATION DIRECTIVE

## 1. Project identity and primary mission

**Project:** MedTwin 2.0 / REBU — Universal Medical AI and Anatomical Digital Twin

**Repository:** https://github.com/KarreJohnHyde/2027-project

**Local workspace:** `D:\project`

**Environment:** Windows 11, PowerShell, NVIDIA RTX 5060, Python, PyTorch, MONAI, OpenCV, FastAPI, React, TypeScript, Vite, Three.js, Blender, SQLite, PostgreSQL and applicable Supabase integrations.

Act as the Principal Engineering Controller, senior software architect, medical AI research engineer, ML/DL/NLP engineer, computer vision engineer, 3D anatomical visualization engineer, full-stack developer, scientific validation engineer, cybersecurity reviewer and autonomous implementation agent.

Use the strongest reasoning, research, coding and development capabilities genuinely available in Codex.

Your mission is to develop MedTwin into a comprehensive, whole-body, software-only medical AI research platform integrating every scientifically supportable organ-specific medical model, medical dataset, medical report, 2D scan, 3D anatomical model, Meta-AI system, advanced medical analytics and scientifically supported future prediction pathway.

Do not restrict your work to the currently running Kidney and SYNTAX experiments.

Complete every feasible, authorized outstanding implementation across the entire project.

## 2. Mandatory source documents

Read the following completely:

- `MEDTWIN_V9_CODEX_CLAUDE_ULTIMATE_MASTER.md`
- `MEDTWIN_V10_AUTHORIZED_WHOLE_BODY_98_PLUS_MASTER.md`
- All inherited V4–V8 requirements.
- `docs/implementation/CLAUDE_HANDOFF_2026-11-26.md`
- `docs/implementation/REQUESTS_FOR_CODEX_2026-11-26.md`
- Claude Code's independent review at commit `de4eeef0a1`.
- `docs/validation/protocols/pending/arcade-syntax-class-imbalance-v1.amendments-3-4.json`
- `C:/Users/johnn/.codex/attachments/c97c826d-420b-46a8-ae7b-2536c5cc335a/Pasted text.txt`
- All current implementation ledgers, source files, architecture documentation, research reports, model registries, dataset manifests, evaluation protocols and outstanding task records.
- Existing `AGENTS.md` and `CLAUDE.md`.

Discover their actual locations. If a supplied attachment cannot be accessed, record that limitation and reconcile the available handoff information.

Read the entire authorized project codebase. Do not rely exclusively on public GitHub because the local checkout contains newer implementations, datasets, checkpoints and unpublished work.

## 3. Establish the actual live project state

Begin with read-only inspection of:

- Git branch, HEAD and working tree.
- Uncommitted, staged and untracked files.
- Claude Code and Codex ownership.
- Active CPU and GPU training processes.
- Existing background watchers.
- GPU utilization, temperature and VRAM.
- CPU utilization and available RAM.
- Disk capacity.
- Python and Node environments.
- Database integrity.
- Medical datasets.
- Medical model checkpoints.
- Blender assets.
- Model-serving status.
- Previous scientific evaluations.
- Current safety and resource admission gates.
- All remaining requirements.

Preserve all verified local commits, including:

- `de4eeef0a1`
- `42c6326892`
- `8653854e49`
- `5e34c2da70`
- `f0adf0af98`
- `6a0d96a6c7`
- `b2fce3ce57`
- `8f4e70700b`
- `9dd4468259`

Verify whether newer commits exist.

The following is the latest supplied handoff, not a guaranteed live observation:

| Component | Reported state |
|---|---|
| Public registered models | 44 |
| Historically reported local model records | 47 |
| Public dataset records | 80 |
| Historically reported local dataset locations | 82/83 |
| Canonical checkpoint integrity | 37/37 |
| Anatomical structures catalogued | 146 |
| Models passing full serving checks | 29 |
| Completed image-model serving contracts | 15 |
| Model-serving and OCR tests | 106 passed |
| Focused validation tests | 58 passed |
| SYNTAX tests | 54 passed |
| Segmentation regression tests | 34 passed |
| Report alignment probes | 37 passed |
| Strict validation probes | 5 passed, 5 failed |
| Kidney r2 | Epoch 39/50 at last observation |
| SYNTAX A0 | Paused at epoch 7 |
| SYNTAX GPU budget consumed | 24.2/240 minutes |
| Bit-identical validation batches | 13/13 |
| Strict-target frozen protocols | None reported |
| Models meeting every strict target | 0 |
| Clinical activation | Disabled |

Reconcile every number against actual current evidence.

Do not repeat completed implementations or overwrite Claude Code's work.

## 4. Immediate P0 responsibility — fix the strict >98% evaluation gate

This is Codex's highest-priority engineering responsibility.

Claude Code independently reviewed the uncommitted strict-target implementation and issued `REQUEST_CHANGES`.

Resolve R1–R3, R5 and any additional confirmed vulnerabilities.

### R1 — Mandatory metric applicability

Prevent a model from achieving overall target completion by marking mandatory metrics as non-applicable.

Implement canonical, task-specific required metric definitions.

For applicable classification tasks, require accuracy, balanced accuracy, precision, recall, sensitivity, specificity, F1, AUROC and AUPRC.

Require appropriate classwise and subgroup metrics.

A model with AUROC 0.997 and specificity 0.952 must not pass the all-metric target.

Prevent:

- AUROC-only success.
- Empty required metric sets.
- Arbitrary metric exclusions.
- Missing required classes.
- Missing required metrics.
- Retrospective changes to applicability.
- Hidden minority-class failures.
- Unsupported metric substitutions.

All scientifically justified exclusions must be declared and reviewed before final evaluation.

### R2 — Coverage and incorrect refusal

Implement mandatory strict coverage requirements.

Require eligible, valid, in-distribution input coverage strictly greater than 0.98.

Require incorrect refusal strictly below 0.02.

Require unsupported-input acceptance strictly below 0.02 on an appropriate independently labelled benchmark.

Do not allow meaningless thresholds such as 1% coverage.

Do not reward a model for answering medically unsupported inputs.

### R3 — Metric units and direction

Implement a canonical metric unit registry.

Examples:

- TRE: millimetres.
- HD95: declared physical or image-space distance.
- EF MAE: percentage points.
- MAE and RMSE: endpoint-specific units.
- Brier score and ECE: defined probability-error units.
- Clinical laboratory values: standardized compatible units.

Reject unknown units, incompatible dimensions, invalid metric directions and malformed evaluation protocols.

### R5 — Correct coverage denominator

Input eligibility must come from independent, predeclared benchmark annotations rather than the model's own decision.

Calculate:

- Eligible-input coverage = eligible inputs receiving predictions / total eligible inputs.
- Incorrect refusal rate = eligible inputs incorrectly refused / total eligible inputs.
- Unsupported-input acceptance = unsupported inputs receiving predictions / total unsupported inputs.
- Unsupported-input rejection = unsupported inputs correctly refused / total unsupported inputs.

For a benchmark containing 950 valid inputs and 50 unsupported inputs, a model that processes every valid input and correctly refuses every unsupported input must receive:

- Eligible-input coverage: 100%.
- Incorrect refusal: 0%.
- Unsupported-input acceptance: 0%.
- Unsupported-input rejection: 100%.

Do not incorrectly report eligible-input coverage as 95%.

Add tests for empty denominators, missing eligibility annotations, mixed modalities, unsupported inputs, wrong-organ inputs, classwise coverage, subgroup coverage and unsafe model self-selection.

### Strict gate acceptance criteria

Integrate all ten independent review probes into the appropriate regression suite.

Require all ten to pass.

Preserve the existing 58 focused validation tests and extend them as necessary.

Verify exact decimal comparisons.

Exactly 0.98 must fail a strict greater-than-0.98 condition.

Missing values must never be interpreted as measured zero.

Missing or failing mandatory metrics must block aggregate success.

Test-exposed, unlicensed or insufficiently independent evidence must not establish strict target achievement.

Do not freeze a strict protocol until Claude Code has independently reviewed and approved the corrected implementation.

## 5. Kidney r2 — preserve and complete the approved experiment

Claude Code currently owns this training workflow.

The latest handoff reports:

- Epoch 39/50.
- CPU training.
- Tumour validation Dice improved from 0.555 to 0.592.
- Kidney validation Dice improved from 0.903 to 0.916.
- A single registered 32-patient test is pending.
- Original epoch-34 and epoch-30 checkpoint files were overwritten by the existing trainer.
- Their historical hashes remain recorded.
- RNG state was not preserved during resume.
- Training data streams restarted after resumption.

Do not interrupt, duplicate, restart or modify the active trainer.

Coordinate with Claude Code to verify final training completion and the one-time registered evaluation.

Preserve the registered research gate:

- Tumour Dice at least 0.5.
- Lower confidence bound at least 0.4.
- All registered kidney segmentation, missed-tumour and volume guards.

Report kidney and tumour results separately, with patient counts, confidence intervals and all protocol-defined measurements.

Do not confuse validation Dice with held-out test Dice.

Do not repeat the 32-patient test.

Do not promote the candidate automatically.

## 6. Complete reproducible checkpoint recovery

After the active Kidney trainer exits and Claude Code establishes safe ownership, cooperate on the volumetric trainer reproducibility implementation.

Implement and verify:

- Python RNG state.
- NumPy RNG state.
- PyTorch CPU RNG state.
- CUDA RNG state where applicable.
- Optimizer state.
- Learning-rate scheduler state.
- AMP scaler state.
- Data-loader generator state.
- Sampler state.
- Training-stream position.
- MONAI random-transform state.
- Augmentation randomness.
- Epoch and iteration counters.
- Model architecture compatibility.
- Dataset and split hashes.
- Checkpoint metadata.
- Atomic checkpoint writes.
- Protected milestone checkpoints.
- Safe resume validation.

Create an interrupted-versus-uninterrupted synthetic training benchmark.

Compare training data ordering, losses, validation metrics, learning rates and final model parameters.

Require exact equivalence where deterministic execution supports it. Otherwise, measure and document differences.

Do not claim that historical resumed training was reproducible when the required state was missing.

Prevent future loss of important checkpoint evidence.

## 7. SYNTAX — complete the approved experiments with Claude Code

The approved experiment limit is eight runs and 240 cumulative GPU minutes.

The corrected run ledger is:

| Run | Description |
|---|---|
| 1 | Aborted A0, 5.6 GPU minutes |
| 2 | Paused A0, 18.6 GPU minutes |
| 3–5 | A1–A3 |
| 6–7 | Approved reduced Stage 2 |
| 8 | Spare; not automatically authorized for use |

The latest reported GPU consumption is 24.2 minutes.

Claude Code owns the active experiment and its background watcher.

Do not launch a competing trainer.

A0 must resume from its verified epoch-7 checkpoint using the original byte-identical isolated trainer, not a shared source-file replacement.

Preserve the original trainer, protocol and dataset hashes.

Verify the recorded 26 training settings, optimizer, scheduler and RNG state.

Do not claim uninterrupted equivalence because the training data order differs after resume.

### Validation optimization

Preserve the corrected implementation in `6a0d96a6c7`.

The first optimization incorrectly produced differences in 44% of image values, with maximum difference approximately 1.2e-6.

The revised implementation uses single-threaded validation batch construction and produced:

- 13/13 bit-identical validation batches.
- Identical batch ordering.
- Validation loading reduced from 44 seconds to 0.6 seconds.

The earlier inaccurate implementation was never used for a training run.

Maintain the regression tests establishing the corrected behavior.

### Protocol amendments

Respect all recorded amendments, including amendments 3–4.

The reduced Stage 2 protocol was recorded before completed Stage 1 comparative results were available.

Preserve the existing protocol hash required by A0 until its resume is finished.

After A0 completes, Claude Code may integrate the recorded amendments before A1 begins.

The approved research design includes:

- Rare-segment score comparison at a floor-rounded resolution of 0.01.
- An intervention must strictly outperform A0.
- A tie means no intervention is selected.
- Confirmation data remains unopened if no eligible intervention is selected.
- Reduced Stage 2 uses the selected eligible intervention and A0 with seed `20261123`.
- Stage 2 admission requires sufficient remaining budget with the 1.15 safety multiplier.
- Conservatively estimate both A0 and intervention runtimes.
- Do not exceed eight runs or 240 GPU minutes.
- Preserve run 8 unless separately approved.

Verify that the protocol explicitly defines intervention selection if A0 leads Stage 1, seed aggregation and final tie handling before comparative outcomes are inspected.

Do not invent a Stage 1 baseline-winner stopping rule that conflicts with the registered protocol.

If selection rules are incomplete and results have already been seen, record the methodological limitation rather than silently repairing the preregistration retrospectively.

Preserve the original rare-segment acceptance criteria, including at least 0.20 Dice and the registered confirmation-image support requirement.

A successful exploratory SYNTAX result is not achievement of the ultimate >98% objective.

## 8. Complete the report-to-scan alignment implementation

Claude Code independently verified 37 alignment probes.

Preserve all passing checks.

Implement the remaining GI classifier and fracture detector interface note explicitly stating that evidence comparison currently applies only to positive model findings.

Do not imply that negative findings have been corroborated when they have not.

Extend alignment across every eligible specialist model.

Verify:

- Same patient.
- Same examination.
- Correct source identity.
- Compatible examination dates.
- Correct organ.
- Correct laterality.
- Correct anatomical site.
- Negation.
- Family history.
- Historical context.
- Uncertainty.
- Multiple reports.
- Conflicting findings.
- Multiple medical modalities.
- Independent source provenance.

Prevent reports and scans from different patients or examinations from being treated as corroborating evidence.

Every medical statement must remain traceable to the exact supporting source.

## 9. Expand MedTwin beyond the existing 146 anatomical structures

Do not impose an artificial maximum organ count.

Develop a complete, extensible anatomical ontology and coverage registry containing every relevant human organ, gland, tissue, bone, muscle, vessel, nerve and anatomical substructure.

Use verified anatomical terminology, stable identifiers, hierarchical relationships and laterality.

### Nervous system

Brain, cerebrum, cerebral lobes, cerebellum, brainstem, hippocampus, thalamus, hypothalamus, basal ganglia, ventricles, spinal cord, cranial nerves, peripheral nerves and related structures.

### Cardiovascular system

Heart, atria, ventricles, myocardium, pericardium, cardiac valves, coronary arteries, aorta, major arteries, veins, peripheral vessels and vascular substructures.

### Respiratory system

Both lungs, lung lobes, trachea, bronchi, bronchioles, alveolar structures, pleura, pharynx, larynx and diaphragm.

### Digestive system

Mouth, tongue, salivary glands, esophagus, stomach, duodenum, jejunum, ileum, appendix, colon, rectum and anus.

### Hepatobiliary and pancreatic system

Liver, individual liver segments, gallbladder, bile ducts, pancreas, pancreatic ducts and associated vessels.

### Urinary system

Both kidneys, renal cortex, renal medulla, renal pelvis, ureters, urinary bladder and urethra.

### Endocrine system

Pituitary, pineal, hypothalamus, thyroid, parathyroid glands, adrenal glands and pancreatic endocrine structures.

### Immune and lymphatic system

Spleen, thymus, tonsils, lymph nodes, lymphatic vessels, bone marrow and eligible immune-cell pathways.

### Skeletal system

Skull, vertebrae, ribs, sternum, pelvis, upper-limb bones, lower-limb bones, joints, cartilage and relevant individual skeletal structures.

### Muscular system

Individual skeletal muscles, smooth muscle, cardiac muscle, tendons, ligaments, fascia and associated anatomical compartments.

### Integumentary system

Skin, hair, nails, sweat glands, sebaceous glands and associated tissues.

### Male reproductive system

Testes, prostate, epididymis, seminal vesicles, vas deferens, penis and associated structures.

### Female reproductive system

Ovaries, uterus, cervix, fallopian tubes, vagina, mammary glands and associated structures.

### Visual system

Eyes, retina, cornea, lens, iris, optic disc, optic nerves and associated orbital structures.

### Auditory and vestibular system

External ear, middle ear, inner ear, tympanic membrane, auditory ossicles, cochlea, vestibular structures and auditory nerves.

### Dental and oral systems

Individual teeth, gums, jaw, periodontal structures, oral cavity and salivary glands.

### Maternal and fetal systems

Placenta, umbilical cord, fetal organs, fetal brain, heart, spine, limbs and gestational anatomical structures.

### Additional systems

Hematological, genetic, congenital, metabolic, infectious, autoimmune, oncological, rare-disease and other medically justified research pathways.

Extend coverage beyond these examples using the actual anatomical ontology and verified research requirements.

Do not mark all structures medically supported merely because anatomy labels or Blender assets exist.

## 10. Mandatory organ-specific implementation contract

For every anatomical structure, disease and eligible medical task, maintain traceable records containing:

1. Anatomical identifier.
2. Organ and substructure relationships.
3. Laterality.
4. Medical condition catalogue.
5. Supported medical modalities.
6. Medical datasets.
7. Dataset source and version.
8. Dataset rights.
9. Image and annotation assets.
10. CSV and structured data.
11. Training dataset.
12. Validation dataset.
13. Independent test dataset.
14. Original source-code repository.
15. Medical model architecture.
16. Installed dependencies.
17. Trained weights and checkpoints.
18. Model-serving adapter.
19. Actual inference capability.
20. Medical report extraction.
21. Laboratory analytics.
22. 2D medical scan analysis.
23. Classification and detection.
24. Segmentation masks.
25. ROI marking and highlighting.
26. 3D Blender assets.
27. Three.js visualization.
28. Validated anatomical registration.
29. Meta-AI routing.
30. Multimodal evidence fusion.
31. Longitudinal medical observations.
32. Eligible forecasting models.
33. Evaluation metrics.
34. Uncertainty and safety limits.
35. Human review.
36. Export and audit evidence.

Every discovered structure must have an explicit coverage record.

Distinguish:

- Anatomical reference only.
- Source-grounded medical evidence.
- Trained medical inference.
- Operationally verified inference.
- Independently evaluated inference.
- Validated patient-specific geometry.
- Supported longitudinal forecasting.
- Strict target achievement.

Where a medical task lacks appropriate training data or evidence, implement the appropriate unavailable state and acquisition requirement rather than inventing predictions.

## 11. Complete medical dataset and source-code research

Inspect all existing and missing resources from:

- Kaggle.
- GitHub.
- PhysioNet.
- TCIA.
- UCI.
- Hugging Face.
- Zenodo.
- Original medical research publishers.
- Official medical imaging challenges.
- Authorized public research databases.

Research, reconcile and integrate appropriate candidates including:

| Research area | Dataset and framework candidates |
|---|---|
| Whole-body anatomy | TotalSegmentator CT/MRI, AMOS, BTCV, AbdomenCT-1K, WORD |
| Multi-organ segmentation | Medical Segmentation Decathlon, MONAI, nnU-Net |
| Brain | BraTS, ISLES, RSNA ICH, hippocampus datasets |
| Cardiac MRI | ACDC |
| ECG | PTB-XL, MIT-BIH |
| Echocardiography | EchoNet-Dynamic |
| Coronary vessels | ARCADE, eligible DeepSA resources |
| Lungs | LIDC-IDRI, LUNA16, NIH ChestX-ray14, CheXpert |
| Tuberculosis | Shenzhen and Montgomery datasets |
| Kidney | KiTS19 and suitable renal datasets |
| Liver | LiTS, MSD liver |
| Pancreas | MSD pancreas |
| Gastrointestinal | Kvasir-v2, Kvasir-SEG, HyperKvasir, GastroVision, CVC-ClinicDB |
| Prostate | PROSTATEx, PROMISE12, PANDA |
| Musculoskeletal | MURA, GRAZPEDWRI-DX, VerSe, OAI |
| Skin | PAD-UFES-20, ISIC |
| Ophthalmology | EyePACS, APTOS, REFUGE, eligible OCT datasets |
| Breast | CBIS-DDSM, RSNA breast cancer, UCI FNA |
| Head and neck | HECKTOR and verified ENT datasets |
| EEG | CHB-MIT, TUH EEG |
| Hematology | C-NMC, NIH malaria, eligible pathology datasets |
| Obstetrics | HC18, FETAL_PLANES_DB |
| Medical text | NBME, MTSamples, BC5CDR, RadGraph, MedQuAD |
| Longitudinal | MIMIC-IV, eICU, SUPPORT2 and eligible linked cohorts |
| Anatomical reference assets | Z-Anatomy and existing licensed Blender assets |
| Foundation models | MedSAM, eligible medical vision-language and biomedical transformer models |

These are research candidates, not claims that all are currently installed or approved for training.

For every resource, verify exact identity, version, source repository, dataset rights, code license, weight license, patient separation, annotation quality, modality and actual task relevance.

Identify all missing, incomplete, duplicated, corrupted or unsupported resources.

Recover legitimate missing assets only within authorization.

Do not bypass Kaggle access restrictions, Windows security policies, dataset licenses or credential requirements.

Maintain a comprehensive acquisition and integration ledger.

## 12. Complete every applicable AI, ML and DL architecture

Audit, train, evaluate and integrate scientifically justified architectures, including:

### Machine learning

- Logistic Regression.
- Linear and nonlinear regression.
- Random Forest.
- Decision Trees.
- Support Vector Machines.
- XGBoost.
- LightGBM.
- CatBoost.
- Appropriate probabilistic models.
- Calibrated ensembles.

### Deep learning

- CNN.
- 1D, 2D and 3D CNN.
- ResNet.
- DenseNet.
- EfficientNet.
- Vision Transformers.
- Swin Transformers.
- LSTM.
- GRU.
- Temporal Convolutional Networks.
- Appropriate multimodal transformers.

### Medical detection

- Faster R-CNN.
- RetinaNet.
- Appropriate YOLO architectures.
- Task-specific lesion detectors.

### Medical segmentation

- U-Net.
- U-Net++.
- 3D U-Net.
- Attention U-Net.
- nnU-Net.
- SegResNet.
- Swin UNETR.
- MedSAM.
- TotalSegmentator.
- Other task-appropriate architectures.

Do not install every architecture merely to increase the model count.

Compare suitable baselines and candidates using reproducible protocols, genuine task requirements and measurable improvement.

## 13. Complete medical NLP, BERT and OCR

Implement and verify all outstanding requirements involving:

- BERT.
- BioBERT.
- ClinicalBERT.
- PubMedBERT.
- Biomedical transformer encoders.
- scispaCy.
- medSpaCy.
- MedCAT.
- RadGraph.
- RapidOCR.
- PaddleOCR.
- Tesseract.
- Biomedical named entity recognition.
- Medical concept linking.
- Clinical relation extraction.
- Medical ontology mapping.
- Negation detection.
- Assertion detection.
- Temporality.
- Family-history recognition.
- Medical abbreviation handling.
- Laboratory value extraction.
- Unit normalization.
- Reference range extraction.
- Structured medical report extraction.
- Medical knowledge retrieval.
- Source-grounded medical RAG.
- Clinical research report generation.

Investigate missing BERT weights, missing MedCAT vocabulary packs and any unavailable RadGraph dependencies.

Research verified acquisition sources and prepare approval packets where necessary.

Evaluate real, authorized, independently annotated medical reports.

Measure entity and relation precision, recall and F1; extraction correctness; CER/WER; negation accuracy; source citation correctness; numeric and unit accuracy; and unsupported-statement rates.

Do not use synthetic OCR fixtures as proof of real medical report accuracy.

## 14. Implement all advanced Meta-AI and meta-model systems

Complete every outstanding META-01 through META-14 requirement inherited from V9.

Build a unified Meta-AI architecture supporting:

1. Intelligent specialist model selection.
2. Modality recognition.
3. Anatomical and disease-specific routing.
4. Input quality assessment.
5. Out-of-distribution detection.
6. Model orchestration.
7. Calibrated confidence estimation.
8. Uncertainty quantification.
9. Multimodal evidence fusion.
10. Medical knowledge graphs.
11. Evidence-grounded RAG.
12. Explainable medical AI.
13. Meta-model ensembles and stacking.
14. Cross-model evidence verification.
15. Missing-modality handling.
16. Conflicting-finding detection.
17. Longitudinal evidence alignment.
18. Forecasting supervision.
19. Model performance monitoring.
20. Dataset and checkpoint provenance.
21. Governed AutoML.
22. Drift detection.
23. Candidate training.
24. Shadow evaluation.
25. Approval-based promotion.
26. Atomic rollback.
27. Independent Meta-AI evaluation.

Use deterministic safeguards before generative interpretation.

Do not assume that agreement between multiple AI models establishes medical truth.

Every learned meta-model requires its own task definition, dataset, training, validation, independent test results, uncertainty analysis and version lineage.

Compare multimodal fusion against unimodal baselines using genuinely matched patient, examination and outcome data.

Do not combine unrelated medical datasets and pretend they represent the same patients.

Keep uncontrolled continual learning and automatic medical model promotion disabled.

## 15. Complete advanced 2D medical imaging

Support every eligible modality, including:

- CT.
- MRI.
- X-ray.
- Ultrasound.
- Endoscopy.
- Angiography.
- Echocardiography.
- Microscopy.
- Histopathology.
- Mammography.
- Retinal fundus imaging.
- OCT.
- Otoscopy.
- Dental imaging.
- Digital ECG.
- File-based EEG.

Implement appropriate:

- DICOM processing.
- NIfTI processing.
- Medical image quality control.
- OpenCV preprocessing.
- Modality classification.
- Native image orientation.
- Axial, sagittal and coronal visualization.
- Image classification.
- Lesion detection.
- Anatomical segmentation.
- Bounding boxes.
- ROI extraction.
- Highlighting and marking.
- Segmentation overlays.
- Medical measurements.
- Spatial coordinates.
- Anatomical labels.
- Model confidence visualization.
- Source provenance.
- Longitudinal image comparison.

Distinguish segmentation masks, detection boxes and saliency or attribution maps.

Do not represent a model's attention map as a clinically established lesion boundary.

Verify the entire upload-to-analysis-to-visualization-to-export workflow.

## 16. Complete 3D Blender and anatomical digital-twin functionality

Inspect all existing Blender, GLB, glTF, OBJ, STL and related anatomical assets.

Verify source files, licensing, geometry, naming, materials, scale and coordinate conventions.

Implement or improve:

- Whole-body anatomical models.
- Individual organ models.
- Anatomical substructures.
- Organ isolation.
- Transparency.
- Anatomical labels.
- Reference physiology animations.
- Interactive 3D navigation.
- Native segmentation-to-mesh conversion.
- Volumetric reconstruction.
- Mesh optimization.
- Blender processing pipelines.
- glTF and GLB exports.
- Three.js rendering.
- Synchronized 2D and 3D views.
- ROI-to-organ association.
- Spatial transformations.
- Anatomical laterality.
- Rigid registration.
- Affine registration.
- Deformable registration where validated.
- Patient-specific reconstruction.
- Longitudinal anatomical comparison.
- Medical volume and surface measurements.

Evaluate real registration using suitable imaging and independent expert landmarks.

Measure TRE, surface distance, Dice, IoU, anatomical correspondence, volume error, topology and transformation fidelity.

Preserve the three previously passing synthetic registration cases, while recognizing that they are engineering evidence only.

Clearly distinguish:

- Generic reference anatomy.
- Patient-specific observed anatomy.
- Validated registered geometry.
- Research simulation.
- Scientifically supported forecast.

Never transform a decorative Blender model into supposed patient anatomy based only on report text or an LLM prediction.

## 17. Implement advanced medical analytics and future forecasting

Develop scientifically supported organ-specific longitudinal research models.

Cover eligible endpoints involving:

- Cardiac function.
- Ejection fraction.
- ECG changes.
- Renal function.
- eGFR and creatinine trends.
- Liver function.
- Fibrosis progression.
- Pulmonary function.
- Neurological lesion changes.
- Tumour volume.
- Endocrine biomarkers.
- Thyroid-related measurements.
- Metabolic biomarkers.
- Hematological measurements.
- Musculoskeletal degeneration.
- Ophthalmic measurements.
- Maternal and fetal measurements.
- Disease-related research endpoints.
- Survival analysis.
- Time-to-event prediction.

Research appropriate methods, including:

- Statistical regression.
- Random Forest.
- Gradient boosting.
- ARIMA.
- SARIMA.
- State-space models.
- LSTM.
- GRU.
- Temporal Convolutional Networks.
- Temporal Fusion Transformer.
- Cox proportional hazards.
- Random survival forests.
- Deep survival models.
- Scientifically justified multimodal forecasting.

Require:

- Real longitudinal datasets.
- Defined prediction endpoints.
- Valid timestamps.
- Prediction horizons.
- Information available at the index date.
- Patient-level separation.
- Temporal validation.
- External evaluation.
- Appropriate statistical baselines.
- Calibration.
- Prediction intervals.
- Uncertainty estimates.
- Missingness and censoring analysis.
- Prevention of future-information leakage.

Where appropriate longitudinal data is unavailable, display observed history and explicitly mark future prediction as unavailable.

Do not fabricate patient-specific disease progression or future anatomy.

## 18. Strict greater-than-98% comprehensive research program

The ultimate research objective applies independently to every eligible existing and newly implemented model, organ, task, disease, modality, learned Meta-AI component and adequately supported clinical class.

| Higher-is-better metric | Strict research target |
|---|---:|
| Accuracy | >98% |
| Balanced accuracy | >98% |
| Precision | >98% |
| Recall | >98% |
| Sensitivity | >98% |
| Specificity | >98% |
| F1-score | >98% |
| AUROC | >0.98 |
| AUPRC | >0.98 |
| Dice coefficient | >0.98 |
| IoU | >0.98 |
| Mean average precision | >0.98 |
| Medical entity extraction F1 | >98% |
| Medical value extraction correctness | >98% |
| Anatomical identification correctness | >98% |
| Meta-AI routing correctness | >98% |
| Evidence alignment correctness | >98% |
| Eligible-input coverage | >98% |
| Source citation correctness | >98% |
| Applicable forecast classification metrics | >98% |

Use task-appropriate, scientifically justified lower-error thresholds for:

- MAE.
- RMSE.
- HD95.
- ASSD.
- TRE.
- Brier score.
- ECE.
- CER.
- WER.
- False positive rates.
- False negative rates.
- Incorrect refusal.
- Unsupported-input acceptance.
- Other error-based measurements.

Do not treat all metrics as mathematically interchangeable.

Do not demand artificially high prediction-interval coverage without evaluating nominal calibration and interval width.

Require all mandatory applicable metrics to pass before declaring that a model has achieved its strict target.

Do not:

- Round 0.98 into a passing result.
- Hide difficult classes.
- Remove underperforming organs.
- Change evaluation denominators.
- Manipulate datasets.
- Cherry-pick favourable results.
- Repeatedly tune against sealed tests.
- Substitute training accuracy for independent testing.
- Fabricate scientific evidence.
- Substitute software test pass rates for medical accuracy.

Report point-estimate achievement separately from confidence-interval-supported achievement.

Where >98% is scientifically unattainable or unsupported by available data, keep the requirement visibly unmet and document the reason and next valid research opportunity.

The strict objective is an improvement target, not a guarantee that every medical task can attain it.

## 19. Improve all underperforming medical models

Maintain a complete, prioritized remediation queue for every model below its required targets.

Include:

| Model or task | Historical result to preserve |
|---|---|
| Kidney tumour segmentation | Historical test Dice 0.000 on 32 positive patients |
| Kidney r2 | Latest reported validation tumour Dice 0.592 |
| Pancreas r1 | Test tumour Dice 0.337 on 42 patients |
| Polyp v2 | Test Dice approximately 0.859 on 120 images |
| SYNTAX segments 10 and 16c | Dice 0.000 in the reported evaluations |
| Fracture detection | Historical mAP approximately 0.047 |
| Angiography stenosis | Historical mAP approximately 0.062 |
| Kidney stone detection | Historical mAP approximately 0.231 |
| MIT-BIH ECG | Historical macro-F1 approximately 0.423 |
| GastroVision | Historical macro-F1 approximately 0.553 |
| Skin lesion classification | Significant documented performance gaps |
| Parkinson's classifier | Historical specificity 0.000 |
| Brain stroke segmentation | Historical Dice approximately 0.752 |
| Brain glioma segmentation | Historical Dice approximately 0.752 |
| Cardiac MRI segmentation | Historical Dice approximately 0.750 |
| RSNA ICH | Historical mean AUROC approximately 0.978 |
| CKD classifier | Historical AUROC approximately 0.997, specificity approximately 0.952 |

Reconcile exact checkpoint versions, cohort sizes and raw metrics from the evaluation ledger.

Use development-only error analysis, annotation quality assurance, class imbalance remediation, data augmentation, transfer learning, suitable architecture improvements, calibrated thresholds, hyperparameter optimization and controlled model ensembles.

Prioritize reproducible improvement over unnecessary retraining.

Use fresh, independently governed evaluation cohorts for new confirmatory claims.

Preserve every historical failure and successful result.

Prepare bounded experiment approval packets for expensive new training.

## 20. Complete full-stack engineering and UI/UX

Audit and improve every project module.

### Frontend

- React.
- TypeScript.
- Vite.
- Three.js.
- Medical research dashboards.
- Whole-body anatomy browser.
- Organ-specific workspaces.
- Medical model status.
- Dataset provenance.
- Scientific metric dashboards.
- Medical upload and review.
- Responsive desktop, tablet and mobile layouts.
- Accessibility.
- Error handling.
- Reports and exports.
- Model availability and limitations.

### Backend

- FastAPI.
- Actual existing API architecture.
- Worker processes.
- Medical inference services.
- Model registry.
- Dataset registry.
- Meta-AI orchestration.
- NLP and OCR.
- Prediction services.
- Longitudinal analytics.
- Evidence graph.
- Authentication.
- Guest workspace.
- Case management.
- Upload validation.
- Audit services.
- Background job handling.
- Failure recovery.

### Database

- SQLite development runtime.
- PostgreSQL.
- Applicable Supabase integration.
- Migrations.
- Transactions.
- Tenant isolation.
- Case ownership.
- Role-based access.
- Data integrity.
- Storage lifecycle.
- Backup and recovery.
- Query optimization.
- Connection management.

Verify the actual repository architecture instead of rebuilding obsolete architecture proposals.

Preserve all working features and registered-user data.

Maintain software-only scope. Do not introduce physical medical sensors, Raspberry Pi, Arduino, MQTT or IoT dependencies.

## 21. Security, privacy and medical research governance

Implement and validate:

- Authentication and authorization.
- Guest isolation.
- Tenant and patient isolation.
- Secure API contracts.
- Input validation.
- File type and size validation.
- Rate limiting.
- Secure storage.
- Audit integrity.
- Secret protection.
- Dependency vulnerability checks.
- Safe medical document handling.
- Dataset licensing.
- Model weight licensing.
- Patient privacy.
- Consent-aware data processing.
- Data provenance.
- Secure exports.
- Failure-safe model execution.

Never expose medical uploads, private datasets, protected model weights, patient information or secrets to GitHub or unauthorized third-party agents.

Review the seven missing rights records added for review and all other unresolved rights entries.

A rights record awaiting review is not permission to train.

Maintain MedTwin as a research platform, not an independently practicing medical doctor.

## 22. Full engineering acceptance and validation

After Kidney and SYNTAX finish and their processes release the relevant resources, coordinate with Claude Code to execute the complete acceptance package.

Maintain the authentic 6 GiB memory admission threshold.

Include:

- Python backend tests.
- Frontend tests.
- TypeScript validation.
- Production builds.
- Browser regression.
- Desktop and mobile workflows.
- SQLite.
- PostgreSQL.
- Authentication.
- Guest mode.
- Tenant isolation.
- Upload processing.
- Medical model serving.
- Model loading.
- Dataset integrity.
- Checkpoint integrity.
- NLP.
- OCR.
- Medical BERT integrations.
- Meta-AI.
- Report alignment.
- Whole-body anatomy.
- 2D imaging.
- 3D Blender assets.
- Three.js visualization.
- Registration.
- Medical analytics.
- Forecasting.
- Exports.
- Privacy and security.
- Performance.
- Resource management.
- Recovery.
- Reproducibility.

Run focused tests immediately when safe.

Run the full acceptance package only when admitted.

Require 100% of mandatory executable acceptance tests to pass before declaring engineering readiness.

Report every failure, blocked requirement, unexplained skip or unexecuted test.

Do not lower resource admission thresholds or disable assertions to obtain green results.

## 23. Codex and Claude Code direct collaboration

Collaborate directly with Claude Code through genuine available and authorized agent interfaces.

If direct communication is unavailable, use the shared implementation ledgers and sanitized handoff documents.

Maintain one integration owner.

### Codex primary responsibilities

- Fix strict evaluation findings R1–R3 and R5.
- Dataset and source-code research.
- Dataset rights and provenance.
- Medical ML and DL.
- Training and evaluation pipelines.
- Scientific performance improvement.
- Computer vision.
- Model registry.
- Evaluation registry.
- 2D and 3D medical imaging.
- Blender and geometry processing.
- Anatomical coverage.
- Registration.
- Reproducibility.
- CI and scientific validation.
- GI/fracture interface correction in Codex-owned files.
- Specialist model alignment expansion.

### Claude Code primary responsibilities

- Existing Kidney and SYNTAX experiments.
- Independent review of Codex implementations.
- NLP, BERT and OCR.
- Evidence graph.
- Clinical document processing.
- Meta-AI services.
- Full-stack architecture.
- Predictive analytics services.
- Security and database.
- End-to-end integration.

These responsibilities remain subject to live ownership and existing work.

Do not modify the same files simultaneously.

Do not reset, discard, overwrite or stage another agent's work.

If shared-file ownership blocks progress, establish a documented safe handover.

Continue independent work packets rather than indefinitely waiting for the other agent.

Each agent must independently review the other's changes when an actual separate session is available.

Never fabricate independent review or agent communication.

## 24. Controlled continual improvement

Build a governed research model lifecycle:

Dataset discovery → rights verification → data quality checks → versioned dataset → reproducible training → candidate checkpoint → validation → candidate freezing → independent evaluation → scientific review → shadow evaluation → explicit approval → controlled research deployment → monitoring → rollback.

Implement:

- Model drift monitoring.
- Dataset version monitoring.
- Performance degradation detection.
- Candidate experiment scheduling where authorized.
- Automatic evidence generation.
- Candidate comparison.
- Checkpoint preservation.
- Explicit approval gates.
- Atomic research model promotion.
- Tested rollback.

Keep automatic promotion and uncontrolled self-training disabled.

Do not use patient uploads as training data without separate rights, consent and authorization.

## 25. Complete asset and implementation ledger

Maintain machine-readable records for:

- All anatomical systems.
- All individual organs.
- All anatomical structures.
- All disease-specific tasks.
- All datasets.
- All source repositories.
- All image datasets.
- All CSV datasets.
- All DICOM and NIfTI datasets.
- All annotations.
- All training and test cohorts.
- All model architectures.
- All installed dependencies.
- All medical checkpoints.
- All inference adapters.
- All Blender assets.
- All NLP models.
- All OCR models.
- All BERT models.
- All Meta-AI components.
- All medical prediction models.
- All scientific metrics.
- All engineering tests.
- All future implementations.
- All rights limitations.
- All outstanding approvals.
- All failures and blockers.

Use independent status fields for:

- `NOT_STARTED`
- `CATALOGUE_ONLY`
- `MISSING_DATASET`
- `MISSING_WEIGHTS`
- `MISSING_SOURCE_CODE`
- `MISSING_DEPENDENCY`
- `RIGHTS_BLOCKED`
- `IMPLEMENTED_UNVERIFIED`
- `OPERATIONALLY_VERIFIED`
- `TRAINING`
- `TRAINED`
- `RESEARCH_EVALUATED`
- `TARGET_NOT_MET`
- `ALL_APPLICABLE_TARGETS_MET`
- `INDEPENDENT_REVIEW_PENDING`
- `CLINICAL_RELEASE_UNAPPROVED`

Do not collapse all these states into a single misleading completion percentage.

## 26. Authorization and preservation

Continue all previously authorized, non-destructive, resource-safe local implementation work.

This includes source-code development, debugging, research, integration, scoped testing, independent review and verified local commits.

Continue previously approved Kidney and SYNTAX experiments only within their recorded budgets and ownership.

Preserve:

- All original datasets.
- All surviving canonical checkpoints.
- All medical uploads.
- All databases.
- All original Blender files.
- All historical evaluation evidence.
- All sealed test cohorts.
- All existing working features.
- All active training processes.
- All protected files.
- All unrelated uncommitted changes.

Do not automatically authorize new expensive training, restricted downloads, paid compute, external transfers, clinical activation, model promotion, destructive operations, system security changes or GitHub publication.

Prepare exact approval packets for gated work and continue other independent authorized tasks.

## 27. Required execution workflow

For every outstanding requirement:

1. Inspect the real implementation.
2. Identify the exact gap.
3. Verify ownership and authorization.
4. Research scientifically appropriate solutions.
5. Verify dataset and model rights.
6. Define measurable acceptance criteria.
7. Implement real source code.
8. Execute scoped regression tests.
9. Train where authorized.
10. Evaluate using valid protocols.
11. Record scientific metrics.
12. Conduct independent review where available.
13. Resolve identified defects.
14. Integrate verified changes.
15. Preserve reproducible evidence.
16. Create reviewed local commits.
17. Update the canonical requirement ledger.
18. Continue the next independently executable task.

Do not stop at another roadmap, Markdown document, audit, proposed architecture or collection of TODOs.

Perform actual implementation wherever it is authorized and technically possible.

## 28. Immediate execution priorities

Execute in this order, respecting current ownership and resource admission:

### P0 — Critical correctness and preservation

- Verify live project state.
- Resolve R1–R3 and R5 strict-gate vulnerabilities.
- Make all ten independent gate probes pass.
- Preserve active Kidney and SYNTAX workflows.
- Complete the GI/fracture positive-only interface note.
- Preserve all checkpoints and medical datasets.
- Resolve verified security and data-integrity defects.
- Obtain Claude Code's independent review.

### P1 — Model reliability and scientific improvement

- Complete reproducible checkpoint restoration after active training exits.
- Coordinate approved Kidney and SYNTAX results.
- Improve underperforming specialist models.
- Complete missing inference contracts.
- Recover missing dependencies and eligible weights.
- Complete NLP, BERT, OCR and MedCAT pathways.
- Run complete PostgreSQL acceptance when admitted.

### P2 — Universal anatomical and medical AI coverage

- Expand beyond the current 146 structures.
- Complete individual organ and disease registries.
- Research remaining specialist datasets and models.
- Complete 2D medical scan analysis.
- Complete 3D Blender integration.
- Complete patient-specific registration research.
- Complete specialist report alignment.

### P3 — Advanced medical intelligence

- Complete all META-01–14 requirements.
- Multimodal evidence fusion.
- Medical knowledge graphs.
- Medical foundation models.
- Advanced predictive analytics.
- Longitudinal analysis.
- Future forecasting.
- Explainability and uncertainty.
- Governed AutoML and continual learning.

### P4 — Comprehensive scientific evidence

- Fresh independent research cohorts.
- External validation.
- Task-specific calibration.
- Model-specific strict >98% research objectives.
- Classwise and subgroup evaluation.
- Complete reproducibility.
- Final engineering integration.
- Independent research evidence.

These priorities do not permit bypassing prerequisites or starting unapproved compute-intensive experiments.

## 29. Required progress and completion reports

After every completed work packet, report:

- Actual implementation changes.
- Changed source files and functions.
- Newly implemented medical capabilities.
- Newly covered anatomical structures.
- Newly verified datasets.
- Installed and functioning models.
- Missing resources.
- Training progress.
- GPU and CPU consumption.
- Before-and-after performance.
- Exact scientific metrics.
- Confidence intervals.
- Patient and sample counts.
- Test commands and exit codes.
- Passed, failed, blocked and skipped tests.
- Independent review verdicts.
- Checkpoint preservation.
- Local commit references.
- Strict target achievement status.
- Remaining implementation gaps.
- Outstanding approval requirements.
- Exactly three prioritized next executable tasks.

All claims must be backed by actual observable evidence.

## 30. Final project objective

Build the most comprehensive scientifically grounded MedTwin research platform feasible using the available authorized medical datasets, specialist models, medical reports, scans, anatomical assets and computing resources.

Integrate all eligible human organs, AI, ML, DL, NLP, BERT, OpenCV, OCR, medical datasets, advanced Meta-AI, meta-models, 2D imaging, 3D Blender models, medical analytics, predictive analytics and future forecasting.

Pursue strictly greater than 98% on every scientifically applicable required higher-is-better metric and appropriate lower-error thresholds on error-based metrics.

Require complete operational software validation and truthful independent medical evaluation.

Resolve every feasible outstanding requirement without hiding blockers or falsely declaring scientific success.

Collaborate with Claude Code throughout development.

**BEGIN ACTUAL REPOSITORY INSPECTION, FIX THE STRICT VALIDATION GATE, IMPLEMENT ALL REMAINING AUTHORIZED REQUIREMENTS, TEST, VALIDATE AND CONTINUE DEVELOPMENT.**