"""Tests for Phase 7: Ed25519 Cryptographic Authorization, Verification, and Atomic Redemption."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from app.api.authorizations import get_key_management_provider
from app.core.auth import AuthenticatedContext
from app.core.config import Settings
from app.database.models import Document, DocumentPage, Tenant, User, Vendor
from app.database.models.authorization_token import (
    AuthorizationTokenRecord,
    SigningKeyRecord,
)
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.database.session import create_db_engine, create_session_factory
from app.main import create_app
from app.modules.authorization.keys import (
    InMemoryEd25519KeyProvider,
    UnconfiguredEd25519KeyProvider,
)
from app.modules.authorization.service import ApprovalService
from app.modules.authorization.token_service import (
    AuthorizationTokenError,
    AuthorizationTokenService,
)
from app.modules.authorization.tokens import (
    AuthorizationClaims,
    TokenVerificationError,
    compute_canonical_sha256,
    sign_authorization_claims,
    verify_signed_authorization_token,
)
from app.modules.policy_engine.decision_service import PolicyDecisionService
from app.modules.policy_engine.service import PolicyService
from sqlalchemy import select
from sqlalchemy.orm import Session

TEST_JWT_SECRET = "test-only-hs256-secret-key-minimum-32-bytes"
TEST_ISSUER = "s5-auth-test"
TEST_AUDIENCE = "s5-api-test"


def _make_jwt(user_id: uuid.UUID, tenant_id: uuid.UUID) -> str:
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "tenant_id": str(tenant_id),
        "iss": TEST_ISSUER,
        "aud": TEST_AUDIENCE,
        "exp": int(time.time()) + 300,
        "token_type": "access",
        "jti": str(uuid.uuid4()),
    }
    return jwt.encode(payload, TEST_JWT_SECRET, algorithm="HS256")


def _test_settings(test_database_url: str, storage_dir: Path) -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ISSUER=TEST_ISSUER,
        JWT_AUDIENCE=TEST_AUDIENCE,
        JWT_ALLOWED_ALGORITHMS=["HS256"],
        S5_DOCUMENT_STORAGE_PATH=str(storage_dir),
        S5_OCR_ENABLED=False,
    )


def _setup_tenant_decisions(pg_session: Session, prefix: str) -> dict[str, Any]:
    now = datetime.now(UTC)
    tenant = Tenant(name=f"{prefix} Co", slug=f"{prefix}-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()

    u_req = User(
        tenant_id=tenant.id,
        email=f"{prefix}-req@test.local",
        full_name="Requester",
        status="ACTIVE",
    )
    u_app = User(
        tenant_id=tenant.id,
        email=f"{prefix}-app@test.local",
        full_name="Approver",
        status="ACTIVE",
    )
    pg_session.add_all([u_req, u_app])
    vendor = Vendor(tenant_id=tenant.id, name=f"{prefix} Vendor", status="ACTIVE")
    pg_session.add(vendor)
    pg_session.flush()

    doc = Document(
        tenant_id=tenant.id,
        vendor_id=vendor.id,
        uploaded_by_user_id=u_req.id,
        original_filename="msa.pdf",
        content_type="application/pdf",
        file_size_bytes=512,
        sha256_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        storage_backend="local",
        storage_key=f"{tenant.id}/{uuid.uuid4()}.pdf",
        extraction_status="EXTRACTED",
        page_count=1,
    )
    pg_session.add(doc)
    pg_session.flush()

    page = DocumentPage(
        tenant_id=tenant.id,
        document_id=doc.id,
        page_number=1,
        extraction_method="DIRECT_TEXT",
        embedded_text="Minimum 20 seats, purchased 25 seats.",
        extracted_text="Minimum 20 seats, purchased 25 seats.",
        character_count=36,
        extraction_status="SUCCEEDED",
        quality_status="PASS",
        ocr_required=False,
        confidence_score=1.0,
        processed_at=now,
    )
    pg_session.add(page)
    pg_session.flush()

    run = ObligationExtractionRun(
        tenant_id=tenant.id,
        document_id=doc.id,
        status="COMPLETED",
        provider_name="mock",
        model_name="mock-v1",
        input_page_count=1,
        obligations_count=2,
        started_at=now,
        completed_at=now,
    )
    pg_session.add(run)
    pg_session.flush()

    ctx_req = AuthenticatedContext(user_id=u_req.id, tenant_id=tenant.id, subject=str(u_req.id))
    ctx_app = AuthenticatedContext(user_id=u_app.id, tenant_id=tenant.id, subject=str(u_app.id))
    policy_svc = PolicyService(session=pg_session, context=ctx_req)

    ob_min = ContractObligation(
        tenant_id=tenant.id,
        document_id=doc.id,
        document_page_id=page.id,
        extraction_run_id=run.id,
        obligation_type="MIN_SEAT_COMMITMENT",
        extracted_value="20 seats",
        normalized_value={"seats": 20},
        source_attribution="EXPLICIT",
        page_number=1,
        evidence_text="Minimum 20 seats",
        source_extraction_method="DIRECT_TEXT",
        confidence_score=0.98,
        validation_status="VALIDATED",
        validated_by_user_id=u_app.id,
        validated_at=now,
        extracted_at=now,
    )
    ob_cap = ContractObligation(
        tenant_id=tenant.id,
        document_id=doc.id,
        document_page_id=page.id,
        extraction_run_id=run.id,
        obligation_type="PURCHASED_SEAT_QUANTITY",
        extracted_value="25 seats",
        normalized_value={"seats": 25},
        source_attribution="EXPLICIT",
        page_number=1,
        evidence_text="purchased 25 seats",
        source_extraction_method="DIRECT_TEXT",
        confidence_score=0.98,
        validation_status="VALIDATED",
        validated_by_user_id=u_app.id,
        validated_at=now,
        extracted_at=now,
    )
    pg_session.add_all([ob_min, ob_cap])
    pg_session.commit()

    v_min = policy_svc.compile_obligation(ob_min.id)
    policy_svc.approve_version(v_min.policy_id, v_min.id)
    policy_svc.activate_version(v_min.policy_id, v_min.id)

    v_cap = policy_svc.compile_obligation(ob_cap.id)
    policy_svc.approve_version(v_cap.policy_id, v_cap.id)
    policy_svc.activate_version(v_cap.policy_id, v_cap.id)

    dec_svc = PolicyDecisionService(session=pg_session, context=ctx_req)
    d_allow = dec_svc.evaluate_action(
        actor_id="usage_agent",
        actor_type="AGENT",
        action_type="SEAT_MODIFICATION",
        vendor_id=vendor.id,
        resource_type="subscription",
        resource_id="sub-1",
        proposed_parameters={"target_seats": 22},
        context_data={"reason": "rightsize"},
    )
    d_step_up = dec_svc.evaluate_action(
        actor_id="usage_agent",
        actor_type="AGENT",
        action_type="SEAT_MODIFICATION",
        vendor_id=vendor.id,
        resource_type="subscription",
        resource_id="sub-1",
        proposed_parameters={"target_seats": 30},
        context_data={"reason": "expansion"},
    )
    d_block = dec_svc.evaluate_action(
        actor_id="usage_agent",
        actor_type="AGENT",
        action_type="SEAT_MODIFICATION",
        vendor_id=vendor.id,
        resource_type="subscription",
        resource_id="sub-1",
        proposed_parameters={"target_seats": 10},
        context_data={},
    )
    d_retrieve = dec_svc.evaluate_action(
        actor_id="usage_agent",
        actor_type="AGENT",
        action_type="SEAT_MODIFICATION",
        vendor_id=vendor.id,
        resource_type="subscription",
        resource_id="sub-1",
        proposed_parameters={},
        context_data={},
    )
    pg_session.commit()

    return {
        "tenant": tenant,
        "u_req": u_req,
        "u_app": u_app,
        "ctx_req": ctx_req,
        "ctx_app": ctx_app,
        "vendor": vendor,
        "v_cap": v_cap,
        "d_allow": d_allow,
        "d_step_up": d_step_up,
        "d_block": d_block,
        "d_retrieve": d_retrieve,
    }


@asynccontextmanager
async def _make_client(
    test_database_url: str,
    tmp_path: Path,
    key_provider: Any,
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_key_management_provider] = lambda: key_provider
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.mark.asyncio
async def test_phase7_issuance_eligibility_and_fail_closed_gates(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p7-elig")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    tok_req = _make_jwt(setup["u_req"].id, setup["tenant"].id)
    tok_app = _make_jwt(setup["u_app"].id, setup["tenant"].id)
    hdr_req = {"Authorization": f"Bearer {tok_req}"}
    hdr_app = {"Authorization": f"Bearer {tok_app}"}

    async with _make_client(test_database_url, tmp_path, provider) as client:
        # 1. ALLOW decision -> 201 ISSUED
        r_allow = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_allow"].id)},
        )
        assert r_allow.status_code == 201, r_allow.text
        allow_body = r_allow.json()
        assert allow_body["token"]["status"] == "ISSUED"
        assert allow_body["token"]["approval_id"] is None
        assert allow_body["token"]["key_id"] == "test-ed25519-k1"
        assert allow_body["signed_token"]

        # 2. BLOCK and RETRIEVE_MORE -> 422
        r_block = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_block"].id)},
        )
        assert r_block.status_code == 422

        r_ret = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_retrieve"].id)},
        )
        assert r_ret.status_code == 422

        # 3. STEP_UP without approval_id -> 422
        r_no_app = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id)},
        )
        assert r_no_app.status_code == 422

        # 4. Create approval -> PENDING cannot issue -> APPROVE -> issues 201
        r_sub = await client.post(
            "/api/v1/approvals",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id)},
        )
        assert r_sub.status_code == 201
        app_id = r_sub.json()["approval"]["id"]
        app_hash = r_sub.json()["approval"]["payload_hash"]

        r_pend = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id), "approval_id": app_id},
        )
        assert r_pend.status_code == 422

        r_ok = await client.post(
            f"/api/v1/approvals/{app_id}/approve",
            headers=hdr_app,
            json={"payload_hash": app_hash, "comment": "Approved expansion"},
        )
        assert r_ok.status_code == 200

        r_step_tok = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id), "approval_id": app_id},
        )
        assert r_step_tok.status_code == 201, r_step_tok.text
        assert r_step_tok.json()["token"]["approval_id"] == app_id

    # 5. Unconfigured provider -> 503
    async with _make_client(
        test_database_url, tmp_path, UnconfiguredEd25519KeyProvider()
    ) as unconf_client:
        r_unconf = await unconf_client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_allow"].id)},
        )
        assert r_unconf.status_code == 503


@pytest.mark.asyncio
async def test_phase7_rejected_cancelled_expired_approval_and_stale_policy(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p7-states")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    tok_req = _make_jwt(setup["u_req"].id, setup["tenant"].id)
    tok_app = _make_jwt(setup["u_app"].id, setup["tenant"].id)
    hdr_req = {"Authorization": f"Bearer {tok_req}"}
    hdr_app = {"Authorization": f"Bearer {tok_app}"}

    app_svc = ApprovalService(session=pg_session, context=setup["ctx_req"])
    dec_svc = PolicyDecisionService(session=pg_session, context=setup["ctx_req"])

    # Rejected approval cannot issue token
    d_rej = dec_svc.evaluate_action(
        actor_id="usage_agent",
        actor_type="AGENT",
        action_type="SEAT_MODIFICATION",
        vendor_id=setup["vendor"].id,
        resource_type="subscription",
        resource_id="sub-rej",
        proposed_parameters={"target_seats": 31},
        context_data={},
    )
    pg_session.commit()

    async with _make_client(test_database_url, tmp_path, provider) as client:
        r_sub_rej = await client.post(
            "/api/v1/approvals", headers=hdr_req, json={"decision_id": str(d_rej.id)}
        )
        assert r_sub_rej.status_code == 201
        rej_id = r_sub_rej.json()["approval"]["id"]
        await client.post(
            f"/api/v1/approvals/{rej_id}/reject",
            headers=hdr_app,
            json={"comment": "Denied"},
        )
        r_iss_rej = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(d_rej.id), "approval_id": rej_id},
        )
        assert r_iss_rej.status_code == 422

        # Cancelled approval cannot issue token
        d_can = dec_svc.evaluate_action(
            actor_id="usage_agent",
            actor_type="AGENT",
            action_type="SEAT_MODIFICATION",
            vendor_id=setup["vendor"].id,
            resource_type="subscription",
            resource_id="sub-can",
            proposed_parameters={"target_seats": 32},
            context_data={},
        )
        pg_session.commit()
        r_sub_can = await client.post(
            "/api/v1/approvals", headers=hdr_req, json={"decision_id": str(d_can.id)}
        )
        can_id = r_sub_can.json()["approval"]["id"]
        await client.post(
            f"/api/v1/approvals/{can_id}/cancel",
            headers=hdr_req,
            json={"comment": "Withdrawn"},
        )
        r_iss_can = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(d_can.id), "approval_id": can_id},
        )
        assert r_iss_can.status_code == 422

        # Expired approval cannot issue token
        a_exp, _ = app_svc.create_approval_request(
            decision_id=setup["d_step_up"].id,
        )
        a_exp.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        pg_session.commit()
        r_iss_exp = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id), "approval_id": str(a_exp.id)},
        )
        assert r_iss_exp.status_code == 422

        # Issue token while policy is active, then deactivate policy -> 409 on verify/redeem/issue
        r_pre_stale = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_allow"].id)},
        )
        assert r_pre_stale.status_code == 201
        pre_stale_signed = r_pre_stale.json()["signed_token"]

        policy_svc = PolicyService(session=pg_session, context=setup["ctx_req"])
        policy_svc.deactivate_policy(setup["v_cap"].policy_id)
        pg_session.commit()

        stale_check_body = {
            "signed_token": pre_stale_signed,
            "expected_actor_id": "usage_agent",
            "expected_action_type": "SEAT_MODIFICATION",
            "expected_vendor_id": str(setup["vendor"].id),
            "expected_resource_type": "subscription",
            "expected_resource_id": "sub-1",
            "expected_payload": {"target_seats": 22},
        }
        r_ver_stale = await client.post(
            "/api/v1/authorizations/tokens/verify",
            headers=hdr_req,
            json=stale_check_body,
        )
        assert r_ver_stale.status_code == 409

        r_red_stale = await client.post(
            "/api/v1/authorizations/tokens/redeem",
            headers=hdr_req,
            json=stale_check_body,
        )
        assert r_red_stale.status_code == 409

        r_stale = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_allow"].id)},
        )
        assert r_stale.status_code == 409


@pytest.mark.asyncio
async def test_phase7_verify_tamper_scope_rotation_revocation_and_expiry(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p7-ver")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    tok_req = _make_jwt(setup["u_req"].id, setup["tenant"].id)
    hdr_req = {"Authorization": f"Bearer {tok_req}"}

    async with _make_client(test_database_url, tmp_path, provider) as client:
        r_iss = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_allow"].id)},
        )
        assert r_iss.status_code == 201
        signed_k1 = r_iss.json()["signed_token"]
        auth_id_k1 = r_iss.json()["token"]["authorization_id"]

        valid_verify_body = {
            "signed_token": signed_k1,
            "expected_actor_id": "usage_agent",
            "expected_action_type": "SEAT_MODIFICATION",
            "expected_vendor_id": str(setup["vendor"].id),
            "expected_resource_type": "subscription",
            "expected_resource_id": "sub-1",
            "expected_payload": {"target_seats": 22},
        }
        r_ok = await client.post(
            "/api/v1/authorizations/tokens/verify", headers=hdr_req, json=valid_verify_body
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["valid"] is True

        # Payload tampering -> 403
        tampered_payload = {**valid_verify_body, "expected_payload": {"target_seats": 99}}
        r_tamper = await client.post(
            "/api/v1/authorizations/tokens/verify", headers=hdr_req, json=tampered_payload
        )
        assert r_tamper.status_code == 403

        # Signature tampering -> 403
        parts = signed_k1.split(".")
        bad_sig = parts[1][:-4] + ("AAAA" if parts[1][-4:] != "AAAA" else "BBBB")
        r_bad_sig = await client.post(
            "/api/v1/authorizations/tokens/verify",
            headers=hdr_req,
            json={**valid_verify_body, "signed_token": f"{parts[0]}.{bad_sig}"},
        )
        assert r_bad_sig.status_code == 403

        # Scope mismatches -> 403
        for field, bad_val in [
            ("expected_actor_id", "other_agent"),
            ("expected_action_type", "RENEWAL_NOTICE"),
            ("expected_vendor_id", str(uuid.uuid4())),
            ("expected_resource_type", "contract"),
            ("expected_resource_id", "sub-999"),
        ]:
            r_scope = await client.post(
                "/api/v1/authorizations/tokens/verify",
                headers=hdr_req,
                json={**valid_verify_body, field: bad_val},
            )
            assert r_scope.status_code == 403, f"Expected 403 for {field}"

        # Key rotation: rotate to k2, k1 still verifies, new token uses k2
        provider.rotate_key("test-ed25519-k2")
        r_k1_after_rot = await client.post(
            "/api/v1/authorizations/tokens/verify", headers=hdr_req, json=valid_verify_body
        )
        assert r_k1_after_rot.status_code == 200

        r_iss_k2 = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_allow"].id)},
        )
        assert r_iss_k2.status_code == 201
        assert r_iss_k2.json()["token"]["key_id"] == "test-ed25519-k2"

        r_keys = await client.get("/api/v1/authorizations/keys", headers=hdr_req)
        assert r_keys.status_code == 200
        key_ids = {k["key_id"] for k in r_keys.json()["keys"]}
        assert {"test-ed25519-k1", "test-ed25519-k2"} <= key_ids
        assert "PRIVATE KEY" not in r_keys.text

        # Get metadata endpoint
        r_meta = await client.get(f"/api/v1/authorizations/tokens/{auth_id_k1}", headers=hdr_req)
        assert r_meta.status_code == 200
        assert r_meta.json()["authorization_id"] == auth_id_k1

        # Revoke k1 -> k1 token fails verification
        provider.revoke_key("test-ed25519-k1")
        r_revoked = await client.post(
            "/api/v1/authorizations/tokens/verify", headers=hdr_req, json=valid_verify_body
        )
        assert r_revoked.status_code == 403

    # Direct expired claims verification -> TokenVerificationError
    now = datetime.now(UTC)
    expired_claims = AuthorizationClaims(
        authorization_id=uuid.uuid4(),
        tenant_id=setup["tenant"].id,
        decision_id=setup["d_allow"].id,
        approval_id=None,
        actor_id="usage_agent",
        action_type="SEAT_MODIFICATION",
        vendor_id=setup["vendor"].id,
        resource_type="subscription",
        resource_id="sub-1",
        payload_hash=compute_canonical_sha256({"target_seats": 22}),
        context_hash=compute_canonical_sha256({}),
        key_id="test-ed25519-k2",
        issued_at=now - timedelta(minutes=5),
        expires_at=now - timedelta(seconds=10),
        nonce="expired-nonce",
    )
    signed_exp = sign_authorization_claims(
        claims=expired_claims,
        private_key=provider.get_active_signing_key()[1],
    )
    with pytest.raises(TokenVerificationError) as exc_info:
        verify_signed_authorization_token(
            signed_token=signed_exp,
            key_provider=provider,
            now=now,
        )
    assert exc_info.value.code == "TOKEN_EXPIRED"


@pytest.mark.asyncio
async def test_phase7_single_use_redemption_and_concurrent_replay(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p7-redeem")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    tok_req = _make_jwt(setup["u_req"].id, setup["tenant"].id)
    tok_app = _make_jwt(setup["u_app"].id, setup["tenant"].id)
    hdr_req = {"Authorization": f"Bearer {tok_req}"}
    hdr_app = {"Authorization": f"Bearer {tok_app}"}

    async with _make_client(test_database_url, tmp_path, provider) as client:
        # Step-up approval + token
        r_sub = await client.post(
            "/api/v1/approvals",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id)},
        )
        app_id = r_sub.json()["approval"]["id"]
        app_hash = r_sub.json()["approval"]["payload_hash"]
        await client.post(
            f"/api/v1/approvals/{app_id}/approve",
            headers=hdr_app,
            json={"payload_hash": app_hash, "comment": "ok"},
        )
        r_iss = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id), "approval_id": app_id},
        )
        assert r_iss.status_code == 201
        signed = r_iss.json()["signed_token"]

        redeem_body = {
            "signed_token": signed,
            "expected_actor_id": "usage_agent",
            "expected_action_type": "SEAT_MODIFICATION",
            "expected_vendor_id": str(setup["vendor"].id),
            "expected_resource_type": "subscription",
            "expected_resource_id": "sub-1",
            "expected_payload": {"target_seats": 30},
        }
        r_red1 = await client.post(
            "/api/v1/authorizations/tokens/redeem", headers=hdr_req, json=redeem_body
        )
        assert r_red1.status_code == 200
        assert r_red1.json()["token"]["status"] == "REDEEMED"
        assert r_red1.json()["token"]["redeemed_at"] is not None

        # Replay redeem -> 403
        r_red2 = await client.post(
            "/api/v1/authorizations/tokens/redeem", headers=hdr_req, json=redeem_body
        )
        assert r_red2.status_code == 403

        # Verify after redeem -> 403
        r_ver_after = await client.post(
            "/api/v1/authorizations/tokens/verify", headers=hdr_req, json=redeem_body
        )
        assert r_ver_after.status_code == 403

        # Second token for already-redeemed approval -> 409
        r_iss_dup = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id), "approval_id": app_id},
        )
        assert r_iss_dup.status_code == 409

    # Concurrent atomic redemption test across two independent DB sessions
    svc_main = AuthorizationTokenService(
        session=pg_session, context=setup["ctx_req"], key_provider=provider
    )
    _, concurrent_signed = svc_main.issue_token(decision_id=setup["d_allow"].id)
    pg_session.commit()

    session_factory = create_session_factory(create_db_engine(test_database_url))

    def _attempt_redeem() -> str:
        with session_factory() as s:
            svc = AuthorizationTokenService(
                session=s, context=setup["ctx_req"], key_provider=provider
            )
            try:
                rec = svc.redeem_token(
                    signed_token=concurrent_signed,
                    expected_actor_id="usage_agent",
                    expected_action_type="SEAT_MODIFICATION",
                    expected_vendor_id=setup["vendor"].id,
                    expected_resource_type="subscription",
                    expected_resource_id="sub-1",
                    expected_payload={"target_seats": 22},
                )
                s.commit()
                return f"OK:{rec.status}"
            except AuthorizationTokenError as exc:
                s.rollback()
                return f"ERR:{exc.status_code}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: _attempt_redeem(), range(2)))

    assert sorted(results) == ["ERR:403", "OK:REDEEMED"]


@pytest.mark.asyncio
async def test_phase7_tenant_isolation_and_no_private_keys_in_db(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup_a = _setup_tenant_decisions(pg_session, "p7-ta")
    setup_b = _setup_tenant_decisions(pg_session, "p7-tb")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    hdr_a = {"Authorization": f"Bearer {_make_jwt(setup_a['u_req'].id, setup_a['tenant'].id)}"}
    hdr_b = {"Authorization": f"Bearer {_make_jwt(setup_b['u_req'].id, setup_b['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path, provider) as client:
        # Unauthenticated -> 401
        r_unauth = await client.post(
            "/api/v1/authorizations/tokens",
            json={"decision_id": str(setup_a["d_allow"].id)},
        )
        assert r_unauth.status_code == 401

        # Tenant A issues token
        r_iss = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_a,
            json={"decision_id": str(setup_a["d_allow"].id)},
        )
        assert r_iss.status_code == 201
        signed_a = r_iss.json()["signed_token"]
        auth_id_a = r_iss.json()["token"]["authorization_id"]

        # Tenant B cannot issue from Tenant A decision -> 404
        r_cross_iss = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_b,
            json={"decision_id": str(setup_a["d_allow"].id)},
        )
        assert r_cross_iss.status_code == 404

        # Tenant B cannot read Tenant A token metadata -> 404
        r_cross_get = await client.get(f"/api/v1/authorizations/tokens/{auth_id_a}", headers=hdr_b)
        assert r_cross_get.status_code == 404

        # Tenant B cannot verify or redeem Tenant A token -> 403
        verify_body = {
            "signed_token": signed_a,
            "expected_actor_id": "usage_agent",
            "expected_action_type": "SEAT_MODIFICATION",
            "expected_vendor_id": str(setup_a["vendor"].id),
            "expected_resource_type": "subscription",
            "expected_resource_id": "sub-1",
            "expected_payload": {"target_seats": 22},
        }
        r_cross_ver = await client.post(
            "/api/v1/authorizations/tokens/verify", headers=hdr_b, json=verify_body
        )
        assert r_cross_ver.status_code == 403

        r_cross_red = await client.post(
            "/api/v1/authorizations/tokens/redeem", headers=hdr_b, json=verify_body
        )
        assert r_cross_red.status_code == 403

    # Verify database stores no private keys or raw signed tokens
    signing_rows = pg_session.execute(select(SigningKeyRecord)).scalars().all()
    assert signing_rows
    for srow in signing_rows:
        assert "PUBLIC KEY" in srow.public_key_pem
        assert "PRIVATE KEY" not in srow.public_key_pem

    tok_rows = pg_session.execute(select(AuthorizationTokenRecord)).scalars().all()
    assert tok_rows
    for trow in tok_rows:
        assert signed_a not in str(trow.__dict__)
