"""FastAPI application factory and lifecycle management."""

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from app.api.router import build_root_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import configure_logging
from app.database.session import create_db_engine, create_session_factory
from app.modules.ingestion.ocr import RapidOCREngine

logger = logging.getLogger("s5.app")


class AppMetadataResponse(BaseModel):
    """Root metadata response schema."""

    name: str
    version: str
    environment: str
    api_v1_prefix: str


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """Manage application startup and shutdown resources."""
    settings: Settings = app.state.settings
    app.state.db_engine = create_db_engine(
        database_url=settings.DATABASE_URL,
        connect_timeout_seconds=settings.DB_READINESS_TIMEOUT_SECONDS,
        pool_size=settings.DATABASE_POOL_SIZE,
        max_overflow=settings.DATABASE_MAX_OVERFLOW,
    )
    app.state.session_factory = create_session_factory(app.state.db_engine)
    app.state.ocr_engine = RapidOCREngine() if settings.S5_OCR_ENABLED else None
    logger.info(
        "S5 backend started",
        extra={"extra_fields": {"env": settings.APP_ENV, "version": settings.APP_VERSION}},
    )
    try:
        yield
    finally:
        ocr_engine: RapidOCREngine | None = getattr(app.state, "ocr_engine", None)
        if ocr_engine is not None:
            ocr_engine.close()
        app.state.db_engine.dispose()
        logger.info("S5 backend shutdown complete")


def create_app(settings: Settings | None = None) -> FastAPI:
    """Construct and configure the S5 FastAPI application."""
    resolved_settings = settings or get_settings()
    configure_logging(
        log_level=resolved_settings.LOG_LEVEL,
        app_name=resolved_settings.APP_NAME,
        app_env=resolved_settings.APP_ENV,
    )

    app = FastAPI(
        title=resolved_settings.APP_NAME,
        version=resolved_settings.APP_VERSION,
        docs_url="/docs" if resolved_settings.APP_ENV != "production" else None,
        redoc_url="/redoc" if resolved_settings.APP_ENV != "production" else None,
        lifespan=lifespan,
    )
    app.state.settings = resolved_settings

    app.add_middleware(
        CORSMiddleware,
        allow_origins=resolved_settings.CORS_ALLOW_ORIGINS,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-CSRF-Token"],
    )

    register_exception_handlers(app)
    app.include_router(build_root_router(resolved_settings.API_V1_PREFIX))

    @app.get("/", response_model=AppMetadataResponse, tags=["Meta"])
    async def root_metadata() -> AppMetadataResponse:
        """Return basic non-sensitive application metadata."""
        return AppMetadataResponse(
            name=resolved_settings.APP_NAME,
            version=resolved_settings.APP_VERSION,
            environment=resolved_settings.APP_ENV,
            api_v1_prefix=resolved_settings.API_V1_PREFIX,
        )

    return app


app = create_app()
