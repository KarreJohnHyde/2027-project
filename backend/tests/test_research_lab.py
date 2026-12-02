"""Research workflow arithmetic, source binding, independence and tamper regressions."""
from datetime import date, datetime, timedelta, timezone
import hashlib

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat, PrivateFormat, NoEncryption

from app.models.entities import (Case, Examination, UploadedFile, InferenceRun, Finding, MedicalMeasurement,
                                ModalityType, EvidenceStatus, UserRole, VerificationStatus, HumanReview, CorrectionDecision)
from app.models.research_lab import ResearchArtifact
from app.services.research_lab_core import canonical
from conftest import get_auth_headers

H = "a" * 64
J = "b" * 64


@pytest.fixture
def lab(db_session, client, test_users):
    user = test_users["clinician_a"]
    case = Case(pseudonymous_id="SYNTHETIC-LAB", created_by_id=user.id)
    db_session.add(case); db_session.flush()
    measurements, uploads, findings = [], [], []
    for i in range(8):
        when = datetime(2025, 1, 1) + timedelta(days=i*30)
        exam = Examination(case_id=case.id, exam_date=when, modality=ModalityType.IMAGE)
        db_session.add(exam); db_session.flush()
        upload = UploadedFile(case_id=case.id, examination_id=exam.id, filename=f"synthetic-{i}.nii", stored_filename=f"synthetic-{i}.nii",
            file_path=f"/synthetic/{i}", file_hash=hashlib.sha256(f"synthetic-{i}".encode()).hexdigest(), file_size_bytes=100,
            mime_type="application/octet-stream", modality=ModalityType.IMAGE, is_associated=True)
        db_session.add(upload); db_session.flush()
        run = InferenceRun(case_id=case.id, file_id=upload.id, modality=ModalityType.IMAGE, model_name="synthetic-software-control", model_version="1", preprocessing_version="1", status=EvidenceStatus.COMPLETED)
        db_session.add(run); db_session.flush()
        finding = Finding(case_id=case.id, inference_run_id=run.id, modality=ModalityType.IMAGE, category="kidney", label="Synthetic kidney volume", mapping_status="SOURCE_GRID", review_status=EvidenceStatus.PENDING_HUMAN_REVIEW)
        db_session.add(finding); db_session.flush()
        m = MedicalMeasurement(case_id=case.id, examination_id=exam.id, source_file_id=upload.id, finding_id=finding.id,
            name="kidney_lesion_volume", display_name="Synthetic kidney volume", value=20-i, unit="ml", raw_value=str(20-i), raw_unit="ml",
            source_span="Synthetic software measurement", source_span_start=0, source_span_end=30, result_operator="=",
            documented_date=when.date().isoformat(), anatomy_system="urinary")
        db_session.add(m); db_session.flush()
        measurements.append(m); uploads.append(upload); findings.append(finding)
    db_session.commit()
    headers = get_auth_headers(user)
    other_headers = get_auth_headers(test_users["clinician_b"])
    url = f"/api/v1/cases/{case.id}/research-lab"
    def create(kind, **body):
        return client.post(url+"/records", headers=headers, json={"kind": kind, "title": "Synthetic software control", **body})
    def approve(record):
        response = client.post(url+f"/records/{record['id']}/decision", headers=get_auth_headers(test_users["admin"]),
            json={"decision": "APPROVED", "rationale": "Independent software control review"})
        assert response.status_code == 201, response.text
    return {"db": db_session, "client": client, "users": test_users, "case": case, "url": url, "headers": headers,
            "other": other_headers, "measurements": measurements, "uploads": uploads, "findings": findings, "create": create, "approve": approve}


def created(response):
    assert response.status_code == 201, response.text
    return response.json()


def test_impact_transitive_products_and_originals(lab):
    a = created(lab["create"]("evidence_snapshot", source_ids=[lab["uploads"][0].id], purpose="summary"))
    b = created(lab["create"]("evidence_snapshot", source_ids=[lab["uploads"][1].id], purpose="comparison", parent_ids=[a["id"]]))
    result = lab["client"].post(lab["url"]+"/impact-preview", headers=lab["headers"], json={"source_id": lab["uploads"][0].id})
    assert result.status_code == 200, result.text
    assert {p["id"] for p in result.json()["affected_products"]} == {a["id"], b["id"]}
    assert lab["db"].get(MedicalMeasurement, lab["measurements"][0].id).value == 20
    lab["uploads"][0].withdrawn_at = datetime.now(timezone.utc); lab["db"].commit()
    for row in [a, b]:
        refreshed = lab["client"].get(lab["url"]+f"/records/{row['id']}", headers=lab["headers"]).json()
        assert refreshed["freshness"] == "STALE"


