"""Existing frozen Cox inference: parity, input boundaries and no fabricated readiness."""
import json,math
import numpy as np
import pytest
from pathlib import Path
from app.services import survival_inference as service
from app.services.model_inference import InferenceNotPermitted
from conftest import get_auth_headers
from tests.private_artifacts import require_files, require_model_artifacts

MODEL="pbc_mayo_survival_cox"


@pytest.fixture
def _frozen_checkpoints(request):
    require_model_artifacts("heart_failure_survival_cox" if "poor_heldout" in request.node.name else MODEL)


def values():
    c=service.contract(MODEL)
    return {f["name"]:f["allowed_values"][0] if f["allowed_values"] else (f["minimum"]+f["maximum"])/2 for f in c["fields"]}


@pytest.mark.usefixtures("_frozen_checkpoints")
def test_pbc_declared_horizons_and_probability_contract():
    result=service.predict(MODEL,values(),True)
    probabilities=[r["survival_probability"] for r in result["estimates"]]
    assert [r["horizon_days"] for r in result["estimates"]]==[365,1095,1826]
    assert all(0<=p<=1 for p in probabilities) and probabilities==sorted(probabilities,reverse=True)
    assert result["clinical_activation"] is result["stored"] is False
    assert result["individual_uncertainty"] is None


@pytest.mark.usefixtures("_frozen_checkpoints")
def test_actual_heldout_predictions_reproduced_without_fitting():
    from ml_training.survival import ROOT,load_cohort,COHORTS
    import csv
    from app.services.model_registry import _resolve_artifact_path
    from app.services import model_inference
    registered=next(m for m in model_inference._load_registry()["models"] if m["model_id"]==MODEL)
    require_files(ROOT/COHORTS["pbc"]["file"],_resolve_artifact_path(registered["artifact_bundle"]["held_out_predictions_path"]))
    X,_,_,_,split,_=load_cohort("pbc")
    c=service.contract(MODEL)
    model=service._model(MODEL)
    rows=list(csv.DictReader(_resolve_artifact_path(model["artifact_bundle"]["held_out_predictions_path"]).open()))
    checked=0
    for vector,reference in zip(X[split=="test"],rows):
        inputs={f["name"]:math.exp(v) if f["transform"]=="natural_log" else float(v) for f,v in zip(c["fields"],vector)}
        try: result=service.predict(MODEL,inputs,True)
        except InferenceNotPermitted as exc:
            assert "OUT_OF_DEVELOPMENT_RANGE" in str(exc);continue
        for r in result["estimates"]: assert r["survival_probability"]==pytest.approx(float(reference[f"survival_{r['horizon_days']}d"]),abs=5.1e-7)
        checked+=1
    assert checked>=50


@pytest.mark.usefixtures("_frozen_checkpoints")
def test_poor_heldout_skill_remains_blocked():
    contract=service.contract("heart_failure_survival_cox")
    assert not contract["runnable"]
    with pytest.raises(InferenceNotPermitted,match="BRIER_SKILL"): service.predict("heart_failure_survival_cox",{},True)


def test_quality_refusal_with_no_checkpoint_access(monkeypatch):
    model = {"display_name": "Synthetic survival fixture", "validation_readiness": {"run_scope": "RESEARCH"}}
    monkeypatch.setattr(service, "_model", lambda _: model)
    monkeypatch.setattr(service, "_envelope", lambda _: {"fields": []})
    monkeypatch.setattr(service, "evaluation_summary", lambda _: {"integrated_brier_skill": -0.05})
    assert service.contract("synthetic-survival")["blockers"] == ["NO_POSITIVE_HELD_OUT_BRIER_SKILL"]
    with pytest.raises(InferenceNotPermitted, match="NO_POSITIVE_HELD_OUT_BRIER_SKILL"):
        service.predict("synthetic-survival", {}, True)


@pytest.mark.usefixtures("_frozen_checkpoints")
def test_input_and_population_refusals():
    for patch in ({"age_years":float('nan')},{"age_years":999},{"edema":.3},{"age_years":True}):
        with pytest.raises(InferenceNotPermitted): service.predict(MODEL,{**values(),**patch},True)
    with pytest.raises(InferenceNotPermitted,match="POPULATION"):service.predict(MODEL,values(),False)
    with pytest.raises(InferenceNotPermitted,match="EXACT_REQUIRED"):service.predict(MODEL,{**values(),"unexpected":1},True)


@pytest.mark.usefixtures("_frozen_checkpoints")
def test_api_privacy_and_authentication(client,db_session,test_users):
    from app.models.entities import AuditEvent
    url=f"/api/v1/research-models/{MODEL}/survival-inference"
    body={"values":values(),"population_confirmed":True}
    assert client.post(url,json=body).status_code==401
    response=client.post(url,json=body,headers=get_auth_headers(test_users["clinician_a"]))
    assert response.status_code==200,response.text
    events=db_session.query(AuditEvent).filter_by(action="SURVIVAL_RESEARCH_INFERENCE").all()
    assert events and all('values' not in e.details for e in events)
    assert response.json()["stored"] is False
