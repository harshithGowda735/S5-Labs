"""Tests for Phase 9: Execution Verification, UNKNOWN Reconciliation, and Tamper-Evident Audit."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from datetime import UTC, datetime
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
from app.database.models.audit import AuditEvent
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.database.session import create_db_engine, create_session_factory
from app.main import create_app
from app.modules.audit.service import AuditLedgerService
from app.modules.authorization.keys import InMemoryEd25519KeyProvider
from app.modules.execution_gateway.adapters import (
    AdapterRegistry,
    DeterministicMockAdapter,
)
from app.modules.policy_engine.decision_service import PolicyDecisionService
from app.modules.policy_engine.service import PolicyService
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError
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
        "doc": doc,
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
async def test_phase9_verification_outcomes_reconciliation_and_full_lineage(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p9-verif")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    adapter = DeterministicMockAdapter()
    registry = AdapterRegistry([adapter])
    hdr_req = {"Authorization": f"Bearer {_make_jwt(setup['u_req'].id, setup['tenant'].id)}"}
    hdr_app = {"Authorization": f"Bearer {_make_jwt(setup['u_app'].id, setup['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path, provider, registry) as client:
        # 1. Step-up full lifecycle + lineage check
        r_app = await client.post(
            "/api/v1/approvals",
            headers=hdr_req,
            json={"decision_id": str(setup["d_step_up"].id)},
        )
        app_id = r_app.json()["approval"]["id"]
        app_hash = r_app.json()["approval"]["payload_hash"]
        await client.post(
            f"/api/v1/approvals/{app_id}/approve",
            headers=hdr_app,
            json={"payload_hash": app_hash, "comment": "Approved"},
        )
        signed_step = (
            await client.post(
                "/api/v1/authorizations/tokens",
                headers=hdr_req,
                json={"decision_id": str(setup["d_step_up"].id), "approval_id": app_id},
            )
        ).json()["signed_token"]

        r_exec = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "p9-step-1"},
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
        assert r_exec.status_code == 201
        exec_id = r_exec.json()["id"]

        r_lin = await client.get(f"/api/v1/audit/evidence/{exec_id}", headers=hdr_req)
        assert r_lin.status_code == 200
        lineage = r_lin.json()
        assert lineage["execution"]["id"] == exec_id
        assert len(lineage["verification_records"]) == 1
        assert lineage["verification_records"][0]["verification_method"] == "ADAPTER_READ_BACK"
        assert lineage["verification_records"][0]["evidence_json"]["expected_payload_hash"]
        assert lineage["authorization_token"]["status"] == "REDEEMED"
        assert lineage["approval"]["id"] == app_id
        assert lineage["decision"]["id"] == str(setup["d_step_up"].id)
        assert len(lineage["policies"]) == 2
        assert len(lineage["obligations"]) == 2
        assert lineage["documents"][0]["id"] == str(setup["doc"].id)
        assert len(lineage["audit_events"]) >= 5

        # 2. INCONCLUSIVE verification + FAILED verification
        adapter.set_resource_mode(setup["tenant"].id, "subscription", "sub-1", "inconclusive")
        r_ver_inc = await client.post(
            f"/api/v1/executions/{exec_id}/verify",
            headers=hdr_req,
            json={"target_seats": 30},
        )
        # sub-2 is still normal -> PROVEN; set sub-2 to inconclusive -> INCONCLUSIVE
        assert r_ver_inc.status_code == 200
        adapter.set_resource_mode(setup["tenant"].id, "subscription", "sub-2", "inconclusive")
        r_inc = await client.post(
            f"/api/v1/executions/{exec_id}/verify",
            headers=hdr_req,
            json={"target_seats": 30},
        )
        assert r_inc.status_code == 200
        assert r_inc.json()["verification_status"] == "INCONCLUSIVE"

        adapter.set_resource_mode(setup["tenant"].id, "subscription", "sub-2", "readback_fail")
        r_vfail = await client.post(
            f"/api/v1/executions/{exec_id}/verify",
            headers=hdr_req,
            json={"target_seats": 30},
        )
        assert r_vfail.status_code == 200
        assert r_vfail.json()["verification_status"] == "FAILED"

        # 3. UNKNOWN execution reconciliation without re-executing adapter
        adapter.set_resource_mode(setup["tenant"].id, "subscription", "sub-1", "timeout")
        t_unk = (
            await client.post(
                "/api/v1/authorizations/tokens",
                headers=hdr_req,
                json={"decision_id": str(setup["d_allow"].id)},
            )
        ).json()["signed_token"]
        calls_before = adapter.execute_call_count
        r_unk = await client.post(
            "/api/v1/executions",
            headers={**hdr_req, "Idempotency-Key": "p9-unk-1"},
            json={
                "signed_token": t_unk,
                "actor_id": "usage_agent",
                "action_type": "SEAT_MODIFICATION",
                "vendor_id": str(setup["vendor"].id),
                "resource_type": "subscription",
                "resource_id": "sub-1",
                "payload": {"target_seats": 22},
                "context_data": {"reason": "rightsize"},
            },
        )
        assert r_unk.status_code == 201
        unk_id = r_unk.json()["id"]
        assert r_unk.json()["status"] == "UNKNOWN"
        assert r_unk.json()["verification_status"] == "PENDING"
        assert adapter.execute_call_count == calls_before + 1

        # Simulate external state actually committed before timeout, then reconcile
        adapter._state_store[(setup["tenant"].id, "subscription", "sub-1")] = {
            "external_reference": "ext-reconciled-1",
            "action_type": "SEAT_MODIFICATION",
            "payload": {"target_seats": 22},
        }
        adapter.set_resource_mode(setup["tenant"].id, "subscription", "sub-1", "normal")

        r_rec = await client.post(
            f"/api/v1/executions/{unk_id}/reconcile",
            headers=hdr_req,
            json={"target_seats": 22},
        )
        assert r_rec.status_code == 200
        assert r_rec.json()["verification_status"] == "PROVEN"
        assert r_rec.json()["verification_method"] == "RECONCILIATION_READ_BACK"
        # Critical invariant: reconcile NEVER re-invokes adapter.execute()
        assert adapter.execute_call_count == calls_before + 1

        # Verify execution status remains UNKNOWN while verification_status is PROVEN
        r_det_unk = await client.get(f"/api/v1/executions/{unk_id}", headers=hdr_req)
        assert r_det_unk.json()["execution"]["status"] == "UNKNOWN"
        assert r_det_unk.json()["execution"]["verification_status"] == "PROVEN"

        # Verify audit chain is valid across all emitted events
        r_chain = await client.post("/api/v1/audit/verify-chain", headers=hdr_req)
        assert r_chain.status_code == 200
        assert r_chain.json()["valid"] is True
        assert r_chain.json()["checked_events"] >= 8


@pytest.mark.asyncio
async def test_phase9_audit_immutability_tamper_detection_and_redaction(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p9-tamper")
    audit_svc = AuditLedgerService(session=pg_session, context=setup["ctx_req"])

    ev1 = audit_svc.append_event(
        actor_id="system",
        event_type="TEST_SENSITIVE",
        entity_type="EXECUTION",
        entity_id="exec-1",
        payload={
            "signed_token": "eyJhbGciOiJFZERTQSJ9.secret_sig",
            "private_key_pem": "-----BEGIN PRIVATE KEY-----\nSECRET\n-----END PRIVATE KEY-----",
            "api_key": "sk-live-12345",
            "safe_hash": "abc123",
        },
        commit=True,
    )
    ev2 = audit_svc.append_event(
        actor_id="system",
        event_type="TEST_NEXT",
        entity_type="EXECUTION",
        entity_id="exec-2",
        payload={"action": "check"},
        commit=True,
    )

    # Sensitive fields must be redacted
    assert ev1.payload_json["signed_token"] == "[REDACTED]"
    assert ev1.payload_json["private_key_pem"] == "[REDACTED]"
    assert ev1.payload_json["api_key"] == "[REDACTED]"
    assert ev1.payload_json["safe_hash"] == "abc123"
    assert audit_svc.verify_chain().valid is True

    # PostgreSQL trigger prevents direct UPDATE or DELETE
    with pytest.raises(DBAPIError):
        pg_session.execute(
            text("UPDATE audit_events SET event_type = 'TAMPERED' WHERE id = :id"),
            {"id": ev1.id},
        )
    pg_session.rollback()

    with pytest.raises(DBAPIError):
        pg_session.execute(
            text("DELETE FROM audit_events WHERE id = :id"),
            {"id": ev2.id},
        )
    pg_session.rollback()

    # Simulate privileged tampering (disable trigger -> mutate payload_json -> re-enable)
    pg_session.execute(text("ALTER TABLE audit_events DISABLE TRIGGER trg_audit_events_immutable"))
    pg_session.execute(
        text("UPDATE audit_events SET payload_json = '{\"tampered\": true}'::jsonb WHERE id = :id"),
        {"id": ev1.id},
    )
    pg_session.execute(text("ALTER TABLE audit_events ENABLE TRIGGER trg_audit_events_immutable"))
    pg_session.commit()
    pg_session.expire_all()

    res_payload_tamper = audit_svc.verify_chain()
    assert res_payload_tamper.valid is False
    assert res_payload_tamper.failure_reason == "PAYLOAD_HASH_MISMATCH"
    assert res_payload_tamper.failed_seq_num == 1

    # Simulate missing/deleted row in sequence -> SEQUENCE_GAP_OR_REORDER
    pg_session.execute(text("ALTER TABLE audit_events DISABLE TRIGGER trg_audit_events_immutable"))
    pg_session.execute(text("DELETE FROM audit_events WHERE id = :id"), {"id": ev1.id})
    pg_session.execute(text("ALTER TABLE audit_events ENABLE TRIGGER trg_audit_events_immutable"))
    pg_session.commit()
    pg_session.expire_all()

    res_gap = audit_svc.verify_chain()
    assert res_gap.valid is False
    assert res_gap.failure_reason is not None
    assert "SEQUENCE_GAP_OR_REORDER" in res_gap.failure_reason


def test_phase9_concurrent_audit_appends_preserve_strict_hash_chain(
    pg_session: Session,
    test_database_url: str,
) -> None:
    setup = _setup_tenant_decisions(pg_session, "p9-conc")
    session_factory = create_session_factory(create_db_engine(test_database_url))

    def _append_worker(idx: int) -> int:
        with session_factory() as s:
            svc = AuditLedgerService(session=s, context=setup["ctx_req"])
            ev = svc.append_event(
                actor_id=f"worker-{idx}",
                event_type="CONCURRENT_EVENT",
                entity_type="EXECUTION",
                entity_id=f"exec-{idx}",
                payload={"worker": idx},
                commit=True,
            )
            return ev.seq_num

    with ThreadPoolExecutor(max_workers=4) as pool:
        seqs = sorted(pool.map(_append_worker, range(8)))

    assert seqs == [1, 2, 3, 4, 5, 6, 7, 8]
    verify_res = AuditLedgerService(session=pg_session, context=setup["ctx_req"]).verify_chain()
    assert verify_res.valid is True
    assert verify_res.checked_events == 8
    assert verify_res.head_seq_num == 8


@pytest.mark.asyncio
async def test_phase9_audit_and_reconciliation_tenant_isolation(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup_a = _setup_tenant_decisions(pg_session, "p9-ta")
    setup_b = _setup_tenant_decisions(pg_session, "p9-tb")
    provider = InMemoryEd25519KeyProvider(active_key_id="test-ed25519-k1")
    adapter = DeterministicMockAdapter()
    registry = AdapterRegistry([adapter])
    hdr_a = {"Authorization": f"Bearer {_make_jwt(setup_a['u_req'].id, setup_a['tenant'].id)}"}
    hdr_b = {"Authorization": f"Bearer {_make_jwt(setup_b['u_req'].id, setup_b['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path, provider, registry) as client:
        # Unauthenticated -> 401
        assert (await client.get("/api/v1/audit/events")).status_code == 401
        assert (await client.post("/api/v1/audit/verify-chain")).status_code == 401

        tok_a = (
            await client.post(
                "/api/v1/authorizations/tokens",
                headers=hdr_a,
                json={"decision_id": str(setup_a["d_allow"].id)},
            )
        ).json()["signed_token"]

        r_exec_a = await client.post(
            "/api/v1/executions",
            headers={**hdr_a, "Idempotency-Key": "p9-ta-1"},
            json={
                "signed_token": tok_a,
                "actor_id": "usage_agent",
                "action_type": "SEAT_MODIFICATION",
                "vendor_id": str(setup_a["vendor"].id),
                "resource_type": "subscription",
                "resource_id": "sub-1",
                "payload": {"target_seats": 22},
                "context_data": {"reason": "rightsize"},
            },
        )
        exec_id_a = r_exec_a.json()["id"]

        # Tenant B cannot see Tenant A's audit events or evidence lineage
        r_events_b = await client.get("/api/v1/audit/events", headers=hdr_b)
        assert r_events_b.status_code == 200
        assert r_events_b.json()["total"] == 0

        assert (
            await client.get(f"/api/v1/audit/evidence/{exec_id_a}", headers=hdr_b)
        ).status_code == 404
        assert (
            await client.post(
                f"/api/v1/executions/{exec_id_a}/reconcile",
                headers=hdr_b,
                json={"target_seats": 22},
            )
        ).status_code == 404

        # Tenant A's chain is valid and contains only Tenant A events
        r_chain_a = await client.post("/api/v1/audit/verify-chain", headers=hdr_a)
        assert r_chain_a.status_code == 200
        assert r_chain_a.json()["valid"] is True
        assert r_chain_a.json()["checked_events"] >= 4

    # Ensure no raw signed token in audit_events
    all_audit = pg_session.execute(select(AuditEvent)).scalars().all()
    assert all_audit
    for row in all_audit:
        assert tok_a not in str(row.payload_json)
