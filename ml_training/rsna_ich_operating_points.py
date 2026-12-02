"""Isolated RSNA validation-threshold development; no registered checkpoint mutation.

Requires a canonical, source-matched research training binding. Per-label F1
selection evaluates complete probability tie groups. Test predictions and CQ500
labels are never loaded. Outputs are unpromoted development candidates only.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
import hashlib
import io
import json
import math
from pathlib import Path
import sys

import numpy as np
import torch
from torch.utils.data import DataLoader
from torchvision import models, transforms
from torch import nn

from ml_training import rsna_ich as source_training
from ml_training.authorization import require_training_authorization
from ml_training.common import ROOT, sha256_file
from ml_training.development_run import DevelopmentRun
from ml_training.volumetric_manifest import enforce_training_license

sys.path.insert(0,str(ROOT / "backend"))
from app.services.evaluation_metrics import evaluate_classification

LABELS, NAMES, MODEL_ID = source_training.LABELS, source_training.NAMES, source_training.MODEL_ID


def checked_arrays(y, probability):
    y, probability = np.asarray(y), np.asarray(probability,dtype=float)
    if (y.ndim != 1 or probability.ndim != 1 or len(y) == 0 or len(y) != len(probability)
            or not np.isin(y,[0,1]).all() or not np.isfinite(probability).all()
            or np.any((probability < 0) | (probability > 1))):
        raise ValueError("MATCHED_BINARY_LABELS_AND_FINITE_PROBABILITIES_REQUIRED")
    return y.astype(int), probability


def f1_threshold(y: np.ndarray, p: np.ndarray) -> float:
    y,p = checked_arrays(y,p)
    if set(y) != {0,1}: raise ValueError("BOTH_CLASSES_REQUIRED_FOR_THRESHOLD_SELECTION")
    order = np.argsort(-p,kind="stable")
    sorted_y,sorted_p = y[order],p[order]
    tp,fp = np.cumsum(sorted_y),np.cumsum(1-sorted_y)
    endpoints = np.r_[np.flatnonzero(sorted_p[:-1] != sorted_p[1:]),len(p)-1]
    f1 = 2*tp[endpoints]/(2*tp[endpoints]+fp[endpoints]+y.sum()-tp[endpoints])
    # Descending distinct thresholds: preserve the highest threshold on equal F1.
    return float(sorted_p[endpoints[int(np.argmax(f1))]])


def operating_point(y: np.ndarray, p: np.ndarray, threshold: float) -> dict:
    y,p = checked_arrays(y,p)
    if not math.isfinite(threshold) or not 0 <= threshold <= 1: raise ValueError("FINITE_PROBABILITY_THRESHOLD_REQUIRED")
    predicted = p >= threshold
    tp,fp,fn,tn = [int(value) for value in [(predicted & (y==1)).sum(),(predicted & (y==0)).sum(),
                                           (~predicted & (y==1)).sum(),(~predicted & (y==0)).sum()]]
    ratio = lambda a,b:a/b if b else None
    return {"threshold":float(threshold),"tp":tp,"fp":fp,"fn":fn,"tn":tn,
            "accuracy":(tp+tn)/len(y),"sensitivity":ratio(tp,tp+fn),"specificity":ratio(tn,tn+fp),
            "ppv":ratio(tp,tp+fp),"f1":ratio(2*tp,2*tp+fp+fn),"flagged_slices":tp+fp}


def canonical_binding(model,report,registry):
    manifest = (ROOT / model["artifact_bundle"]["split_manifest_path"]).resolve()
    version = model["artifact_bundle"]["dataset_version"]
    candidates = []
    for dataset in registry.get("datasets",[]):
        for task in dataset.get("tasks",[]):
            prep = task.get("preparation") or {}
            path = prep.get("sample_manifest")
            if (task.get("task_id") == source_training.TASK_ID and path
                    and (ROOT / path).resolve() == manifest and prep.get("dataset_version") == version):
                candidates.append((dataset,task))
    if len(candidates) != 1:
        raise PermissionError("CANONICAL_RSNA_DATASET_TASK_BINDING_REQUIRED" if not candidates else "AMBIGUOUS_CANONICAL_RSNA_BINDING")
    dataset,task = candidates[0]
    if report.get("dataset_id") not in (None,dataset["id"]): raise ValueError("REPORT_CANONICAL_DATASET_MISMATCH")
    if task.get("training_eligible") is not True: raise PermissionError("RSNA_SOURCE_NOT_TRAINING_ELIGIBLE")
    return dataset,task


def validation_rows(path,*,deduplicate_development=False):
    selected,patients,studies,entries,counts = [],{},{},{},Counter()
    digest,last_entry=hashlib.sha256(),None
    view_digest,excluded=hashlib.sha256(),Counter()
    fields=["entry","patient","study","split",*LABELS]
    with path.open(newline="",encoding="utf-8") as handle:
        for row in csv.DictReader(handle):
            split,patient,study,entry = [row.get(key) for key in ["split","patient","study","entry"]]
            if (split not in {"train","val","test"} or not patient or not patient.strip()
                    or not study or not study.strip() or not entry or not entry.strip()):
                raise ValueError("COMPLETE_RSNA_SPLIT_PATIENT_STUDY_ENTRY_REQUIRED")
            if patients.setdefault(patient,split) != split: raise ValueError("CROSS_SPLIT_RSNA_PATIENT_LEAKAGE")
            if studies.setdefault(study,(patient,split)) != (patient,split): raise ValueError("CROSS_PATIENT_OR_SPLIT_RSNA_STUDY_LEAKAGE")
            if last_entry is not None and entry<last_entry: raise ValueError("SOURCE_RSNA_MANIFEST_SORT_ORDER_MISMATCH")
            last_entry=entry
            encoded=("\t".join(str(row[field]) for field in fields)+"\n").encode("utf-8")
            digest.update(encoded); counts[split]+=1
            signature=tuple(row[field] for field in fields)
            if entry in entries:
                if not deduplicate_development: raise ValueError("DUPLICATE_RSNA_SOURCE_ENTRY_REQUIRES_REVIEW")
                if signature!=entries[entry]: raise ValueError("CONFLICTING_RSNA_SOURCE_RECORD_REQUIRES_REVIEW")
                if split in {"train","val"}:
                    excluded[split]+=1
                    continue
            else: entries[entry]=signature
            view_digest.update(encoded)
            if split == "val":
                if any(row.get(key) not in ("0","1") for key in LABELS): raise ValueError("BINARY_RSNA_VALIDATION_LABELS_REQUIRED")
                selected.append({**row,**{key:int(row[key]) for key in LABELS}})
    if not selected: raise ValueError("NONEMPTY_RSNA_VALIDATION_REQUIRED")
    return selected,{"rows":dict(counts),"patient_groups":len(patients),"study_groups":len(studies),"dataset_version":digest.hexdigest(),
        "development_view_version":view_digest.hexdigest(),"extra_identical_development_rows_excluded":dict(excluded),
        "development_duplicate_policy":"FIRST_EXACT_RECORD_TRAIN_VAL_ALL_TEST_ROWS_RETAINED" if deduplicate_development else "REFUSE_DUPLICATES",
        "scope":"RECORDED_PSEUDONYMOUS_KEYS_NOT_NEW_PHYSICAL_PATIENT_ADJUDICATION"}


def build_network(payload):
    if payload["arch"] != "efficientnet_b0": raise ValueError("SUPPORTED_RSNA_SOURCE_ARCHITECTURE_REQUIRED")
    network = models.efficientnet_b0(weights=None)
    network.classifier[-1] = nn.Linear(network.classifier[-1].in_features,len(LABELS))
    return network


def label_diagnostics(y,p,groups,threshold,rounds):
    stream=io.StringIO(); writer=csv.writer(stream); writer.writerow(["y_true","y_score","group_id"])
    writer.writerows(zip(y,p,groups))
    result=evaluate_classification(stream.getvalue().encode(),threshold=threshold,rounds=rounds,seed=20261118)
    result.pop("accuracy_target",None)
    result["assumptions"][0]="These validation rows select the threshold; estimates and intervals are conditional development diagnostics."
    result["classification_target"]["scope"]="CONDITIONAL_REUSED_VALIDATION_NOT_INDEPENDENT_QUALIFICATION"
    for key,interval in list(result["confidence_intervals_95"].items()):
        if isinstance(interval,dict) and interval.get("status")=="COMPUTED" and interval.get("low")==interval.get("high"):
            result["confidence_intervals_95"][key]={"status":"NOT_COMPUTED_DEGENERATE_CLUSTER_INTERVAL"}
    result["positive_patient_groups"]=len(set(groups[np.asarray(y)==1]))
    result["negative_patient_groups"]=len(set(groups[np.asarray(y)==0]))
    result["independent_clinical_qualification"]=False
    return result


def select_thresholds(truth,probability,groups,original,rounds):
    groups=np.asarray(groups)
    if truth.shape != probability.shape or truth.ndim != 2 or truth.shape[1] != len(LABELS) or len(groups) != len(truth):
        raise ValueError("FULL_MATCHED_RSNA_VALIDATION_ARRAYS_REQUIRED")
    if groups.ndim!=1 or any(not isinstance(group,str) or not group.strip() for group in groups):
        raise ValueError("COMPLETE_RSNA_VALIDATION_PATIENT_GROUPS_REQUIRED")
    thresholds,results={},{}
    for index,key in enumerate(LABELS):
        y,p=checked_arrays(truth[:,index],probability[:,index])
        previous=float(original[key])
        if not math.isfinite(previous) or not 0 <= previous <= 1: raise ValueError("VALID_SOURCE_THRESHOLDS_REQUIRED")
        if set(y) != {0,1}:
            thresholds[key]=previous
            results[key]={"status":"DEFERRED_MISSING_VALIDATION_CLASS","threshold_unchanged":True,
                "validation_rows":len(y),"positives":int(y.sum()),"operating_point":operating_point(y,p,previous)}
            continue
        chosen=f1_threshold(y,p); thresholds[key]=chosen
        results[key]={"status":"VALIDATION_THRESHOLD_SELECTED","name":NAMES[key],
            "original_validation":label_diagnostics(y,p,groups,previous,rounds),
            "candidate_validation":label_diagnostics(y,p,groups,chosen,rounds)}
    return thresholds,results


def run(output:Path,*,prepare_only=False,batch_size=8,threads=2,rounds=200,exploratory=False,deduplicate_development=False):
    if output.exists(): raise ValueError("NEW_OUTPUT_DIRECTORY_REQUIRED")
    if not 1 <= batch_size <= 32 or not 1 <= threads <= 4 or not 100 <= rounds <= 1000:
        raise ValueError("BOUNDED_RSNA_BATCH_THREADS_AND_BOOTSTRAP_REQUIRED")
    registry_path,task_path=ROOT/"model_registry/models.json",ROOT/"dataset_registry/tasks.json"
    models_registry=json.loads(registry_path.read_text())
    model=next(row for row in models_registry["models"] if row["model_id"]==MODEL_ID)
    bundle=model["artifact_bundle"]
    report_path=ROOT/bundle["evaluation_report_path"]; report=json.loads(report_path.read_text())
    dataset,task=canonical_binding(model,report,json.loads(task_path.read_text()))
    require_training_authorization(MODEL_ID,dataset["id"])
    rights=enforce_training_license({"dataset_id":dataset["id"]},task_path)
    if task.get("validation_ready") is not True and not exploratory: raise PermissionError("RSNA_EXPLORATORY_OPT_IN_REQUIRED")
    checkpoint,manifest=ROOT/bundle["checkpoint_path"],ROOT/bundle["split_manifest_path"]
    if sha256_file(checkpoint) != bundle["checkpoint_sha256"]: raise ValueError("SOURCE_RSNA_CHECKPOINT_HASH_MISMATCH")
    if (report["dataset_version"] != bundle["dataset_version"] or report.get("task_id")!=source_training.TASK_ID
            or (ROOT/report["checkpoint"]["path"]).resolve()!=checkpoint.resolve()):
        raise ValueError("SOURCE_RSNA_REPORT_IDENTITY_MISMATCH")
    if report["checkpoint"]["sha256"] != bundle["checkpoint_sha256"]: raise ValueError("SOURCE_RSNA_REPORT_CHECKPOINT_MISMATCH")
    archive=source_training.ARCHIVE
    expected_archive=dataset.get("source_sha256")
    if not isinstance(expected_archive,str) or len(expected_archive)!=64 or sha256_file(archive)!=expected_archive:
        raise PermissionError("RSNA_CANONICAL_ARCHIVE_INTEGRITY_REQUIRED")
    rows,group_audit=validation_rows(manifest,deduplicate_development=deduplicate_development)
    if group_audit["dataset_version"]!=bundle["dataset_version"]:
        raise ValueError("SOURCE_RSNA_MANIFEST_DATASET_VERSION_MISMATCH")
    originals={str(path):sha256_file(path) for path in [registry_path,task_path,report_path,checkpoint,manifest]}
    originals[str(archive)]=expected_archive
    card_path=ROOT/bundle["model_card_path"]
    if card_path.is_file(): originals[str(card_path)]=sha256_file(card_path)
    run=DevelopmentRun(MODEL_ID,source_training.TASK_ID,{"device":"cpu","threads":threads,"batch_size":batch_size,"bootstrap_rounds":rounds},output)
    run.write_json("protocol.json",{"source_artifacts":originals,"rights":rights,"source_archive_sha256":expected_archive,
        "group_audit":group_audit,"validation_rows":len(rows),"test_predictions_read":0,"new_test_predictions":0,
        "external_evaluation_labels_used":False,"selection":"MAX_ATTAINABLE_VALIDATION_F1_COMPLETE_TIE_GROUPS_HIGHEST_THRESHOLD_ON_EQUAL_F1",
        "clinical_validation":False,"automatic_registry_promotion":False,"source_code_sha256":sha256_file(Path(__file__))})
    run.copy_file("split-manifest.csv",manifest)
    if prepare_only:
        run.write_json("preparation.json",{"status":"PREPARED_NOT_TUNED","model_constructed":False,"source_images_predicted":0,
            "test_predictions_read":0,"registry_promoted":False})
        return {"status":"PREPARED_NOT_TUNED"}
    torch.set_num_threads(threads)
    payload=torch.load(checkpoint,map_location="cpu",weights_only=True)
    if (payload["kind"]!="image_multilabel_classifier" or payload["classes"]!=[NAMES[key] for key in LABELS]
            or payload["label_keys"]!=list(LABELS) or payload["dataset_version"]!=bundle["dataset_version"]
            or payload["normalization"]!={"mean":source_training.MEAN,"std":source_training.STD}):
        raise ValueError("EXACT_RSNA_CHECKPOINT_LABEL_AND_PREPROCESSING_CONTRACT_REQUIRED")
    network=build_network(payload).cpu().eval(); network.load_state_dict(payload["state_dict"])
    size=payload["image_size"]
    transform=transforms.Compose([transforms.Resize(size),transforms.CenterCrop(size),transforms.ToTensor(),
        transforms.Normalize(source_training.MEAN,source_training.STD)])
    dataset_view=source_training.SliceSet(rows,transform)
    try:
        probability=source_training.predict(network,DataLoader(dataset_view,batch_size=batch_size,num_workers=0,shuffle=False),torch.device("cpu"))
    finally:
        handle=getattr(dataset_view,"_handle",None)
        if handle is not None: handle.close()
    truth=np.array([[row[key] for key in LABELS] for row in rows],dtype=int)
    groups=np.array([row["patient"] for row in rows])
    thresholds,diagnostics=select_thresholds(truth,probability,groups,payload["thresholds"],rounds)
    candidate={**payload,"thresholds":thresholds,"threshold_rule":"Maximum attainable F1 on reused validation patients; complete score ties",
        "development_only":True,"source_checkpoint_sha256":bundle["checkpoint_sha256"],"clinical_activation":False,
        "threshold_development_view":group_audit}
    candidate_path,candidate_sha=run.save_checkpoint(candidate)
    reopened=torch.load(candidate_path,map_location="cpu",weights_only=True)
    if (reopened["thresholds"]!=thresholds or any(not torch.equal(value,reopened["state_dict"][name]) for name,value in payload["state_dict"].items())):
        raise ValueError("THRESHOLD_CANDIDATE_RELOAD_OR_WEIGHT_PARITY_FAILED")
    prediction_path=run.child("predictions_validation.csv")
    with prediction_path.open("x",newline="",encoding="utf-8") as handle:
        writer=csv.writer(handle); writer.writerow(["entry","patient","study",*["y_"+key for key in LABELS],*["p_"+key for key in LABELS]])
        writer.writerows([row["entry"],row["patient"],row["study"],*y.tolist(),*p.tolist()] for row,y,p in zip(rows,truth,probability))
    result={"status":"EXPLORATORY_RSNA_THRESHOLD_DEVELOPMENT_COMPLETE","model_id":MODEL_ID,
        "validation_rows":len(rows),"validation_patients":len(set(groups)),"per_label":diagnostics,
        "thresholds":thresholds,"candidate_checkpoint_sha256":candidate_sha,"network_weights_unchanged":True,
        "development_view":group_audit,"validation_predictions_sha256":sha256_file(prediction_path),
        "test_predictions_read":0,"new_test_predictions":0,"models_promoted":0,"clinical_validation":False,
        "joint_external_accuracy_precision_98_qualification":"NOT_ESTABLISHED",
        "scope":"VALIDATION_REUSED_FOR_THRESHOLD_SELECTION_NOT_INDEPENDENT_FINAL_EVIDENCE"}
    result_path=run.write_json("report.json",result)
    preprocessing=run.write_json("preprocessing.json",{"image_size":size,"normalization":payload["normalization"],
        "resize":"short side then centre crop","color":"source single-window grayscale replicated to RGB"})
    labels=run.write_json("labels.json",{"label_keys":list(LABELS),"classes":payload["classes"]})
    threshold_path=run.write_json("thresholds.json",{"thresholds":thresholds,"comparison":">="})
    calibration=run.write_json("calibration.json",{"method":"NONE","threshold_selection_is_probability_calibration":False})
    card=run.write_text("model-card.md","# RSNA threshold development candidate\n\nSame frozen network weights; thresholds selected on reused validation only. Original test and external results remain preserved. No independent clinical qualification or automatic promotion.\n")
    if any(sha256_file(Path(path))!=expected for path,expected in originals.items()): raise ValueError("ORIGINAL_RSNA_SOURCE_OR_REGISTRY_CHANGED")
    run.candidate({"weights":candidate_path,"preprocessing":preprocessing,"labels":labels,"thresholds":threshold_path,
        "calibration":calibration,"evaluation":result_path,"split_manifest":run.child("split-manifest.csv"),"model_card":card})
    return result


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--development-only",required=True,action="store_true")
    parser.add_argument("--output",type=Path,required=True); parser.add_argument("--prepare-only",action="store_true")
    parser.add_argument("--batch-size",type=int,default=8); parser.add_argument("--threads",type=int,default=2)
    parser.add_argument("--bootstrap",type=int,default=200); parser.add_argument("--exploratory",action="store_true")
    parser.add_argument("--deduplicate-development-rows",action="store_true",
        help="Use first exact train/validation record per source entry; retain every test row and original source version")
    args=parser.parse_args(argv)
    result=run(args.output,prepare_only=args.prepare_only,batch_size=args.batch_size,threads=args.threads,
        rounds=args.bootstrap,exploratory=args.exploratory,deduplicate_development=args.deduplicate_development_rows)
    print(json.dumps({"status":result["status"]}))
    return 0


if __name__=="__main__": sys.exit(main())
