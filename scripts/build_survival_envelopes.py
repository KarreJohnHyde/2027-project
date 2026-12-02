"""Freeze development-only input envelopes for existing Cox checkpoints. Never trains."""
from pathlib import Path
import argparse,hashlib,json,sys
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/"backend")]
from ml_training.survival import COHORTS,load_cohort


def envelope(name,model):
    spec=COHORTS[name];X,_,_,features,split,_=load_cohort(name)
    version=hashlib.sha256((ROOT/spec["file"]).read_bytes()).hexdigest()
    if version!=model["artifact_bundle"]["dataset_version"]: raise ValueError("SOURCE_COHORT_CHANGED")
    fields=[]
    for i,key in enumerate(features):
        log=key.startswith("log_");values=X[split=="train",i]
        if log: values=np.exp(values)
        # Clinical category codes are not continuous ranges.
        codes=sorted(float(v) for v in np.unique(values)) if key in {"sex","anaemia","diabetes","high_blood_pressure","smoking","edema"} else None
        fields.append({"name":key[4:] if log else key,"checkpoint_feature":key,"transform":"natural_log" if log else "identity",
                       "minimum":float(values.min()),"maximum":float(values.max()),"allowed_values":codes})
    return {"schema_version":"medtwin.survival-envelope.v1","model_id":spec["model_id"],"dataset_version":version,
        "checkpoint_sha256":model["artifact_bundle"]["checkpoint_sha256"],"population":spec["population"],
        "horizons_days":spec["horizons_days"],"fields":fields,"source_units":"Exact units/codes of the linked source cohort; no unit conversion is inferred.",
        "source":spec["license"]["source"],"fit_partition":"train","test_used_for_envelope":False}


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--write-registry",action="store_true");args=parser.parse_args()
    path=ROOT/"model_registry/models.json";before=path.read_bytes();registry=json.loads(before)
    for name,spec in COHORTS.items():
        model=next(m for m in registry["models"] if m["model_id"]==spec["model_id"])
        data=(json.dumps(envelope(name,model),indent=2)+"\n").encode()
        target=ROOT/f"docs/validation/models/{spec['model_id']}_survival_envelope.json"
        if target.exists() and target.read_bytes()!=data: raise ValueError("EXISTING_ENVELOPE_DIFFERENT_CREATE_REVIEWED_VERSION")
        if not target.exists(): target.write_bytes(data)
        model["artifact_bundle"].update(input_envelope_path=target.relative_to(ROOT).as_posix(),input_envelope_sha256=hashlib.sha256(data).hexdigest())
    if args.write_registry:
        if path.read_bytes()!=before: raise ValueError("REGISTRY_CHANGED_DURING_PREPARATION")
        temporary=path.with_suffix(".survival.tmp");temporary.write_text(json.dumps(registry,indent=2,ensure_ascii=False)+"\n",encoding="utf-8");temporary.replace(path)
    print(json.dumps({"envelopes":len(COHORTS),"registry_bound":args.write_registry,"training_executed":False}))

if __name__=="__main__":main()
