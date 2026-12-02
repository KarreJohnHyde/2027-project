"""Bounded, local research operations. Imported declarations are never clinical truth."""
from __future__ import annotations

from collections import Counter, defaultdict
from io import BytesIO
import hashlib
import json
import math
import os
import re
from pathlib import Path
import zipfile

import numpy as np
from PIL import Image, ImageDraw

from app.models.entities import Case, MedicalMeasurement, Finding
from app.models.research_lab import ResearchDecision
from app.services import research_lab_core as core

KINDS = {"region_annotation", "annotation_adjudication", "cohort_definition", "drift_evaluation",
         "experiment_comparison", "hospital_sandbox", "hospital_return", "study_package"}


def source_image(db, case_id, user, source_id, view, page=1, axis="axial", slice_index=0):
    """Return exactly the displayed source grid; no registration or physical coordinates."""
    from app.services import imaging_readers, upload_store
    upload = core.source(db, case_id, source_id)
    if view == "document_page":
        with upload_store.materialize(Path(upload.file_path)) as plain:
            with plain.open("rb") as handle:
                if hashlib.file_digest(handle,"sha256").hexdigest()!=upload.file_hash:
                    core.fail("ANNOTATION_STORED_SOURCE_HASH_MISMATCH",409)
        from app.routers.modalities import get_report_page_image
        response = get_report_page_image(source_id, page, db, user)
        content = response.body
    else:
        with upload_store.materialize(Path(upload.file_path)) as plain:
            with plain.open("rb") as handle:
                if hashlib.file_digest(handle,"sha256").hexdigest()!=upload.file_hash:
                    core.fail("ANNOTATION_STORED_SOURCE_HASH_MISMATCH",409)
            if view == "native_slice":
                try:
                    content, render = imaging_readers.render_slice(plain, index=slice_index, axis=axis)
                except imaging_readers.ImagingReadError:
                    core.fail("ANNOTATION_SOURCE_CANNOT_BE_RENDERED")
                if render.get("slice_index") != slice_index or render.get("wsi_thumbnail"):
                    core.fail("ANNOTATION_SLICE_OUT_OF_RANGE_OR_REDUCED_GRID")
            elif view == "raster":
                try:
                    image, _ = imaging_readers.open_raster(plain)
                except (imaging_readers.ImagingReadError, OSError, ValueError):
                    core.fail("ANNOTATION_SOURCE_CANNOT_BE_RENDERED")
                if image.width * image.height > 25_000_000:
                    core.fail("ANNOTATION_IMAGE_TOO_LARGE", 413)
                output = BytesIO(); image.convert("RGB").save(output, "PNG"); content = output.getvalue()
            else:
                core.fail("UNKNOWN_ANNOTATION_VIEW")
    with Image.open(BytesIO(content)) as image:
        width, height = image.size
    if width * height > 25_000_000:
        core.fail("ANNOTATION_IMAGE_TOO_LARGE", 413)
    return content, {"width": width, "height": height, "source_sha256": upload.file_hash,
                     "view": view, "page": page, "axis": axis, "slice_index": slice_index}


