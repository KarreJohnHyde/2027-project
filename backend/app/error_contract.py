"""Recoverable, correlated errors without echoed request values or exception text."""
from __future__ import annotations
import logging
from typing import get_args

from fastapi import Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from app.request_context import REQUEST_ID_HEADER, get_request_id

logger = logging.getLogger(__name__)
CODES = {400: "INPUT_INVALID", 401: "AUTH_REQUIRED", 403: "ACCESS_DENIED", 404: "NOT_FOUND", 409: "CONFLICT",
         413: "PAYLOAD_TOO_LARGE", 415: "UNSUPPORTED_MEDIA", 422: "INPUT_INVALID", 429: "RATE_LIMITED", 503: "SERVICE_UNAVAILABLE"}

# Public, source-authored validation guidance only. Never expose arbitrary validator text.
PUBLIC_VALIDATION_MESSAGES = frozenset({
    'Value error, Choose a role from the list.',
    'Value error, Enter your name.',
    'Value error, Select a hospital department for this requested profile.',
    'Value error, A department can only be requested for doctor, surgeon, or department expert profiles.',
    'Value error, Enter the name of the other department.',
    'Value error, Only provide a department name when Other department is selected.',
    'Value error, AMEND requires at least one corrected entity field.',
    'Value error, REMOVE cannot include corrected entity fields.',
    'Value error, AMEND requires at least one corrected measurement field.',
    'Value error, REMOVE cannot include corrected measurement fields.',
    'Value error, Corrected reference_low cannot exceed corrected reference_high.',
    'Value error, At least one typed correction is required.',
    'Value error, At most 20 corrections are allowed per review.',
    'Value error, A statement may be corrected only once per review.',
    'Value error, A measurement may be corrected only once per review.',
    'Value error, Correction payload exceeds the 8192-byte limit.',
    'Value error, MODIFIED reviews require a reviewer rationale.',
    'Value error, MODIFIED reviews require a typed correction_payload.',
    'Value error, correction_payload is allowed only for MODIFIED reviews.',
})
# Fixed permission field names are safe to identify when rejected as forbidden extras.
RESERVED_FIELDS = frozenset({"role", "verification_status", "is_active", "is_guest", "is_visitor"})


def _field_names(request: Request) -> set[str]:
    """Only schema-defined or fixed reserved field names may appear in a location."""
    names, visited = set(), set()
    def model_fields(annotation):
        if id(annotation) in visited:
            return
        visited.add(id(annotation))
        if isinstance(annotation, type) and issubclass(annotation, BaseModel):
            for name, field in annotation.model_fields.items():
                names.add(name)
                if isinstance(field.alias, str): names.add(field.alias)
                model_fields(field.annotation)
        for argument in get_args(annotation): model_fields(argument)
    dependant = getattr(request.scope.get("route"), "dependant", None)
    for kind in ("body_params", "path_params", "query_params", "header_params", "cookie_params"):
        for field in getattr(dependant, kind, ()):
            names.add(field.name)
            if isinstance(field.alias, str): names.add(field.alias)
            model_fields(field.field_info.annotation)
    return names


async def validation_error(request: Request, exc: RequestValidationError):
    request_id = get_request_id(request)
    allowed = _field_names(request)
    details = []
    for error in exc.errors()[:100]:
        location = []
        for index, value in enumerate(error.get("loc", ())[:12]):
            if index == 0 and isinstance(value, str) and value in {"body", "path", "query", "header", "cookie"}: location.append(value)
            elif type(value) is int and 0 <= value <= 10000: location.append(value)
            elif isinstance(value, str) and (value in allowed or (error.get("type") == "extra_forbidden" and value in RESERVED_FIELDS)): location.append(value)
            else: location.append("item")
        kind = error.get("type", "invalid")
        message = "Field required" if kind == "missing" else "Invalid request value."
        if kind == "value_error" and error.get("msg") in PUBLIC_VALIDATION_MESSAGES:
            message = error["msg"]
        details.append({"loc": location, "type": kind, "msg": message})
    return JSONResponse(status_code=422, content={"detail": details, "error_code": "INPUT_INVALID", "request_id": request_id},
                        headers={REQUEST_ID_HEADER: request_id} if request_id else None)


async def http_error(request: Request, exc: HTTPException):
    request_id = get_request_id(request)
    headers = dict(exc.headers or {})
    if request_id: headers[REQUEST_ID_HEADER] = request_id
    return JSONResponse(status_code=exc.status_code, headers=headers,
                        content=jsonable_encoder({"detail": exc.detail, "error_code": CODES.get(exc.status_code, "REQUEST_REFUSED"), "request_id": request_id}))


async def internal_error(request: Request, exc: Exception):
    request_id = get_request_id(request)
    route = getattr(request.scope.get("route"), "path", "unmatched_route")
    # Exception messages, traces, concrete paths and request bodies can contain PHI.
    logger.error("Unhandled %s on route %s [request_id=%s]", type(exc).__name__, route, request_id)
    return JSONResponse(status_code=500, headers={REQUEST_ID_HEADER: request_id} if request_id else None,
                        content={"error": "InternalServerError", "error_code": "INTERNAL_ERROR",
                                 "message": "The request could not be completed.", "request_id": request_id})


async def database_error(request: Request, exc: Exception):
    # A specific ExceptionMiddleware handler consumes SQLAlchemy errors. A
    # generic ServerErrorMiddleware handler alone rethrows after responding,
    # which lets the ASGI server log raw SQL/driver details and bound values.
    return await internal_error(request, exc)


async def job_execution_revoked(request: Request, exc: Exception):
    request_id = get_request_id(request)
    return JSONResponse(status_code=409, headers={REQUEST_ID_HEADER:request_id} if request_id else None,
        content={"error_code":"JOB_EXECUTION_REVOKED","detail":"Job execution changed. Refresh the case before trying again.",
                 "request_id":request_id})
