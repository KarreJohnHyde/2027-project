"""Research additions: real API persistence, matching, disclosure and independence gates."""
from io import BytesIO
import hashlib
import json
import zipfile

import pytest
from PIL import Image

from test_research_lab import lab, created, experiment, H, J
from app.models.entities import HumanReview, CorrectionDecision
from conftest import get_auth_headers


def cohort_rows(n=10, prefix="baseline", **changes):
    return [{"subject": f"s-{i}","study": f"{prefix}-{i}","source_sha256":hashlib.sha256(f"{prefix}-{i}".encode()).hexdigest(),
        "site":"site-a","modality":"CT","acquisition":"renal-contrast","partition":"validation","quality":.9,
        "label": i%2,"refused":False,"exposed_to_development":False,**changes} for i in range(n)]


def cohort(lab, rows=None, **kwargs):
    return created(lab["create"]("cohort_definition",rows=rows or cohort_rows(),deidentified_attested=True,**kwargs))


def test_cohort_filters_freezes_and_detects_leakage(lab):
    rows=cohort_rows(); rows[0]["quality"]=None; rows[1]["quality"]=.1
    row=cohort(lab,rows,minimum_quality=.5,required_fields=["label","quality"])
    assert row["result"]["included_count"]==8
    assert row["result"]["missingness"]["quality"]==1
    assert row["result"]["evaluation_eligible"]
    duplicate={**rows[2],"study":"another","partition":"test"}
    bad=cohort(lab,[*rows,duplicate])
    codes={r["code"] for r in bad["result"]["blocking_issues"]}
    assert {"PATIENT_SPLIT_LEAKAGE","DUPLICATE_BYTES_ACROSS_IDENTITIES_OR_SPLITS"}<=codes
    assert not bad["result"]["evaluation_eligible"]


def test_cohort_split_is_patient_stable_and_reproducible(lab):
    rows=cohort_rows(100)
    rows += [{**rows[0],"study":"second-scan","source_sha256":H}]
    a=cohort(lab,rows,split_policy="patient_hash")
    b=cohort(lab,list(reversed(rows)),split_policy="patient_hash")
    assert a["result"]["manifest_sha256"]==b["result"]["manifest_sha256"]
    assert len({r["partition"] for r in a["result"]["manifest"]["rows"] if r["subject"]=="s-0"})==1


@pytest.mark.parametrize("change,code", [({"exposed_to_development":True},"HOLDOUT_EXPOSED_TO_DEVELOPMENT"),
    ({"site":"external","partition":"external_test"},"EXTERNAL_SITE_LEAKAGE")])
def test_cohort_protected_holdout_checks(lab,change,code):
    rows=cohort_rows(); rows[0].update(change)
    if code=="EXTERNAL_SITE_LEAKAGE": rows[1]["site"]="external"
    result=cohort(lab,rows)["result"]
    assert code in {r["code"] for r in result["blocking_issues"]}


def test_drift_approval_disjoint_windows_and_real_shift(lab):
    baseline=cohort(lab)
    current=cohort(lab,cohort_rows(prefix="current",quality=.1,refused=True,acquisition="new-scanner"))
    body={"baseline_id":baseline["id"],"current_id":current["id"]}
    assert lab["create"]("drift_evaluation",**body).status_code==409
    lab["approve"](baseline)
    result=created(lab["create"]("drift_evaluation",**body))["result"]
    assert {"quality","acquisition","refusal_rate"}<=set(result["alerts"])
    assert not result["accuracy_degradation_established"]
    copy=cohort(lab)
    assert lab["create"]("drift_evaluation",baseline_id=baseline["id"],current_id=copy["id"]).status_code==422


def candidate(lab,cohort_hash,checkpoint,split_hash):
    protocol=experiment(lab)
    # Create another approved protocol with the declared cohort bound before predictions.
    payload={k:v for k,v in protocol["payload"].items() if k not in {"kind","title"}}
    payload["dataset_manifest_sha256"]=cohort_hash
    payload["split_manifest_sha256"]=split_hash
    protocol=created(lab["create"]("experiment_protocol",**payload)); lab["approve"](protocol)
    return created(lab["create"]("experiment_run",protocol_id=protocol["id"],state="completed",checkpoint_sha256=checkpoint,
        evaluation_sha256=H,split_manifest_sha256=split_hash,preprocessing_sha256=H,metric=.7,gpu_hours=.1,peak_memory_gb=1,partition="validation"))


