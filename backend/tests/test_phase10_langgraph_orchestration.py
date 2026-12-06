"""Tests for Phase 10: LangGraph Agent Orchestration, Checkpointing, and Policy Routing."""

from __future__ import annotations

import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from app.core.auth import AuthenticatedContext
from app.core.config import Settings
from app.database.models import Document, DocumentPage, Tenant, User, Vendor
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.database.models.spend import SpendImportBatch, SpendRecord
from app.database.models.usage import UsageImportBatch, UsageSnapshot
from app.database.models.workflow import WorkflowCheckpointRecord
from app.main import create_app
from app.modules.orchestration.schemas import AgentResult
from app.modules.orchestration.service import WorkflowOrchestrationService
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


def _setup_vendor_full_context(pg_session: Session, prefix: str) -> dict[str, Any]:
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
        embedded_text="Min 20 seats, purchased 25 seats, SLA 99.9%, notice 30 days.",
        extracted_text="Min 20 seats, purchased 25 seats, SLA 99.9%, notice 30 days.",
        character_count=60,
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
        obligations_count=5,
        started_at=now,
        completed_at=now,
    )
    pg_session.add(run)
    pg_session.flush()

    ctx_req = AuthenticatedContext(user_id=u_req.id, tenant_id=tenant.id, subject=str(u_req.id))
    policy_svc = PolicyService(session=pg_session, context=ctx_req)

    obs_specs = [
        ("MIN_SEAT_COMMITMENT", "20 seats", {"seats": 20}, "Minimum 20 seats"),
        ("PURCHASED_SEAT_QUANTITY", "25 seats", {"seats": 25}, "Purchased 25 seats"),
        ("SLA_COMMITMENT", "99.9%", {"uptime_percent": 99.9}, "SLA 99.9% uptime"),
        ("RENEWAL_DATE", "2027-01-01", {"date": "2027-01-01"}, "Renews 2027-01-01"),
        ("RENEWAL_NOTICE_PERIOD", "30 days", {"days": 30}, "30 days prior notice"),
    ]
    obs: list[ContractObligation] = []
    for otype, eval_str, norm_val, ev_txt in obs_specs:
        ob = ContractObligation(
            tenant_id=tenant.id,
            document_id=doc.id,
            document_page_id=page.id,
            extraction_run_id=run.id,
            obligation_type=otype,
            extracted_value=eval_str,
            normalized_value=norm_val,
            source_attribution="EXPLICIT",
            page_number=1,
            evidence_text=ev_txt,
            source_extraction_method="DIRECT_TEXT",
            confidence_score=0.98,
            validation_status="VALIDATED",
            validated_by_user_id=u_app.id,
            validated_at=now,
            extracted_at=now,
        )
        pg_session.add(ob)
        obs.append(ob)
    pg_session.commit()

    for ob in obs:
        ver = policy_svc.compile_obligation(ob.id)
        policy_svc.approve_version(ver.policy_id, ver.id)
        policy_svc.activate_version(ver.policy_id, ver.id)

    # Spend & Usage records
    s_batch = SpendImportBatch(
        tenant_id=tenant.id,
        uploaded_by_user_id=u_req.id,
        source_filename="spend.csv",
        total_rows=1,
        imported_rows=1,
        duplicate_rows=0,
        invalid_rows=0,
        status="COMPLETED",
    )
    pg_session.add(s_batch)
    pg_session.flush()
    pg_session.add(
        SpendRecord(
            tenant_id=tenant.id,
            vendor_id=vendor.id,
            import_batch_id=s_batch.id,
            row_number=1,
            vendor_name_raw=vendor.name,
            invoice_number="INV-1001",
            amount_minor=100000,
            currency="USD",
            invoice_date=date(2026, 11, 1),
            payment_status="PENDING",
            source_system="CSV_IMPORT",
            duplicate_fingerprint=uuid.uuid4().hex + uuid.uuid4().hex,
        )
    )

    u_batch = UsageImportBatch(
        tenant_id=tenant.id,
        uploaded_by_user_id=u_req.id,
        source_filename="usage.csv",
        total_rows=1,
        imported_rows=1,
        invalid_rows=0,
        status="COMPLETED",
    )
    pg_session.add(u_batch)
    pg_session.flush()
    pg_session.add(
        UsageSnapshot(
            tenant_id=tenant.id,
            vendor_id=vendor.id,
            import_batch_id=u_batch.id,
            row_number=1,
            product_name="Core SaaS",
            purchased_seats=25,
            assigned_seats=22,
            active_users=20,
            dormant_users=2,
            snapshot_date=date(2026, 11, 15),
        )
    )
    pg_session.commit()

    return {
        "tenant": tenant,
        "u_req": u_req,
        "u_app": u_app,
        "ctx_req": ctx_req,
        "vendor": vendor,
        "doc": doc,
    }


