"""Serving pathways are separate from checkpoint, research and clinical gates."""

REPLACEMENTS={
    "brain_imaging_adapter":["brain_ct_rsna_ich_classifier","brain_mri_stroke_lesion_segresnet","brain_mri_glioma_segresnet"],
    "lung_imaging_adapter":["cxr_torchxrayvision_densenet121","ct_totalsegmentator_v2"],
    "gi_endoscopy_adapter":["gi_kvasir_v2_classifier","gi_gastrovision_27class_classifier","gi_kvasir_seg_polyp_segmenter"],
    "deepsa_angiography_adapter":["angiography_stenosis_detector","angiography_syntax_segmenter"],
}


def describe(model):
    identity=model["model_id"]
    result={"can_run_new_inputs":False,"state":"WORKFLOW_DEPENDENT","workflow":None,"alternatives":REPLACEMENTS.get(identity,[]),"clinical_activation":False}
    if identity in REPLACEMENTS:
        return {**result,"state":"LEGACY_PLACEHOLDER","notice":"The specialist dispatcher can run an explicitly selected provider through its original input and applicability gates. The missing legacy architecture remains unavailable."}
    if identity=="medcat_adapter":
        return {**result,"state":"MEDCAT_MODEL_PACK_UNAVAILABLE","notice":"General concept linking is disabled until publisher, checksum, terminology, usage rights, loading and representative evaluation are verified."}
    if model.get("processor_only") or identity in {"scispacy_adapter","medspacy_context_adapter","radgraph_adapter"}:
        return {**result,"state":"PROCESSOR_COMPONENT","workflow":"/documents","notice":"This is a pipeline component, not a standalone trained image model."}
    if model.get("inference_route"):
        return {**result,"state":"DEDICATED_WORKFLOW","workflow":"/imaging","notice":"Use this model's dedicated modality workflow and input checks."}
    gate=model.get("research_gate") or {}
    if not gate.get("allowed"):
        return {**result,"state":"BLOCKED","notice":"Research execution is blocked by the recorded model or artifact requirements."}
    if (model.get("validation_readiness") or {}).get("run_scope")=="EXPLORATORY_ONLY":
        return {**result,"state":"EVALUATION_ONLY","notice":"Held-out skill was insufficient for new-input serving. Historical evaluation remains available."}
    task=model.get("task")
    kind=model.get("inference_input","image_2d")
    if identity=="ecg_mitbih_beat_classifier":
        return {**result,"state":"RESEARCH_RUNNABLE","can_run_new_inputs":True,"workflow":"/models?search=ecg_mitbih_beat_classifier","notice":"Reviewed MLII 360 Hz beat windows and reference RR annotations only; no automatic beat detector or live predictions."}
    if task=="survival_prediction":
        if not model["artifact_bundle"].get("input_envelope_sha256"):
            return {**result,"state":"ENVELOPE_REQUIRED","notice":"A frozen development-only input envelope is required."}
        return {**result,"state":"RESEARCH_RUNNABLE","can_run_new_inputs":True,"workflow":"/risk","notice":"Typed source-cohort inputs and fixed, evaluated horizons only."}
    if task=="tabular_classification":
        return {**result,"state":"RESEARCH_RUNNABLE","can_run_new_inputs":True,"workflow":"/models","notice":"Use typed values within the registered input envelope."}
    if kind in {"image_2d","volume_nifti","echo_video","head_ct_series","ecg_12lead"}:
        return {**result,"state":"RESEARCH_RUNNABLE","can_run_new_inputs":True,"workflow":"/multimodal" if kind=="ecg_12lead" else "/imaging","notice":"Run an applicable source through the declared modality workflow; a model load alone does not verify a prediction."}
    return {**result,"state":"OFFLINE_EVALUATION_ONLY","notice":"No application inference adapter exists for this checkpoint input yet."}
