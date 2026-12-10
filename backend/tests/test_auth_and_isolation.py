"""Unit and PostgreSQL integration tests for JWT validation, auth, and tenant isolation."""

import time
import uuid
from typing import Any

import httpx
import jwt
import pytest
from app.core.auth import AuthenticatedContext
from app.core.config import Settings
from app.core.security import PyJWTVerifier, TokenVerificationError
from app.database.models import Agent, Tenant, User, Vendor
from app.database.tenant_scope import TenantScopedRepository
from app.main import create_app
from sqlalchemy.orm import Session

TEST_JWT_SECRET = "test-only-hs256-secret-key-minimum-32-bytes"
TEST_ISSUER = "s5-auth-test"
TEST_AUDIENCE = "s5-api-test"


def _make_token(
    *,
    sub: str | None = None,
    tenant_id: str | None = None,
    secret: str = TEST_JWT_SECRET,
    issuer: str = TEST_ISSUER,
    audience: str = TEST_AUDIENCE,
    algorithm: str = "HS256",
    exp_offset_seconds: int = 300,
    token_type: str | None = "access",
    jti: str | None = None,
    omit_claims: set[str] | None = None,
) -> str:
    payload: dict[str, Any] = {
        "sub": sub or str(uuid.uuid4()),
        "tenant_id": tenant_id or str(uuid.uuid4()),
        "iss": issuer,
        "aud": audience,
        "exp": int(time.time()) + exp_offset_seconds,
        "token_type": token_type,
        "jti": str(uuid.uuid4()) if jti is None else jti,
    }
    for claim in omit_claims or set():
        payload.pop(claim, None)
    return jwt.encode(payload, secret, algorithm=algorithm)


def _verifier() -> PyJWTVerifier:
    return PyJWTVerifier(
        secret_key=TEST_JWT_SECRET,
        issuer=TEST_ISSUER,
        audience=TEST_AUDIENCE,
        allowed_algorithms=["HS256"],
    )


# ---------------------------------------------------------------------------
# 1. JWT Validation Unit Tests
# ---------------------------------------------------------------------------


def test_jwt_valid_token_succeeds() -> None:
    """Valid HS256 token with all required claims verifies cleanly."""
    uid = uuid.uuid4()
    tid = uuid.uuid4()
    token = _make_token(sub=str(uid), tenant_id=str(tid))
    claims = _verifier().verify_access_token(token)
    assert claims.sub == uid
    assert claims.tenant_id == tid
    assert claims.token_type == "access"


def test_jwt_invalid_signature_rejected() -> None:
    """Token signed with a different secret is rejected."""
    token = _make_token(secret="wrong-secret-key-at-least-32-bytes-long")
    with pytest.raises(TokenVerificationError):
        _verifier().verify_access_token(token)


def test_jwt_expired_token_rejected() -> None:
    """Expired token is rejected."""
    token = _make_token(exp_offset_seconds=-60)
    with pytest.raises(TokenVerificationError, match="expired"):
        _verifier().verify_access_token(token)


def test_jwt_wrong_issuer_rejected() -> None:
    """Token with unexpected issuer is rejected."""
    token = _make_token(issuer="untrusted-issuer")
    with pytest.raises(TokenVerificationError, match="issuer"):
        _verifier().verify_access_token(token)


def test_jwt_wrong_audience_rejected() -> None:
    """Token with unexpected audience is rejected."""
    token = _make_token(audience="other-api")
    with pytest.raises(TokenVerificationError, match="audience"):
        _verifier().verify_access_token(token)


@pytest.mark.parametrize("missing", ["sub", "tenant_id", "exp", "iss", "aud", "token_type", "jti"])
def test_jwt_missing_required_claim_rejected(missing: str) -> None:
    """Token missing any required claim (including jti) is rejected."""
    token = _make_token(omit_claims={missing})
    with pytest.raises(TokenVerificationError):
        _verifier().verify_access_token(token)


@pytest.mark.parametrize("bad_jti", ["", "   "])
def test_jwt_empty_jti_rejected(bad_jti: str) -> None:
    """Token with empty or whitespace-only jti is rejected."""
    token = _make_token(jti=bad_jti)
    with pytest.raises(TokenVerificationError, match="Invalid token claims"):
        _verifier().verify_access_token(token)


def test_jwt_unsupported_algorithm_rejected() -> None:
    """Tokens using HS512 or alg=none are rejected by the explicit allowlist."""
    hs512_token = _make_token(algorithm="HS512")
    with pytest.raises(TokenVerificationError, match="Unsupported JWT algorithm"):
        _verifier().verify_access_token(hs512_token)

    none_token = jwt.encode(
        {
            "sub": str(uuid.uuid4()),
            "tenant_id": str(uuid.uuid4()),
            "iss": TEST_ISSUER,
            "aud": TEST_AUDIENCE,
            "exp": int(time.time()) + 300,
            "token_type": "access",
        },
        "",
        algorithm="none",
    )
    with pytest.raises(TokenVerificationError, match="Unsupported JWT algorithm"):
        _verifier().verify_access_token(none_token)


