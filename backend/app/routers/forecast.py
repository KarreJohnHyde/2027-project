"""
Longitudinal Forecasting and Timeline Router for MedTwin.
Implements Equations 13-14, Section VI-E, and Line 18 of Algorithm 1.
"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.entities import User, ForecastRecord
from app.schemas.entities import ForecastRequest, ForecastResponse
from app.services.auth import get_current_user, verify_case_access
from app.services.forecasting_service import evaluate_case_forecasting
from app.services.audit_service import log_audit_event

router = APIRouter(tags=["Longitudinal Forecasting"])


@router.get("/research/longitudinal-readiness")
def longitudinal_readiness(_: User = Depends(get_current_user)):
    from app.services.longitudinal_intake import readiness
    return readiness()


@router.get("/research/longitudinal-template")
def longitudinal_template(_: User = Depends(get_current_user)):
    from app.services.longitudinal_intake import synthetic_template
    return synthetic_template()


from app.services.longitudinal_intake import Intake


@router.post("/research/longitudinal-preflight")
def longitudinal_preflight(request: Intake, _: User = Depends(get_current_user)):
    from app.services.longitudinal_intake import preflight
    try:
        return preflight(request)
    except ValueError as exc:
        raise HTTPException(422, detail=str(exc)) from exc


from datetime import datetime as _datetime, timezone as _timezone
from typing import Literal as _Literal, Optional as _Optional

from pydantic import BaseModel as _BaseModel, ConfigDict as _ConfigDict, Field as _Field


class ForecastSupervisionRequest(_BaseModel):
    model_config = _ConfigDict(extra="forbid")
    organ: str = _Field(min_length=1, max_length=64)
    endpoint_id: str = _Field(min_length=1, max_length=64)
    unit: str = _Field(min_length=1, max_length=32)
    requested_kind: _Literal["OBSERVED_HISTORY", "MEASURED_TREND", "RESEARCH_ESTIMATE", "MODEL_PREDICTION",
                             "RESEARCH_SIMULATION"]
    index_date: _Optional[_datetime] = None
    horizon_days: _Optional[int] = _Field(default=None, ge=1, le=3650)
    model_id: _Optional[str] = _Field(default=None, max_length=128)
    test_name: _Optional[str] = _Field(default=None, max_length=128)


@router.post("/cases/{case_id}/forecast-supervision")
def supervise_case_forecast(case_id: int, body: ForecastSupervisionRequest, db: Session = Depends(get_db),
                            current_user: User = Depends(get_current_user)):
    """META-10: classify the request (observed history, measured trend, research estimate, model prediction, research
    simulation) and return it only if every evidence, horizon, model and uncertainty check passes; otherwise abstain
    with reasons. Case-scoped, nothing stored."""
    from app.services import forecast_supervisor as supervisor

    verify_case_access(case_id, current_user, db, access="read")
    index_date = body.index_date or _datetime.now(_timezone.utc)
    request = supervisor.SupervisionRequest(patient_ref=f"case:{case_id}", case_id=case_id, organ=body.organ,
                                            endpoint_id=body.endpoint_id, unit=body.unit,
                                            requested_kind=body.requested_kind, index_date=index_date,
                                            horizon_days=body.horizon_days, model_id=body.model_id)
    try:
        observations = supervisor.observations_from_case(case_id, db, body.endpoint_id, body.unit, test_name=body.test_name)
    except supervisor.ForecastSourceMismatch as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    result = supervisor.supervise(request, observations)
    log_audit_event(db=db, action="FORECAST_SUPERVISED", resource_type="FORECAST", user=current_user,
                    details={"case_id": case_id, "endpoint": body.endpoint_id, "requested": body.requested_kind,
                             "output_kind": result["output_kind"], "reasons": result["reasons"][:10]})
    return result


@router.get("/cases/{case_id}/forecast-history")
def get_forecast_history(case_id: int, db: Session = Depends(get_db), current_user: User = Depends(get_current_user)):
    verify_case_access(case_id, current_user, db, access="read")
    rows = db.query(ForecastRecord).filter(ForecastRecord.case_id == case_id).order_by(ForecastRecord.id.desc()).limit(100).all()
    fields = ("id", "case_id", "target_metric", "unit", "horizon_days", "observations_count", "predicted_value",
              "baseline_analysis", "eligibility_status", "ineligibility_reason", "notice", "created_at")
    results = []
    for row in rows:
        value = {field: getattr(row, field) for field in fields}
        # Preserve stored historical bytes while preventing old unvalidated
        # projections from appearing as currently available patient forecasts.
        if row.predicted_value is not None:
            analysis = dict(row.baseline_analysis or {})
            analysis.update(status="HISTORICAL_UNVALIDATED", forecast_date=None,
                            historical_prediction_withheld=True)
            value.update(predicted_value=None, baseline_analysis=analysis,
                         eligibility_status="NOT_ELIGIBLE",
                         ineligibility_reason="FORECAST_MODEL_NOT_INDEPENDENTLY_VALIDATED",
                         notice="Historical unvalidated forecast retained in storage; future estimate withheld.")
        results.append(value)
    return results


@router.post("/cases/{case_id}/forecast", response_model=ForecastResponse)
@router.post("/forecast/{case_id}/evaluate", response_model=ForecastResponse)
@router.post("/forecast/{case_id}", response_model=ForecastResponse)
def compute_case_forecast(
    case_id: int,
    forecast_req: ForecastRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    """
    Computes eligible longitudinal forecasts against persistence and linear baselines.
    Enforces minimum history requirement (L >= L_min = 3).
    Returns explicit NOT_ELIGIBLE status if observations are insufficient.
    """
    verify_case_access(case_id, current_user, db)
    if forecast_req.case_id != case_id:
        raise HTTPException(status_code=400, detail="CASE_ID_MISMATCH")
    if forecast_req.method != "eligibility_only":
        if not forecast_req.same_patient_confirmed:
            raise HTTPException(status_code=400, detail="Confirm that the historical observations belong to the same patient.")
        from app.services.research_baselines import evaluate
        result = evaluate(case_id, db, forecast_req.target_metric, forecast_req.unit, forecast_req.horizon_days, forecast_req.method)
    else:
        result = evaluate_case_forecasting(
            case_id=case_id,
            db=db,
            target_metric=forecast_req.target_metric,
            unit=forecast_req.unit,
            horizon_days=forecast_req.horizon_days
        )

    log_audit_event(
        db=db,
        action="FORECAST_EVALUATED",
        resource_type="FORECAST",
        user=current_user,
        details={
            "case_id": case_id,
            "metric": forecast_req.target_metric,
            "status": result["eligibility_status"],
            "obs_count": result["observations_count"]
        }
    )

    return result


@router.get("/cases/{case_id}/forecast", response_model=ForecastResponse)
@router.get("/cases/{case_id}/forecasts")
@router.get("/forecast/{case_id}", response_model=ForecastResponse)
def get_case_forecast(
    case_id: int,
    target_metric: str = Query("Joint Space Width", min_length=1, max_length=128),
    unit: str = Query("mm", min_length=1, max_length=32),
    horizon_days: int = Query(180, ge=1, le=3650),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user)
):
    verify_case_access(case_id, current_user, db, access="read")
    res = evaluate_case_forecasting(
        case_id=case_id,
        db=db,
        target_metric=target_metric,
        unit=unit,
        horizon_days=horizon_days,
        persist=False,
    )
    # If route called was /forecasts list, wrap in list if needed or return single
    return res
