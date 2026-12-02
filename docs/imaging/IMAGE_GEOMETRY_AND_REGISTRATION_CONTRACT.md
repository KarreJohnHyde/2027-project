# Image geometry and registration contract

Use `x_world_mm = A_native @ [i,j,k,1]` and its validated inverse. NIfTI and DICOM native frames require explicit RAS/LPS identification and millimetre units. Record preprocessing/restoration transforms; categorical masks use nearest-neighbour interpolation. Reject nonfinite, singular or unsupported geometry rather than inventing coordinates.

`backend/app/services/universal_geometry.py`, `patient_mesh.py`, `volume_inference.py` and `ml_training/ct_preprocessing.py` implement the current contracts. Native patient-mask GLBs use metres with the declared source-to-renderer transform and retain label/source/checkpoint provenance.

An image-derived mesh is aligned to its own scan only. Generic reference geometry, bounding-box fitting, symbolic report associations and physiological replay are not validated anatomical registration. Registration claims require independent landmarks and measured error.

EXIF orientation is applied before raster preprocessing so browser display and source dimensions agree. Pixel-only JPEG/PDF inputs cannot silently enter native volumetric inference. See [overlay acceptance](ACTUAL_2D_3D_OVERLAY_ACCEPTANCE.md).
