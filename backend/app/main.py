"""Canonical FastAPI entrypoint for the MedTwin research application."""

from app.services.native_runtime import configure_native_threads

configure_native_threads()  # before routers import NumPy, BLAS or optional ML

from contextlib import asynccontextmanager
from datetime import datetime, timezone
import logging
import time

from fastapi import Depends, FastAPI, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from sqlalchemy.orm import Session

from app.config import (
    API_PREFIX,
    CORS_ORIGINS,
    DEBUG,
    DESCRIPTION,
    DEV_SEED_CASE_ENABLED,
    DEV_SEED_EMAIL,
    DEV_SEED_ENABLED,
    DEV_SEED_FULL_NAME,
    DEV_SEED_PASSWORD,
    DEV_SEED_ROLE,
    DEV_SEED_USERNAME,
    ENVIRONMENT,
    PROJECT_NAME,
    VERSION,
)
from app.database import Base, SessionLocal, engine, get_db, schema_lock
from app.migrations import require_approved_migrations, run_migrations
from app.models.entities import (
    AnatomicalAsset,
    Case,
    RepresentationLevel,
    User,
    UserRole,
    VerificationStatus,
)
from app.routers import (
    analysis,
    workflow,
    anatomy,
    anatomy_studio,
    auth,
    cases,
    demographics,
    catalog,
    comparison,
    concordance,
    evaluation,
    files,
    findings,
    forecast,
    fusion,
    jobs,
    members,
    metrics,
    modalities,
    portal,
    private_references,
    prognosis,
    provenance,
    queue,
    registry,
    datasets,
    research,
    research_models,
    reviews,
    system,
    video,
    universal_catalogue,
    universal_imaging,
    universal_intelligence,
    universal_arena,
    completion_research,
    upright_word_ocr,
    temporal_comparison,
    matched_model_explorer,
    universal_structures,
    research_readiness,
    tabular_models,
    telemetry,
    research_lab,
    biomedbert_experimental,
)
from app.request_context import REQUEST_ID_HEADER, get_request_id
from app.security import RequestIdMiddleware, SecurityHeadersMiddleware
from app.services.performance import PerformanceMiddleware
from app.services import upload_store
from app.services.auth import get_password_hash
from app.services.anatomy_registry import REFERENCE_ASSETS


logger = logging.getLogger(__name__)


def seed_reference_assets(db: Session) -> None:
    """Register generic L1 reference assets; never imply patient-specific anatomy."""
    changed = False
    for definition in REFERENCE_ASSETS:
        exists = db.query(AnatomicalAsset).filter(
            AnatomicalAsset.asset_path == definition["asset_path"]
        ).first()
        if exists:
            continue
        db.add(
            AnatomicalAsset(
                **definition,
                format="glb",
                representation_level=RepresentationLevel.L1_GENERIC,
                is_available=True,
            )
        )
        changed = True
    if changed:
        db.commit()


def seed_development_data(db: Session) -> None:
    """Create an opt-in development user (and optional empty case) from environment values."""
    if not DEV_SEED_ENABLED:
        return
    if ENVIRONMENT not in {"development", "test"}:
        raise RuntimeError("DEV_SEED_ENABLED is allowed only in development or test environments.")
    if not DEV_SEED_USERNAME or not DEV_SEED_PASSWORD or not DEV_SEED_EMAIL:
        raise RuntimeError(
            "DEV_SEED_USERNAME, DEV_SEED_PASSWORD, and DEV_SEED_EMAIL are required when DEV_SEED_ENABLED=true."
        )
    if len(DEV_SEED_PASSWORD) < 12:
        raise RuntimeError("DEV_SEED_PASSWORD must contain at least 12 characters.")

    try:
        role = UserRole(DEV_SEED_ROLE)
    except ValueError as exc:
        allowed = ", ".join(role.value for role in UserRole)
        raise RuntimeError(f"DEV_SEED_ROLE must be one of: {allowed}.") from exc

    user = db.query(User).filter(User.username == DEV_SEED_USERNAME).first()
    if user is None:
        user = User(
            username=DEV_SEED_USERNAME,
            email=DEV_SEED_EMAIL,
            hashed_password=get_password_hash(DEV_SEED_PASSWORD),
            full_name=DEV_SEED_FULL_NAME,
            role=role,
            verification_status=(
                VerificationStatus.UNVERIFIED
                if role == UserRole.PUBLIC
                else VerificationStatus.VERIFIED
            ),
            is_active=True,
        )
        db.add(user)
        db.commit()
        db.refresh(user)

    if DEV_SEED_CASE_ENABLED:
        existing = db.query(Case).filter(Case.created_by_id == user.id).first()
        if existing is None:
            today_prefix = f"DEV-{datetime.now(timezone.utc):%Y%m%d}"
            seq = 1
            while db.query(Case).filter(Case.pseudonymous_id == f"{today_prefix}-{seq:03d}").first() is not None:
                seq += 1
            db.add(
                Case(
                    pseudonymous_id=f"{today_prefix}-{seq:03d}",
                    patient_ref=None,
                    description="De-identified development case. No clinical inference has been run.",
                    created_by_id=user.id,
                )
            )
            db.commit()