def test_jwt_malformed_token_rejected() -> None:
    """Malformed non-JWT strings are rejected cleanly."""
    with pytest.raises(TokenVerificationError):
        _verifier().verify_access_token("not.a.valid.jwt")


# ---------------------------------------------------------------------------
# 2. PostgreSQL Integration Fixtures for Auth & Tenant Isolation
# ---------------------------------------------------------------------------


def _test_settings(test_database_url: str) -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ISSUER=TEST_ISSUER,
        JWT_AUDIENCE=TEST_AUDIENCE,
        JWT_ALLOWED_ALGORITHMS=["HS256"],
    )


# ---------------------------------------------------------------------------
# 3. Authentication Endpoint Integration Tests (PostgreSQL)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auth_me_missing_and_invalid_header(
    pg_session: Session, test_database_url: str
) -> None:
    """Missing or invalid Bearer headers are rejected while /health/live stays open."""
    app = create_app(settings=_test_settings(test_database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            live = await client.get("/health/live")
            assert live.status_code == 200

            missing = await client.get("/api/v1/auth/me")
            assert missing.status_code == 401

            bad = await client.get(
                "/api/v1/auth/me", headers={"Authorization": "Bearer invalid.token.here"}
            )
            assert bad.status_code == 401


@pytest.mark.asyncio
async def test_auth_me_resolves_active_user_and_tenant(
    pg_session: Session, test_database_url: str
) -> None:
    """Valid JWT resolves the exact active user and tenant from PostgreSQL."""
    tenant = Tenant(name="Alpha Corp", slug=f"alpha-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()
    user = User(
        tenant_id=tenant.id,
        email="alice@alpha.test",
        full_name="Alice Alpha",
        status="ACTIVE",
    )
    pg_session.add(user)
    pg_session.commit()

    token = _make_token(sub=str(user.id), tenant_id=str(tenant.id))
    app = create_app(settings=_test_settings(test_database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get(
                "/api/v1/auth/me",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200
            assert resp.json() == {
                "user_id": str(user.id),
                "tenant_id": str(tenant.id),
                "email": "alice@alpha.test",
                "full_name": "Alice Alpha",
                "tenant_name": "Alpha Corp",
                "tenant_slug": tenant.slug,
                "subject": str(user.id),
            }


@pytest.mark.asyncio
async def test_auth_rejects_nonexistent_or_inactive_user_and_tenant(
    pg_session: Session, test_database_url: str
) -> None:
    """Nonexistent user, inactive user, nonexistent tenant, and inactive tenant are rejected."""
    active_tenant = Tenant(name="Active Co", slug=f"act-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    inactive_tenant = Tenant(
        name="Suspended Co", slug=f"susp-{uuid.uuid4().hex[:8]}", status="SUSPENDED"
    )
    pg_session.add_all([active_tenant, inactive_tenant])
    pg_session.flush()

    inactive_user = User(
        tenant_id=active_tenant.id,
        email="disabled@active.test",
        full_name="Disabled User",
        status="DISABLED",
    )
    user_in_inactive_tenant = User(
        tenant_id=inactive_tenant.id,
        email="user@suspended.test",
        full_name="Suspended Tenant User",
        status="ACTIVE",
    )
    pg_session.add_all([inactive_user, user_in_inactive_tenant])
    pg_session.commit()

    app = create_app(settings=_test_settings(test_database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Nonexistent user
            tok_missing_user = _make_token(sub=str(uuid.uuid4()), tenant_id=str(active_tenant.id))
            r1 = await client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_missing_user}"}
            )
            assert r1.status_code == 401

            # Inactive user
            tok_inactive_user = _make_token(
                sub=str(inactive_user.id), tenant_id=str(active_tenant.id)
            )
            r2 = await client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_inactive_user}"}
            )
            assert r2.status_code == 403

            # Nonexistent tenant
            tok_missing_tenant = _make_token(sub=str(uuid.uuid4()), tenant_id=str(uuid.uuid4()))
            r3 = await client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_missing_tenant}"}
            )
            assert r3.status_code == 401

            # Inactive tenant
            tok_inactive_tenant = _make_token(
                sub=str(user_in_inactive_tenant.id), tenant_id=str(inactive_tenant.id)
            )
            r4 = await client.get(
                "/api/v1/auth/me", headers={"Authorization": f"Bearer {tok_inactive_tenant}"}
            )
            assert r4.status_code == 403


# ---------------------------------------------------------------------------
# 4. Cross-Tenant Isolation Tests (PostgreSQL)
# ---------------------------------------------------------------------------


def test_cross_tenant_isolation_for_vendor_user_and_agent(pg_session: Session) -> None:
    """Tenant A cannot read or modify Tenant B's User, Vendor, or Agent records."""
    tenant_a = Tenant(name="Tenant A", slug=f"ta-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    tenant_b = Tenant(name="Tenant B", slug=f"tb-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add_all([tenant_a, tenant_b])
    pg_session.flush()

    user_a = User(tenant_id=tenant_a.id, email="a@a.test", full_name="User A", status="ACTIVE")
    user_b = User(tenant_id=tenant_b.id, email="b@b.test", full_name="User B", status="ACTIVE")
    vendor_b = Vendor(tenant_id=tenant_b.id, name="Vendor B", legal_name="Vendor B LLC")
    agent_b = Agent(tenant_id=tenant_b.id, name="spend_agent", agent_type="SPEND_INTELLIGENCE")
    pg_session.add_all([user_a, user_b, vendor_b, agent_b])
    pg_session.commit()

    ctx_a = AuthenticatedContext(user_id=user_a.id, tenant_id=tenant_a.id, subject=str(user_a.id))

    vendor_repo_a = TenantScopedRepository(session=pg_session, model=Vendor, context=ctx_a)
    user_repo_a = TenantScopedRepository(session=pg_session, model=User, context=ctx_a)
    agent_repo_a = TenantScopedRepository(session=pg_session, model=Agent, context=ctx_a)

    # Tenant A cannot read Tenant B's Vendor, User, or Agent
    assert vendor_repo_a.get_by_id(vendor_b.id) is None
    assert vendor_repo_a.list_all() == []
    assert user_repo_a.get_by_id(user_b.id) is None
    assert [u.id for u in user_repo_a.list_all()] == [user_a.id]
    assert agent_repo_a.get_by_id(agent_b.id) is None
    assert agent_repo_a.list_all() == []

    # Tenant A cannot modify Tenant B's Vendor
    assert vendor_repo_a.update_fields(vendor_b.id, name="Hijacked") is None
    pg_session.refresh(vendor_b)
    assert vendor_b.name == "Vendor B"


def test_repository_overwrites_tenant_id_blocks_immutable_updates_and_validates_pagination(
    pg_session: Session,
) -> None:
    """Repository add() forces tenant_id, blocks id/tenant_id edits, and validates paging."""
    tenant_a = Tenant(name="Tenant A3", slug=f"ta3-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    tenant_b = Tenant(name="Tenant B3", slug=f"tb3-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add_all([tenant_a, tenant_b])
    pg_session.flush()
    user_a = User(tenant_id=tenant_a.id, email="a3@a.test", full_name="User A3", status="ACTIVE")
    pg_session.add(user_a)
    pg_session.commit()

    ctx_a = AuthenticatedContext(user_id=user_a.id, tenant_id=tenant_a.id, subject=str(user_a.id))
    vendor_repo_a = TenantScopedRepository(session=pg_session, model=Vendor, context=ctx_a)

    # Caller tries to sneak tenant_b.id into add() -> must be overwritten with tenant_a.id
    spoofed_vendor = Vendor(tenant_id=tenant_b.id, name="Spoofed Vendor")
    created = vendor_repo_a.add(spoofed_vendor)
    pg_session.commit()
    assert created.tenant_id == tenant_a.id

    # update_fields() must reject mutating id or tenant_id
    with pytest.raises(ValueError, match="immutable field 'tenant_id'"):
        vendor_repo_a.update_fields(created.id, tenant_id=tenant_b.id)
    with pytest.raises(ValueError, match="immutable field 'id'"):
        vendor_repo_a.update_fields(created.id, id=uuid.uuid4())

    # Pagination validation
    with pytest.raises(ValueError, match="limit must be between"):
        vendor_repo_a.list_all(limit=0)
    with pytest.raises(ValueError, match="limit must be between"):
        vendor_repo_a.list_all(limit=1001)
    with pytest.raises(ValueError, match="offset must be >= 0"):
        vendor_repo_a.list_all(offset=-1)


@pytest.mark.asyncio
async def test_client_supplied_tenant_id_cannot_override_context(
    pg_session: Session, test_database_url: str
) -> None:
    """Query params or arbitrary X-Tenant-ID headers cannot override verified tenant context."""
    tenant_a = Tenant(name="Tenant A", slug=f"ta2-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    tenant_b = Tenant(name="Tenant B", slug=f"tb2-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add_all([tenant_a, tenant_b])
    pg_session.flush()
    user_a = User(tenant_id=tenant_a.id, email="a2@a.test", full_name="User A2", status="ACTIVE")
    pg_session.add(user_a)
    pg_session.commit()

    token_a = _make_token(sub=str(user_a.id), tenant_id=str(tenant_a.id))
    app = create_app(settings=_test_settings(test_database_url))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.get(
                f"/api/v1/auth/me?tenant_id={tenant_b.id}",
                headers={
                    "Authorization": f"Bearer {token_a}",
                    "X-Tenant-ID": str(tenant_b.id),
                },
            )
            assert resp.status_code == 200
            assert resp.json()["tenant_id"] == str(tenant_a.id)
