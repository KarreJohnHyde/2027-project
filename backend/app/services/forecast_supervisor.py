"""META-10 forecasting supervisor: one gate in front of every kind of forward-looking output.

Every request is classified into exactly one output kind, and the supervisor either produces that kind with its evidence
or abstains with machine-readable reasons:

  OBSERVED_HISTORY       the source-linked measurements themselves
  MEASURED_TREND         a descriptive summary of those measurements (change, rate); no value beyond the last observation
  RESEARCH_ESTIMATE      a statistical baseline projection; needs a registered temporal evaluation at that horizon
  MODEL_PREDICTION       a learned forecast; needs a registered evaluated model, its horizon, its input domain and an
                         interval on every prediction
  SURVIVAL_ESTIMATE      a survival or event probability from a frozen survival model; curve checks apply
  RESEARCH_SIMULATION    labelled scenario output; needs a registered simulation (none exists)
  UNAVAILABLE            abstention (the reasons say why)

Deterministic checks run before anything is returned: wrong patient or organ, invalid or naive timestamps, observations
after the index date (excluded from inputs and reported), duplicates and conflicting duplicates, unit mismatches (no
silent conversion), missing history, unregistered endpoints, values outside the endpoint's plausibility bounds,
unevaluated horizons (never extrapolated), unavailable models and missing uncertainty.

No learned forecasting model, evaluated baseline or simulation is registered today, so every request beyond observed
history and the descriptive trend abstains. Survival estimates come from survival_inference and are checked here.
Synthetic tests establish that this logic is correct; they say nothing about forecasting accuracy.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Iterable, Optional

OUTPUT_KINDS = ("OBSERVED_HISTORY", "MEASURED_TREND", "RESEARCH_ESTIMATE", "MODEL_PREDICTION", "SURVIVAL_ESTIMATE",
                "RESEARCH_SIMULATION", "UNAVAILABLE")

DISPLAY_LABELS = {
    "OBSERVED_HISTORY": "Observed history",
    "MEASURED_TREND": "Measured trend (descriptive, not a prediction)",
    "RESEARCH_ESTIMATE": "Research estimate",
    "MODEL_PREDICTION": "Model prediction with prediction interval",
    "SURVIVAL_ESTIMATE": "Research survival estimate",
    "RESEARCH_SIMULATION": "Research simulation",
    "UNAVAILABLE": "Unsupported forecast",
    "INSUFFICIENT_EVIDENCE": "Insufficient evidence",
}

# Reasons that mean "the evidence supplied is not enough or not usable" (shown as Insufficient evidence) rather than
# "this kind of forecast is not supported" (shown as Unsupported forecast).
_EVIDENCE_REASONS = {"NO_OBSERVATIONS", "INSUFFICIENT_HISTORY", "INSUFFICIENT_DISTINCT_DATES", "NO_HISTORY_BEFORE_INDEX"}


@dataclass(frozen=True)
class Endpoint:
    """A longitudinal endpoint the supervisor knows. ``plausible_range`` is a sanity bound for refusing impossible or
    out-of-domain values; it is NOT a reference interval and NOT a model's development range."""
    endpoint_id: str
    organ: str
    unit: str
    plausible_range: tuple[float, float]
    minimum_observations: int = 3
    evaluated_baseline_horizons_days: dict[int, str] = field(default_factory=dict)  # horizon -> evidence path
    source_test_names: tuple[str, ...] = ()


@dataclass(frozen=True)
class ForecastModel:
    """A learned forecasting model registration. ``evaluated_horizons_days`` are the horizons its chronological
    held-out evaluation covered; ``input_range`` is its development input domain."""
    model_id: str
    version: str
    endpoint_id: str
    evaluated_horizons_days: tuple[int, ...]
    input_range: tuple[float, float]
    evaluation_evidence: str
    interval_level: float


# Endpoints with a canonical unit. Values outside plausible_range are refused as out of domain.
ENDPOINTS: dict[str, Endpoint] = {e.endpoint_id: e for e in (
    Endpoint("egfr", "kidney", "mL/min/1.73m2", (0.0, 200.0), source_test_names=("estimated glomerular filtration rate",)),
    Endpoint("creatinine", "kidney", "mg/dL", (0.05, 30.0), source_test_names=("serum creatinine",)),
    Endpoint("hba1c", "endocrine", "%", (2.0, 20.0), source_test_names=("hemoglobin a1c", "haemoglobin a1c")),
    Endpoint("alt", "liver", "U/L", (0.0, 10000.0), source_test_names=("alanine aminotransferase",)),
    Endpoint("lvef", "heart", "%", (5.0, 90.0), source_test_names=("left ventricular ejection fraction",)),
)}

