"""Frozen MIT-BIH classifier on reviewed MLII beat windows, never automatic peak detection."""
from functools import lru_cache
from io import BytesIO
import hashlib,json,math
import numpy as np
from app.services.model_inference import get_model,InferenceNotPermitted,evaluation_summary
from app.services.model_registry import _resolve_artifact_path

MODEL="ecg_mitbih_beat_classifier"


def build_network(classes):
    from torch import nn
    import torch
    class BeatNet(nn.Module):
        def __init__(self):
            super().__init__()
            self.features=nn.Sequential(nn.Conv1d(1,16,7,padding=3),nn.BatchNorm1d(16),nn.ReLU(),nn.MaxPool1d(2),
                nn.Conv1d(16,32,7,padding=3),nn.BatchNorm1d(32),nn.ReLU(),nn.MaxPool1d(2),
                nn.Conv1d(32,64,5,padding=2),nn.BatchNorm1d(64),nn.ReLU(),nn.AdaptiveAvgPool1d(8))
            self.head=nn.Sequential(nn.Linear(64*8+3,64),nn.ReLU(),nn.Dropout(.3),nn.Linear(64,classes))
        def forward(self,beat,rr):return self.head(torch.cat([self.features(beat.unsqueeze(1)).flatten(1),rr],dim=1))
    return BeatNet()


@lru_cache(maxsize=2)
def _load(sha,raw):
    import torch
    payload=torch.load(BytesIO(raw),map_location="cpu",weights_only=True)
    if payload.get("kind")!="ecg_beat_classifier" or payload.get("arch")!="BeatNet" or payload.get("window")!=[90,166] or payload.get("classes")!=["N","S","V","F"] or payload.get("lead")!="MLII" or payload.get("sampling_rate_hz")!=360:
        raise InferenceNotPermitted("ANNOTATED_BEAT_CHECKPOINT_CONTRACT_MISMATCH")
    network=build_network(4);network.load_state_dict(payload["state_dict"]);network.eval()
    return network,payload


def contract(identity):
    model=get_model(identity)
    if identity!=MODEL:raise InferenceNotPermitted("MODEL_NOT_ANNOTATED_BEAT_CLASSIFIER")
    ready=(model.get("validation_readiness") or {}).get("run_scope")=="RESEARCH"
    return {"model_id":identity,"display_name":model["display_name"],"runnable":ready,
        "blockers":[] if ready else ["INSUFFICIENT_HELD_OUT_CLASS_DETECTION"],"lead":"MLII","sampling_rate_hz":360,"samples":256,"r_peak_index":90,
        "required_rr_fields":["previous_rr_s","next_rr_s","local_mean_rr_s"],"local_mean_intervals":10,
        "notice":"Use the reviewed reference R peak, 90 samples before and 166 after, in source millivolts. RR values use reference beat positions; the local mean uses up to ten preceding intervals. The next RR is required, so this is retrospective annotated-beat research, not real-time monitoring.",
        "held_out_evaluation":evaluation_summary(model),"stored":False,"clinical_activation":False}


def predict(identity,samples_mv,previous_rr_s,next_rr_s,local_mean_rr_s,reference_annotations_confirmed,lead="MLII",sampling_rate_hz=360):
    spec=contract(identity)
    if not spec["runnable"]:raise InferenceNotPermitted("INSUFFICIENT_HELD_OUT_CLASS_DETECTION: new-value prediction remains blocked")
    if reference_annotations_confirmed is not True:raise InferenceNotPermitted("REVIEWED_REFERENCE_BEAT_ANNOTATIONS_REQUIRED")
    if lead!="MLII" or sampling_rate_hz!=360:raise InferenceNotPermitted("EXACT_MLII_360HZ_REQUIRED")
    window=np.asarray(samples_mv,dtype=np.float32)
    if window.shape!=(256,) or not np.isfinite(window).all() or np.max(np.abs(window))>1e6:raise InferenceNotPermitted("BOUNDED_FINITE_256_SAMPLE_BEAT_REQUIRED")
    intervals=[previous_rr_s,next_rr_s,local_mean_rr_s]
    if any(type(x) not in {float,int} or not math.isfinite(x) or not 0<x<=10 for x in intervals):raise InferenceNotPermitted("FINITE_POSITIVE_RR_INTERVALS_REQUIRED")
    spread=np.percentile(window,95)-np.percentile(window,5)
    if spread<=1e-6:raise InferenceNotPermitted("FLAT_BEAT_WINDOW_REFUSED")
    normalized=((window-np.median(window))/(spread+1e-6)).astype(np.float32)
    rr=np.array([previous_rr_s,next_rr_s,previous_rr_s/(local_mean_rr_s+1e-6)],dtype=np.float32)
    model=get_model(identity);bundle=model["artifact_bundle"]
    raw=_resolve_artifact_path(bundle["checkpoint_path"]).read_bytes()
    if hashlib.sha256(raw).hexdigest()!=bundle["checkpoint_sha256"]:raise InferenceNotPermitted("ANNOTATED_BEAT_CHECKPOINT_HASH_MISMATCH")
    from app.services.torch_runtime import apply
    apply()
    import torch
    network,payload=_load(bundle["checkpoint_sha256"],raw)
    with torch.inference_mode():probabilities=torch.softmax(network(torch.from_numpy(normalized[None]),torch.from_numpy(rr[None])),1)[0].numpy()
    if probabilities.shape!=(4,) or not np.isfinite(probabilities).all():raise InferenceNotPermitted("INVALID_BEAT_MODEL_OUTPUT")
    digest=hashlib.sha256(window.tobytes()+rr.tobytes()).hexdigest()
    return {"model_id":identity,"classes":[{"class":name,"probability":float(p)} for name,p in zip(payload["classes"],probabilities)],
        "predicted_class":payload["classes"][int(probabilities.argmax())],"input_sha256":digest,"checkpoint_sha256":bundle["checkpoint_sha256"],
        "device":"cpu","annotation_method":"REVIEWER_SUPPLIED_REFERENCE_POSITIONS","automatic_r_peak_detection":False,
        "notice":spec["notice"],"stored":False,"clinical_activation":False,"output_status":"RETROSPECTIVE_RESEARCH_ONLY"}
