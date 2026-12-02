"""Explicit specialist dispatch for historical adapter names; no invented weights."""
from app.services import model_inference
from app.services.model_registry import _load_registry

ROUTES = {
    "brain_imaging_adapter": [
        ("HEAD_CT", "classification", "brain_ct_rsna_ich_classifier", "upload"),
        ("BRAIN_MRI_DIFFUSION", "segmentation", "brain_mri_stroke_lesion_segresnet", "upload"),
        ("BRAIN_MRI_MULTISEQUENCE", "segmentation", "brain_mri_glioma_segresnet", "upload"),
    ],
    "lung_imaging_adapter": [
        ("CHEST_XRAY", "classification", "cxr_torchxrayvision_densenet121", "chest"),
        ("CT_CHEST_VOLUME", "segmentation", "ct_totalsegmentator_v2", "ct_organs"),
    ],
    "gi_endoscopy_adapter": [
        ("ENDOSCOPY", "classification", "gi_kvasir_v2_classifier", "upload"),
        ("ENDOSCOPY", "classification", "gi_gastrovision_27class_classifier", "upload"),
        ("ENDOSCOPY", "segmentation", "gi_kvasir_seg_polyp_segmenter", "upload"),
    ],
    "deepsa_angiography_adapter": [
        ("ANGIOGRAPHY", "detection", "angiography_stenosis_detector", "upload"),
        ("ANGIOGRAPHY", "segmentation", "angiography_syntax_segmenter", "upload"),
    ],
}


def contract(adapter_id):
    if adapter_id not in ROUTES:
        raise model_inference.InferenceNotPermitted("UNKNOWN_COMPATIBILITY_ADAPTER")
    registry = {m["model_id"]: m for m in _load_registry()["models"]}
    return {
        "adapter_id": adapter_id, "original_architecture_available": False,
        "status": "EXPLICIT_SPECIALIST_DISPATCH", "clinical_activation": False,
        "notice": "Execution uses the named specialist checkpoint and its complete input and applicability gates. No original legacy architecture is supplied.",
        "routes": [{"declared_input_type": source, "task": task, "provider_id": provider,
                    "handler": handler, "display_name": registry[provider]["display_name"],
                    "input_contract": model_inference.MODALITY_LABELS[source]}
                   for source, task, provider, handler in ROUTES[adapter_id] if provider in registry],
    }


def resolve(adapter_id, declared_input_type, task, provider_id=None):
    spec = contract(adapter_id)
    routes = [r for r in spec["routes"] if r["declared_input_type"] == declared_input_type and r["task"] == task]
    if provider_id is not None:
        routes = [r for r in routes if r["provider_id"] == provider_id]
    if len(routes) != 1:
        raise model_inference.InferenceNotPermitted(
            "COMPATIBILITY_PROVIDER_SELECTION_REQUIRED" if len(routes) > 1 else "COMPATIBILITY_INPUT_TASK_UNSUPPORTED")
    route = routes[0]
    if route["handler"] == "upload":
        model_inference.get_model(route["provider_id"])
    return {**route, "requested_adapter_id": adapter_id, "original_architecture_available": False,
            "output_status": "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"}