def test_comparison_matched_subjects_refusals_and_uncertainty(lab):
    c=cohort(lab); lab["approve"](c)
    a=candidate(lab,c["result"]["manifest_sha256"],H,c["result"]["split_manifest_sha256"])
    b=candidate(lab,c["result"]["manifest_sha256"],J,c["result"]["split_manifest_sha256"])
    rows=[{"subject":r["subject"],"study":r["study"],"prediction_a":None,"prediction_b":r["label"]} for r in cohort_rows()]
    body={"cohort_id":c["id"],"candidate_a_id":a["id"],"candidate_b_id":b["id"],"rows":rows}
    result=created(lab["create"]("experiment_comparison",**body))["result"]
    assert result["correct_fraction_a"]==0 and result["correct_fraction_b"]==1
    assert result["acceptance_rate_a"]==0 and result["paired_subject_bootstrap_95_interval"]==[1.,1.]
    assert len(result["failure_cases"])==10 and not result["clinical_superiority_established"]
    assert lab["create"]("experiment_comparison",**{**body,"rows":rows[:-1]}).status_code==422
    assert lab["create"]("experiment_comparison",**{**body,"rows":[*rows,rows[0]]}).status_code==422


def fhir(lab):
    return {"resourceType":"Observation","status":"final","id":"test-glucose",
        "subject":{"reference":f"Patient/{lab['case'].pseudonymous_id}"},
        "code":{"coding":[{"system":"http://loinc.org","code":"2345-7"}]},"valueQuantity":{"value":90,"unit":"mg/dL"}}


def test_fhir_sandbox_discards_raw_message_and_creates_no_measurements(lab):
    before=len(lab["measurements"])
    response=created(lab["create"]("hospital_sandbox",format="FHIR_R4",message=json.dumps(fhir(lab)),
        subject_mapping_confirmed=True,deidentified_attested=True))
    assert response["result"]["observations"][0]["value"]==90
    assert response["result"]["observations"][0]["canonical_code"]=="2345-7"
    assert "message" not in response["payload"]
    assert "test-glucose" not in json.dumps(response)
    assert not response["result"]["patient_records_created"]
    assert len(lab["client"].get(lab["url"],headers=lab["headers"]).json()["measurements"])==before


@pytest.mark.parametrize("patch", [{"subject":{"reference":"Patient/other"}}, {"identifier":[{"value":"PHI"}]},
    {"subject":{"reference":"https://remote.invalid/Patient/1"}}, {"status":"entered-in-error"}, {"valueString":"sensitive narrative"},
    {"valueQuantity":{"value":True,"unit":"mg/dL"}}, {"valueQuantity":{"value":"90","unit":"mg/dL"}}])
def test_sandbox_rejects_unmapped_external_identifiers_and_narrative(lab,patch):
    assert lab["create"]("hospital_sandbox",format="FHIR_R4",message=json.dumps({**fhir(lab),**patch}),
        subject_mapping_confirmed=True,deidentified_attested=True).status_code==422


def test_hl7_mapping_and_numeric_source_import(lab):
    message=f"MSH|^~\\&|RESEARCH||||||ORU^R01|SYNTHETIC|P|2.5\rPID|||{lab['case'].pseudonymous_id}\rOBX|1|NM|2345-7^Glucose^LN||90|mg/dL|70-100|N|||F"
    row=created(lab["create"]("hospital_sandbox",format="HL7_V2",message=message,subject_mapping_confirmed=True,deidentified_attested=True))
    assert row["result"]["observations"][0]["value"]==90
    assert "message" not in row["payload"]
    assert lab["create"]("hospital_sandbox",format="HL7_V2",message=message.replace("PID|||","PID|||different"),subject_mapping_confirmed=True,deidentified_attested=True).status_code==422


def test_outbound_requires_review_and_tracks_source_changes(lab):
    m=lab["measurements"][0]
    assert lab["create"]("hospital_return",measurement_ids=[m.id]).status_code==422
    lab["db"].add(HumanReview(finding_id=m.finding_id,reviewer_id=lab["users"]["admin"].id,review_status="CONFIRMED")); lab["db"].commit()
    row=created(lab["create"]("hospital_return",measurement_ids=[m.id]))
    observation=row["result"]["bundle"]["entry"][0]["resource"]
    assert observation["valueQuantity"]["value"]==20
    assert not row["result"]["network_transmission"]
    lab["uploads"][0].is_associated=False; lab["db"].commit()
    assert lab["client"].get(lab["url"]+f"/records/{row['id']}",headers=lab["headers"]).json()["freshness"]=="STALE"


