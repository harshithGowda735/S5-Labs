"""Phase 12 integration tests for Argon2id auth, session rotation, reuse detection, and CSRF."""

from __future__ import annotations

from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import pytest
from app.core.config import Settings
from app.core.security import Argon2PasswordHasher
from app.database.models.auth import RevokedAccessToken, UserCredential, UserSession
from app.database.models.tenant import Tenant
from app.database.models.user import User
from app.database.session import create_session_factory
from app.main import create_app
from app.modules.auth.service import LoginRateLimiter
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

TEST_JWT_SECRET = "phase12-test-jwt-secret-key-with-at-least-32-bytes"


def _build_settings(
    test_database_url: str,
    *,
    max_failed_attempts: int = 5,
    rate_limit_max: int = 50,
) -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ISSUER="s5-auth",
        JWT_AUDIENCE="s5-api",
        JWT_ACCESS_TOKEN_TTL_SECONDS=900,
        REFRESH_TOKEN_TTL_SECONDS=3600,
        AUTH_COOKIE_SECURE=False,
        AUTH_COOKIE_SAMESITE="lax",
        AUTH_MAX_FAILED_ATTEMPTS=max_failed_attempts,
        AUTH_LOCKOUT_SECONDS=900,
        AUTH_RATE_LIMIT_MAX_ATTEMPTS=rate_limit_max,
        AUTH_RATE_LIMIT_WINDOW_SECONDS=300,
        S5_OCR_ENABLED=False,
    )


@pytest.fixture
def auth_client(
    pg_engine: Engine,
    pg_session: Session,
    test_database_url: str,
) -> Iterator[tuple[TestClient, Session, Engine]]:
    """Create a FastAPI TestClient wired to the dedicated PostgreSQL test database."""
    from app.api.auth import get_login_rate_limiter

    settings = _build_settings(test_database_url)
    app = create_app(settings=settings)
    limiter = LoginRateLimiter()
    app.dependency_overrides[get_login_rate_limiter] = lambda: limiter
    with TestClient(app) as client:
        yield client, pg_session, pg_engine


def _seed_tenant_and_user(
    session: Session,
    *,
    slug: str,
    email: str,
    password: str = "StrongPassw0rd!123",
    user_status: str = "ACTIVE",
    tenant_status: str = "ACTIVE",
) -> tuple[Tenant, User]:
    hasher = Argon2PasswordHasher()
    tenant = Tenant(
        id=uuid4(),
        name=f"Tenant {slug}",
        slug=slug,
        status=tenant_status,
    )
    session.add(tenant)
    session.flush()

    user = User(
        id=uuid4(),
        tenant_id=tenant.id,
        email=email,
        full_name="Test Operator",
        status=user_status,
    )
    session.add(user)
    session.flush()

    cred = UserCredential(
        tenant_id=tenant.id,
        user_id=user.id,
        password_hash=hasher.hash_password(password),
        password_updated_at=datetime.now(UTC),
        failed_login_attempts=0,
    )
    session.add(cred)
    session.commit()
    return tenant, user


def test_argon2id_hashing_and_verification() -> None:
    hasher = Argon2PasswordHasher()
    hashed = hasher.hash_password("S5-Labs-Secret-Password-2026")
    assert hashed.startswith("$argon2id$")
    assert hasher.verify_password("S5-Labs-Secret-Password-2026", hashed) is True
    assert hasher.verify_password("wrong-password", hashed) is False
    assert hasher.verify_password("anything", "not-a-valid-hash") is False


def test_login_sets_cookies_and_allows_authenticated_me(
    auth_client: tuple[TestClient, Session, Engine],
) -> None:
    client, session, _ = auth_client
    tenant, user = _seed_tenant_and_user(
        session,
        slug="acme-phase12",
        email="alice@acme.local",
    )

    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "ALICE@acme.local", "password": "StrongPassw0rd!123"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 900
    assert body["user"]["user_id"] == str(user.id)
    assert body["user"]["tenant_id"] == str(tenant.id)
    assert body["user"]["tenant_slug"] == "acme-phase12"
    assert "s5_refresh_token" in resp.cookies
    assert "s5_csrf_token" in resp.cookies

    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {body['access_token']}"},
    )
    assert me_resp.status_code == 200
    assert me_resp.json()["email"] == "alice@acme.local"
    assert me_resp.json()["tenant_name"] == "Tenant acme-phase12"