def test_correction_decision_invalidates_products(lab):
    item = created(lab["create"]("evidence_snapshot", source_ids=[lab["uploads"][0].id], purpose="model_input"))
    f, m = lab["findings"][0], lab["measurements"][0]
    review = HumanReview(finding_id=f.id, reviewer_id=lab["users"]["clinician_a"].id, review_status="MODIFIED", correction_payload={"measurement_corrections": [{"target_measurement_id": m.id, "action": "REPLACE", "corrected_value": 18}], "entity_corrections": []})
    lab["db"].add(review); lab["db"].commit()
    preview = lab["client"].post(lab["url"]+"/impact-preview", headers=lab["headers"], json={"review_id": review.id})
    assert preview.status_code == 200, preview.text
    assert f"measurement:{m.id}" in preview.json()["roots"]
    assert lab["client"].get(lab["url"]+f"/records/{item['id']}", headers=lab["headers"]).json()["freshness"] == "STALE"


@pytest.mark.private_workspace
def test_case_access_and_reference_rebinding(lab):
    denied = lab["client"].get(lab["url"], headers=lab["other"])
    assert denied.status_code == 403
    other_case = Case(pseudonymous_id="SYNTHETIC-OTHER", created_by_id=lab["users"]["clinician_b"].id)
    lab["db"].add(other_case); lab["db"].commit()
    response = lab["client"].post(f"/api/v1/cases/{other_case.id}/research-lab/records", headers=lab["other"], json={
        "kind": "evidence_snapshot", "title": "Cross-case reference control", "source_ids": [lab["uploads"][0].id], "purpose": "summary"})
    assert response.status_code == 404
    assert lab["client"].get(lab["url"]).status_code == 401


def test_unverified_professional_cannot_create(lab):
    lab["users"]["clinician_a"].verification_status = VerificationStatus.UNVERIFIED; lab["db"].commit()
    assert lab["create"]("evidence_snapshot", source_ids=[lab["uploads"][0].id], purpose="summary").status_code == 403


def test_learning_independence_partition_and_immutable_dataset(lab):
    label = created(lab["create"]("learning_label", finding_id=lab["findings"][0].id, label="Synthetic reference", rationale="Synthetic reference annotation", partition="development"))
    body = {"decision": "APPROVED", "rationale": "Self review must fail"}
    assert lab["client"].post(lab["url"]+f"/records/{label['id']}/decision", headers=lab["headers"], json=body).status_code == 403
    assert lab["create"]("learning_dataset", label_ids=[label["id"]], version="v1").status_code == 422
    lab["approve"](label)
    dataset = created(lab["create"]("learning_dataset", label_ids=[label["id"]], version="v1"))
    assert dataset["result"]["training_eligible"] is False
    assert len(dataset["result"]["manifest_sha256"]) == 64
    assert lab["create"]("learning_label", finding_id=lab["findings"][1].id, label="Holdout control", rationale="Synthetic label", partition="holdout").status_code == 409
    assert lab["create"]("learning_dataset", label_ids=[label["id"], label["id"]], version="v2").status_code == 422


def test_lesion_volume_bounds_and_identity(lab):
    observations = [{"measurement_id": lab["measurements"][i].id, "uncertainty_ml": 1} for i in [0, 2]]
    track = created(lab["create"]("lesion_track", protocol="Synthetic CT protocol", same_lesion_attested=True, observations=observations))
    assert track["result"]["change_ml"] == -2
    assert track["result"]["change_bounds_ml"] == [-4, 0]
    assert track["result"]["disease_progression_claim"] is False
    lab["measurements"][2].unit = "mm"; lab["db"].commit()
    assert lab["create"]("lesion_track", protocol="Synthetic CT protocol", same_lesion_attested=True, observations=observations).status_code == 422


