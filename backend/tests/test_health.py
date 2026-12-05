"""HTTPX-based tests for application startup, configuration, and health endpoints."""

import httpx
import pytest
from app.api.health import get_db_engine
from app.core.config import Settings
from app.main import create_app
from pydantic import ValidationError
from sqlalchemy import create_engine


@pytest.mark.asyncio
async def test_root_metadata_and_liveness() -> None:
    """Verify app factory startup, root metadata, and /health/live."""
    settings = Settings(
        APP_NAME="S5 Test",
        APP_ENV="test",
        APP_VERSION="0.1.0-test",
        API_V1_PREFIX="/api/v1",
        LOG_LEVEL="INFO",
        DATABASE_URL="sqlite:///:memory:",
    )
    app = create_app(settings=settings)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            root_resp = await client.get("/")
            assert root_resp.status_code == 200
            assert root_resp.json() == {
                "name": "S5 Test",
                "version": "0.1.0-test",
                "environment": "test",
                "api_v1_prefix": "/api/v1",
            }

            live_resp = await client.get("/health/live")
            assert live_resp.status_code == 200
            assert live_resp.json() == {
                "status": "alive",
                "service": "S5 Test",
                "version": "0.1.0-test",
            }


@pytest.mark.asyncio
async def test_readiness_returns_200_when_database_is_reachable() -> None:
    """Verify /health/ready returns 200 when database check succeeds."""
    settings = Settings(APP_ENV="test", DATABASE_URL="sqlite:///:memory:")
    app = create_app(settings=settings)
    test_engine = create_engine("sqlite:///:memory:")
    app.dependency_overrides[get_db_engine] = lambda: test_engine

    try:
        async with app.router.lifespan_context(app):
            transport = httpx.ASGITransport(app=app)
            async with httpx.AsyncClient(
                transport=transport, base_url="http://testserver"
            ) as client:
                resp = await client.get("/health/ready")
                assert resp.status_code == 200
                assert resp.json() == {
                    "status": "ready",
                    "checks": {"database": "up"},
                    "detail": None,
                }
    finally:
        test_engine.dispose()


@pytest.mark.asyncio
async def test_readiness_returns_503_when_database_is_unreachable() -> None:
    """Verify /health/ready returns 503 when PostgreSQL cannot be reached."""
    settings = Settings(
        APP_ENV="test",
        DATABASE_URL="postgresql+psycopg://invalid:invalid@127.0.0.1:1/nonexistent",
        DB_READINESS_TIMEOUT_SECONDS=0.5,
    )
    app = create_app(settings=settings)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get("/health/ready")
            assert resp.status_code == 503
            body = resp.json()
            assert body["status"] == "unavailable"
            assert body["checks"] == {"database": "down"}
            assert "PostgreSQL readiness check failed" in body["detail"]


@pytest.mark.asyncio
async def test_error_response_uses_problem_details_format() -> None:
    """Verify HTTP 404 responses use consistent RFC 7807 Problem Details shape."""
    settings = Settings(APP_ENV="test", DATABASE_URL="sqlite:///:memory:")
    app = create_app(settings=settings)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get("/non-existent-route")
            assert resp.status_code == 404
            body = resp.json()
            assert body["status"] == 404
            assert body["title"] == "HTTP Error"
            assert body["instance"] == "/non-existent-route"


def test_invalid_configuration_raises_validation_error() -> None:
    """Verify invalid environment, prefix, or database URL is rejected."""
    with pytest.raises(ValidationError):
        Settings.model_validate({"APP_ENV": "invalid_env"})

    with pytest.raises(ValidationError):
        Settings(API_V1_PREFIX="api/v1")

    with pytest.raises(ValidationError):
        Settings(DATABASE_URL="mysql://user:pass@localhost/db")
