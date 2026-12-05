"""Tests for Phase 6: Payload-bound Human Approval Workflow and lifecycle."""

import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from app.core.auth import AuthenticatedContext
from app.core.config import Settings
from app.database.models import Document, DocumentPage, Tenant, User, Vendor
from app.database.models.approval import ApprovalRequest
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.database.session import create_session_factory
from app.main import create_app
from app.modules.authorization.service import ApprovalService, ApprovalServiceError
from app.modules.policy_engine.decision_service import PolicyDecisionService
from app.modules.policy_engine.service import PolicyService
from sqlalchemy import select
from sqlalchemy.orm import Session

TEST_JWT_SECRET = "test-only-hs256-secret-key-minimum-32-bytes"
TEST_ISSUER = "s5-auth-test"
TEST_AUDIENCE = "s5-api-test"


def _make_token(user_id: uuid.UUID, tenant_id: uuid.UUID) -> str:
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


def _setup_tenant_two_users_and_decisions(pg_session: Session, prefix: str) -> dict[str, Any]:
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
        tenant_id=tenant.id, email=f"{prefix}-app@test.local", full_name="Approver", status="ACTIVE"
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
    d_step_up = dec_svc.evaluate_action(
        actor_id="usage_agent",
        actor_type="AGENT",
        action_type="SEAT_MODIFICATION",
        vendor_id=vendor.id,
        resource_type="subscription",
        resource_id="sub-1",
        proposed_parameters={"target_seats": 30},
        context_data={},
    )
    d_block = dec_svc.evaluate_action(
        actor_id="usage_agent",
        actor_type="AGENT",
        action_type="SEAT_MODIFICATION",
        vendor_id=vendor.id,
        resource_type="subscription",
        resource_id="sub-1",
        proposed_parameters={"target_seats": 15},
        context_data={},
    )
    d_allow = dec_svc.evaluate_action(
        actor_id="usage_agent",
        actor_type="AGENT",
        action_type="SEAT_MODIFICATION",
        vendor_id=vendor.id,
        resource_type="subscription",
        resource_id="sub-1",
        proposed_parameters={"target_seats": 22},
        context_data={},
    )
    d_retrieve = dec_svc.evaluate_action(
        actor_id="usage_agent",
        actor_type="AGENT",
        action_type="SEAT_MODIFICATION",
        vendor_id=None,
        resource_type="subscription",
        resource_id="sub-1",
        proposed_parameters={"target_seats": 22},
        context_data={},
    )

    return {
        "tenant": tenant,
        "u_req": u_req,
        "u_app": u_app,
        "vendor": vendor,
        "v_cap": v_cap,
        "d_step_up": d_step_up,
        "d_block": d_block,
        "d_allow": d_allow,
        "d_retrieve": d_retrieve,
    }


