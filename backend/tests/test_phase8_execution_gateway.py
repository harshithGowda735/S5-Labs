"""Tests for Phase 8: Secure Execution Gateway, Idempotency, Adapters, and Verification."""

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
from app.api.executions import get_adapter_registry
from app.core.auth import AuthenticatedContext
from app.core.config import Settings
from app.database.models import Document, DocumentPage, Tenant, User, Vendor
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.database.session import create_db_engine, create_session_factory
from app.main import create_app
from app.modules.authorization.keys import InMemoryEd25519KeyProvider
from app.modules.authorization.token_service import AuthorizationTokenService
from app.modules.authorization.tokens import (
    AuthorizationClaims,
    compute_canonical_sha256,
    sign_authorization_claims,
)
from app.modules.execution_gateway.adapters import (
    AdapterRegistry,
    DeterministicMockAdapter,
)
from app.modules.execution_gateway.service import (
    ExecutionGatewayError,
    ExecutionGatewayService,
)
from app.modules.policy_engine.decision_service import PolicyDecisionService
from app.modules.policy_engine.service import PolicyService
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
        resource_id="sub-2",
        proposed_parameters={"target_seats": 30},
        context_data={"reason": "expansion"},
    )
    pg_session.commit()

    return {
        "tenant": tenant,
        "u_req": u_req,
        "u_app": u_app,
        "ctx_req": ctx_req,
        "vendor": vendor,
        "v_cap": v_cap,
        "d_allow": d_allow,
        "d_step_up": d_step_up,
    }


@asynccontextmanager
async def _make_client(
    test_database_url: str,
    tmp_path: Path,
    key_provider: Any,
    adapter_registry: AdapterRegistry,
) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_key_management_provider] = lambda: key_provider
    app.dependency_overrides[get_adapter_registry] = lambda: adapter_registry
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.mark.asyncio
async def test_phase8_allow_and_step_up_executions_with_verification(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p8-ok")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    adapter = DeterministicMockAdapter()
    registry = AdapterRegistry([adapter])

    hdr_req = {"Authorization": f"Bearer {_make_jwt(setup['u_req'].id, setup['tenant'].id)}"}
    hdr_app = {"Authorization": f"Bearer {_make_jwt(setup['u_app'].id, setup['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path, provider, registry) as client:
        # 1. ALLOW flow: issue token -> execute -> SUCCEEDED + PROVEN
        r_tok = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_allow"].id)},
        )
        assert r_tok.status_code == 201
        signed_allow = r_tok.json()["signed_token"]

        exec_body = {
            "signed_token": signed_allow,
            "actor_id": "usage_agent",
            "action_type": "SEAT_MODIFICATION",
            "vendor_id": str(setup["vendor"].id),
            "resource_type": "subscription",
            "resource_id": "sub-1",
            "payload": {"target_seats": 22},
            "context_data": {"reason": "rightsize"},
        }
        r_exec = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "idem-allow-1"},
            json=exec_body,
        )
        assert r_exec.status_code == 201, r_exec.text
        ex = r_exec.json()
        assert ex["status"] == "SUCCEEDED"
        assert ex["verification_status"] == "PROVEN"
        assert ex["adapter_name"] == "deterministic_mock_adapter"
        assert ex["external_reference"].startswith("mock-ref-")
        assert adapter.execute_call_count == 1

        # Detail + events
        r_det = await client.get(f"/api/v1/executions/{ex['id']}", headers=hdr_req)
        assert r_det.status_code == 200
        ev_types = [e["event_type"] for e in r_det.json()["events"]]
        assert ev_types == ["CREATED", "RUNNING", "SUCCEEDED", "VERIFIED"]

        # Verification history
        r_ver = await client.get(f"/api/v1/executions/{ex['id']}/verification", headers=hdr_req)
        assert r_ver.status_code == 200
        assert r_ver.json()["verification_status"] == "PROVEN"
        assert len(r_ver.json()["records"]) == 1

        # 2. STEP_UP flow: create approval -> approve -> issue token -> execute
        r_app_req = await client.post(
            "/api/v1/approvals",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id)},
        )
        assert r_app_req.status_code == 201
        app_id = r_app_req.json()["approval"]["id"]
        app_hash = r_app_req.json()["approval"]["payload_hash"]

        r_app_ok = await client.post(
            f"/api/v1/approvals/{app_id}/approve",
            headers=hdr_app,
            json={"payload_hash": app_hash, "comment": "Approved"},
        )
        assert r_app_ok.status_code == 200

        r_tok_step = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id), "approval_id": app_id},
        )
        assert r_tok_step.status_code == 201
        signed_step = r_tok_step.json()["signed_token"]

        r_exec_step = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "idem-step-1"},
            json={
                "signed_token": signed_step,
                "actor_id": "usage_agent",
                "action_type": "SEAT_MODIFICATION",
                "vendor_id": str(setup["vendor"].id),
                "resource_type": "subscription",
                "resource_id": "sub-2",
                "payload": {"target_seats": 30},
                "context_data": {"reason": "expansion"},
            },
        )
        assert r_exec_step.status_code == 201
        assert r_exec_step.json()["approval_id"] == app_id
        assert r_exec_step.json()["status"] == "SUCCEEDED"
        assert r_exec_step.json()["verification_status"] == "PROVEN"

        # List endpoint
        r_list = await client.get("/api/v1/executions", headers=hdr_req)
        assert r_list.status_code == 200
        assert r_list.json()["total"] == 2