# No learned forecasting model has been evaluated on a chronological held-out split; this registry is empty on purpose.
FORECAST_MODELS: dict[str, ForecastModel] = {}


@dataclass(frozen=True)
class Observation:
    patient_ref: str
    organ: str
    endpoint_id: str
    unit: str
    value: float
    observed_at: datetime
    source_id: str
    source_kind: str = "LAB_REPORT"


@dataclass(frozen=True)
class SupervisionRequest:
    patient_ref: str
    case_id: Optional[int]
    organ: str
    endpoint_id: str
    unit: str
    requested_kind: str
    index_date: datetime
    horizon_days: Optional[int] = None
    model_id: Optional[str] = None


def _key(text: str) -> str:
    return str(text).strip().casefold()


def _aware(value: Any) -> bool:
    return isinstance(value, datetime) and value.tzinfo is not None and value.utcoffset() is not None


def _abstain(request: SupervisionRequest, reasons: list[str], checks: dict, history: list[dict]) -> dict:
    insufficient = bool(reasons) and all(r.split(":")[0] in _EVIDENCE_REASONS for r in reasons)
    return {"output_kind": "UNAVAILABLE", "requested_kind": request.requested_kind,
            "display_label": DISPLAY_LABELS["INSUFFICIENT_EVIDENCE" if insufficient else "UNAVAILABLE"],
            "reasons": reasons, "checks": checks, "observed_history": history, "prediction": None,
            "endpoint_id": request.endpoint_id, "unit": request.unit, "index_date": request.index_date.isoformat()
            if _aware(request.index_date) else None, "horizon_days": request.horizon_days, "stored": False}


def screen_history(request: SupervisionRequest, observations: Iterable[Observation]) -> tuple[list[dict], list[str], dict]:
    """Apply the evidence checks. Returns (usable history up to the index date, refusal reasons, check summary).

    Wrong-patient, wrong-organ, wrong-endpoint, unit and timestamp problems refuse the whole request: mixing such
    evidence silently is worse than abstaining. Observations after the index date are excluded and counted."""
    reasons: list[str] = []
    checks = {"excluded_after_index": 0, "identical_duplicates_collapsed": 0}
    endpoint = ENDPOINTS.get(_key(request.endpoint_id))
    if endpoint is None:
        return [], ["ENDPOINT_NOT_REGISTERED"], checks
    if _key(request.organ) != endpoint.organ:
        reasons.append("REQUEST_ORGAN_DOES_NOT_MATCH_ENDPOINT")
    if _key(request.unit) != _key(endpoint.unit):
        reasons.append("REQUEST_UNIT_NOT_ENDPOINT_UNIT")
    if not _aware(request.index_date):
        return [], reasons + ["INDEX_DATE_INVALID_OR_WITHOUT_TIMEZONE"], checks
    if request.index_date > datetime.now(timezone.utc):
        reasons.append("INDEX_DATE_IN_THE_FUTURE")

    by_source: dict[str, Observation] = {}
    by_time: dict[datetime, float] = {}
    usable: list[Observation] = []
    for obs in observations:
        if obs.patient_ref != request.patient_ref:
            reasons.append("WRONG_PATIENT_EVIDENCE")
            continue
        if _key(obs.organ) != endpoint.organ:
            reasons.append("WRONG_ORGAN_EVIDENCE")
            continue
        if _key(obs.endpoint_id) != endpoint.endpoint_id:
            reasons.append("WRONG_ENDPOINT_EVIDENCE")
            continue
        if _key(obs.unit) != _key(endpoint.unit):
            reasons.append(f"INCOMPATIBLE_UNIT: {obs.unit}")
            continue
        if not _aware(obs.observed_at):
            reasons.append("OBSERVATION_TIMESTAMP_INVALID_OR_WITHOUT_TIMEZONE")
            continue
        if isinstance(obs.value, bool) or not isinstance(obs.value, (int, float)) or not math.isfinite(obs.value):
            reasons.append("NON_FINITE_OR_NON_NUMERIC_VALUE")
            continue
        low, high = endpoint.plausible_range
        if not low <= obs.value <= high:
            reasons.append("VALUE_OUTSIDE_ENDPOINT_PLAUSIBILITY_BOUNDS")
            continue
        if obs.observed_at > request.index_date:
            checks["excluded_after_index"] += 1  # future information never enters the inputs
            continue
        previous = by_source.get(obs.source_id)
        if previous is not None:
            if previous == obs:
                checks["identical_duplicates_collapsed"] += 1
                continue
            reasons.append("CONFLICTING_DUPLICATE_SOURCE")
            continue
        at = obs.observed_at.astimezone(timezone.utc)
        if at in by_time and by_time[at] != obs.value:
            reasons.append("CONFLICTING_VALUES_AT_THE_SAME_TIME")
            continue
        by_source[obs.source_id] = obs
        by_time[at] = obs.value
        usable.append(obs)
    usable.sort(key=lambda o: o.observed_at)
    history = [{"observed_at": o.observed_at.astimezone(timezone.utc).isoformat(), "value": o.value, "unit": endpoint.unit,
                "source_id": o.source_id, "source_kind": o.source_kind} for o in usable]
    checks.update(usable_observations=len(usable), distinct_dates=len({o.observed_at.astimezone(timezone.utc).date()
                                                                        for o in usable}),
                  minimum_observations=endpoint.minimum_observations)
    return history, sorted(set(reasons)), checks