@pytest.mark.asyncio
async def test_approval_lifecycle_self_approval_hash_mismatch_and_outcomes(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Verify STEP_UP eligibility, self-approval block, hash binding, and approval history."""
    data = _setup_tenant_two_users_and_decisions(pg_session, "p6ok")
    tok_req = _make_token(data["u_req"].id, data["tenant"].id)
    tok_app = _make_token(data["u_app"].id, data["tenant"].id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Ineligible outcomes cannot create approvals
            for bad_dec in (data["d_block"], data["d_allow"], data["d_retrieve"]):
                r_bad = await client.post(
                    "/api/v1/approvals",
                    headers={"Authorization": f"Bearer {tok_req}"},
                    json={"decision_id": str(bad_dec.id)},
                )
                assert r_bad.status_code == 422

            # Eligible STEP_UP creates PENDING approval + REQUESTED event
            r_create = await client.post(
                "/api/v1/approvals",
                headers={"Authorization": f"Bearer {tok_req}"},
                json={"decision_id": str(data["d_step_up"].id), "comment": "Need 5 extra seats."},
            )
            assert r_create.status_code == 201
            body = r_create.json()
            app_id = body["approval"]["id"]
            payload_hash = body["approval"]["payload_hash"]
            assert body["approval"]["status"] == "PENDING"
            assert len(body["events"]) == 1
            assert body["events"][0]["event_type"] == "REQUESTED"

            # Duplicate approval request for same decision -> 409
            r_dup = await client.post(
                "/api/v1/approvals",
                headers={"Authorization": f"Bearer {tok_req}"},
                json={"decision_id": str(data["d_step_up"].id)},
            )
            assert r_dup.status_code == 409

            # Self-approval by requester -> 403
            r_self = await client.post(
                f"/api/v1/approvals/{app_id}/approve",
                headers={"Authorization": f"Bearer {tok_req}"},
                json={"payload_hash": payload_hash, "comment": "Self approving"},
            )
            assert r_self.status_code == 403

            # Payload hash mismatch by approver -> 409
            r_tamper = await client.post(
                f"/api/v1/approvals/{app_id}/approve",
                headers={"Authorization": f"Bearer {tok_app}"},
                json={"payload_hash": "0" * 64, "comment": "Wrong digest"},
            )
            assert r_tamper.status_code == 409

            # Valid approval by second user -> 200 APPROVED + APPROVED event
            r_ok = await client.post(
                f"/api/v1/approvals/{app_id}/approve",
                headers={"Authorization": f"Bearer {tok_app}"},
                json={"payload_hash": payload_hash, "comment": "Approved per budget review."},
            )
            assert r_ok.status_code == 200
            ok_body = r_ok.json()
            assert ok_body["approval"]["status"] == "APPROVED"
            assert ok_body["approval"]["decided_by_user_id"] == str(data["u_app"].id)
            assert [e["event_type"] for e in ok_body["events"]] == ["REQUESTED", "APPROVED"]

            # Cannot reject or re-approve an already APPROVED request -> 409
            r_again = await client.post(
                f"/api/v1/approvals/{app_id}/reject",
                headers={"Authorization": f"Bearer {tok_app}"},
                json={"comment": "Too late"},
            )
            assert r_again.status_code == 409


@pytest.mark.asyncio
async def test_approval_expiry_reject_cancel_and_policy_staleness(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Verify expiry, reject/cancel transitions, and blocking on policy version changes."""
    data = _setup_tenant_two_users_and_decisions(pg_session, "p6exp")
    tok_req = _make_token(data["u_req"].id, data["tenant"].id)
    tok_app = _make_token(data["u_app"].id, data["tenant"].id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Create and expire an approval
            r1 = await client.post(
                "/api/v1/approvals",
                headers={"Authorization": f"Bearer {tok_req}"},
                json={"decision_id": str(data["d_step_up"].id)},
            )
            app1_id = r1.json()["approval"]["id"]
            hash1 = r1.json()["approval"]["payload_hash"]

            row1 = pg_session.execute(
                select(ApprovalRequest).where(ApprovalRequest.id == uuid.UUID(app1_id))
            ).scalar_one()
            row1.expires_at = datetime.now(UTC) - timedelta(seconds=5)
            pg_session.commit()

            r_exp = await client.post(
                f"/api/v1/approvals/{app1_id}/approve",
                headers={"Authorization": f"Bearer {tok_app}"},
                json={"payload_hash": hash1, "comment": "Expired"},
            )
            assert r_exp.status_code == 422

            # Verify status became EXPIRED with EXPIRED event
            g1 = await client.get(
                f"/api/v1/approvals/{app1_id}",
                headers={"Authorization": f"Bearer {tok_req}"},
            )
            assert g1.json()["approval"]["status"] == "EXPIRED"
            assert [e["event_type"] for e in g1.json()["events"]] == ["REQUESTED", "EXPIRED"]

            # 2. New approval after expiry is allowed (EXPIRED is terminal) -> cancel it
            r2 = await client.post(
                "/api/v1/approvals",
                headers={"Authorization": f"Bearer {tok_req}"},
                json={"decision_id": str(data["d_step_up"].id)},
            )
            assert r2.status_code == 201
            app2_id = r2.json()["approval"]["id"]
            r_cancel = await client.post(
                f"/api/v1/approvals/{app2_id}/cancel",
                headers={"Authorization": f"Bearer {tok_req}"},
                json={"comment": "No longer needed."},
            )
            assert r_cancel.status_code == 200
            assert r_cancel.json()["approval"]["status"] == "CANCELLED"

            # 3. Deactivate policy after creation -> approve blocked with 409 stale error
            r3 = await client.post(
                "/api/v1/approvals",
                headers={"Authorization": f"Bearer {tok_req}"},
                json={"decision_id": str(data["d_step_up"].id)},
            )
            app3_id = r3.json()["approval"]["id"]
            hash3 = r3.json()["approval"]["payload_hash"]

            deact = await client.post(
                f"/api/v1/policies/{data['v_cap'].policy_id}/deactivate",
                headers={"Authorization": f"Bearer {tok_app}"},
            )
            assert deact.status_code == 200

            r_stale_app = await client.post(
                f"/api/v1/approvals/{app3_id}/approve",
                headers={"Authorization": f"Bearer {tok_app}"},
                json={"payload_hash": hash3, "comment": "Stale policy"},
            )
            assert r_stale_app.status_code == 409


@pytest.mark.asyncio
async def test_approval_tenant_isolation_auth_and_concurrent_locking(
    pg_engine: Any,
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Enforce JWT auth (401), tenant isolation (404), and FOR UPDATE NOWAIT locking (409)."""
    data_a = _setup_tenant_two_users_and_decisions(pg_session, "p6ta")
    data_b = _setup_tenant_two_users_and_decisions(pg_session, "p6tb")
    tok_a = _make_token(data_a["u_req"].id, data_a["tenant"].id)
    tok_b = _make_token(data_b["u_app"].id, data_b["tenant"].id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            assert (await client.get("/api/v1/approvals")).status_code == 401

            r_a = await client.post(
                "/api/v1/approvals",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={"decision_id": str(data_a["d_step_up"].id)},
            )
            app_a_id = uuid.UUID(r_a.json()["approval"]["id"])
            hash_a = r_a.json()["approval"]["payload_hash"]

            # Tenant B cannot read, approve, reject, or cancel Tenant A's approval -> 404
            assert (
                await client.get(
                    f"/api/v1/approvals/{app_a_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.post(
                    f"/api/v1/approvals/{app_a_id}/approve",
                    headers={"Authorization": f"Bearer {tok_b}"},
                    json={"payload_hash": hash_a, "comment": "Cross-tenant"},
                )
            ).status_code == 404
            assert (
                await client.post(
                    f"/api/v1/approvals/{app_a_id}/reject",
                    headers={"Authorization": f"Bearer {tok_b}"},
                    json={"comment": "Cross-tenant"},
                )
            ).status_code == 404

    # Concurrent row lock on ApprovalRequest returns 409
    pg_session.execute(
        select(ApprovalRequest).where(ApprovalRequest.id == app_a_id).with_for_update()
    ).scalar_one()
    factory2 = create_session_factory(pg_engine)
    session2 = factory2()
    try:
        ctx_app = AuthenticatedContext(
            user_id=data_a["u_app"].id,
            tenant_id=data_a["tenant"].id,
            subject=str(data_a["u_app"].id),
        )
        svc2 = ApprovalService(session=session2, context=ctx_app)
        with pytest.raises(ApprovalServiceError) as lock_err:
            svc2.approve_request(app_a_id, payload_hash=hash_a, comment="Concurrent")
        assert lock_err.value.status_code == 409
    finally:
        session2.close()
        pg_session.rollback()