@pytest.mark.asyncio
async def test_phase8_rejects_invalid_expired_tampered_scope_and_replay(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p8-sec")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    adapter = DeterministicMockAdapter()
    registry = AdapterRegistry([adapter])
    hdr_req = {"Authorization": f"Bearer {_make_jwt(setup['u_req'].id, setup['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path, provider, registry) as client:
        r_tok = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_allow"].id)},
        )
        assert r_tok.status_code == 201
        signed = r_tok.json()["signed_token"]

        valid_body = {
            "signed_token": signed,
            "actor_id": "usage_agent",
            "action_type": "SEAT_MODIFICATION",
            "vendor_id": str(setup["vendor"].id),
            "resource_type": "subscription",
            "resource_id": "sub-1",
            "payload": {"target_seats": 22},
            "context_data": {"reason": "rightsize"},
        }

        # Missing Idempotency-Key -> 422
        r_no_idem = await client.post("/api/v1/executions", headers=hdr_req, json=valid_body)
        assert r_no_idem.status_code == 422

        # Tampered signature -> 403
        parts = signed.split(".")
        bad_sig = parts[1][:-4] + ("AAAA" if parts[1][-4:] != "AAAA" else "BBBB")
        r_bad_sig = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "k-bad-sig"},
            json={**valid_body, "signed_token": f"{parts[0]}.{bad_sig}"},
        )
        assert r_bad_sig.status_code == 403

        # Payload tampering -> 403
        r_tamper_p = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "k-tamper-p"},
            json={**valid_body, "payload": {"target_seats": 99}},
        )
        assert r_tamper_p.status_code == 403

        # Context tampering -> 403
        r_tamper_c = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "k-tamper-c"},
            json={**valid_body, "context_data": {"reason": "tampered"}},
        )
        assert r_tamper_c.status_code == 403

        # Scope mismatches -> 403
        for field, bad_val in [
            ("actor_id", "evil_agent"),
            ("vendor_id", str(uuid.uuid4())),
            ("resource_type", "contract"),
            ("resource_id", "sub-999"),
        ]:
            r_scope = await client.post(
                "/api/v1/executions",
                headers={**hdr_req, "Idempotency-Key": f"k-scope-{field}"},
                json={**valid_body, field: bad_val},
            )
            assert r_scope.status_code == 403

        # Expired token -> 403
        now = datetime.now(UTC)
        exp_claims = AuthorizationClaims(
            authorization_id=uuid.uuid4(),
            tenant_id=setup["tenant"].id,
            actor_id="usage_agent",
            decision_id=setup["d_allow"].id,
            approval_id=None,
            action_type="SEAT_MODIFICATION",
            vendor_id=setup["vendor"].id,
            resource_type="subscription",
            resource_id="sub-1",
            payload_hash=compute_canonical_sha256({"target_seats": 22}),
            context_hash=compute_canonical_sha256({"reason": "rightsize"}),
            key_id="test-ed25519-k1",
            nonce="exp-nonce",
            issued_at=now - timedelta(minutes=5),
            expires_at=now - timedelta(seconds=5),
        )
        signed_exp = sign_authorization_claims(
            claims=exp_claims, private_key=provider.get_active_signing_key()[1]
        )
        r_exp = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "k-exp"},
            json={**valid_body, "signed_token": signed_exp},
        )
        assert r_exp.status_code == 403

        # Adapter has still never been called
        assert adapter.execute_call_count == 0

        # Valid execution succeeds once
        r_ok = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "k-valid-1"},
            json=valid_body,
        )
        assert r_ok.status_code == 201
        assert adapter.execute_call_count == 1

        # Replay with different Idempotency-Key -> 403, adapter NOT called again
        r_replay = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "k-replay-2"},
            json=valid_body,
        )
        assert r_replay.status_code == 403
        assert adapter.execute_call_count == 1


