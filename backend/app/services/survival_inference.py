"""Existing frozen Cox models on typed, bounded research inputs. No care forecasts."""
from functools import lru_cache
from io import BytesIO
from pathlib import Path
import hashlib,json,math
import numpy as np

from app.services.model_inference import get_model,InferenceNotPermitted,evaluation_summary
from app.services.model_registry import _resolve_artifact_path,text_artifact_matches


def refuse(code): raise InferenceNotPermitted(code)


def _model(identity):
    model=get_model(identity)
    if model.get("task")!="survival_prediction": refuse("MODEL_NOT_SURVIVAL")
    return model


def _envelope(model):
    bundle=model["artifact_bundle"]
    if not bundle.get("input_envelope_path") or not bundle.get("input_envelope_sha256"): refuse("SURVIVAL_ENVELOPE_NOT_REGISTERED")
    try: raw=_resolve_artifact_path(bundle["input_envelope_path"]).read_bytes()
    except OSError: refuse("SURVIVAL_ENVELOPE_UNAVAILABLE")
    if not text_artifact_matches(raw,bundle["input_envelope_sha256"]): refuse("SURVIVAL_ENVELOPE_HASH_MISMATCH")
    try: value=json.loads(raw)
    except ValueError: refuse("SURVIVAL_ENVELOPE_INVALID")
    if value.get("schema_version")!="medtwin.survival-envelope.v1" or value.get("model_id")!=model["model_id"] or value.get("checkpoint_sha256")!=bundle["checkpoint_sha256"] or value.get("dataset_version")!=bundle["dataset_version"]:
        refuse("SURVIVAL_ENVELOPE_IDENTITY_MISMATCH")
    return value


def contract(identity):
    model=_model(identity);envelope=_envelope(model)
    research=(model.get("validation_readiness") or {}).get("run_scope")=="RESEARCH"
    summary=evaluation_summary(model)
    skilled=summary.get("integrated_brier_skill") is not None and summary["integrated_brier_skill"]>0
    return {**envelope,"display_name":model["display_name"],"runnable":bool(research and skilled),
        "blockers":[] if research and skilled else ["NO_POSITIVE_HELD_OUT_BRIER_SKILL"],"held_out_evaluation":summary,
        "limitations":model.get("limitations",[]),"output_status":"RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED","stored":False}


@lru_cache(maxsize=4)
def _decode(sha,raw):
    import torch
    payload=torch.load(BytesIO(raw),map_location="cpu",weights_only=True)
    if payload.get("kind")!="cox_proportional_hazards": refuse("CHECKPOINT_NOT_COX")
    return payload


def predict(identity,values,population_confirmed=False):
    spec=contract(identity)
    if not spec["runnable"]: refuse("NO_POSITIVE_HELD_OUT_BRIER_SKILL")
    if population_confirmed is not True: refuse("SOURCE_POPULATION_CONFIRMATION_REQUIRED")
    fields=spec["fields"]
    if set(values)!={f["name"] for f in fields}: refuse("EXACT_REQUIRED_SURVIVAL_FIELDS_REQUIRED")
    vector=[]
    for field in fields:
        value=values[field["name"]]
        if type(value) not in {int,float} or not math.isfinite(value): refuse("FINITE_NUMERIC_SURVIVAL_INPUT_REQUIRED")
        tolerance=1e-12*max(1,abs(field["minimum"]),abs(field["maximum"]))
        if not field["minimum"]-tolerance<=value<=field["maximum"]+tolerance: refuse("OUT_OF_DEVELOPMENT_RANGE: "+field["name"])
        if field.get("allowed_values") is not None and value not in field["allowed_values"]: refuse("INVALID_CATEGORY_CODE: "+field["name"])
        if field["transform"]=="natural_log":
            if value<=0: refuse("POSITIVE_LOG_INPUT_REQUIRED")
            value=math.log(value)
        elif field["transform"]!="identity": refuse("UNKNOWN_SURVIVAL_TRANSFORM")
        vector.append(value)
    model=_model(identity);bundle=model["artifact_bundle"]
    try: raw=_resolve_artifact_path(bundle["checkpoint_path"]).read_bytes()
    except OSError: refuse("SURVIVAL_CHECKPOINT_UNAVAILABLE")
    if hashlib.sha256(raw).hexdigest()!=bundle["checkpoint_sha256"]: refuse("SURVIVAL_CHECKPOINT_HASH_MISMATCH")
    payload=_decode(bundle["checkpoint_sha256"],raw)
    if payload.get("features")!=[f["checkpoint_feature"] for f in fields] or payload.get("dataset_version")!=spec["dataset_version"]: refuse("SURVIVAL_FEATURE_CONTRACT_MISMATCH")
    mean=np.asarray(payload["feature_mean"],dtype=float);sd=np.asarray(payload["feature_sd"],dtype=float);beta=np.asarray(payload["coefficients"],dtype=float)
    times=np.asarray(payload["baseline_times"],dtype=float);hazard=np.asarray(payload["baseline_cumulative_hazard"],dtype=float)
    if any(a.shape!=(len(fields),) or not np.isfinite(a).all() for a in (mean,sd,beta)) or np.any(sd<=0): refuse("INVALID_COX_PARAMETERS")
    if times.ndim!=1 or not len(times) or hazard.shape!=times.shape or not np.isfinite([times,hazard]).all() or np.any(np.diff(times)<=0) or np.any(hazard<0) or np.any(np.diff(hazard)<0): refuse("INVALID_BASELINE_HAZARD")
    lp=float(((np.asarray(vector)-mean)/sd)@beta)
    if not math.isfinite(lp) or abs(lp)>50: refuse("SURVIVAL_LINEAR_PREDICTOR_OUT_OF_NUMERIC_RANGE")
    estimates=[]
    for day in spec["horizons_days"]:
        if not 0<day<=times[-1]: refuse("HORIZON_OUTSIDE_FROZEN_BASELINE")
        index=int(np.searchsorted(times,day,side="right"))-1
        survival=math.exp(-(hazard[index] if index>=0 else 0)*math.exp(lp))
        estimates.append({"horizon_days":day,"survival_probability":survival,"event_probability":1-survival})
    return {"model_id":identity,"display_name":spec["display_name"],"estimates":estimates,"population":spec["population"],
        "checkpoint_sha256":bundle["checkpoint_sha256"],"envelope_sha256":bundle["input_envelope_sha256"],
        "held_out_evaluation":spec["held_out_evaluation"],"limitations":spec["limitations"],"individual_uncertainty":None,
        "notice":"Cox research estimates for the source population and frozen horizons. Marginal input bounds do not establish patient applicability. No treatment effects or future anatomy are predicted.",
        "output_status":"RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED","stored":False,"clinical_activation":False}