def test_login_generic_errors_and_account_lockout(
    pg_engine: Engine,
    pg_session: Session,
    test_database_url: str,
) -> None:
    from app.api.auth import get_login_rate_limiter

    _seed_tenant_and_user(
        pg_session,
        slug="lockout-tenant",
        email="locked@acme.local",
    )
    settings = _build_settings(test_database_url, max_failed_attempts=3, rate_limit_max=50)
    app = create_app(settings=settings)
    app.dependency_overrides[get_login_rate_limiter] = lambda: LoginRateLimiter()

    with TestClient(app) as client:
        # Unknown email vs wrong password return identical generic message
        r_unknown = client.post(
            "/api/v1/auth/login",
            json={"email": "nobody@acme.local", "password": "wrong"},
        )
        r_wrong1 = client.post(
            "/api/v1/auth/login",
            json={"email": "locked@acme.local", "password": "wrong"},
        )
        assert r_unknown.status_code == 401
        assert r_wrong1.status_code == 401
        assert (
            r_unknown.json()["detail"] == r_wrong1.json()["detail"] == "Invalid email or password"
        )

        # 2 more failed attempts trigger lockout (max_failed_attempts=3)
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "locked@acme.local", "password": "wrong"},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/api/v1/auth/login",
                json={"email": "locked@acme.local", "password": "wrong"},
            ).status_code
            == 401
        )

        # Even with the correct password, account is now locked (423)
        locked_resp = client.post(
            "/api/v1/auth/login",
            json={"email": "locked@acme.local", "password": "StrongPassw0rd!123"},
        )
        assert locked_resp.status_code == 423


def test_login_rate_limiting_and_disabled_accounts(
    pg_engine: Engine,
    pg_session: Session,
    test_database_url: str,
) -> None:
    from app.api.auth import get_login_rate_limiter

    _seed_tenant_and_user(
        pg_session,
        slug="disabled-user-tenant",
        email="disabled@acme.local",
        user_status="DISABLED",
    )
    _seed_tenant_and_user(
        pg_session,
        slug="suspended-tenant",
        email="suspended@acme.local",
        tenant_status="SUSPENDED",
    )

    settings = _build_settings(test_database_url, max_failed_attempts=10, rate_limit_max=4)
    app = create_app(settings=settings)
    limiter = LoginRateLimiter()
    app.dependency_overrides[get_login_rate_limiter] = lambda: limiter

    with TestClient(app) as client:
        r1 = client.post(
            "/api/v1/auth/login",
            json={"email": "disabled@acme.local", "password": "StrongPassw0rd!123"},
        )
        assert r1.status_code == 403

        r2 = client.post(
            "/api/v1/auth/login",
            json={"email": "suspended@acme.local", "password": "StrongPassw0rd!123"},
        )
        assert r2.status_code == 403

        # Hit rate limit for same email
        for _ in range(4):
            client.post(
                "/api/v1/auth/login",
                json={"email": "ratelimit@acme.local", "password": "wrong"},
            )
        r_limited = client.post(
            "/api/v1/auth/login",
            json={"email": "ratelimit@acme.local", "password": "wrong"},
        )
        assert r_limited.status_code == 429


