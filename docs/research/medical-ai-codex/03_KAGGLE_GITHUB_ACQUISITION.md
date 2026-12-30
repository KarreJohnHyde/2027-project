# Kaggle, GitHub and upstream resource acquisition

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Execute
Use the existing acquisition registries as the gap queue. Find original publisher sources first; compare Kaggle mirrors by version, counts and hash rather than assuming equivalence. Investigate existing Kaggle CLI/access issues without bypassing restrictions. For each source obtain exact URL, revision, licence, citations, size, modality, annotation support, data-use agreement and intended target. Check storage reserves and archive integrity before acquisition.

Review notebooks and third-party code in isolation; pin dependency/commit versions, inspect executable hooks and model serialization, preserve notices, benchmark against native trainers, and integrate only needed code. Separate code, dataset, annotation and weight rights. Record actual downloads versus candidate links. No account sign-up, paid resources or restricted dataset agreements without required owner authorization.

## Done when
Eligible missing assets have a verified acquisition receipt or a precise blocker; reviewed code is pinned and tested. Update existing Kaggle/GitHub source registries rather than duplicate them.

## Source directive scope (transcript lines 1933–2040)

### 2. KAGGLE DATASET AND NOTEBOOK ACQUISITION

Search Kaggle for suitable medical datasets and source-code notebooks covering all required MedTwin capabilities.

Include:

- Medical image classification.

- Organ and lesion detection.

- Semantic and instance segmentation.

- CT and MRI volumetric analysis.

- X-ray analysis.

- Endoscopy.

- Ultrasound and echocardiography.

- Coronary angiography.

- ECG and EEG.

- Microscopy.

- Clinical CSV and Excel datasets.

- Medical documents and reports.

- NLP and biomedical entity extraction.

- Clinical risk analysis.

- Medical time-series forecasting.

For each resource, record its exact Kaggle identifier, version, original publisher, licence, citation, download size, annotations, task compatibility and known limitations.

Review associated Kaggle notebooks for preprocessing, augmentation, architectures, training loops, validation methods, testing code, visualization and reported metrics.

Check for leakage, hidden dependencies, unsafe code, invalid splits, copied results and unsupported performance claims.

- Acquire only appropriate, permitted and necessary resources.

- Never bypass Kaggle authentication, competition rules or access restrictions.

### 3. GITHUB SOURCE CODE AND MODEL ACQUISITION

Search GitHub for reliable open-source medical AI implementations and relevant research repositories.

Evaluate:

- MONAI.

- nnU-Net.

- TotalSegmentator.

- TorchXRayVision.

- KiTS.

- EchoNet.

- MedMNIST.

- Medical detection and segmentation implementations.

- Clinical NLP and BERT implementations.

- scispaCy, medSpaCy and MedCAT.

- Medical image registration.

- Anatomical mesh reconstruction.

- Multimodal medical learning.

- Time-series and survival forecasting.

- Explainable AI and uncertainty estimation.

For every selected repository:

- Record the upstream URL.

- Pin the exact commit, release or tag.

- Inspect the licence and dependencies.

- Scan for vulnerabilities and unsafe execution.

- Review installation and training instructions.

- Verify pretrained weight provenance.

- Check compatibility with the existing environment.

- Identify reusable functionality.

- Preserve attribution and copyright notices.

- Use isolated environments for evaluation.

- Adapt appropriate code into MedTwin through maintainable, tested interfaces.

- Do not blindly execute downloaded notebooks, shell scripts or remote model code.

Do not copy entire repositories into the project without a justified technical and licensing requirement.

## Source directive scope (transcript lines 3553–3599)

### 5. Complete Kaggle and GitHub acquisition

Proceed with the existing acquisition and source-code registries.

Identify missing resources for:

- Brain MRI and CT.

- Cardiac MRI and ECG.

- Coronary angiography.

- Lung imaging.

- Liver, kidney and pancreatic tumours.

- Breast imaging.

- Ophthalmology.

- Musculoskeletal imaging.

- Skin disorders.

- Reproductive anatomy.

- Endocrine disorders.

- Blood disorders.

- Medical reports and NLP.

- Multimodal patient data.

- Longitudinal medical data.

- Search Kaggle datasets and notebooks, GitHub repositories and authoritative original publishers.

- Acquire eligible resources that address actual MedTwin coverage gaps.

- Pin source-code revisions and dataset versions.

- Verify licences, dependencies, security, annotations and storage budgets.

- Prefer original publisher data where available.

- Do not download duplicate archives or execute unreviewed third-party code.
