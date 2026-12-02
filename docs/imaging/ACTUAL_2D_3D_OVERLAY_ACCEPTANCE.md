# Source-coordinate overlay acceptance

Rasters, photographed films and PDF page images provide 2-D source pixels. They do not supply a native CT/MRI stack, calibrated physical lesion dimensions or atlas registration. Classification explanations, detector boxes, categorical masks and reviewer findings remain different output types.

Tests cover source-sized mask restoration, clipping of all detector coordinates, explicit omission of degenerate boxes, invalid tensor refusal, native DICOM/NIfTI geometry and source-slice links. `src/components/VolumeSurfaceView.tsx` displays only source-bound volumetric derivatives. Its demand render loop and memoized framing do not change masks or anatomical transforms.

`src/anatomy/geometry.ts` batches fragments only inside an existing atlas structure/label. It preserves all source triangles, transforms, vertex buffers and selection IDs. It does not merge different selectable organs or decimate anatomical surfaces. Asset sources remain immutable.

The supplied report/image regression proves input, provenance, persistence and access behavior. It is not independently annotated spatial or diagnostic validation. Exact current results are in [the upgrade report](../implementation/2026-11-16/ADVANCED_UPGRADE.md).