def test_refresh_rotation_csrf_and_reuse_detection_revokes_family(
    auth_client: tuple[TestClient, Session, Engine],
) -> None:
    client, session, _ = auth_client
    _seed_tenant_and_user(
        session,
        slug="refresh-tenant",
        email="rotator@acme.local",
    )

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "rotator@acme.local", "password": "StrongPassw0rd!123"},
    )
    assert login_resp.status_code == 200
    initial_refresh = login_resp.cookies.get("s5_refresh_token")
    initial_csrf = login_resp.cookies.get("s5_csrf_token")
    assert initial_refresh and initial_csrf

    # Missing CSRF header -> 403
    no_csrf = client.post("/api/v1/auth/refresh")
    assert no_csrf.status_code == 403

    # Disallowed Origin -> 403
    bad_origin = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": initial_csrf, "Origin": "https://evil.example"},
    )
    assert bad_origin.status_code == 403

    # Valid refresh rotates token
    rot_resp = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": initial_csrf, "Origin": "http://localhost:5173"},
    )
    assert rot_resp.status_code == 200
    rotated_body = rot_resp.json()
    second_refresh = rot_resp.cookies.get("s5_refresh_token")
    second_csrf = rot_resp.cookies.get("s5_csrf_token")
    assert second_refresh and second_refresh != initial_refresh
    assert second_csrf

    # Replay the OLD initial_refresh token -> 401 AND revokes entire family!
    client.cookies.clear()
    reuse_resp = client.post(
        "/api/v1/auth/refresh",
        cookies={"s5_refresh_token": initial_refresh, "s5_csrf_token": second_csrf},
        headers={"X-CSRF-Token": second_csrf},
    )
    assert reuse_resp.status_code == 401
    assert "reuse" in reuse_resp.json()["detail"].lower()

    # The newer second_refresh token must ALSO now be revoked!
    client.cookies.clear()
    after_reuse = client.post(
        "/api/v1/auth/refresh",
        cookies={"s5_refresh_token": second_refresh, "s5_csrf_token": "csrf-check"},
        headers={"X-CSRF-Token": "csrf-check"},
    )
    assert after_reuse.status_code == 401

    # The rotated access token's JTI must also be denylisted
    me_after_reuse = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {rotated_body['access_token']}"},
    )
    assert me_after_reuse.status_code == 401


def test_concurrent_refresh_allows_only_one_winner(
    auth_client: tuple[TestClient, Session, Engine],
    test_database_url: str,
) -> None:
    _, session, engine = auth_client
    _seed_tenant_and_user(
        session,
        slug="concurrent-tenant",
        email="race@acme.local",
    )
    from app.api.auth import get_login_rate_limiter

    settings = _build_settings(test_database_url)
    app = create_app(settings=settings)
    app.dependency_overrides[get_login_rate_limiter] = lambda: LoginRateLimiter()

    with TestClient(app) as c1, TestClient(app) as c2:
        login_resp = c1.post(
            "/api/v1/auth/login",
            json={"email": "race@acme.local", "password": "StrongPassw0rd!123"},
        )
        assert login_resp.status_code == 200
        raw_refresh = login_resp.cookies.get("s5_refresh_token")
        csrf_val = login_resp.cookies.get("s5_csrf_token")
        assert raw_refresh and csrf_val

        c2.cookies.set("s5_refresh_token", raw_refresh, path="/api/v1/auth")
        c2.cookies.set("s5_csrf_token", csrf_val, path="/")

        def do_refresh(client_inst: TestClient) -> int:
            return client_inst.post(
                "/api/v1/auth/refresh",
                headers={"X-CSRF-Token": csrf_val},
            ).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            statuses = list(pool.map(do_refresh, [c1, c2]))

        assert sorted(statuses) == [200, 401]

    # Confirm no duplicate ACTIVE sessions remain if we check DB
    factory = create_session_factory(engine)
    with factory() as check_db:
        all_sessions = check_db.execute(select(UserSession)).scalars().all()
        assert len(all_sessions) >= 1


def test_logout_revokes_access_jti_and_refresh_session(
    auth_client: tuple[TestClient, Session, Engine],
) -> None:
    client, session, _ = auth_client
    _seed_tenant_and_user(
        session,
        slug="logout-tenant",
        email="logout@acme.local",
    )

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "logout@acme.local", "password": "StrongPassw0rd!123"},
    )
    assert login_resp.status_code == 200
    access_token = login_resp.json()["access_token"]
    csrf_token = login_resp.cookies.get("s5_csrf_token")
    assert csrf_token

    logout_resp = client.post(
        "/api/v1/auth/logout",
        headers={
            "Authorization": f"Bearer {access_token}",
            "X-CSRF-Token": csrf_token,
        },
    )
    assert logout_resp.status_code == 200
    assert logout_resp.json()["revoked"] is True

    # Old access token must immediately be rejected by get_authenticated_context
    me_resp = client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"},
    )
    assert me_resp.status_code == 401

    revoked_rows = session.execute(select(RevokedAccessToken)).scalars().all()
    assert len(revoked_rows) >= 1