def test_twin_holdout_does_not_enter_fit(lab):
    ids = [m.id for m in lab["measurements"]]
    a = created(lab["create"]("dynamic_twin", measurement_ids=ids, holdout_count=2, same_protocol_attested=True))
    lab["measurements"][-1].value = 1000; lab["db"].commit()
    b = created(lab["create"]("dynamic_twin", measurement_ids=ids, holdout_count=2, same_protocol_attested=True))
    assert a["result"]["parameters"] == b["result"]["parameters"]
    assert a["result"]["holdout_mae_ml"] != b["result"]["holdout_mae_ml"]
    assert b["result"]["future_prediction_enabled"] is False
    assert lab["create"]("dynamic_twin", measurement_ids=[*ids[:-1], ids[0]], holdout_count=2, same_protocol_attested=True).status_code == 422


def test_rejected_measurement_finding_cannot_enter_twin(lab):
    lab["db"].add(HumanReview(finding_id=lab["findings"][0].id, reviewer_id=lab["users"]["admin"].id, review_status="REJECTED"))
    lab["db"].commit()
    response = lab["create"]("dynamic_twin", measurement_ids=[m.id for m in lab["measurements"]], holdout_count=2, same_protocol_attested=True)
    assert response.status_code == 422
    assert "MEASUREMENT_NOT_CURRENT_ELIGIBLE_EVIDENCE" in response.text


def test_shadow_metrics_pending_refusals_and_replay(lab):
    study = created(lab["create"]("shadow_study", model_id="synthetic-control", checkpoint_sha256=H, protocol_sha256=J,
        endpoint="Synthetic binary outcome", enrollment_start=date.today().isoformat(), minimum_subgroup_size=5,
        declared_input_type="MICROSCOPY", positive_class="positive", decision_threshold=0.5))
    rows = [{"subject": f"s-{i}", "subgroup": "small", "prediction": int(i % 2), "outcome": int(i % 2), "refused": False} for i in range(4)]
    rows += [{"subject": "pending", "prediction": 1, "outcome": None, "refused": False}, {"subject": "refused", "prediction": None, "outcome": 1, "refused": True}]
    body = dict(study_id=study["id"], checkpoint_sha256=H, protocol_sha256=J, rows=rows, source_ids=[lab["uploads"][0].id], enrolled_after_freeze_attested=True, independent_outcomes_attested=True)
    result = created(lab["create"]("shadow_batch", **body))
    assert result["result"]["metrics"]["error_rate"] == 0
    assert result["result"]["metrics"]["pending_accepted_outcomes"] == 1
    assert result["result"]["metrics"]["refused"] == 1
    assert all(g["suppressed"] for g in result["result"]["subgroups"])
    assert lab["create"]("shadow_batch", **body).status_code == 409
    body["checkpoint_sha256"] = J
    assert lab["create"]("shadow_batch", **body).status_code == 422


def test_disagreement_comparison_retains_sources(lab):
    mids = [m.id for m in lab["measurements"][:2]]
    result = created(lab["create"]("disagreement", node_ids=[f"measurement:{i}" for i in mids], assessment="different_dates", rationale="Different collection dates in synthetic control"))
    assert "COLLECTION_DATE_DIFFERENCE" in result["result"]["detected_differences"]
    assert not result["result"]["automatic_evidence_overwrite"]
    assert lab["create"]("disagreement", node_ids=["measurement:999999", f"measurement:{mids[0]}"], assessment="unresolved", rationale="Control").status_code == 422


def experiment(lab):
    p = created(lab["create"]("experiment_protocol", model_id="synthetic-kidney", dataset_manifest_sha256=H, split_manifest_sha256=J,
        preprocessing_sha256=H, code_sha256=H, recipe_sha256=H, seed=1, maximum_gpu_hours=2, maximum_memory_gb=8,
        selection_metric="tumour_dice", acceptance_threshold=0.5, rights_review_reference="Synthetic software control only"))
    lab["approve"](p)
    return p


def test_experiments_failures_budget_and_test_seal(lab):
    p = experiment(lab)
    run = dict(protocol_id=p["id"], state="completed", checkpoint_sha256=H, evaluation_sha256=H,
        split_manifest_sha256=J, preprocessing_sha256=H, metric=0.6, gpu_hours=1, peak_memory_gb=4, partition="validation")
    candidate = created(lab["create"]("experiment_run", **run))
    assert candidate["result"]["declared_threshold_met"]
    lab["approve"](candidate)
    test = created(lab["create"]("experiment_run", **{**run, "partition": "test", "parent_ids": [candidate["id"]]}))
    assert test["result"]["registry_promotion"] is False
    assert lab["create"]("experiment_run", **run).status_code == 409


