"""PostgreSQL integration tests for models, constraints, sessions, and migrations."""

import uuid
from collections.abc import Generator, Iterator
from typing import cast

import httpx
import pytest
from app.core.config import Settings
from app.database.models import Agent, Tenant, User, Vendor
from app.database.session import create_db_engine, create_session_factory, get_db_session
from app.main import create_app
from sqlalchemy import Engine, inspect, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker


@pytest.fixture(scope="module")
def pg_engine() -> Iterator[Engine]:
    """Connect to the configured PostgreSQL database for integration tests."""
    settings = Settings()
    engine = create_db_engine(
        database_url=settings.DATABASE_URL,
        connect_timeout_seconds=settings.DB_READINESS_TIMEOUT_SECONDS,
    )
    try:
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
    except Exception as exc:
        engine.dispose()
        pytest.fail(f"PostgreSQL integration database is not reachable: {exc}")

    yield engine
    engine.dispose()


@pytest.fixture
def db_session(pg_engine: Engine) -> Iterator[Session]:
    """Provide a clean PostgreSQL session and truncate test rows after each test."""
    factory: sessionmaker[Session] = create_session_factory(pg_engine)
    session = factory()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        with pg_engine.begin() as conn:
            conn.execute(text("TRUNCATE TABLE users, vendors, agents, tenants CASCADE"))


def test_alembic_schema_tables_exist(pg_engine: Engine) -> None:
    """Verify Alembic created all core tables and alembic_version in PostgreSQL."""
    inspector = inspect(pg_engine)
    tables = set(inspector.get_table_names())
    assert {"alembic_version", "tenants", "users", "vendors", "agents"}.issubset(tables)


def test_tenant_and_child_relationships(db_session: Session) -> None:
    """Verify Tenant, User, Vendor, and Agent creation and ORM relationships."""
    tenant = Tenant(name="Acme Corp", slug=f"acme-{uuid.uuid4().hex[:8]}")
    db_session.add(tenant)
    db_session.flush()

    user = User(tenant_id=tenant.id, email="alice@acme.test", full_name="Alice Admin")
    vendor = Vendor(tenant_id=tenant.id, name="CloudCRM", legal_name="CloudCRM Inc.")
    agent = Agent(tenant_id=tenant.id, name="contract_agent", agent_type="CONTRACT_INTELLIGENCE")
    db_session.add_all([user, vendor, agent])
    db_session.commit()

    db_session.refresh(tenant)
    assert tenant.id is not None
    assert tenant.created_at is not None
    assert tenant.updated_at is not None
    assert [u.email for u in tenant.users] == ["alice@acme.test"]
    assert [v.name for v in tenant.vendors] == ["CloudCRM"]
    assert [a.name for a in tenant.agents] == ["contract_agent"]


def test_unique_tenant_slug_constraint(db_session: Session) -> None:
    """Verify duplicate tenant slugs are rejected by PostgreSQL."""
    slug = f"unique-slug-{uuid.uuid4().hex[:8]}"
    db_session.add(Tenant(name="Tenant One", slug=slug))
    db_session.commit()

    db_session.add(Tenant(name="Tenant Two", slug=slug))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_unique_user_email_within_tenant_only(db_session: Session) -> None:
    """Verify email is unique per tenant, while different tenants may share an email."""
    t1 = Tenant(name="Tenant A", slug=f"tenant-a-{uuid.uuid4().hex[:8]}")
    t2 = Tenant(name="Tenant B", slug=f"tenant-b-{uuid.uuid4().hex[:8]}")
    db_session.add_all([t1, t2])
    db_session.flush()

    db_session.add(User(tenant_id=t1.id, email="shared@example.com", full_name="User One"))
    db_session.commit()

    # Same email in a different tenant must succeed
    db_session.add(User(tenant_id=t2.id, email="shared@example.com", full_name="User Two"))
    db_session.commit()

    # Same email in the same tenant must fail
    db_session.add(User(tenant_id=t1.id, email="shared@example.com", full_name="Duplicate"))
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


def test_foreign_key_and_restrict_delete(db_session: Session) -> None:
    """Verify FK enforcement and RESTRICT deletion protection on Tenant."""
    orphan_user = User(
        tenant_id=uuid.uuid4(),
        email="orphan@example.com",
        full_name="Orphan User",
    )
    db_session.add(orphan_user)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()

    tenant = Tenant(name="Protected Tenant", slug=f"protected-{uuid.uuid4().hex[:8]}")
    db_session.add(tenant)
    db_session.flush()
    db_session.add(User(tenant_id=tenant.id, email="owner@protected.test", full_name="Owner"))
    db_session.commit()

    db_session.delete(tenant)
    with pytest.raises(IntegrityError):
        db_session.commit()
    db_session.rollback()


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
async def test_readiness_endpoint_against_live_postgres() -> None:
    """Verify /health/ready returns 200 OK against the live PostgreSQL container."""
    settings = Settings()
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