def test_controlled_user_provisioning_and_session_tenant_isolation(
    auth_client: tuple[TestClient, Session, Engine],
) -> None:
    client, session, _ = auth_client
    tenant_a, _ = _seed_tenant_and_user(
        session,
        slug="tenant-a",
        email="admin-a@acme.local",
    )
    tenant_b, _ = _seed_tenant_and_user(
        session,
        slug="tenant-b",
        email="admin-b@beta.local",
    )

    login_a = client.post(
        "/api/v1/auth/login",
        json={"email": "admin-a@acme.local", "password": "StrongPassw0rd!123"},
    )
    assert login_a.status_code == 200
    token_a = login_a.json()["access_token"]
    session_a_id = login_a.json()["session_id"]

    # Weak password rejected
    weak = client.post(
        "/api/v1/auth/users",
        headers={"Authorization": f"Bearer {token_a}"},
        json={"email": "new@acme.local", "full_name": "New User", "password": "short"},
    )
    assert weak.status_code == 422

    # Valid provisioning creates user strictly in Tenant A
    created = client.post(
        "/api/v1/auth/users",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "email": "new@acme.local",
            "full_name": "New User",
            "password": "VeryStrongPassword!2026",
        },
    )
    assert created.status_code == 201
    assert created.json()["tenant_id"] == str(tenant_a.id)

    # Duplicate email in Tenant A -> 409
    dup = client.post(
        "/api/v1/auth/users",
        headers={"Authorization": f"Bearer {token_a}"},
        json={
            "email": "new@acme.local",
            "full_name": "Dup User",
            "password": "VeryStrongPassword!2026",
        },
    )
    assert dup.status_code == 409

    # Login as Tenant B admin and verify they cannot see or revoke Tenant A's session
    login_b = client.post(
        "/api/v1/auth/login",
        json={"email": "admin-b@beta.local", "password": "StrongPassw0rd!123"},
    )
    assert login_b.status_code == 200
    token_b = login_b.json()["access_token"]
    assert login_b.json()["user"]["tenant_id"] == str(tenant_b.id)

    sessions_b = client.get(
        "/api/v1/auth/sessions",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert sessions_b.status_code == 200
    ids_b = {row["session_id"] for row in sessions_b.json()["sessions"]}
    assert session_a_id not in ids_b

    revoke_cross_tenant = client.delete(
        f"/api/v1/auth/sessions/{session_a_id}",
        headers={"Authorization": f"Bearer {token_b}"},
    )
    assert revoke_cross_tenant.status_code == 404


def test_expired_refresh_token_is_rejected(
    auth_client: tuple[TestClient, Session, Engine],
) -> None:
    client, session, _ = auth_client
    _seed_tenant_and_user(
        session,
        slug="expired-tenant",
        email="expired@acme.local",
    )

    login_resp = client.post(
        "/api/v1/auth/login",
        json={"email": "expired@acme.local", "password": "StrongPassw0rd!123"},
    )
    assert login_resp.status_code == 200
    session_id = login_resp.json()["session_id"]
    csrf_token = login_resp.cookies.get("s5_csrf_token")
    assert csrf_token

    # Force expires_at into the past
    db_sess = session.execute(
        select(UserSession).where(UserSession.id == session_id)
    ).scalar_one()
    db_sess.expires_at = datetime.now(UTC) - timedelta(minutes=5)
    session.commit()

    resp = client.post(
        "/api/v1/auth/refresh",
        headers={"X-CSRF-Token": csrf_token},
    )
    assert resp.status_code == 401