def test_failed_experiment_retained_and_invalid_metrics_refused(lab):
    p = experiment(lab)
    failed = dict(protocol_id=p["id"], state="failed", evaluation_sha256=H, split_manifest_sha256=J,
        preprocessing_sha256=H, gpu_hours=3, peak_memory_gb=9, failure_reason="Synthetic resource failure")
    result = created(lab["create"]("experiment_run", **failed))
    assert not result["result"]["budget_within_limit"]
    assert not result["result"]["declared_threshold_met"]
    assert lab["create"]("experiment_run", **{**failed, "metric": .7}).status_code == 422


def network(lab):
    key = Ed25519PrivateKey.generate()
    public = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    p = created(lab["create"]("network_protocol", checkpoint_sha256=H, protocol_sha256=J, minimum_cell_size=5, site_keys={"site-a": public}))
    lab["approve"](p)
    aggregate = {"schema_version": "medtwin.site-aggregate.v1", "network_id": p["id"], "site_id": "site-a", "checkpoint_sha256": H,
        "protocol_sha256": J, "true_positive": 10, "true_negative": 10, "false_positive": 5, "false_negative": 5, "refused": 5}
    return key, p, aggregate


def test_signed_sites_tamper_rare_cells_and_replay(lab):
    key, p, aggregate = network(lab)
    signature = key.sign(canonical(aggregate)).hex()
    assert lab["create"]("network_result", aggregate={**aggregate, "true_positive": 15}, signature=signature).status_code == 422
    rare = {**aggregate, "false_negative": 1}
    assert lab["create"]("network_result", aggregate=rare, signature=key.sign(canonical(rare)).hex()).status_code == 422
    result = created(lab["create"]("network_result", aggregate=aggregate, signature=signature))
    assert result["result"]["signature_verified"]
    assert result["result"]["accuracy"] == pytest.approx(2/3)
    assert lab["create"]("network_result", aggregate=aggregate, signature=signature).status_code == 409


def test_signed_package_excludes_private_case_data(lab, tmp_path, monkeypatch):
    _, p, _ = network(lab)
    key = Ed25519PrivateKey.generate()
    key_path = tmp_path / "coordinator.key"
    key_path.write_bytes(key.private_bytes(Encoding.Raw, PrivateFormat.Raw, NoEncryption()))
    monkeypatch.setenv("MEDTWIN_RESEARCH_SIGNING_KEY_FILE", str(key_path))
    response = lab["client"].get(lab["url"]+f"/networks/{p['id']}/package", headers=lab["headers"])
    assert response.status_code == 200, response.text
    signed = response.json()
    key.public_key().verify(bytes.fromhex(signed["signature"]), canonical(signed["package"]))
    assert "case_id" not in signed["package"]
    assert "SYNTHETIC-LAB" not in response.text
    assert "source_versions" not in response.text


def trial(lab):
    return created(lab["create"]("trial_protocol", population="Synthetic population", eligibility="Synthetic eligibility",
        time_zero="Common synthetic enrollment", intervention="Strategy one", comparator="Strategy zero", outcome="Synthetic binary endpoint",
        confounders=["age_band"], horizon_days=30, propensity_floor=.05))


def test_target_trial_weighted_arithmetic_and_refusals(lab):
    p = trial(lab)
    rows = [{"subject": f"s-{i}", "treatment": int(i >= 5), "outcome": int(i >= 5), "propensity": .5, "followup_days": 30, "time_zero_aligned": True} for i in range(10)]
    body = dict(protocol_id=p["id"], source_ids=[lab["uploads"][0].id], rows=rows, confounders_measured_before_treatment_attested=True)
    result = created(lab["create"]("trial_analysis", **body))
    assert result["result"]["weighted_risk_difference"] == 1
    assert result["result"]["arms"]["0"]["effective_sample_size"] == 5
    assert result["result"]["treatment_recommendation"] is None
    rows[0]["propensity"] = .001
    assert lab["create"]("trial_analysis", **body).status_code == 422
    rows[0]["propensity"] = .5; rows[0]["followup_days"] = 29
    assert lab["create"]("trial_analysis", **body).status_code == 422


