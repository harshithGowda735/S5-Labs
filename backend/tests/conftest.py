"""Shared pytest fixtures and dedicated test-database safety guards."""

import os
from collections.abc import Iterator
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from app.database.session import create_db_engine, create_session_factory
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parent.parent


def validate_test_database_url(raw_url: str | None) -> str:
    """Ensure an explicit, dedicated PostgreSQL test database URL is configured.

    Never falls back to `DATABASE_URL` or `Settings().DATABASE_URL`.
    """
    test_url = (raw_url or "").strip()
    if not test_url:
        raise RuntimeError(
            "TEST_DATABASE_URL is not set. PostgreSQL integration tests require an explicit "
            "dedicated test database (database name ending in '_test') and will never fall "
            "back to DATABASE_URL."
        )

    parsed = make_url(test_url)
    if not parsed.drivername.startswith("postgresql"):
        raise RuntimeError(
            f"TEST_DATABASE_URL must use a PostgreSQL driver, got '{parsed.drivername}'."
        )

    db_name = (parsed.database or "").strip()
    if not db_name.endswith("_test"):
        raise RuntimeError(
            f"Refusing to run integration tests against non-test database '{db_name}'. "
            "The target database name must end with '_test' (for example, 's5_test')."
        )

    app_db_url = os.environ.get("DATABASE_URL", "").strip()
    if app_db_url and app_db_url == test_url:
        raise RuntimeError(
            "TEST_DATABASE_URL must not match DATABASE_URL. Configure a separate '_test' database."
        )

    return test_url


def assert_connected_to_test_database(engine: Engine) -> str:
    """Verify the live PostgreSQL connection targets an explicitly named '*_test' database."""
    with engine.connect() as conn:
        current_db: object = conn.execute(text("SELECT current_database()")).scalar_one()
    if not isinstance(current_db, str) or not current_db.endswith("_test"):
        raise RuntimeError(
            f"Safety guard aborted: connected database '{current_db}' does not end with '_test'."
        )
    return current_db


@pytest.fixture(scope="session")
def test_database_url() -> str:
    """Return the validated dedicated TEST_DATABASE_URL."""
    return validate_test_database_url(os.environ.get("TEST_DATABASE_URL"))


@pytest.fixture(scope="session")
def pg_engine(test_database_url: str) -> Iterator[Engine]:
    """Connect to the dedicated PostgreSQL test database and apply Alembic migrations."""
    engine = create_db_engine(database_url=test_database_url, connect_timeout_seconds=3.0)
    try:
        assert_connected_to_test_database(engine)
    except Exception as exc:
        engine.dispose()
        pytest.fail(f"PostgreSQL test database safety/connectivity check failed: {exc}")

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", test_database_url)
    command.upgrade(alembic_cfg, "head")

    yield engine
    engine.dispose()


@pytest.fixture
def pg_session(pg_engine: Engine) -> Iterator[Session]:
    """Provide a clean PostgreSQL session and safely truncate only verified '*_test' DBs."""
    assert_connected_to_test_database(pg_engine)
    factory = create_session_factory(pg_engine)
    session = factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        assert_connected_to_test_database(pg_engine)
        with pg_engine.begin() as conn:
            conn.execute(
                text(
                    "TRUNCATE TABLE document_pages, extraction_jobs, documents, "
                    "users, vendors, agents, tenants CASCADE"
                )
            )