@asynccontextmanager
async def lifespan(_: FastAPI):
    with schema_lock(engine):
        require_approved_migrations(engine)  # before create_all, so a refused start changes nothing
        Base.metadata.create_all(bind=engine)
        run_migrations(engine)
    upload_store.startup_cleanup()
    with SessionLocal() as db:
        seed_reference_assets(db)
        seed_development_data(db)
    yield


app = FastAPI(
    title=PROJECT_NAME,
    version=VERSION,
    description=DESCRIPTION,
    lifespan=lifespan,
    docs_url="/docs",
    redoc_url="/redoc",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-MedTwin-Render", "X-MedTwin-Page", "X-MedTwin-Comparison", REQUEST_ID_HEADER],
)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(RequestIdMiddleware)
app.add_middleware(PerformanceMiddleware)


class PoolMetricsMiddleware:
    """Plain ASGI middleware (keeps the context variable visible to threadpool handlers): request latency, active
    requests and pool timeouts per route template, for app/services/db_pool_monitor.py. No request content is read."""

    def __init__(self, inner):
        self.inner = inner

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.inner(scope, receive, send)
            return
        from sqlalchemy.exc import TimeoutError as PoolTimeout
        from app.services import db_pool_monitor
        route = f"{scope['method']} {db_pool_monitor.route_template(scope['path'])}"
        token = db_pool_monitor.current_route.set(route)
        db_pool_monitor.request_started()
        started, pool_timeout = time.perf_counter(), False
        try:
            await self.inner(scope, receive, send)
        except PoolTimeout:
            pool_timeout = True
            raise
        finally:
            db_pool_monitor.request_finished(route, time.perf_counter() - started, pool_timeout)
            db_pool_monitor.current_route.reset(token)


app.add_middleware(PoolMetricsMiddleware)

for router in (
    auth.router,
    workflow.router,
    members.router,
    portal.router,
    private_references.router,
    cases.router,
    demographics.router,
    files.router,
    analysis.router,
    jobs.router,
    queue.router,
    findings.router,
    provenance.router,
    registry.router,
    datasets.router,
    fusion.router,
    concordance.router,
    anatomy.router,
    forecast.router,
    reviews.router,
    system.router,
    catalog.router,
    comparison.router,
    metrics.router,
    anatomy_studio.router,
    modalities.router,
    prognosis.router,
    evaluation.router,
    research.router,
    research_models.router,
    video.router,
    universal_catalogue.router,
    universal_imaging.router,
    universal_intelligence.router,
    universal_arena.router,
    completion_research.router,
    upright_word_ocr.router,
    temporal_comparison.router,
    matched_model_explorer.router,
    universal_structures.router,
    research_readiness.router,
    tabular_models.router,
    telemetry.router,
    research_lab.router,
    biomedbert_experimental.router,
):
    app.include_router(router, prefix=API_PREFIX)


@app.get("/health")
def health(db: Session = Depends(get_db)):
    """Unversioned infrastructure probe; product resources live below /api/v1."""
    from app.routers.system import get_system_health

    return get_system_health(db=db)


@app.get("/")
def root():
    return {
        "framework": PROJECT_NAME,
        "version": VERSION,
        "status": "ONLINE",
        "api_prefix": API_PREFIX,
        "api_docs": "/docs",
        "research_notice": (
            "MedTwin is a software-only research prototype. "
            "It is not a validated diagnostic device or a replacement for clinical judgment."
        ),
    }


from app.error_contract import http_error, internal_error, validation_error, database_error, job_execution_revoked
from app.services.job_queue import JobLeaseLost
from sqlalchemy.exc import SQLAlchemyError

app.add_exception_handler(StarletteHTTPException, http_error)
app.add_exception_handler(RequestValidationError, validation_error)
app.add_exception_handler(Exception, internal_error)
app.add_exception_handler(SQLAlchemyError, database_error)
app.add_exception_handler(JobLeaseLost, job_execution_revoked)