def test_target_trial_reports_covariate_balance_and_stays_exploratory(lab):
    """META-11: balance diagnostics use the analysis's own weights and never turn the association into a causal claim."""
    p = trial(lab)
    # age_band 1: 8 subjects, 2 treated (propensity .25); age_band 2: 8 subjects, 6 treated (.75). Weighting balances.
    rows = [{"subject": f"s-{age}-{k}", "treatment": int(k < treated), "outcome": k % 2, "propensity": prop,
             "followup_days": 30, "time_zero_aligned": True, "covariates": {"age_band": float(age)}}
            for age, treated, prop in ((1, 2, .25), (2, 6, .75)) for k in range(8)]
    body = dict(protocol_id=p["id"], source_ids=[lab["uploads"][0].id], rows=rows, confounders_measured_before_treatment_attested=True)
    result = created(lab["create"]("trial_analysis", **body))["result"]
    balance = result["covariate_balance"]["covariates"]["age_band"]
    assert abs(balance["smd_adjusted"]) < 1e-9 < abs(balance["smd_unadjusted"]) and balance["change"] == "IMPROVED"
    assert result["state"] == "EXPLORATORY_ASSOCIATION_ONLY" and result["treatment_recommendation"] is None
    assert result["causal_identification_established"] is False and "UNMEASURED_CONFOUNDING_ASSESSMENT" in result["missing_evidence"]
    # Wrong propensities: the imbalance is reported, and adequate balance is listed as missing evidence.
    for row in rows:
        row["propensity"] = 1 - row["propensity"]
    worse = created(lab["create"]("trial_analysis", **body))["result"]
    assert worse["covariate_balance"]["state"] == "RESIDUAL_IMBALANCE" and "ADEQUATE_COVARIATE_BALANCE" in worse["missing_evidence"]
    # A covariate the protocol did not declare, or a missing value, is never silently used or imputed.
    rows[0]["covariates"] = {"zip_code": 1.0}
    assert lab["create"]("trial_analysis", **body).status_code == 422
    rows[0]["covariates"] = {"age_band": None}
    gap = created(lab["create"]("trial_analysis", **body))["result"]
    assert gap["covariate_balance"]["state"] == "INSUFFICIENT_EVIDENCE" and "COVARIATE_BALANCE_ANALYSIS" in gap["missing_evidence"]


def test_export_revision_guard_and_workspace_persistence(lab):
    c = lab["client"]
    version = c.get(lab["url"]+"/evidence-version", headers=lab["headers"]).json()
    body = {"kind": "evidence_snapshot", "title": "Synthetic report export", "purpose": "report_export", "content_sha256": H,
        "source_ids": [s.id for s in lab["uploads"]], "expected_source_versions": version["source_versions"]}
    record = created(c.post(lab["url"]+"/export-registrations", headers=lab["headers"], json=body))
    assert record["freshness"] == "CURRENT"
    lab["measurements"][0].value = 21; lab["db"].commit()
    assert c.post(lab["url"]+"/export-registrations", headers=lab["headers"], json=body).status_code == 409
    workspace = c.get(lab["url"], headers=lab["headers"])
    assert workspace.status_code == 200, workspace.text
    assert workspace.json()["records"][0]["freshness"] == "STALE"
    assert lab["db"].query(ResearchArtifact).filter_by(case_id=lab["case"].id).count() == 1


@pytest.mark.parametrize("body", [
    {"kind": "dynamic_twin", "measurement_ids": [1,2,3,4,5,6], "holdout_count": 2, "same_protocol_attested": "true"},
    {"kind": "network_protocol", "checkpoint_sha256": H, "protocol_sha256": J, "minimum_cell_size": 1, "site_keys": {"a": H}},
    {"kind": "evidence_snapshot", "source_ids": [1], "purpose": "summary", "unexpected": "refused"},
])
def test_request_contract_rejects_coercion_and_unsafe_bounds(lab, body):
    kind = body.pop("kind")
    assert lab["create"](kind, **body).status_code == 422