def _trend(history: list[dict]) -> dict:
    first, last = history[0], history[-1]
    days = (datetime.fromisoformat(last["observed_at"]) - datetime.fromisoformat(first["observed_at"])).total_seconds() / 86400
    change = last["value"] - first["value"]
    return {"first_value": first["value"], "last_value": last["value"], "absolute_change": change,
            "span_days": days, "change_per_365_days": change / days * 365 if days > 0 else None,
            "observations": len(history),
            "notice": "Descriptive summary of the observed values only. It is not a forecast and is not extended past "
                      "the last observation."}


def _finite_number(value) -> Optional[float]:
    """A finite int or float (bool excluded) as float; anything else None."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        return None
    return float(value)


def check_prediction(prediction: dict, model: ForecastModel, unit: str) -> list[str]:
    """Output checks for a learned forecast: finite point, an interval that contains it, the registered level, the unit."""
    reasons = []
    point, low, high = (_finite_number(prediction.get(k)) for k in ("value", "interval_low", "interval_high"))
    if point is None or low is None or high is None:
        return ["UNCERTAINTY_MISSING_OR_NON_FINITE"]
    if not low <= point <= high:
        reasons.append("INTERVAL_DOES_NOT_CONTAIN_POINT")
    if prediction.get("interval_level") != model.interval_level:
        reasons.append("INTERVAL_LEVEL_NOT_THE_EVALUATED_LEVEL")
    if _key(prediction.get("unit", "")) != _key(unit):
        reasons.append("PREDICTION_UNIT_MISMATCH")
    return reasons


def check_survival_estimates(estimates: list[dict], supported_horizons: Iterable[int], *,
                             competing_risks: bool = False) -> list[str]:
    """Curve checks for survival output. Probabilities lie in [0, 1], survival + event probability = 1 at each horizon,
    survival never increases with horizon, and every horizon is one the model was frozen with (no extrapolation).
    With competing risks, 1 - survival is not the event risk of interest, so that label is refused."""
    supported = set(supported_horizons)
    reasons: list[str] = []
    if competing_risks:
        reasons.append("COMPETING_RISKS_REQUIRE_CUMULATIVE_INCIDENCE_NOT_ONE_MINUS_SURVIVAL")
    if not estimates:
        return reasons + ["NO_SURVIVAL_ESTIMATES"]
    previous = 1.0
    for estimate in sorted(estimates, key=lambda e: e.get("horizon_days", -1)):
        horizon = estimate.get("horizon_days")
        survival = _finite_number(estimate.get("survival_probability"))
        event = _finite_number(estimate.get("event_probability"))
        if horizon not in supported:
            reasons.append(f"HORIZON_NOT_EVALUATED: {horizon}")
        if survival is None or event is None or not 0 <= survival <= 1 or not 0 <= event <= 1:
            reasons.append("PROBABILITY_OUTSIDE_0_1")
            continue
        if abs(survival + event - 1) > 1e-9:
            reasons.append("SURVIVAL_AND_EVENT_PROBABILITIES_DO_NOT_SUM_TO_ONE")
        if survival > previous + 1e-12:
            reasons.append("SURVIVAL_INCREASES_WITH_HORIZON")
        previous = survival
    return sorted(set(reasons))


def supervise(request: SupervisionRequest, observations: Iterable[Observation], *,
              models: Optional[dict[str, ForecastModel]] = None, predictor=None) -> dict:
    """The single entry point. ``predictor(model, history, horizon_days)`` is called only after every input check
    passes, and its output is checked before it is returned. Nothing is persisted."""
    models = FORECAST_MODELS if models is None else models
    if request.requested_kind not in OUTPUT_KINDS or request.requested_kind == "UNAVAILABLE":
        return _abstain(request, ["UNKNOWN_REQUESTED_KIND"], {}, [])
    if request.requested_kind == "SURVIVAL_ESTIMATE":
        return _abstain(request, ["USE_SUPERVISE_SURVIVAL: survival estimates take model covariates, not a series"], {}, [])
    history, reasons, checks = screen_history(request, observations)
    if reasons:
        return _abstain(request, reasons, checks, [])
    endpoint = ENDPOINTS[_key(request.endpoint_id)]
    if request.requested_kind == "OBSERVED_HISTORY":
        if not history:
            return _abstain(request, ["NO_HISTORY_BEFORE_INDEX"], checks, history)
        return {**_abstain(request, [], checks, history), "output_kind": "OBSERVED_HISTORY",
                "display_label": DISPLAY_LABELS["OBSERVED_HISTORY"]}
    if len(history) < 2:
        return _abstain(request, ["NO_OBSERVATIONS" if not history else "INSUFFICIENT_HISTORY"], checks, history)
    if request.requested_kind == "MEASURED_TREND":
        if checks["distinct_dates"] < 2:
            return _abstain(request, ["INSUFFICIENT_DISTINCT_DATES"], checks, history)
        return {**_abstain(request, [], checks, history), "output_kind": "MEASURED_TREND",
                "display_label": DISPLAY_LABELS["MEASURED_TREND"], "trend": _trend(history)}
    if request.requested_kind == "RESEARCH_SIMULATION":
        return _abstain(request, ["NO_REGISTERED_SIMULATION"], checks, history)
    # Forward-looking value at a horizon: history requirements, horizon and model/evaluation gates.
    if len(history) < endpoint.minimum_observations:
        return _abstain(request, [f"INSUFFICIENT_HISTORY: {len(history)} of {endpoint.minimum_observations}"], checks, history)
    if checks["distinct_dates"] < endpoint.minimum_observations:
        return _abstain(request, ["INSUFFICIENT_DISTINCT_DATES"], checks, history)
    if not isinstance(request.horizon_days, int) or isinstance(request.horizon_days, bool) or request.horizon_days <= 0:
        return _abstain(request, ["HORIZON_REQUIRED"], checks, history)
    if request.requested_kind == "RESEARCH_ESTIMATE":
        evidence = endpoint.evaluated_baseline_horizons_days.get(request.horizon_days)
        if evidence is None:
            return _abstain(request, ["BASELINE_NOT_EVALUATED_AT_THIS_HORIZON"], checks, history)
        return _abstain(request, ["RESEARCH_ESTIMATE_PRODUCER_NOT_IMPLEMENTED"], checks, history)
    # MODEL_PREDICTION
    model = models.get(request.model_id or "")
    if model is None:
        return _abstain(request, ["MODEL_UNAVAILABLE"], checks, history)
    if model.endpoint_id != endpoint.endpoint_id:
        return _abstain(request, ["MODEL_NOT_FOR_THIS_ENDPOINT"], checks, history)
    if request.horizon_days not in model.evaluated_horizons_days:
        return _abstain(request, ["HORIZON_NOT_EVALUATED"], checks, history)
    low, high = model.input_range
    if any(not low <= h["value"] <= high for h in history):
        return _abstain(request, ["INPUT_OUTSIDE_MODEL_DEVELOPMENT_DOMAIN"], checks, history)
    if predictor is None:
        return _abstain(request, ["MODEL_PREDICTOR_NOT_AVAILABLE"], checks, history)
    prediction = predictor(model, history, request.horizon_days)
    output_reasons = check_prediction(prediction or {}, model, endpoint.unit)
    if output_reasons:
        return _abstain(request, output_reasons, checks, history)
    return {**_abstain(request, [], checks, history), "output_kind": "MODEL_PREDICTION",
            "display_label": DISPLAY_LABELS["MODEL_PREDICTION"],
            "prediction": {**prediction, "model_id": model.model_id, "model_version": model.version,
                           "evaluation_evidence": model.evaluation_evidence,
                           "output_status": "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"}}


def supervise_survival(model_id: str, horizon_days: int, values: dict, population_confirmed: bool, *,
                       contract=None, predict=None) -> dict:
    """Survival estimates go through survival_inference (frozen Cox models with an input envelope and positive held-out
    Brier skill); this checks the requested horizon before the call and the returned curve after it."""
    if contract is None or predict is None:
        from app.services import survival_inference
        contract, predict = contract or survival_inference.contract, predict or survival_inference.predict
    base = {"requested_kind": "SURVIVAL_ESTIMATE", "model_id": model_id, "horizon_days": horizon_days, "stored": False}
    try:
        spec = contract(model_id)
    except Exception as exc:  # InferenceNotPermitted and registry errors carry a reason code in str(exc)
        return {**base, "output_kind": "UNAVAILABLE", "display_label": DISPLAY_LABELS["UNAVAILABLE"],
                "reasons": [f"SURVIVAL_MODEL_UNAVAILABLE: {exc}"], "estimate": None}
    if not spec.get("runnable"):
        return {**base, "output_kind": "UNAVAILABLE", "display_label": DISPLAY_LABELS["UNAVAILABLE"],
                "reasons": list(spec.get("blockers") or ["SURVIVAL_MODEL_NOT_RUNNABLE"]), "estimate": None}
    horizons = tuple(spec.get("horizons_days") or ())
    if horizon_days not in horizons:
        return {**base, "output_kind": "UNAVAILABLE", "display_label": DISPLAY_LABELS["UNAVAILABLE"],
                "reasons": ["HORIZON_NOT_EVALUATED"], "supported_horizons_days": list(horizons), "estimate": None}
    try:
        result = predict(model_id, values, population_confirmed=population_confirmed)
    except Exception as exc:
        return {**base, "output_kind": "UNAVAILABLE", "display_label": DISPLAY_LABELS["UNAVAILABLE"],
                "reasons": [f"SURVIVAL_INPUT_REFUSED: {exc}"], "estimate": None}
    reasons = check_survival_estimates(result.get("estimates") or [], horizons,
                                       competing_risks=bool(spec.get("competing_risks")))
    if reasons:
        return {**base, "output_kind": "UNAVAILABLE", "display_label": DISPLAY_LABELS["UNAVAILABLE"],
                "reasons": reasons, "estimate": None}
    estimate = next(e for e in result["estimates"] if e["horizon_days"] == horizon_days)
    return {**base, "output_kind": "SURVIVAL_ESTIMATE", "display_label": DISPLAY_LABELS["SURVIVAL_ESTIMATE"],
            "reasons": [], "estimate": {**estimate, "quantities": {"survival_probability": "P(no event by horizon)",
                                                                   "event_probability": "1 - survival (single event type)"}},
            "checkpoint_sha256": result.get("checkpoint_sha256"), "held_out_evaluation": result.get("held_out_evaluation"),
            "individual_uncertainty": result.get("individual_uncertainty"),
            "output_status": "RESEARCH_ONLY_NOT_CLINICALLY_VALIDATED"}


class ForecastSourceMismatch(ValueError):
    """The requested test name is outside the registered endpoint's source scope."""


def observations_from_case(case_id: int, db, endpoint_id: str, unit: str, *, test_name: Optional[str] = None) -> list[Observation]:
    """Read case-scoped lab reports using a name explicitly bound to the requested endpoint."""
    from app.services.forecasting_service import _matching_numeric_series

    endpoint = ENDPOINTS.get(_key(endpoint_id))
    if endpoint is None:
        return []
    if test_name is not None and _key(test_name) not in (endpoint.endpoint_id, *endpoint.source_test_names):
        raise ForecastSourceMismatch("ENDPOINT_TEST_NAME_MISMATCH")
    rows = _matching_numeric_series(case_id, db, test_name if test_name is not None else endpoint.endpoint_id, unit)
    return [Observation(patient_ref=f"case:{case_id}", organ=endpoint.organ, endpoint_id=endpoint.endpoint_id, unit=unit,
                        value=row["value"], observed_at=datetime.fromisoformat(row["date"]),
                        source_id=f"lab-report:{row['report_id']}:{row['date']}:{row['value']}")
            for row in rows]
