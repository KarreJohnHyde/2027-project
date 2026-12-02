# Chest radiograph findings, 18 labels (TorchXRayVision DenseNet-121, third-party)

Machine-readable passport (aggregate evidence only):

```json
{
  "model_id": "cxr_torchxrayvision_densenet121",
  "display_name": "Chest radiograph findings, 18 labels (TorchXRayVision DenseNet-121, third-party)",
  "state": "RESEARCH_ONLY",
  "registry_status": "READY_UNVALIDATED",
  "processor_only": false,
  "organ": "lungs",
  "task": "multilabel_image_classification",
  "label_ontology": [
    "Atelectasis",
    "Consolidation",
    "Infiltration",
    "Pneumothorax",
    "Edema",
    "Emphysema",
    "Fibrosis",
    "Effusion",
    "Pneumonia",
    "Pleural_Thickening",
    "Cardiomegaly",
    "Nodule",
    "Mass",
    "Hernia",
    "Lung Lesion",
    "Fracture",
    "Lung Opacity",
    "Enlarged Cardiomediastinum"
  ],
  "framework": "pytorch",
  "adapter": "app.services.cxr_research",
  "modalities": [
    "XRAY"
  ],
  "supported_inputs": [
    "image/png",
    "image/jpeg",
    "image/bmp"
  ],
  "input_contract": null,
  "input_envelope": null,
  "checkpoint": {
    "path": "artifacts/third_party/torchxrayvision/nih-pc-chex-mimic_ch-google-openi-kaggle-densenet121-d121-tw-lr001-rot45-tr15-sc15-seed0-best.pt",
    "exists": true,
    "sha256": "56524913dd16a906422e8d8b66a7a5c46be1d82eb7ac012d8103776f1aa68899",
    "declared_sha256": "56524913dd16a906422e8d8b66a7a5c46be1d82eb7ac012d8103776f1aa68899",
    "matches_declared": true
  },
  "evaluation_report": {
    "path": null,
    "exists": false,
    "sha256": null
  },
  "historical_evaluation": {},
  "dataset_version_declared": "Publisher training: NIH ChestX-ray14, PadChest, CheXpert, MIMIC-CXR, Google, OpenI, RSNA/Kaggle",
  "dataset_licence_declared": "Library Apache-2.0; weights trained on datasets with their own research-use terms",
  "split_manifest": {
    "path": null,
    "exists": false,
    "sha256": null
  },
  "quality_assessment": null,
  "limitations": [
    "Third-party pretrained weights (Cohen et al., MIDL 2022) trained on public digital chest radiographs; MedTwin has not evaluated their scores. Their Grad-CAM attention was measured against NIH ChestX-ray14 radiologist boxes (local_evaluation).",
    "Publisher-scaled outputs (0.5 = operating point) are not probabilities and are not calibrated for any local population.",
    "A photograph of a printed film is outside the training data; scores near the operating point are reported as weak.",
    "Grad-CAM attention is shown by lung zone and as a peak with a region (connected area at half the maximum); it shows where a score depends on, not a lesion outline or a detection; nothing is registered to 3-D anatomy.",
    "Runs from Medical Imaging only after the user states the upload is a frontal chest radiograph and both lungs are found on their expected sides."
  ],
  "validation_readiness": null,
  "rights_resources_declared": [],
  "exact_purpose_rights_review": "UNVERIFIED_BY_THIS_AUDIT",
  "clinical_activation": false,
  "public_commercial_eligibility": "NOT_ESTABLISHED",
  "current_task_execution": "NOT_EXECUTED_BY_THIS_AUDIT",
  "independent_external_validation": "NOT_VERIFIED_BY_THIS_AUDIT"
}
```
