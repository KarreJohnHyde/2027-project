# Medical image, volume, signal and annotation preparation

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Execute
Prepare CT, MRI, X-ray, angiography, endoscopy, ultrasound, echocardiography, microscopy, dermatology, ECG and EEG tasks according to actual label and modality support. For DICOM/NIfTI/NRRD/MHA preserve physical spacing, orientation, laterality, affine and scan identity. For 2D masks and COCO/YOLO boxes verify labels, source-image correspondence, coordinate transforms and native geometry. Prevent patient/slice/augmentation leakage. For ECG/EEG preserve sampling rate, channel/lead metadata and subject grouping. Do not create synthetic labels as clinical truth.

## Done when
Eligible tasks have deterministic manifest receipts, label/geometry checks, representative decoding tests and failure/refusal tests. Record rights and modality limitations before training admission.

## Source directive scope (transcript lines 2139–2175)

### 6. MEDICAL IMAGE AND VOLUME PREPROCESSING

Validate all image and volumetric datasets.

Implement appropriate:

- Image decoding and corruption detection.

- DICOM metadata validation.

- Orientation and laterality checks.

- Pixel spacing and physical geometry validation.

- Intensity normalization.

- CT windowing.

- MRI preprocessing.

- Image and mask correspondence.

- Bounding-box validation.

- Segmentation label validation.

- COCO and YOLO annotation conversion.

- Native-resolution preservation.

- Volume and voxel-spacing validation.

- Patient-level duplicate identification.

Support medically appropriate augmentation without corrupting anatomy, laterality or clinical labels.

- Preserve source images and spatial transformations.
