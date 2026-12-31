# 2D scan recognition, ROI, masks and overlays

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Execute
Use existing `classify.py`, `detect.py`, `segment.py`, volumetric and inference contracts as appropriate. Route only supported organ/modality/target combinations; test valid input and wrong-organ/modality cases. Validate detector boxes, mask overlays, pixel-to-physical transformations, multiple lesions, measurement provenance and native image orientation. Classification heatmaps are not segmentation or a precise lesion location. Keep raw logits, thresholds, confidence and uncertainty distinct.

## Done when
Frozen candidates have task-specific external localization metrics, not just classification accuracy; browser/API workflows link each finding to correct source image and mask/box. Test stale responses, unsupported input, invalid coordinates, and missing models. Fail closed if no appropriate evidence.

## Source directive scope (transcript lines 782–838)

### WORK PACKAGE 03 — COMPLETE 2D MEDICAL IMAGING INTELLIGENCE

Improve appropriate models for CT, MRI, X-ray, angiography, ultrasound, echocardiography, endoscopy, microscopy and other supported medical images.

Evaluate suitable architectures including:

- U-Net and nnU-Net.

- SegResNet.

- Swin-UNETR.

- TotalSegmentator.

- ResNet, DenseNet and EfficientNet.

- Vision Transformers.

- Faster R-CNN.

- RetinaNet.

- Appropriate YOLO variants.

- Medical foundation segmentation models.

Implement and validate:

- Organ recognition.

- Abnormality classification.

- Lesion detection.

- Bounding boxes.

- Pixel-level segmentation.

- ROI highlighting.

- Multi-lesion tracking.

- Anatomical labels.

- Measurement extraction.

- Explainability overlays.

- DICOM spatial metadata.

- Unsupported-input rejection.

- Uncertainty and abstention.

- Investigate every weak registered model and unpromoted candidate.

- Use task-specific architectures based on controlled evidence rather than model popularity.