def test_shadow_outcomes_append_without_changing_predictions(lab):
    study = created(lab["create"]("shadow_study", model_id="synthetic-control", checkpoint_sha256=H, protocol_sha256=J,
        endpoint="Synthetic endpoint", enrollment_start=date.today().isoformat(), declared_input_type="MICROSCOPY", positive_class="positive"))
    batch = created(lab["create"]("shadow_batch", study_id=study["id"], checkpoint_sha256=H, protocol_sha256=J,
        source_ids=[lab["uploads"][0].id], rows=[{"subject": "pending-subject", "prediction": 1, "outcome": None}],
        enrolled_after_freeze_attested=True, independent_outcomes_attested=True))
    request = {"kind": "shadow_outcomes", "title": "Independent synthetic outcome", "batch_id": batch["id"],
               "source_ids": [lab["uploads"][1].id], "rows": [{"subject": "pending-subject", "outcome": 1}]}
    assert lab["client"].post(lab["url"]+"/records", headers=lab["headers"], json=request).status_code == 403
    admin = get_auth_headers(lab["users"]["admin"])
    assert lab["client"].post(lab["url"]+"/records", headers=admin, json=request).status_code == 201
    assert lab["client"].post(lab["url"]+"/records", headers=admin, json=request).status_code == 409
    workspace = lab["client"].get(lab["url"], headers=lab["headers"]).json()
    assert workspace["shadow_studies"][0]["metrics"]["adjudicated_accepted"] == 1
    assert lab["db"].get(ResearchArtifact, batch["id"]).payload["rows"][0]["outcome"] is None


def test_shadow_unknown_model_is_explicit_refusal(lab, monkeypatch):
    from app.services import model_inference
    study = created(lab["create"]("shadow_study", model_id="unavailable-software-control", checkpoint_sha256=H, protocol_sha256=J,
        endpoint="Synthetic endpoint", enrollment_start=date.today().isoformat(), declared_input_type="MICROSCOPY", positive_class="positive"))
    lab["approve"](study)
    def unavailable(_):
        raise model_inference.InferenceNotPermitted("Unknown model control")
    monkeypatch.setattr(model_inference, "get_model", unavailable)
    response = lab["create"]("shadow_prediction", study_id=study["id"], source_id=lab["uploads"][0].id, subject="synthetic-control")
    assert response.status_code == 422
    assert "FROZEN_SHADOW_MODEL_NOT_RUNNABLE" in response.text


