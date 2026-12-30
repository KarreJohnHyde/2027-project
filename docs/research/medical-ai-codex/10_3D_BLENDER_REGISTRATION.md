# 3D Blender, GLB, Three.js and patient-specific registration

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Execute
Preserve 173 verified GLBs, reconcile asset rights and 341 profiles. Separate L1 generic reference, native scan-space surfaces, L2 patient-to-atlas registration and L3 future anatomy. Validate mapping from image/mask to patient physical coordinates, mesh coordinate transformations, orientation, handedness, laterality, units, topology and transform provenance. Evaluate rigid/affine/deformable methods on independent landmarks with TRE in millimetres, overlap and surface distance. Use known-geometry synthetic tests for implementation only. Add linked 2D/3D selection and unavailable states; report text alone cannot create precise lesion coordinates.

## Done when
Qualified L2 work has frozen transform/data identity, independent landmark measurements, acceptance thresholds and browser/API evidence. Otherwise show L1 association or native scan geometry clearly. L3 remains gated by validated longitudinal imaging and forecasting.

## Source directive scope (transcript lines 839–873)

### WORK PACKAGE 04 — COMPLETE 3D BLENDER ANATOMICAL INTELLIGENCE

Audit and improve every Blender, GLB and Three.js anatomical asset.

Establish a reliable relationship between:

- Medical report findings.

- Organ terminology.

- 2D image coordinates.

- DICOM patient coordinates.

- Volumetric segmentation masks.

- Reconstructed meshes.

- Reference anatomy.

- Patient-specific anatomy.

- Implement patient-to-atlas registration using appropriate rigid, affine and deformable techniques.

Preserve coordinate conventions, orientation, laterality, physical spacing, topology and measurement accuracy.

Validate registration using independent anatomical landmarks, target registration error in millimetres, surface distances and appropriate overlap metrics.

Support interactive organ selection, rotation, zoom, clipping, transparency, cross-sections, lesion markers, segmentation overlays and linked scan navigation.

- Never display estimated lesion coordinates as precise patient-specific findings.

- Retain L1 generic-reference status whenever L2 registration cannot be established.

- Develop L3 predictive anatomy only after sufficient scientific evidence exists.

## Source directive scope (transcript lines 3662–3676)

### 8. Patient-specific 2D-to-3D anatomical intelligence

Acquire appropriate anatomical landmark and volumetric segmentation datasets.

Develop and evaluate the complete spatial pathway:

Medical image → organ recognition → lesion detection → segmentation mask → physical coordinates → reconstructed patient mesh → interactive 3D highlight.

- Validate rigid, affine and deformable registration where appropriate.

Measure target registration error in millimetres, overlap, surface distances and laterality correctness.

- Keep generic Blender reference anatomy distinct from patient-specific anatomy.

- A medical report without spatial coordinates must not produce fabricated exact lesion locations.