def test_outbound_uses_approved_effective_name_bounds_and_value(lab):
    m=lab["measurements"][0]
    review=HumanReview(finding_id=m.finding_id,reviewer_id=lab["users"]["clinician_a"].id,review_status="MODIFIED",
        correction_payload={"measurement_corrections":[{"target_measurement_id":m.id,"action":"REPLACE",
        "corrected_display_name":"Reviewed renal volume","corrected_value":18,"corrected_reference_low":2,"corrected_reference_high":30}],"entity_corrections":[]})
    lab["db"].add(review);lab["db"].flush()
    assert lab["create"]("hospital_return",measurement_ids=[m.id]).status_code==422
    lab["db"].add(CorrectionDecision(review_id=review.id,decided_by_id=lab["users"]["admin"].id,decision="APPROVED",rationale="Independent synthetic correction"));lab["db"].commit()
    row=created(lab["create"]("hospital_return",measurement_ids=[m.id]))
    observation=row["result"]["bundle"]["entry"][0]["resource"]
    assert observation["code"]["text"]=="Reviewed renal volume"
    assert observation["valueQuantity"]["value"]==18
    assert observation["referenceRange"][0]["low"]["value"]==2
    assert observation["effectiveDateTime"]==m.documented_date
    assert m.value==20 and m.display_name=="Synthetic kidney volume"


def test_package_dependency_closure_disclosure_and_review_fingerprint(lab):
    c=cohort(lab)
    pack=created(lab["create"]("study_package",record_ids=[c["id"]],export_scope="aggregate_only"))
    path=lab["url"]+f"/packages/{pack['id']}/download"
    response=lab["client"].get(path,headers=lab["headers"]); assert response.status_code==200,response.text
    archive=zipfile.ZipFile(BytesIO(response.content))
    content=json.loads(archive.read("study-evidence.json"))
    assert set(archive.namelist())=={"study-evidence.json","integrity.json","README.txt"}
    assert "s-0" not in json.dumps(content) and "rows" not in content["records"][0]
    assert not content["source_bytes_included"] and not content["publishable"]
    lab["approve"](c)
    changed=lab["client"].get(path,headers=lab["headers"])
    assert changed.status_code==409 and "RESEAL_REQUIRED" in changed.text
    private=created(lab["create"]("study_package",record_ids=[c["id"]],export_scope="private_full"))
    assert private["result"]["content"]["records"][0]["result"]["manifest"]["rows"]


def test_required_package_signature_never_fabricated(lab,monkeypatch):
    monkeypatch.delenv("MEDTWIN_RESEARCH_SIGNING_KEY_FILE",raising=False)
    c=cohort(lab)
    assert lab["create"]("study_package",record_ids=[c["id"]],require_signature=True).status_code==409


def annotation(lab,folder):
    path=folder/"synthetic-contour.png"; Image.new("RGB",(100,80),"black").save(path)
    upload=lab["uploads"][0]; upload.file_path=str(path); upload.filename=path.name
    upload.file_hash=hashlib.sha256(path.read_bytes()).hexdigest(); lab["db"].commit()
    return {"source_id":upload.id,"source_sha256":upload.file_hash,"view":"raster","source_width":100,"source_height":80,
            "label":"renal-lesion","points":[[.1,.1],[.8,.1],[.8,.8],[.1,.8]]}


def test_contour_source_grid_and_independent_adjudication(lab,managed_upload_dir):
    body=annotation(lab,managed_upload_dir)
    a=created(lab["create"]("region_annotation",**body))
    assert a["result"]["normalized_area"]==pytest.approx(.49)
    response=lab["client"].post(lab["url"]+"/records",headers=get_auth_headers(lab["users"]["admin"]),json={"kind":"region_annotation","title":"Independent contour",**body})
    b=created(response)
    adjudication={"kind":"annotation_adjudication","title":"Independent adjudication","annotation_ids":[a["id"],b["id"]],"selected_id":b["id"],"rationale":"Independent source inspection"}
    assert lab["client"].post(lab["url"]+"/records",headers=lab["headers"],json=adjudication).status_code==403
    # Give clinician B case write access through the existing collaboration contract.
    from app.models.entities import CaseMembership
    lab["db"].add(CaseMembership(case_id=lab["case"].id,user_id=lab["users"]["clinician_b"].id,role="EDITOR",granted_by_id=lab["users"]["clinician_a"].id))
    lab["db"].commit()
    result=created(lab["client"].post(lab["url"]+"/records",headers=lab["other"],json=adjudication))
    assert result["result"]["agreement_dice"]==1


@pytest.mark.parametrize("changes", [{"source_width":101},{"source_sha256":H},{"points":[[.1,.1],[.8,.8],[.8,.1],[.1,.8]]}])
def test_contour_invalid_geometry_and_hash_refused(lab,managed_upload_dir,changes):
    body=annotation(lab,managed_upload_dir)
    assert lab["create"]("region_annotation",**{**body,**changes}).status_code in {409,422}
