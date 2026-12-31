# GitHub resource leads reviewed

| Repository | Scope of evidence | MedTwin disposition |
| --- | --- | --- |
| MONAI | Apache-2.0 at tag 1.0.0, including the published MSD dataset loader. | Used the loader’s pinned archive checksums. The installed runtime and each pretrained bundle require separate version and rights records. [Publisher licence](https://github.com/Project-MONAI/MONAI/blob/1.0.0/LICENSE) |
| ITK | Apache-2.0 upstream code. | Registration and image processing lead. Bind a specific release and test physical-coordinate alignment before integration. [Publisher licence](https://github.com/InsightSoftwareConsortium/ITK/blob/main/LICENSE) |
| EasyOCR | Upstream OCR repository. | Preserve the existing OCR runtime. If evaluated, check exact code, model weights and data lineage separately. [Publisher repository](https://github.com/JaidedAI/EasyOCR) |
| TorchXRayVision | Publisher code names distinct classifier, anatomy and autoencoder weights. | The exact weight and training-data rights are unresolved, so the real-weight regression remains blocked. [Publisher model list](https://github.com/mlmed/torchxrayvision/blob/main/torchxrayvision/models.py) |
| ATLAS | Repository links distinct stroke T1w dataset releases. | Separate release-specific data terms and T1w masks from the acute DWI/ADC target. [Publisher repository](https://github.com/npnl/ATLAS) |
| KiTS23 | The challenge repository distinguishes code from the CT and segmentation payload. | The publisher's CC BY-NC-SA 4.0 data terms rule out a strict-open KiTS19 replacement. [Challenge data terms](https://kits-challenge.org/kits23) |
| Human Reference Atlas | NIH catalogs expert-reviewed reference-organ objects. | Check the exact individual object version and source rights before replacing a local reference mesh. The collection supports generic reference anatomy. [NIH object library](https://3d.nih.gov/collections/hra) |

The complete inventory of GitHub resources, anatomy and pretrained weights for all organs remains open. No repositories, weights or model packs were cloned or installed during this pass.


## Phase II publisher code review, 11 December 2026

Nine version-tagged upstream licence files were retrieved and SHA-256 hashed. The exact tagged source text and digests are retained under `artifacts/audits/open-resource-20261211/phase2-discovery/`. The Python column records package metadata observed in the project's canonical virtual environment. Installed distributions at other versions still require matching source and file-level rights review.

| Publisher repository and tag | Recorded source terms | Local Python version | Intended use and remaining checks |
| --- | --- | --- | --- |
| MIT-LCP/wfdb-python v4.3.0 | MIT | Not established in the canonical Python environment | Reading and validating ECG signals from the original WFDB source. PTB-XL already has a local reader. [Publisher licence file](https://github.com/MIT-LCP/wfdb-python/blob/v4.3.0/LICENSE) |
| SimpleITK/SimpleITK v2.4.1 | Apache-2.0 | 2.5.6 | CT/MRI physical transforms, interpolation and registration. Identity, orientation, landmarks and plausible deformations require validation. [Publisher licence file](https://github.com/SimpleITK/SimpleITK/blob/v2.4.1/LICENSE) |
| ANTsX/ANTsPy v0.5.4 | Apache-2.0 | Not established in the canonical Python environment | Rigid, affine and deformable registration candidate. The native libraries, distributed wheel and included data require separate review. [Publisher licence file](https://github.com/ANTsX/ANTsPy/blob/v0.5.4/LICENSE) |
| nipy/nibabel 5.3.2 | MIT with additional component notices | 5.4.2 | Read affine, spatial units and orientation of segmentation volumes. Keep source voxel-to-world coordinates through reconstruction. [Publisher licence file](https://github.com/nipy/nibabel/blob/5.3.2/COPYING) |
| pyvista/pyvista v0.45.0 | MIT | 0.49.2 | Mesh and volume inspection for offline anatomy QA. The Three.js viewer remains the runtime surface. [Publisher licence file](https://github.com/pyvista/pyvista/blob/v0.45.0/LICENSE) |
| tesseract-ocr/tesseract 5.5.0 | Apache-2.0 | Not established in the canonical Python environment | Document OCR engine candidate. Each language data file needs its own weight identity and rights record. [Publisher licence file](https://github.com/tesseract-ocr/tesseract/blob/5.5.0/LICENSE) |
| pydicom/pydicom v3.0.1 | MIT with file-specific exceptions | 3.0.2 | DICOM metadata and geometry checks. Codec and test-image permissions require separate review. [Publisher licence file](https://github.com/pydicom/pydicom/blob/v3.0.1/LICENSE) |
| scikit-image/scikit-image v0.25.2 | BSD-3-Clause core with file-specific notices | 0.26.0 | Marching cubes and image QA. Map spacing, axis order and affine explicitly and assess mask label scope. [Publisher licence file](https://github.com/scikit-image/scikit-image/blob/v0.25.2/LICENSE.txt) |
| medspacy/medspacy 1.3.1 | MIT | Not established in the canonical Python environment | Clinical context processor. Language resources and linked concepts need separate permission and clinical validation. [Publisher licence file](https://github.com/medspacy/medspacy/blob/1.3.1/LICENSE) |

The ARCADE authors' repository points to the coronary angiography resource. A root licence at the tested source path could not be verified. The code and model weights remain unverified independently of the Zenodo dataset terms. The original otoscopy study also links its source code. Figshare's corresponding image record lacks an explicit licence in the versioned API. [ARCADE authors](https://github.com/cmctec/ARCADE) ? [ARCADE dataset](https://zenodo.org/records/10390295) ? [Otitis study code](https://github.com/zcomert/omnet) ? [Otoscopic data](https://doi.org/10.6084/m9.figshare.13648166.v1)

The GitHub API rate-limited commit metadata during this pass. Source tags and captured licence file hashes identify the reviewed text. Exact package archive hashes, bundled third-party dependencies, release component rights, complete starting-weight data rosters and evaluation remain outstanding. Zero repositories were cloned, zero packages installed and zero weights downloaded.

## Additional anatomy and modality searches

The complementary system-level search traced four GitHub leads to an original research group. This adds coverage for dental X-rays, clinical photographs, capsule endoscopy and MRCP. Repository instructions, pretrained weights and clinical assets were not installed. The full family and modality dispositions are in the [discovery reconciliation](MEDTWIN_KAGGLE_OPEN_DATASETS_INVENTORY.md).

| Repository | Source scope and remaining evidence |
| --- | --- |
| DENTEX | The organizers document panoramic radiographs, tooth labels and CC BY-SA 4.0 for data. Check source-specific annotations and exact artifacts before training. A release also needs separate rights for code and any weights. [Organizers' repository](https://github.com/dentexmiccai/DENTEX-1) |
| SCIN | Google's repository contains a dataset schema and a custom data-use licence for clinical photographs and associated records. The standard open-licence list supplies no automatic authorization. [Publisher schema](https://github.com/google-research-datasets/scin/blob/main/dataset_schema.md) · [Data-use licence](https://github.com/google-research-datasets/scin/blob/main/LICENSE) |
| Kvasir-Capsule | Simula's repository and publisher site describe labelled images, labelled videos and unlabelled footage. Group derivative frames with their source exam and check the terms on the exact intended component. [Project](https://github.com/simula/kvasir-capsule) · [Original publisher](https://datasets.simula.no/kvasir-capsule/) |
| ZS_BH-MRCP | The authors link the MRCP acquisition sample to their reconstruction code. The sample's CC BY 4.0 terms apply to that deposit. Code rights, dependency versions and any weights still require separate evidence. [Authors' code](https://github.com/JinhoKim46/ZS_BH-MRCP) · [Original sample](https://zenodo.org/records/16731625) |

The platform search also returned unrelated modalities for HSG, MRCP, parathyroid nuclear imaging and cystoscopy. Those matches were discarded. Eligibility for these targets follows the original-publisher findings in the discovery reconciliation.
