"""PostgreSQL integration tests for models, constraints, sessions, and migrations."""

import uuid
from collections.abc import Generator
from typing import cast

import httpx
import pytest
from app.core.config import Settings
from app.database.models import Agent, Tenant, User, Vendor
from app.database.session import create_session_factory, get_db_session
from app.main import create_app
from sqlalchemy import Engine, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from tests.conftest import validate_test_database_url


def test_validate_test_database_url_rejects_unsafe_targets(monkeypatch: pytest.MonkeyPatch) -> None:
    """Ensure test DB guard refuses missing, non-Postgres, or non-'_test' databases."""
    monkeypatch.delenv("DATABASE_URL", raising=False)

    with pytest.raises(RuntimeError, match="TEST_DATABASE_URL is not set"):
        validate_test_database_url(None)

    with pytest.raises(RuntimeError, match="PostgreSQL driver"):
        validate_test_database_url("sqlite:///:memory:")

    with pytest.raises(RuntimeError, match="non-test database 's5_dev'"):
        validate_test_database_url("postgresql+psycopg://user:pass@localhost:5432/s5_dev")

    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://user:pass@localhost:5432/s5_test")
    with pytest.raises(RuntimeError, match="must not match DATABASE_URL"):
        validate_test_database_url("postgresql+psycopg://user:pass@localhost:5432/s5_test")

    assert (
        validate_test_database_url("postgresql+psycopg://user:pass@localhost:5432/s5_other_test")
        == "postgresql+psycopg://user:pass@localhost:5432/s5_other_test"
    )


def test_alembic_schema_tables_exist(pg_engine: Engine) -> None:
    """Verify Alembic created all core tables and alembic_version in PostgreSQL."""
    inspector = inspect(pg_engine)
    tables = set(inspector.get_table_names())
    assert {"alembic_version", "tenants", "users", "vendors", "agents"}.issubset(tables)


def test_tenant_and_child_relationships(pg_session: Session) -> None:
    """Verify Tenant, User, Vendor, and Agent creation and ORM relationships."""
    tenant = Tenant(name="Acme Corp", slug=f"acme-{uuid.uuid4().hex[:8]}")
    pg_session.add(tenant)
    pg_session.flush()

    user = User(tenant_id=tenant.id, email="alice@acme.test", full_name="Alice Admin")
    vendor = Vendor(tenant_id=tenant.id, name="CloudCRM", legal_name="CloudCRM Inc.")
    agent = Agent(tenant_id=tenant.id, name="contract_agent", agent_type="CONTRACT_INTELLIGENCE")
    pg_session.add_all([user, vendor, agent])
    pg_session.commit()

    pg_session.refresh(tenant)
    assert tenant.id is not None
    assert tenant.created_at is not None
    assert tenant.updated_at is not None
    assert [u.email for u in tenant.users] == ["alice@acme.test"]
    assert [v.name for v in tenant.vendors] == ["CloudCRM"]
    assert [a.name for a in tenant.agents] == ["contract_agent"]


def test_unique_tenant_slug_constraint(pg_session: Session) -> None:
    """Verify duplicate tenant slugs are rejected by PostgreSQL."""
    slug = f"unique-slug-{uuid.uuid4().hex[:8]}"
    pg_session.add(Tenant(name="Tenant One", slug=slug))
    pg_session.commit()

    pg_session.add(Tenant(name="Tenant Two", slug=slug))
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_unique_user_email_within_tenant_only(pg_session: Session) -> None:
    """Verify email is unique per tenant, while different tenants may share an email."""
    t1 = Tenant(name="Tenant A", slug=f"tenant-a-{uuid.uuid4().hex[:8]}")
    t2 = Tenant(name="Tenant B", slug=f"tenant-b-{uuid.uuid4().hex[:8]}")
    pg_session.add_all([t1, t2])
    pg_session.flush()

    pg_session.add(User(tenant_id=t1.id, email="shared@example.com", full_name="User One"))
    pg_session.commit()

    pg_session.add(User(tenant_id=t2.id, email="shared@example.com", full_name="User Two"))
    pg_session.commit()

    pg_session.add(User(tenant_id=t1.id, email="shared@example.com", full_name="Duplicate"))
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_foreign_key_and_restrict_delete(pg_session: Session) -> None:
    """Verify FK enforcement and RESTRICT deletion protection on Tenant."""
    orphan_user = User(
        tenant_id=uuid.uuid4(),
        email="orphan@example.com",
        full_name="Orphan User",
    )
    pg_session.add(orphan_user)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()

    tenant = Tenant(name="Protected Tenant", slug=f"protected-{uuid.uuid4().hex[:8]}")
    pg_session.add(tenant)
    pg_session.flush()
    pg_session.add(User(tenant_id=tenant.id, email="owner@protected.test", full_name="Owner"))
    pg_session.commit()

    pg_session.delete(tenant)
    with pytest.raises(IntegrityError):
        pg_session.commit()
    pg_session.rollback()


def test_get_db_session_rolls_back_on_error(pg_engine: Engine) -> None:
    """Verify get_db_session rolls back uncommitted work if an exception occurs."""

    class _FakeState:
        session_factory = create_session_factory(pg_engine)

    class _FakeApp:
        state = _FakeState()

    class _FakeRequest:
        app = _FakeApp()

    slug = f"rollback-{uuid.uuid4().hex[:8]}"
    gen = cast(Generator[Session, None, None], get_db_session(_FakeRequest()))  # type: ignore[arg-type]
    session = next(gen)
    session.add(Tenant(name="Should Rollback", slug=slug))
    with pytest.raises(RuntimeError):
        gen.throw(RuntimeError("Simulated failure"))

    verify_factory = create_session_factory(pg_engine)
    with verify_factory() as check_session:
        found = check_session.execute(
            select(Tenant).where(Tenant.slug == slug)
        ).scalar_one_or_none()
        assert found is None


@pytest.mark.asyncio
async def test_readiness_endpoint_against_live_postgres(test_database_url: str) -> None:
    """Verify /health/ready returns 200 OK against the dedicated PostgreSQL test database."""
    settings = Settings(APP_ENV="test", DATABASE_URL=test_database_url)
    app = create_app(settings=settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get("/health/ready")
            assert resp.status_code == 200
            assert resp.json() == {
                "status": "ready",
                "checks": {"database": "up"},
                "detail": None,
            }
