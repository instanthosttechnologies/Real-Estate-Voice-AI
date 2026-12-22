import asyncio
from contextlib import asynccontextmanager
import logging
import os
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.v1 import admin, appointments, auth, company_ai_read, company_search_memory, company_gallery, company_visits, customer, dataset_admin, ingestion, super_owner, voice_diag, voice_ws
from app.core.config import settings, validate_production_security
from app.db.session import SessionLocal, sync_engine
from app.services.real_estate.appointment_booking_service import dispatch_due_reminders

logger = logging.getLogger("main")

validate_production_security(settings)


def _run_reminder_dispatch_once() -> None:
    with SessionLocal() as db:
        dispatch_due_reminders(db)


async def _reminder_scheduler_loop(stop_event: asyncio.Event, interval_seconds: int) -> None:
    """Periodically dispatches due 24h and 1h admin appointment reminders."""
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=max(5, interval_seconds))
            break
        except asyncio.TimeoutError:
            pass
        try:
            await asyncio.to_thread(_run_reminder_dispatch_once)
        except Exception as exc:
            logger.warning(f"[ReminderScheduler] Dispatch cycle failed: {exc}")


def _run_ai_retention_once():
    from app.services.agent.retention import purge
    with SessionLocal() as db:
        purge(db)


async def _ai_retention_loop(stop_event):
    while not stop_event.is_set():
        try:
            await asyncio.wait_for(stop_event.wait(), timeout=3600)
            break
        except asyncio.TimeoutError:
            pass
        try:
            await asyncio.to_thread(_run_ai_retention_once)
        except Exception:
            logger.warning("[AIRetention] Expiry cycle failed.")


@asynccontextmanager
async def lifespan(app: FastAPI):
    try:
        from app.services.real_estate.demo_dataset import DemoDatasetService
        from app.services.real_estate.nearby_sync import (
            ensure_nearby_facilities_columns,
            sync_nearby_facilities_to_db,
        )
        ensure_nearby_facilities_columns(sync_engine)
        with SessionLocal() as db:
            sync_nearby_facilities_to_db(db, DemoDatasetService.get_instance())
    except Exception as exc:
        logger.warning(f"[SchemaInit] property_nearby_facilities sync failed: {exc}")
    stop_event = asyncio.Event()
    interval = getattr(settings, "REMINDER_DISPATCH_INTERVAL_SECONDS", 60)
    scheduler_task = asyncio.create_task(_reminder_scheduler_loop(stop_event, interval))
    from app.services.agent.retention import enabled as retention_enabled
    retention_task = asyncio.create_task(_ai_retention_loop(stop_event)) if retention_enabled() else None
    try:
        yield
    finally:
        stop_event.set()
        if retention_task is not None:
            # A running expiry transaction completes before shutdown.
            await retention_task
        scheduler_task.cancel()
        try:
            await scheduler_task
        except (asyncio.CancelledError, Exception):
            pass


app = FastAPI(
    title=settings.PROJECT_NAME,
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan,
)

# CORS configuration - Strict explicit HTTPS origins in production; localhost in development
def _parse_cors_origins(raw: object) -> list[str]:
    text = str(raw or "").strip()
    if not text:
        return []
    if text.startswith("["):
        try:
            import json as _json
            parsed = _json.loads(text)
            if isinstance(parsed, list):
                return [str(o).strip() for o in parsed if str(o).strip() and str(o).strip() != "*"]
        except Exception:
            pass
    return [o.strip() for o in text.split(",") if o.strip() and o.strip() != "*"]

if str(getattr(settings, "ENVIRONMENT", "development")).strip().lower() == "production":
    ALLOWED_ORIGINS = _parse_cors_origins(getattr(settings, "ALLOWED_CORS_ORIGINS", ""))
    CORS_ORIGIN_REGEX = None
else:
    ALLOWED_ORIGINS = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:3001",
        "http://127.0.0.1:3001",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    CORS_ORIGIN_REGEX = r"^https?://(localhost|127\.0\.0\.1)(:[0-9]+)?$"

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Register V1 API Routers
app.include_router(auth.router, prefix=settings.API_V1_STR)
app.include_router(auth.router)  # Root alias for /auth/*
app.include_router(customer.router, prefix=settings.API_V1_STR)
app.include_router(customer.router)  # Root alias for /customer/*
app.include_router(ingestion.router, prefix=settings.API_V1_STR)
app.include_router(dataset_admin.router, prefix=settings.API_V1_STR)
app.include_router(admin.router, prefix=settings.API_V1_STR)
app.include_router(company_visits.router, prefix=settings.API_V1_STR)
app.include_router(company_gallery.router, prefix=settings.API_V1_STR)
app.include_router(company_ai_read.router, prefix=settings.API_V1_STR)
app.include_router(company_search_memory.router, prefix=settings.API_V1_STR)
app.include_router(appointments.router, prefix=settings.API_V1_STR)
app.include_router(appointments.router)  # Root alias for /appointments/*
app.include_router(super_owner.router, prefix=settings.API_V1_STR)
app.include_router(voice_ws.router, prefix=settings.API_V1_STR)
app.include_router(voice_ws.router)  # Also expose directly at /ws/voice/{session_id}
app.include_router(voice_diag.router, prefix=settings.API_V1_STR)