@pytest.mark.asyncio
async def test_phase8_idempotency_and_concurrent_execution_safety(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p8-idem")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    adapter = DeterministicMockAdapter()
    registry = AdapterRegistry([adapter])
    hdr_req = {"Authorization": f"Bearer {_make_jwt(setup['u_req'].id, setup['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path, provider, registry) as client:
        r_tok = await client.post(
            "/api/v1/authorizations/tokens",
            headers=hdr_req,
            json={"decision_id": str(setup["d_allow"].id)},
        )
        signed = r_tok.json()["signed_token"]

        body = {
            "signed_token": signed,
            "actor_id": "usage_agent",
            "action_type": "SEAT_MODIFICATION",
            "vendor_id": str(setup["vendor"].id),
            "resource_type": "subscription",
            "resource_id": "sub-1",
            "payload": {"target_seats": 22},
            "context_data": {"reason": "rightsize"},
        }
        r1 = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "idem-same"},
            json=body,
        )
        assert r1.status_code == 201

        # Same Idempotency-Key + same body -> 200 OK, exact same record, no extra adapter call
        r2 = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "idem-same"},
            json=body,
        )
        assert r2.status_code == 200
        assert r2.json()["id"] == r1.json()["id"]
        assert adapter.execute_call_count == 1

        # Same Idempotency-Key + different payload -> 409 Conflict
        r_conflict = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "idem-same"},
            json={**body, "payload": {"target_seats": 23}},
        )
        assert r_conflict.status_code == 409

    # Concurrent threads with SAME token and DIFFERENT idempotency keys -> 1 succeeds, 1 rejected
    tok_svc = AuthorizationTokenService(
        session=pg_session, context=setup["ctx_req"], key_provider=provider
    )
    _, conc_signed = tok_svc.issue_token(decision_id=setup["d_allow"].id)
    pg_session.commit()

    conc_adapter = DeterministicMockAdapter()
    conc_registry = AdapterRegistry([conc_adapter])
    session_factory = create_session_factory(create_db_engine(test_database_url))

    def _run_concurrent(idx: int) -> str:
        with session_factory() as s:
            ts = AuthorizationTokenService(
                session=s, context=setup["ctx_req"], key_provider=provider
            )
            gw = ExecutionGatewayService(
                session=s,
                context=setup["ctx_req"],
                token_service=ts,
                adapter_registry=conc_registry,
            )
            try:
                rec, _ = gw.execute_action(
                    signed_token=conc_signed,
                    idempotency_key=f"conc-key-{idx}",
                    actor_id="usage_agent",
                    action_type="SEAT_MODIFICATION",
                    vendor_id=setup["vendor"].id,
                    resource_type="subscription",
                    resource_id="sub-1",
                    payload={"target_seats": 22},
                    context_data={"reason": "rightsize"},
                )
                return f"OK:{rec.status}"
            except ExecutionGatewayError as exc:
                s.rollback()
                return f"ERR:{exc.status_code}"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_run_concurrent, [1, 2]))

    assert sorted(results) == ["ERR:403", "OK:SUCCEEDED"]
    assert conc_adapter.execute_call_count == 1


