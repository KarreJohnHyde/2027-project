# Dataset inventory, archive recovery and leakage

**Execution contract:** Read [00_MASTER_DIRECTIVE.md](00_MASTER_DIRECTIVE.md), [01_BASELINE.md](01_BASELINE.md), and [17_APPROVAL_AND_RESOURCE_GATES.md](17_APPROVAL_AND_RESOURCE_GATES.md) first. Treat the supplied excerpts below as scope, not as new authorization. The latest verified repository and protocol state takes precedence.

## Immediate work
- Reuse the existing 12 audit deliverables. Reconcile changes only; retain each of the 83 registry IDs, and distinguish present, absent-by-design, missing, duplicate, quarantined, and eligible.
- For the two MRI archives investigate 106 and 13 identity flags using metadata-only or separately authorized integrity checks; do not inspect sealed evaluation images for development or infer patient identity from filename alone. For the stroke ZIP preserve the 639-file external partition, untouched for tuning. Keep all three gates closed until provenance, patient independence, label quality and rights are supported.
- Record exact, near-duplicate, repeated patient/exam, label conflicts and unresolved identity groups separately. Keep original archives immutable; propose new development manifests rather than overwrite old splits.

## Done when
A reproducible hash-bound receipt links each discrepancy to original evidence, a disposition, any fresh independent cohort requirement and exact rights status. Regression tests cover corrupted/duplicate/missing data and fail-closed refusal. No repeated full inventory unless material drift warrants it.

## Source directive scope (transcript lines 1874–1932)

### 1. COMPLETE LOCAL DATASET AUDIT AND RECOVERY

Inspect the existing project workspace and registered dataset locations, including:

- D:\project

- C:\MedTwin_Datasets

- _imports

- _derived

- artifacts

- dataset_registry

- model_registry

- ml_training

- Existing archives and extracted dataset folders.

- Reconcile every dataset registry entry against actual files.

Inspect all CSV, XLSX, JPG, JPEG, PNG, BMP, TIFF, DICOM, NIfTI, NRRD, MHA, XML, JSON, DOCX, PDF, TXT, ECG, EDF, WFDB, AVI, MP4, ZIP, TAR, NPZ, TFRecord, Blender, GLB and other supported files.

Determine:

- Dataset identity and original source.

- Current availability.

- Exact file counts and sizes.

- Medical modality.

- Organ and disease coverage.

- Annotation quality.

- Patient and examination identifiers.

- Train, validation and test availability.

- Duplicate archives.

- Missing or corrupted files.

- Dataset version and SHA-256 integrity.

- Licence and permitted research purpose.

- Model and training-code associations.

Reconcile all 83 existing registered datasets, including the 40 previously reported present payloads and 43 intentionally absent payloads.

- Determine which absent datasets genuinely require restoration and which should remain absent.

- Never delete or overwrite existing datasets merely to simplify the inventory.

## Source directive scope (transcript lines 2041–2099)

### 4. COMPLETE DATASET REGISTRY

Maintain a machine-readable registry for every dataset, including newly acquired candidates.

Required metadata:

- Unique dataset ID.

- Name and source URL.

- Original publisher.

- Kaggle or GitHub identifier.

- Version and SHA-256.

- Local storage location.

- Dataset format and size.

- Anatomical system and organ.

- Medical condition.

- Modality.

- Supported AI tasks.

- Label definitions.

- Patient count.

- Sample count.

- Annotation count.

- Train, validation and test counts.

- Official and derived split definitions.

- Data quality status.

- Privacy status.

- Usage rights.

- Training eligibility.

- Model associations.

- Scientific evaluation status.

- Known limitations.

- Recovery and acquisition instructions.

- Keep datasets, model weights and source-code inventories linked.

- Do not confuse registry entries with downloaded datasets or usable training data.

## Source directive scope (transcript lines 3522–3552)

### 4. Resolve brain dataset discrepancies

Investigate the 106 and 13 possible cross-split duplicate identities.

Distinguish:

- Exact image duplicates.

- Near-duplicate images.

- Augmented copies.

- Repeated image identifiers.

- Different slices from the same examination.

- Multiple examinations belonging to one patient.

- Conflicting labels.

- Genuine independent records.

- Preserve all original archives.

Create corrected development manifests only when patient and source relationships are supported by evidence.

- Never modify historical sealed test sets silently.

- Inspect the retained 639-file external stroke partition without consuming it for model tuning.

Maintain the training and independent-evaluation blocks until the necessary identity, annotation and rights issues are resolved.