@app.get("/health", tags=["Health"])
@app.get(f"{settings.API_V1_STR}/health", tags=["Health"])
def health_check():
    database_verified = False
    database_backend = "sqlite" if sync_engine.url.drivername.startswith("sqlite") else "other"
    expected_database = os.getenv("BRAINMAGIC_EXPECTED_DATABASE_PATH", "").strip()
    expected_project = os.getenv("BRAINMAGIC_EXPECTED_PROJECT_ROOT", "").strip()
    project_root = Path(__file__).resolve().parents[2]
    project_verified = (
        bool(expected_project)
        and project_root == Path(expected_project).resolve()
        and (project_root / "backend" / "app" / "main.py").is_file()
    )
    if database_backend == "sqlite" and expected_database:
        with sync_engine.connect() as connection:
            database_rows = connection.exec_driver_sql("PRAGMA database_list").fetchall()
        main_database = next((row[2] for row in database_rows if row[1] == "main"), "")
        if main_database:
            database_verified = (
                Path(main_database).resolve() == Path(expected_database).resolve()
                and Path(expected_database).is_file()
            )

    aws_credentials_disabled = not any(
        os.getenv(name)
        for name in (
            "AWS_ACCESS_KEY_ID",
            "AWS_SECRET_ACCESS_KEY",
            "AWS_SESSION_TOKEN",
            "AWS_PROFILE",
            "AWS_DEFAULT_PROFILE",
            "AWS_WEB_IDENTITY_TOKEN_FILE",
            "AWS_ROLE_ARN",
            "AWS_CONTAINER_CREDENTIALS_RELATIVE_URI",
            "AWS_CONTAINER_CREDENTIALS_FULL_URI",
            "AWS_CONTAINER_AUTHORIZATION_TOKEN",
            "AWS_CONTAINER_AUTHORIZATION_TOKEN_FILE",
        )
    ) and settings.DISABLE_AWS_ACCESS and not settings.AWS_PROFILE and os.getenv("AWS_EC2_METADATA_DISABLED", "").lower() == "true"
    development_base_verified = (
        settings.ENVIRONMENT.lower() == "development"
        and settings.DEVELOPMENT_ONLY_AUTO_LOGIN is False
        and settings.DEMO_DATASET_MODE is True
        and settings.ILLUSTRATIVE_DEMO_IMAGES is True
        and settings.DEVELOPMENT_UNVERIFIED_PROPERTY_PREVIEW is False
        and database_verified
        and project_verified
    )
    offline_mock_profile_verified = (
        settings.USE_MOCK_VOICE is True
        and settings.LIVE_TEST_APPROVED is False
        and settings.DRY_RUN_TEST_MODE is True
        and os.getenv("MOCK_OTP_DELIVERY", "").lower() in ("true", "1", "yes")
        and settings.OTP_REAL_EMAIL_ENABLED is False
        and settings.DISABLE_AWS_ACCESS is True
        and aws_credentials_disabled
    )
    approved_live_voice_profile_verified = (
        settings.USE_MOCK_VOICE is False
        and settings.LIVE_TEST_APPROVED is True
        and settings.DRY_RUN_TEST_MODE is False
        and settings.DISABLE_AWS_ACCESS is False
        and settings.OTP_REAL_EMAIL_ENABLED is True
        and os.getenv("MOCK_OTP_DELIVERY", "").lower() in ("false", "0", "no")
        and settings.LOCAL_VOICE_TEST_MODE is False
        and bool(settings.AWS_PROFILE)
        and bool(settings.AWS_REGION)
        and os.getenv("AWS_EC2_METADATA_DISABLED", "").lower() == "true"
        and not any(
            os.getenv(name)
            for name in ("AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "AWS_SESSION_TOKEN")
        )
    )
    development_configuration_verified = development_base_verified and (
        offline_mock_profile_verified or approved_live_voice_profile_verified
    )
    return {
        "status": "healthy",
        "environment": settings.ENVIRONMENT,
        "mock_voice_enabled": settings.USE_MOCK_VOICE,
        "database_backend": database_backend,
        "development_database_verified": database_verified,
        "development_project_verified": project_verified,
        "development_configuration_verified": development_configuration_verified,
        "development_voice_profile": (
            "offline_mock" if offline_mock_profile_verified
            else "approved_live" if approved_live_voice_profile_verified
            else "unverified"
        ),
        "approved_live_voice_profile_verified": (
            development_base_verified and approved_live_voice_profile_verified
        ),
        "real_email_enabled": settings.OTP_REAL_EMAIL_ENABLED,
        "aws_access_disabled": settings.DISABLE_AWS_ACCESS,
    }