@pytest.mark.asyncio
async def test_phase8_adapter_failure_uncertain_unknown_and_mismatch_verification(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p8-faults")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    adapter = DeterministicMockAdapter()
    registry = AdapterRegistry([adapter])
    hdr_req = {"Authorization": f"Bearer {_make_jwt(setup['u_req'].id, setup['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path, provider, registry) as client:
        # 1. Adapter deterministic failure -> status=FAILED, verification_status=UNVERIFIED
        adapter.set_resource_mode(setup["tenant"].id, "subscription", "sub-1", "fail")
        t1 = (
            await client.post(
                "/api/v1/authorizations/tokens",
                headers=hdr_req,
                json={"decision_id": str(setup["d_allow"].id)},
            )
        ).json()["signed_token"]

        r_fail = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "idem-fail"},
            json={
                "signed_token": t1,
                "actor_id": "usage_agent",
                "action_type": "SEAT_MODIFICATION",
                "vendor_id": str(setup["vendor"].id),
                "resource_type": "subscription",
                "resource_id": "sub-1",
                "payload": {"target_seats": 22},
                "context_data": {"reason": "rightsize"},
            },
        )
        assert r_fail.status_code == 201
        assert r_fail.json()["status"] == "FAILED"
        assert r_fail.json()["verification_status"] == "UNVERIFIED"
        assert r_fail.json()["error_code"] == "MOCK_ADAPTER_REJECTED"

        # 2. Adapter timeout / uncertain -> status=UNKNOWN, replay returns UNKNOWN without retry
        adapter.set_resource_mode(setup["tenant"].id, "subscription", "sub-1", "timeout")
        t2 = (
            await client.post(
                "/api/v1/authorizations/tokens",
                headers=hdr_req,
                json={"decision_id": str(setup["d_allow"].id)},
            )
        ).json()["signed_token"]
        calls_before = adapter.execute_call_count
        unknown_body = {
            "signed_token": t2,
            "actor_id": "usage_agent",
            "action_type": "SEAT_MODIFICATION",
            "vendor_id": str(setup["vendor"].id),
            "resource_type": "subscription",
            "resource_id": "sub-1",
            "payload": {"target_seats": 22},
            "context_data": {"reason": "rightsize"},
        }
        r_unk1 = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "idem-unk"},
            json=unknown_body,
        )
        assert r_unk1.status_code == 201
        assert r_unk1.json()["status"] == "UNKNOWN"
        assert r_unk1.json()["verification_status"] == "PENDING"
        assert adapter.execute_call_count == calls_before + 1

        r_unk2 = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "idem-unk"},
            json=unknown_body,
        )
        assert r_unk2.status_code == 200
        assert r_unk2.json()["status"] == "UNKNOWN"
        assert adapter.execute_call_count == calls_before + 1

        # 3. Verification mismatch -> status=SUCCEEDED, verification_status=MISMATCH
        adapter.set_resource_mode(setup["tenant"].id, "subscription", "sub-1", "mismatch")
        t3 = (
            await client.post(
                "/api/v1/authorizations/tokens",
                headers=hdr_req,
                json={"decision_id": str(setup["d_allow"].id)},
            )
        ).json()["signed_token"]

        r_mis = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "idem-mis"},
            json={
                "signed_token": t3,
                "actor_id": "usage_agent",
                "action_type": "SEAT_MODIFICATION",
                "vendor_id": str(setup["vendor"].id),
                "resource_type": "subscription",
                "resource_id": "sub-1",
                "payload": {"target_seats": 22},
                "context_data": {"reason": "rightsize"},
            },
        )
        assert r_mis.status_code == 201
        assert r_mis.json()["status"] == "SUCCEEDED"
        assert r_mis.json()["verification_status"] == "MISMATCH"

        # Explicit re-verify endpoint
        r_reverify = await client.post(
            f"/api/v1/executions/{r_mis.json()['id']}/verify",
            headers=hdr_req,
            json={"target_seats": 22},
        )
        assert r_reverify.status_code == 200
        assert r_reverify.json()["verification_status"] == "MISMATCH"