@pytest.mark.parametrize("control",["normal","legacy_artifact","different_logical_job","persistence_lease_loss"])
def test_shadow_forward_path_isolated_and_idempotent(lab, managed_upload_dir, monkeypatch,control):
    from contextlib import contextmanager
    from app.models.entities import QueuedJob
    from app.services import research_lab_jobs, research_lab_core, model_inference,job_queue
    path = managed_upload_dir / "synthetic.png"
    path.write_bytes(b"synthetic-software-input")
    upload = lab["uploads"][0]
    upload.file_path = str(path); upload.stored_filename = "synthetic.png"
    upload.file_hash = hashlib.sha256(path.read_bytes()).hexdigest()
    lab["db"].commit()
    model = {"model_id": "synthetic-control", "artifact_bundle": {"checkpoint_sha256": H}}
    monkeypatch.setattr(model_inference, "get_model", lambda _: model)
    monkeypatch.setattr(model_inference, "research_gate", lambda _: {"allowed": True})
    monkeypatch.setattr(model_inference, "check_input", lambda *a, **k: None)
    monkeypatch.setattr(model_inference, "check_distribution", lambda *a: {"status": "ACCEPTED"})
    monkeypatch.setattr(model_inference, "check_document_photograph", lambda *a: {"status": "PASSED"})
    @contextmanager
    def raster(*args):
        yield path, None
    monkeypatch.setattr(model_inference, "raster_input", raster)
    calls = []
    def forward(*args):
        calls.append(1)
        return {"type": "classification", "classes": [{"class": "positive", "probability": .8}, {"class": "negative", "probability": .2}]}
    monkeypatch.setattr(model_inference, "run_model", forward)
    study = created(lab["create"]("shadow_study", model_id="synthetic-control", checkpoint_sha256=H, protocol_sha256=J,
        endpoint="Synthetic endpoint", enrollment_start=date.today().isoformat(), declared_input_type="MICROSCOPY", positive_class="positive"))
    lab["approve"](study)
    request = {"kind": "shadow_prediction", "title": "Isolated synthetic prediction", "study_id": study["id"], "source_id": upload.id, "subject": "synthetic-subject"}
    job = QueuedJob(kind="RESEARCH_SHADOW_PREDICTION",status="QUEUED",resource="GPU",case_id=lab["case"].id,file_id=upload.id,
        requested_by_id=lab["users"]["clinician_a"].id,payload={"request":request,"source_version":research_lab_core.source_version(lab["db"],lab["case"].id,upload.id)})
    lab["db"].add(job); lab["db"].commit()
    lab["db"].refresh(job)
    reference=job_queue.job_reference(job)
    claimed=job_queue.claim_execution(lab["db"],"test-worker",job_id=reference.job_id,expected_job=reference)
    assert claimed is not None
    before = (lab["db"].query(Finding).count(), lab["db"].query(InferenceRun).count())
    context=job_queue.JobContext(lab["db"],claimed.job,"test-worker",120,execution_claim=claimed.identity)
    context.progress(0)
    if control=="persistence_lease_loss":
        from sqlalchemy import event,text
        fired=[]
        connection=lab["db"].connection()
        def revoke(connection,cursor,statement,parameters,execution_context,executemany):
            values=parameters.values() if isinstance(parameters,dict) else parameters
            if not fired and statement.startswith("UPDATE queued_jobs SET") and "Persisting shadow product" in values:
                fired.append(True)
                connection.execute(text("UPDATE queued_jobs SET execution_token=:token WHERE id=:identifier"),
                    {"token":"different-execution","identifier":reference.job_id})
        event.listen(connection,"before_cursor_execute",revoke)
        try:
            with pytest.raises(job_queue.JobLeaseLost):research_lab_jobs.predict(lab["db"],context.inputs,context)
        finally:event.remove(connection,"before_cursor_execute",revoke)
        assert fired and len(calls)==1
        assert lab["db"].query(ResearchArtifact).filter_by(kind="shadow_prediction").count()==0
        return
    result=research_lab_jobs.predict(lab["db"],context.inputs,context)
    if control!="normal":
        record=lab["db"].get(ResearchArtifact,result["research_artifact_id"])
        prior=dict(record.result)
        if control=="legacy_artifact":prior.pop("job_identity")
        else:prior["job_identity"]="another-logical-job"
        record.result=prior;lab["db"].commit()
        from fastapi import HTTPException
        with pytest.raises(HTTPException,match="SHADOW_SUBJECT_ALREADY_RESERVED_REVIEW_REQUIRED"):
            research_lab_jobs.predict(lab["db"],context.inputs,context)
        assert len(calls)==1 and lab["db"].query(ResearchArtifact).filter_by(kind="shadow_prediction").count()==1
        return
    again=research_lab_jobs.predict(lab["db"],context.inputs,context)
    assert result == again and len(calls) == 1
    record = lab["db"].get(ResearchArtifact, result["research_artifact_id"])
    assert record.result["forward_passes_executed"]
    assert record.result["rows"][0]["prediction"] == 1
    assert record.result["clinical_findings_created"] is False
    assert before == (lab["db"].query(Finding).count(), lab["db"].query(InferenceRun).count())


def test_shadow_subject_cannot_silently_change_sources(lab, monkeypatch):
    from app.services import research_lab_jobs
    study = created(lab["create"]("shadow_study", model_id="synthetic-control", checkpoint_sha256=H, protocol_sha256=J,
        endpoint="Synthetic endpoint", enrollment_start=date.today().isoformat(), declared_input_type="MICROSCOPY", positive_class="positive"))
    lab["approve"](study)
    row = lab["db"].get(ResearchArtifact, study["id"])
    monkeypatch.setattr(research_lab_jobs, "checked_study", lambda db, case_id, request: (row, db.get(UploadedFile, request.source_id), {}))
    monkeypatch.setenv("MEDTWIN_JOB_EXECUTION", "worker")
    body = dict(study_id=study["id"], source_id=lab["uploads"][0].id, subject="one-subject")
    first = lab["create"]("shadow_prediction", **body)
    repeated = lab["create"]("shadow_prediction", **body)
    assert first.status_code == repeated.status_code == 202
    assert first.json()["queued_job"]["id"] == repeated.json()["queued_job"]["id"]
    body["source_id"] = lab["uploads"][1].id
    assert lab["create"]("shadow_prediction", **body).status_code == 409