def _polygon(points):
    if len({tuple(p) for p in points}) != len(points):
        core.fail("CONTOUR_REPEATED_VERTICES")
    area = abs(sum(a[0]*b[1]-b[0]*a[1] for a, b in zip(points, points[1:]+points[:1]))) / 2
    if area < 1e-8:
        core.fail("CONTOUR_HAS_NO_AREA")
    def orient(a, b, c):
        return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
    def on(a, b, c):
        return min(a[0], b[0]) <= c[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= c[1] <= max(a[1], b[1])
    edges = list(zip(points, points[1:]+points[:1]))
    for i, (a, b) in enumerate(edges):
        for j, (c, d) in enumerate(edges):
            if j <= i+1 or (i == 0 and j == len(edges)-1):
                continue
            o = (orient(a,b,c), orient(a,b,d), orient(c,d,a), orient(c,d,b))
            if (o[0]*o[1] < 0 and o[2]*o[3] < 0) or any(abs(v) < 1e-12 and on(x,y,z) for v,x,y,z in
                [(o[0],a,b,c),(o[1],a,b,d),(o[2],c,d,a),(o[3],c,d,b)]):
                core.fail("CONTOUR_SELF_INTERSECTION")
    return area


def region_annotation(db, case_id, user, request):
    upload = core.source(db, case_id, request.source_id)
    if upload.file_hash != request.source_sha256:
        core.fail("ANNOTATION_SOURCE_CHANGED", 409)
    _, geometry = source_image(db, case_id, user, request.source_id, request.view, request.page, request.axis, request.slice_index)
    if (request.source_width, request.source_height) != (geometry["width"], geometry["height"]):
        core.fail("ANNOTATION_DISPLAY_GRID_MISMATCH")
    area = _polygon(request.points)
    return {"state": "REFERENCE_CONTOUR_SAVED", "geometry": geometry, "normalized_area": area,
            "physical_measurement_available": False, "independent_ground_truth_verified": False,
            "clinical_activation": False}, [upload.id], []


def annotation_adjudication(db, case_id, user, request):
    if len(set(request.annotation_ids)) != 2 or request.selected_id not in request.annotation_ids:
        core.fail("TWO_DISTINCT_ANNOTATIONS_AND_SELECTED_VERSION_REQUIRED")
    versions = [core.artifact(db, case_id, i, "region_annotation") for i in request.annotation_ids]
    for item in versions:
        core.require_fresh(db, item)
    if versions[0].created_by_id == versions[1].created_by_id or user.id in {r.created_by_id for r in versions}:
        core.fail("TWO_ANNOTATORS_AND_INDEPENDENT_ADJUDICATOR_REQUIRED", 403)
    keys = ("source_id", "source_sha256", "view", "page", "axis", "slice_index", "label", "source_width", "source_height")
    if any(versions[0].payload[k] != versions[1].payload[k] for k in keys):
        core.fail("ANNOTATIONS_REFER_TO_DIFFERENT_SOURCE_FRAMES")
    # Bounded grid for agreement, not a replacement for either original contour.
    masks = []
    for row in versions:
        image = Image.new("1", (512,512)); draw = ImageDraw.Draw(image)
        draw.polygon([(round(x*511), round(y*511)) for x,y in row.payload["points"]], fill=1)
        masks.append(np.asarray(image, dtype=bool))
    intersection = int(np.logical_and(*masks).sum()); union = int(np.logical_or(*masks).sum())
    total = sum(int(m.sum()) for m in masks)
    return {"state": "ADJUDICATED_REFERENCE_VERSION", "selected_id": request.selected_id,
            "agreement_dice": 2*intersection/total if total else None, "agreement_iou": intersection/union if union else None,
            "agreement_grid": [512,512], "accuracy_claim": False}, [], request.annotation_ids


def cohort_definition(db, case_id, user, request):
    if not request.deidentified_attested:
        core.fail("PSEUDONYMOUS_COHORT_ATTESTATION_REQUIRED")
    original = [r.model_dump() for r in request.rows]
    included, excluded = [], []
    for row in original:
        reasons = []
        if request.modalities and row["modality"] not in request.modalities: reasons.append("MODALITY")
        if request.sites and row["site"] not in request.sites: reasons.append("SITE")
        if any(row[k] is None for k in request.required_fields): reasons.append("REQUIRED_FIELD_MISSING")
        if request.minimum_quality > 0 and (row["quality"] is None or row["quality"] < request.minimum_quality): reasons.append("QUALITY")
        if reasons: excluded.append({"subject": row["subject"], "study": row["study"], "reasons": reasons})
        else: included.append(dict(row))
    counts = Counter(r["subject"] for r in included)
    retained = []
    for row in included:
        if counts[row["subject"]] < request.minimum_studies_per_subject:
            excluded.append({"subject": row["subject"], "study": row["study"], "reasons": ["INSUFFICIENT_STUDIES"]})
        else: retained.append(row)
    if request.split_policy == "patient_hash":
        for row in retained:
            fraction = int(core.digest([request.seed, row["subject"]])[:12], 16)/16**12
            row["partition"] = "test" if fraction < request.test_fraction else "validation" if fraction < request.test_fraction+request.validation_fraction else "development"
    issues = []
    identities = Counter((r["subject"],r["study"]) for r in original)
    for identity, count in identities.items():
        if count > 1: issues.append({"code": "DUPLICATE_SUBJECT_STUDY", "subject": identity[0], "study": identity[1]})
    by_subject, by_bytes = defaultdict(set), defaultdict(set)
    for row in retained:
        by_subject[row["subject"]].add(row["partition"])
        by_bytes[row["source_sha256"]].add((row["subject"], row["partition"]))
        if row["exposed_to_development"] and row["partition"] != "development":
            issues.append({"code": "HOLDOUT_EXPOSED_TO_DEVELOPMENT", "subject": row["subject"]})
    for subject, partitions in by_subject.items():
        if len(partitions)>1: issues.append({"code": "PATIENT_SPLIT_LEAKAGE", "subject": subject})
    for sha, identities_set in by_bytes.items():
        if len(identities_set)>1: issues.append({"code": "DUPLICATE_BYTES_ACROSS_IDENTITIES_OR_SPLITS", "source_sha256": sha})
    if not retained: issues.append({"code": "EMPTY_ELIGIBLE_COHORT"})
    site_partitions=defaultdict(set)
    for row in retained: site_partitions[row["site"]].add(row["partition"])
    for site,partitions in site_partitions.items():
        if "external_test" in partitions and len(partitions)>1: issues.append({"code":"EXTERNAL_SITE_LEAKAGE","site":site})
    manifest = {"schema_version": "medtwin.cohort.v1", "rows": sorted(retained, key=lambda r:(r["subject"],r["study"]))}
    return {"state": "COHORT_FROZEN", "manifest": manifest, "manifest_sha256": core.digest(manifest),
            "split_manifest_sha256":core.digest([{k:r[k] for k in ("subject","study","partition")} for r in manifest["rows"]]),
            "input_count": len(original), "included_count": len(retained), "subject_count": len(by_subject),
            "partition_counts": dict(Counter(r["partition"] for r in retained)),
            "site_counts": dict(Counter(r["site"] for r in retained)),
            "missingness": {k: sum(r[k] is None for r in original) for k in ("label","quality")},
            "excluded": excluded, "blocking_issues": issues, "evaluation_eligible": not issues,
            "declared_manifest_only": True, "independence_verified": False}, request.source_ids, []


def _cohort(db, case_id, identity):
    row = core.artifact(db, case_id, identity, "cohort_definition"); core.require_fresh(db, row)
    if not row.result["evaluation_eligible"]: core.fail("COHORT_HAS_BLOCKING_LEAKAGE_OR_ELIGIBILITY_ISSUES")
    return row, row.result["manifest"]["rows"]


def _psi(a, b):
    a = np.asarray(a, dtype=float)+.5; b = np.asarray(b, dtype=float)+.5
    a /= a.sum(); b /= b.sum()
    return float(np.sum((b-a)*np.log(b/a)))


def drift_evaluation(db, case_id, user, request):
    if request.baseline_id == request.current_id: core.fail("DISTINCT_MONITORING_WINDOWS_REQUIRED")
    baseline, before = _cohort(db, case_id, request.baseline_id)
    current, after = _cohort(db, case_id, request.current_id)
    from app.services.research_lab_experiments import require_approval
    require_approval(db, baseline)
    criteria = ("modalities", "sites", "required_fields", "minimum_quality", "minimum_studies_per_subject")
    if any(baseline.payload[k] != current.payload[k] for k in criteria): core.fail("MONITORING_INCLUSION_CRITERIA_MISMATCH")
    if {r["source_sha256"] for r in before} & {r["source_sha256"] for r in after}:
        core.fail("MONITORING_WINDOWS_SHARE_SOURCE_BYTES")
    metrics = []
    for key in ("site","modality","acquisition"):
        categories = sorted({r[key] for r in before+after})
        a,b = Counter(r[key] for r in before),Counter(r[key] for r in after)
        metrics.append({"feature": key, "psi": _psi([a[c] for c in categories],[b[c] for c in categories]),
                        "baseline_counts": dict(a), "current_counts": dict(b)})
    a = [r["quality"] for r in before if r["quality"] is not None]
    b = [r["quality"] for r in after if r["quality"] is not None]
    if a and b:
        edges = np.unique(np.quantile(a, [0,.2,.4,.6,.8,1]))
        edges = np.concatenate(([-np.inf], edges[1:-1], [np.inf]))
        # A constant baseline needs boundaries around that constant to detect shifts.
        if len(edges)==2: edges = np.array([-np.inf, a[0]-1e-9, a[0]+1e-9, np.inf])
        metrics.append({"feature": "quality", "psi": _psi(np.histogram(a,edges)[0],np.histogram(b,edges)[0]),
                        "baseline_observed": len(a), "current_observed": len(b)})
    base_refusal = sum(r["refused"] for r in before)/len(before)
    now_refusal = sum(r["refused"] for r in after)/len(after)
    alerts = [m["feature"] for m in metrics if m["psi"] >= request.psi_threshold]
    if abs(now_refusal-base_refusal) >= request.refusal_change_threshold: alerts.append("refusal_rate")
    missing_a, missing_b = 1-len(a)/len(before), 1-len(b)/len(after)
    if abs(missing_b-missing_a) >= request.refusal_change_threshold: alerts.append("quality_missingness")
    return {"state": "DRIFT_REVIEW_REQUIRED" if alerts else "NO_DECLARED_THRESHOLD_CROSSED", "alerts": alerts,
            "features": metrics, "baseline_n": len(before), "current_n": len(after),
            "baseline_refusal_rate": base_refusal, "current_refusal_rate": now_refusal,
            "baseline_quality_missing_rate": missing_a, "current_quality_missing_rate": missing_b,
            "method": "PSI with baseline quantile bins and 0.5 count smoothing; descriptive research thresholds",
            "accuracy_degradation_established": False, "automatic_model_update": False}, [], [baseline.id,current.id]


def experiment_comparison(db, case_id, user, request):
    cohort, manifest = _cohort(db, case_id, request.cohort_id)
    from app.services.research_lab_experiments import require_approval
    require_approval(db,cohort)
    if request.candidate_a_id == request.candidate_b_id: core.fail("DISTINCT_CANDIDATES_REQUIRED")
    candidates = [core.artifact(db, case_id, i,"experiment_run") for i in (request.candidate_a_id,request.candidate_b_id)]
    if candidates[0].payload["checkpoint_sha256"]==candidates[1].payload["checkpoint_sha256"]: core.fail("DISTINCT_CHECKPOINTS_REQUIRED")
    protocols = []
    for candidate in candidates:
        core.require_fresh(db,candidate)
        if candidate.payload["state"] != "completed": core.fail("COMPLETED_CANDIDATE_REQUIRED")
        protocols.append(core.artifact(db,case_id,candidate.payload["protocol_id"],"experiment_protocol"))
    if candidates[0].payload["partition"] != candidates[1].payload["partition"]: core.fail("CANDIDATE_PARTITION_MISMATCH")
    if any(protocols[0].payload[k] != protocols[1].payload[k] for k in ("dataset_manifest_sha256","split_manifest_sha256")):
        core.fail("CANDIDATE_COHORT_OR_SPLIT_MISMATCH")
    if protocols[0].payload["dataset_manifest_sha256"] != cohort.result["manifest_sha256"]:
        core.fail("CANDIDATES_NOT_BOUND_TO_FROZEN_COHORT")
    if protocols[0].payload["split_manifest_sha256"] != cohort.result["split_manifest_sha256"]:
        core.fail("CANDIDATES_NOT_BOUND_TO_PATIENT_SPLITS")
    partition = candidates[0].payload["partition"]
    expected = {(r["subject"],r["study"]):r for r in manifest if r["partition"] == partition}
    supplied = {(r.subject,r.study):r for r in request.rows}
    if not expected or len(supplied)!=len(request.rows) or set(expected)!=set(supplied):
        core.fail("EXACT_MATCHED_PARTITION_COVERAGE_REQUIRED")
    if any(r["label"] is None for r in expected.values()): core.fail("REFERENCE_LABELS_REQUIRED")
    subject_scores, failures = defaultdict(list), []
    scores = {"a":[],"b":[]}; accepted = Counter()
    for key, truth in expected.items():
        row=supplied[key]; pair=[]
        for side in ("a","b"):
            prediction=getattr(row,"prediction_"+side)
            accepted[side]+=prediction is not None
            score=int(prediction is not None and prediction==truth["label"])
            scores[side].append(score); pair.append(score)
        subject_scores[key[0]].append(pair[1]-pair[0])
        if not all(pair): failures.append({"subject":key[0],"study":key[1],"reference":truth["label"],
            "prediction_a":row.prediction_a,"prediction_b":row.prediction_b})
    differences=np.array([np.mean(v) for v in subject_scores.values()]); ci=None
    if len(differences)>=5:
        rng=np.random.default_rng(20261117)
        means=np.mean(rng.choice(differences,size=(2000,len(differences)),replace=True),axis=1)
        ci=[float(x) for x in np.quantile(means,[.025,.975])]
    n=len(expected)
    return {"state":"MATCHED_COMPARISON_RECORDED","n":n,"subjects":len(differences),
        "correct_fraction_a":sum(scores["a"])/n,"correct_fraction_b":sum(scores["b"])/n,
        "acceptance_rate_a":accepted["a"]/n,"acceptance_rate_b":accepted["b"]/n,
        "subject_mean_difference_b_minus_a":float(differences.mean()),"paired_subject_bootstrap_95_interval":ci,
        "bootstrap_repetitions":2000 if ci else 0,"uncertainty_notice":"At least five independent declared subjects required; small samples remain unstable.",
        "refusals_count_as_incorrect":True,"failure_cases":failures,"prediction_receipts_independently_verified":False,
        "clinical_superiority_established":False},[],[cohort.id,*[r.id for r in candidates]]


def hospital_sandbox(db, case_id, user, request):
    from app.services import fhir_import, hl7_import
    if not request.subject_mapping_confirmed or not request.deidentified_attested:
        core.fail("SANDBOX_PSEUDONYM_MAPPING_AND_DEIDENTIFICATION_REQUIRED")
    case=db.get(Case,case_id)
    if request.format=="FHIR_R4":
        try: data=json.loads(request.message, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
        except (ValueError,RecursionError): core.fail("INVALID_FHIR_JSON")
        if not isinstance(data,dict) or data.get("resourceType") not in fhir_import.FHIR_RESOURCE_TYPES:
            core.fail("UNSUPPORTED_FHIR_RESOURCE")
        def check(value, depth=0):
            if depth>24: core.fail("FHIR_NESTING_LIMIT")
            if isinstance(value,dict):
                if {"identifier","name","address","telecom","birthDate","contained","extension","text","conclusion","valueString","note","presentedForm"}&value.keys():
                    core.fail("SANDBOX_ACCEPTS_STRUCTURED_DEIDENTIFIED_RESULTS_ONLY")
                for k,v in value.items():
                    if k=="reference" and (not isinstance(v,str) or not (v==f"Patient/{case.pseudonymous_id}" or v.startswith("Observation/"))):
                        core.fail("SANDBOX_EXTERNAL_OR_UNMAPPED_REFERENCE")
                    check(v,depth+1)
            elif isinstance(value,list):
                for v in value: check(v,depth+1)
        check(data)
        resources=fhir_import._resources(data)
        if not resources or len(resources)>200: core.fail("SANDBOX_RESOURCE_COUNT_LIMIT")
        known={r.get("id") for r in resources if r.get("resourceType")=="Observation"}
        observations=[]
        for resource in resources:
            if resource.get("resourceType") not in {"Observation","DiagnosticReport"}: core.fail("UNSUPPORTED_SANDBOX_RESOURCE")
            if resource.get("subject",{}).get("reference")!=f"Patient/{case.pseudonymous_id}": core.fail("SANDBOX_PATIENT_MAPPING_MISMATCH")
            for ref in resource.get("result",[]):
                if ref.get("reference","").removeprefix("Observation/") not in known: core.fail("SANDBOX_UNRESOLVED_OBSERVATION_REFERENCE")
            if resource.get("resourceType")=="Observation":
                if resource.get("status") not in {"final","amended","corrected"}: core.fail("SANDBOX_FINAL_RESULT_REQUIRED")
                for holder in [resource,*resource.get("component",[])]:
                    quantity=holder.get("valueQuantity")
                    if quantity is not None and (not isinstance(quantity,dict) or type(quantity.get("value")) not in {int,float}
                        or not math.isfinite(quantity["value"])): core.fail("SANDBOX_FINITE_NUMERIC_RESULTS_REQUIRED")
                observations.extend(fhir_import._observation_lines(resource))
    else:
        segments=hl7_import._segments(request.message)
        if not segments or segments[0][1]!="MSH": core.fail("INVALID_HL7_MESSAGE")
        mapping=False
        for delimiters,kind,fields in segments:
            if kind not in {"MSH","PID","OBR","OBX"}: core.fail("SANDBOX_UNSUPPORTED_HL7_SEGMENT")
            if kind=="PID":
                if hl7_import._field(fields,3)!=case.pseudonymous_id or any(v for i,v in enumerate(fields) if i not in {0,1,3}):
                    core.fail("SANDBOX_PATIENT_MAPPING_MISMATCH")
                mapping=True
            if kind=="OBX" and hl7_import._field(fields,2) not in {"NM","SN"}: core.fail("SANDBOX_NUMERIC_OBSERVATIONS_ONLY")
        if not mapping: core.fail("SANDBOX_PATIENT_MAPPING_REQUIRED")
        # Existing importer handles comparators, flags, units and withdrawn statuses.
        from tempfile import TemporaryDirectory
        with TemporaryDirectory(prefix="medtwin-sandbox-") as temporary:
            path=Path(temporary)/"result.hl7"; path.write_text(request.message,encoding="utf-8")
            text=hl7_import.render_hl7_text(request.message.encode())
            observations=hl7_import.hl7_measurements(path,text) or []
    if not observations or len(observations)>200: core.fail("SANDBOX_NUMERIC_RESULT_COUNT_INVALID")
    # Only normalized numeric fields persist; no raw message, narrative or headers.
    fields=("value","unit","operator","result_operator","low","high","reference_low","reference_high","interpretation","documented_flag")
    safe=[{k:r[k] for k in fields if k in r} for r in observations if r.get("value") is not None]
    numeric=[r for r in observations if r.get("value") is not None]
    for original,row in zip(numeric,safe):
        code=original.get("code") or original.get("canonical_code")
        system=original.get("system") or original.get("code_system")
        if system=="http://loinc.org" and isinstance(code,str) and re.fullmatch(r"\d{1,8}-\d",code):
            row.update(canonical_code=code,code_system=system)
    if not safe or any(not math.isfinite(float(r["value"])) for r in safe): core.fail("SANDBOX_FINITE_NUMERIC_RESULTS_REQUIRED")
    for row in safe:
        if any(isinstance(v,(float,int)) and not math.isfinite(v) for v in row.values()): core.fail("SANDBOX_FINITE_NUMERIC_RESULTS_REQUIRED")
        if any(isinstance(v,str) and len(v)>128 for v in row.values()): core.fail("SANDBOX_RESULT_FIELD_TOO_LONG")
    return {"state":"LOCAL_MESSAGE_VALIDATED","acknowledgement":"AA","observations":safe,
            "message_sha256":hashlib.sha256(request.message.encode()).hexdigest(),"raw_message_retained":False,
            "patient_records_created":False,"network_transmission":False},[],[]


def hospital_return(db, case_id, user, request):
    from app.services.effective_evidence import correction_index, effective_record, MEASUREMENT_FIELDS
    from app.services.report_runs import superseded_report_run_ids
    overrides,_=correction_index(db,case_id); superseded=superseded_report_run_ids(db,[case_id])
    entries=[]; sources=[]
    if len(set(request.measurement_ids))!=len(request.measurement_ids): core.fail("DUPLICATE_MEASUREMENTS")
    case=db.get(Case,case_id)
    for mid in request.measurement_ids:
        m=core.case_row(db,MedicalMeasurement,mid,case_id); upload=core.source(db,case_id,m.source_file_id)
        finding=core.case_row(db,Finding,m.finding_id,case_id)
        review=max(finding.reviews,key=lambda r:(r.reviewed_at,r.id),default=None) if finding else None
        effective=effective_record({k:getattr(m,k) for k in MEASUREMENT_FIELDS.values()},overrides.get(mid,[]),MEASUREMENT_FIELDS)
        run=finding.inference_run
        if run is None or run.case_id!=case_id or run.file_id!=upload.id or run.status.value!="COMPLETED" or finding.failure_reason:
            core.fail("CURRENT_REVIEWED_MEASUREMENT_REQUIRED")
        if not review or review.review_status not in {"CONFIRMED","MODIFIED"} or (review.review_status=="MODIFIED" and
            (not review.decision or review.decision.decision!="APPROVED")) or finding.inference_run_id in superseded or effective["correction_state"]=="REMOVED_IN_EFFECTIVE_VIEW":
            core.fail("CURRENT_REVIEWED_MEASUREMENT_REQUIRED")
        e=effective["effective"]; quantity={"value":e["value"],"unit":e["unit"]}
        if e.get("result_operator") in {"<", "<=", ">", ">="}: quantity["comparator"]=e["result_operator"]
        resource={"resourceType":"Observation","id":f"research-{m.id}","status":"final",
            "meta":{"tag":[{"system":"urn:medtwin:usage","code":"research-only"}]},
            "subject":{"reference":f"Patient/{case.pseudonymous_id}"},"code":{"text":e["display_name"]},"valueQuantity":quantity}
        if m.documented_date: resource["effectiveDateTime"]=m.documented_date
        bounds={k:{"value":e[name],"unit":e["unit"]} for k,name in (("low","reference_low"),("high","reference_high")) if e.get(name) is not None}
        if bounds: resource["referenceRange"]=[bounds]
        entries.append({"resource":resource})
        sources.append(upload.id)
    return {"state":"REVIEWED_RESEARCH_RETURN_DRAFT","bundle":{"resourceType":"Bundle","type":"collection","entry":entries},
        "network_transmission":False,"clinical_use_authorized":False},sources,[]


def _package_content(db,case_id,record_ids,scope):
    selected={}; pending=list(record_ids)
    while pending:
        identity=pending.pop()
        if identity in selected: continue
        if len(selected)>=100: core.fail("PACKAGE_DEPENDENCY_LIMIT",413)
        row=core.artifact(db,case_id,identity); core.require_fresh(db,row)
        if row.kind=="study_package": core.fail("NESTED_EVIDENCE_PACKAGES_NOT_ALLOWED")
        selected[identity]=row; pending.extend(row.parent_ids)
    records=[]
    for row in sorted(selected.values(),key=lambda r:r.id):
        decision=db.query(ResearchDecision).filter_by(artifact_id=row.id).first()
        receipt={"id":row.id,"kind":row.kind,"digest":row.digest,"parent_ids":row.parent_ids,
            "review":{"decision":decision.decision,"reviewer_id":decision.decided_by_id,"rationale_sha256":core.digest(decision.rationale)} if decision else None}
        if scope=="private_full": receipt.update(payload=row.payload,result=row.result,source_versions=row.source_versions,title=row.title)
        else:
            # Explicit allowlist: never publish patient rows, arbitrary strings or small-cell metrics.
            receipt["aggregate_summary"]={k:row.result[k] for k in ("clinical_activation","clinical_superiority_established","accuracy_claim","automatic_model_update") if k in row.result}
        records.append(receipt)
    files=("services/research_lab_core.py","services/research_lab_analysis.py","services/research_lab_experiments.py",
        "services/research_lab_operations.py","services/nlp_processor.py","services/terminology.py","services/effective_evidence.py",
        "services/document_field_evaluation.py","schemas/research_extensions.py","schemas/research_lab.py","routers/research_lab.py","models/research_lab.py")
    code={name:hashlib.sha256((Path(__file__).parent.parent/name).read_bytes()).hexdigest() for name in files}
    source_manifest=[]
    if scope=="private_full":
        ids=sorted({int(i) for r in selected.values() for i in r.source_versions})
        versions=core.source_versions(db,case_id) if ids else {}
        source_manifest=[{"source_id":i,"sha256":core.source(db,case_id,i).file_hash,"evidence_version":versions[str(i)]} for i in ids]
    return {"schema_version":"medtwin.study-evidence.v1","export_scope":scope,"records":records,
        "code_sha256":code,"source_manifest":source_manifest,"source_bytes_included":False,"private_keys_included":False,"publishable":False,
        "notice":"Research review package. Aggregate scope withholds patient rows and unsuppressed metrics; private scope requires local access controls.",
        "clinical_activation":False}


def study_package(db,case_id,user,request):
    content=_package_content(db,case_id,request.record_ids,request.export_scope)
    signature=None
    if request.require_signature:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        key_file=os.getenv("MEDTWIN_RESEARCH_SIGNING_KEY_FILE","")
        if not key_file: core.fail("RESEARCH_PACKAGE_SIGNING_KEY_NOT_CONFIGURED",409)
        try:
            key=Ed25519PrivateKey.from_private_bytes(Path(key_file).read_bytes())
            signature=key.sign(core.canonical(content)).hex()
        except (ValueError,OSError): core.fail("RESEARCH_SIGNING_KEY_UNAVAILABLE",503)
    return {"state":"EVIDENCE_PACKAGE_SEALED","content":content,"sha256":core.digest(content),
        "signature":signature,"algorithm":"Ed25519" if signature else None,
        "unreviewed_records":sum(r["review"] is None for r in content["records"])},[],request.record_ids


def package_download(db,case_id,identity):
    row=core.artifact(db,case_id,identity,"study_package"); core.require_fresh(db,row)
    current=_package_content(db,case_id,row.payload["record_ids"],row.payload["export_scope"])
    if core.digest(current)!=row.result["sha256"]: core.fail("PACKAGE_REVIEW_OR_CODE_CHANGED_RESEAL_REQUIRED",409)
    output=BytesIO()
    with zipfile.ZipFile(output,"w",compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("study-evidence.json",core.canonical(current))
        archive.writestr("integrity.json",core.canonical({k:row.result[k] for k in ("sha256","signature","algorithm")}))
        archive.writestr("README.txt","Research only. Verify the JSON SHA-256 and optional Ed25519 signature against a separately trusted public key. No source file bytes are included.")
    return output.getvalue()