@pytest.mark.asyncio
async def test_phase8_tenant_isolation_and_auth(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup_a = _setup_tenant_decisions(pg_session, "p8-ta")
    setup_b = _setup_tenant_decisions(pg_session, "p8-tb")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    adapter = DeterministicMockAdapter()
    registry = AdapterRegistry([adapter])
    hdr_a = {"Authorization": f"Bearer {_make_jwt(setup_a['u_req'].id, setup_a['tenant'].id)}"}
    hdr_b = {"Authorization": f"Bearer {_make_jwt(setup_b['u_req'].id, setup_b['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path, provider, registry) as client:
        # Unauthenticated -> 401
        r_unauth = await client.post(
            "/api/v1/executions",
            headers={"Idempotency-Key": "k-unauth"},
            json={
                "signed_token": "x" * 20,
                "actor_id": "usage_agent",
                "action_type": "SEAT_MODIFICATION",
                "resource_type": "subscription",
                "resource_id": "sub-1",
            },
        )
        assert r_unauth.status_code == 401

        tok_a = (
            await client.post(
                "/api/v1/authorizations/tokens",
                headers=hdr_a,
                json={"decision_id": str(setup_a["d_allow"].id)},
            )
        ).json()["signed_token"]

        body_a = {
            "signed_token": tok_a,
            "actor_id": "usage_agent",
            "action_type": "SEAT_MODIFICATION",
            "vendor_id": str(setup_a["vendor"].id),
            "resource_type": "subscription",
            "resource_id": "sub-1",
            "payload": {"target_seats": 22},
            "context_data": {"reason": "rightsize"},
        }

        # Tenant B cannot execute Tenant A's token -> 403
        r_cross_exec = await client.post(
            "/api/v1/executions",
            headers={**hdr_b, "Idempotency-Key": "k-cross"},
            json=body_a,
        )
        assert r_cross_exec.status_code == 403

        # Tenant A executes normally
        r_exec_a = await client.post(
            "/api/v1/executions",
            headers={**hdr_a, "Idempotency-Key": "k-a-1"},
            json=body_a,
        )
        assert r_exec_a.status_code == 201
        exec_id_a = r_exec_a.json()["id"]

        # Tenant B cannot read Tenant A execution or verification or trigger verify -> 404
        assert (
            await client.get(f"/api/v1/executions/{exec_id_a}", headers=hdr_b)
        ).status_code == 404
        assert (
            await client.get(f"/api/v1/executions/{exec_id_a}/verification", headers=hdr_b)
        ).status_code == 404
        assert (
            await client.post(f"/api/v1/executions/{exec_id_a}/verify", headers=hdr_b)
        ).status_code == 404

        r_list_b = await client.get("/api/v1/executions", headers=hdr_b)
        assert r_list_b.status_code == 200
        assert r_list_b.json()["total"] == 0