@asynccontextmanager
async def _make_client(test_database_url: str, tmp_path: Path) -> AsyncIterator[httpx.AsyncClient]:
    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://test") as client:
            yield client


@pytest.mark.asyncio
async def test_phase10_specialized_workflows_policy_and_approval_resume(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup = _setup_vendor_full_context(pg_session, "p10-wf")
    hdr_req = {"Authorization": f"Bearer {_make_jwt(setup['u_req'].id, setup['tenant'].id)}"}
    hdr_app = {"Authorization": f"Bearer {_make_jwt(setup['u_app'].id, setup['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path) as client:
        # 1. CONTRACT_ANALYSIS -> COMPLETED with evidence references
        r_con = await client.post(
            "/api/v1/workflows",
            headers={**hdr_req, "Idempotency-Key": "wf-con-1"},
            json={"workflow_type": "CONTRACT_ANALYSIS", "vendor_id": str(setup["vendor"].id)},
        )
        assert r_con.status_code == 201, r_con.text
        assert r_con.json()["status"] == "COMPLETED"
        assert len(r_con.json()["state_json"]["evidence_references"]) == 5

        # Idempotent replay returns 200 with same workflow ID
        r_con_dup = await client.post(
            "/api/v1/workflows",
            headers={**hdr_req, "Idempotency-Key": "wf-con-1"},
            json={"workflow_type": "CONTRACT_ANALYSIS", "vendor_id": str(setup["vendor"].id)},
        )
        assert r_con_dup.status_code == 200
        assert r_con_dup.json()["id"] == r_con.json()["id"]

        # 2. USAGE_ANALYSIS with target_seats=22 -> ALLOW -> COMPLETED
        r_use_allow = await client.post(
            "/api/v1/workflows",
            headers={**hdr_req, "Idempotency-Key": "wf-use-allow"},
            json={
                "workflow_type": "USAGE_ANALYSIS",
                "vendor_id": str(setup["vendor"].id),
                "input_parameters": {"target_seats": 22},
            },
        )
        assert r_use_allow.status_code == 201
        assert r_use_allow.json()["status"] == "COMPLETED"
        assert r_use_allow.json()["state_json"]["routing_outcome"] == "ALLOW"
        assert r_use_allow.json()["policy_decision_id"] is not None

        # 3. USAGE_ANALYSIS with target_seats=10 -> BLOCK -> NEEDS_REVIEW (never overridden)
        r_use_block = await client.post(
            "/api/v1/workflows",
            headers={**hdr_req, "Idempotency-Key": "wf-use-block"},
            json={
                "workflow_type": "USAGE_ANALYSIS",
                "vendor_id": str(setup["vendor"].id),
                "input_parameters": {"target_seats": 10},
            },
        )
        assert r_use_block.status_code == 201
        assert r_use_block.json()["status"] == "NEEDS_REVIEW"
        assert r_use_block.json()["state_json"]["routing_outcome"] == "BLOCK"
        assert r_use_block.json()["approval_id"] is None

        # 4. USAGE_ANALYSIS target_seats=30 -> STEP_UP -> AWAITING_APPROVAL -> approve -> resume
        r_use_step = await client.post(
            "/api/v1/workflows",
            headers={**hdr_req, "Idempotency-Key": "wf-use-step"},
            json={
                "workflow_type": "USAGE_ANALYSIS",
                "vendor_id": str(setup["vendor"].id),
                "input_parameters": {"target_seats": 30},
            },
        )
        assert r_use_step.status_code == 201
        wf_step_id = r_use_step.json()["id"]
        app_id = r_use_step.json()["approval_id"]
        assert r_use_step.json()["status"] == "AWAITING_APPROVAL"
        assert app_id is not None

        # Resuming before approval -> 409
        r_res_early = await client.post(f"/api/v1/workflows/{wf_step_id}/resume", headers=hdr_req)
        assert r_res_early.status_code == 409

        # Approve in Phase 6 API, then resume Phase 10 workflow -> COMPLETED
        app_det = (await client.get(f"/api/v1/approvals/{app_id}", headers=hdr_app)).json()
        app_hash = app_det["approval"]["payload_hash"]
        r_app_ok = await client.post(
            f"/api/v1/approvals/{app_id}/approve",
            headers=hdr_app,
            json={"payload_hash": app_hash, "comment": "Approved expansion"},
        )
        assert r_app_ok.status_code == 200

        r_res_ok = await client.post(f"/api/v1/workflows/{wf_step_id}/resume", headers=hdr_req)
        assert r_res_ok.status_code == 200
        assert r_res_ok.json()["status"] == "COMPLETED"

        # 5. SPEND_ANALYSIS, RENEWAL_ANALYSIS, SLA_ANALYSIS, FULL_GOVERNANCE_REVIEW
        r_sp = await client.post(
            "/api/v1/workflows",
            headers={**hdr_req, "Idempotency-Key": "wf-spend"},
            json={"workflow_type": "SPEND_ANALYSIS", "vendor_id": str(setup["vendor"].id)},
        )
        assert r_sp.status_code == 201
        assert r_sp.json()["status"] == "COMPLETED"

        r_ren = await client.post(
            "/api/v1/workflows",
            headers={**hdr_req, "Idempotency-Key": "wf-ren"},
            json={"workflow_type": "RENEWAL_ANALYSIS", "vendor_id": str(setup["vendor"].id)},
        )
        assert r_ren.status_code == 201
        assert r_ren.json()["status"] == "COMPLETED"

        r_sla = await client.post(
            "/api/v1/workflows",
            headers={**hdr_req, "Idempotency-Key": "wf-sla"},
            json={
                "workflow_type": "SLA_ANALYSIS",
                "vendor_id": str(setup["vendor"].id),
                "input_parameters": {"observed_uptime_pct": 99.5},
            },
        )
        assert r_sla.status_code == 201
        assert r_sla.json()["status"] == "AWAITING_APPROVAL"

        # Detail endpoint shows agent tasks and checkpoints
        r_det = await client.get(f"/api/v1/workflows/{wf_step_id}", headers=hdr_req)
        assert r_det.status_code == 200
        assert len(r_det.json()["agent_tasks"]) == 1
        assert r_det.json()["checkpoint_count"] >= 2


def test_phase10_agent_failure_retry_insufficient_evidence_and_redaction(
    pg_session: Session,
) -> None:
    setup = _setup_vendor_full_context(pg_session, "p10-retry")
    svc = WorkflowOrchestrationService(session=pg_session, context=setup["ctx_req"])

    # 1. Missing vendor_id on SPEND_ANALYSIS -> INSUFFICIENT_EVIDENCE
    wf_insuf, _ = svc.start_workflow(
        workflow_type="SPEND_ANALYSIS",
        vendor_id=None,
        input_parameters={
            "email": "leak@example.com",
            "api_key": "secret-123",
            "private_key_pem": "-----BEGIN PRIVATE KEY-----\nABC",
        },
        idempotency_key="retry-insuf",
    )
    assert wf_insuf.status == "INSUFFICIENT_EVIDENCE"
    # Sensitive data and PII redacted from persisted state and checkpoints
    state_str = str(wf_insuf.state_json)
    assert "secret-123" not in state_str
    assert "BEGIN PRIVATE KEY" not in state_str
    assert "leak@example.com" not in state_str

    cp_rows = (
        pg_session.execute(
            select(WorkflowCheckpointRecord).where(
                WorkflowCheckpointRecord.workflow_id == wf_insuf.id
            )
        )
        .scalars()
        .all()
    )
    assert cp_rows
    for cp in cp_rows:
        assert "secret-123" not in str(cp.checkpoint_json)
        assert "leak@example.com" not in str(cp.checkpoint_json)

    # 2. Flaky agent fails on attempt 1, succeeds on retry attempt 2
    class _FlakyContractAgent:
        agent_id = "contract_agent"

        def __init__(self) -> None:
            self.calls = 0

        def run(
            self,
            *,
            session: Session,
            context: AuthenticatedContext,
            vendor_id: uuid.UUID | None,
            params: dict[str, Any],
        ) -> AgentResult:
            _ = (session, vendor_id, params)
            self.calls += 1
            if self.calls == 1:
                raise RuntimeError("Transient extraction timeout")
            return AgentResult(
                task_id=uuid.uuid4(),
                tenant_id=context.tenant_id,
                agent_id=self.agent_id,
                status="SUCCEEDED",
                structured_result={"recovered": True},
                evidence_references=[],
                confidence=0.9,
                warnings=[],
                proposed_actions=[],
                created_at=datetime.now(UTC),
            )

    flaky = _FlakyContractAgent()
    wf_retry, _ = svc.start_workflow(
        workflow_type="CONTRACT_ANALYSIS",
        vendor_id=setup["vendor"].id,
        input_parameters={},
        idempotency_key="retry-ok",
        max_retries=1,
        agent_overrides={"contract_agent": flaky},
    )
    assert flaky.calls == 2
    assert wf_retry.status == "COMPLETED"

    # 3. Exhausted retries -> FAILED, then resume_workflow recovers from checkpoint
    class _AlwaysFailAgent:
        agent_id = "contract_agent"

        def run(
            self,
            *,
            session: Session,
            context: AuthenticatedContext,
            vendor_id: uuid.UUID | None,
            params: dict[str, Any],
        ) -> AgentResult:
            _ = (session, context, vendor_id, params)
            raise RuntimeError("Hard failure")

    wf_fail, _ = svc.start_workflow(
        workflow_type="CONTRACT_ANALYSIS",
        vendor_id=setup["vendor"].id,
        input_parameters={},
        idempotency_key="retry-fail",
        max_retries=0,
        agent_overrides={"contract_agent": _AlwaysFailAgent()},
    )
    assert wf_fail.status == "FAILED"

    wf_resumed = svc.resume_workflow(wf_fail.id)
    assert wf_resumed.status == "COMPLETED"


@pytest.mark.asyncio
async def test_phase10_tenant_isolation_and_auth(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    setup_a = _setup_vendor_full_context(pg_session, "p10-ta")
    setup_b = _setup_vendor_full_context(pg_session, "p10-tb")
    hdr_a = {"Authorization": f"Bearer {_make_jwt(setup_a['u_req'].id, setup_a['tenant'].id)}"}
    hdr_b = {"Authorization": f"Bearer {_make_jwt(setup_b['u_req'].id, setup_b['tenant'].id)}"}

    async with _make_client(test_database_url, tmp_path) as client:
        assert (
            await client.post(
                "/api/v1/workflows",
                json={"workflow_type": "CONTRACT_ANALYSIS"},
            )
        ).status_code == 401

        # Tenant B cannot start workflow for Tenant A vendor -> 404
        assert (
            await client.post(
                "/api/v1/workflows",
                headers=hdr_b,
                json={"workflow_type": "CONTRACT_ANALYSIS", "vendor_id": str(setup_a["vendor"].id)},
            )
        ).status_code == 404

        r_a = await client.post(
            "/api/v1/workflows",
            headers={**hdr_a, "Idempotency-Key": "p10-ta-1"},
            json={"workflow_type": "CONTRACT_ANALYSIS", "vendor_id": str(setup_a["vendor"].id)},
        )
        assert r_a.status_code == 201
        wf_a_id = r_a.json()["id"]

        # Tenant B cannot read, resume, or cancel Tenant A workflow -> 404
        assert (await client.get(f"/api/v1/workflows/{wf_a_id}", headers=hdr_b)).status_code == 404
        assert (
            await client.post(f"/api/v1/workflows/{wf_a_id}/resume", headers=hdr_b)
        ).status_code == 404
        assert (
            await client.post(f"/api/v1/workflows/{wf_a_id}/cancel", headers=hdr_b)
        ).status_code == 404

        r_list_b = await client.get("/api/v1/workflows", headers=hdr_b)
        assert r_list_b.status_code == 200
        assert r_list_b.json()["total"] == 0
