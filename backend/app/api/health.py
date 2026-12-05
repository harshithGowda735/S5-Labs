"""Health and readiness endpoints."""

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Request, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import Engine

from app.core.config import Settings, get_settings
from app.core.database import check_database_readiness

health_router = APIRouter(prefix="/health", tags=["Health"])


class LivenessResponse(BaseModel):
    """Response schema for process liveness."""

    status: Literal["alive"]
    service: str
    version: str


class ReadinessChecks(BaseModel):
    """Dependency check statuses for readiness."""

    database: Literal["up", "down"]


class ReadinessResponse(BaseModel):
    """Response schema for service readiness."""

    status: Literal["ready", "unavailable"]
    checks: ReadinessChecks
    detail: str | None = None


def get_db_engine(request: Request) -> Engine:
    """Retrieve the SQLAlchemy engine stored on application state."""
    engine: Engine = request.app.state.db_engine
    return engine


def get_app_settings(request: Request) -> Settings:
    """Retrieve settings from application state or fallback to cached settings."""
    state_settings: Settings | None = getattr(request.app.state, "settings", None)
    return state_settings if state_settings is not None else get_settings()


@health_router.get("/live", response_model=LivenessResponse, status_code=status.HTTP_200_OK)
async def liveness(
    settings: Annotated[Settings, Depends(get_app_settings)],
) -> LivenessResponse:
    """Confirm that the FastAPI application process is running."""
    return LivenessResponse(
        status="alive",
        service=settings.APP_NAME,
        version=settings.APP_VERSION,
    )


@health_router.get(
    "/ready",
    response_model=ReadinessResponse,
    responses={
        status.HTTP_200_OK: {"model": ReadinessResponse},
        status.HTTP_503_SERVICE_UNAVAILABLE: {"model": ReadinessResponse},
    },
)
async def readiness(
    engine: Annotated[Engine, Depends(get_db_engine)],
) -> JSONResponse:
    """Verify critical dependencies (PostgreSQL) before accepting traffic."""
    is_ready, error_type = check_database_readiness(engine)
    if is_ready:
        payload = ReadinessResponse(
            status="ready",
            checks=ReadinessChecks(database="up"),
        )
        return JSONResponse(status_code=status.HTTP_200_OK, content=payload.model_dump())

    payload = ReadinessResponse(
        status="unavailable",
        checks=ReadinessChecks(database="down"),
        detail=f"PostgreSQL readiness check failed ({error_type or 'Unavailable'})",
    )
    return JSONResponse(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        content=payload.model_dump(),
    )

