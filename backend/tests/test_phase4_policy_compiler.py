"""Tests for Phase 4: Contract-to-Policy Compiler and versioned policy lifecycle."""

import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from app.core.auth import AuthenticatedContext
from app.core.config import Settings
from app.database.models import Document, DocumentPage, Tenant, User, Vendor
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.database.models.policy import Policy
from app.database.session import create_session_factory
from app.main import create_app
from app.modules.policy_engine.service import PolicyService, PolicyServiceError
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


def _setup_tenant_user_vendor(
    pg_session: Session, prefix: str
) -> tuple[Tenant, User, Vendor, Document, DocumentPage, ObligationExtractionRun]:
    now = datetime.now(UTC)
    tenant = Tenant(name=f"{prefix} Co", slug=f"{prefix}-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()

    user = User(
        tenant_id=tenant.id, email=f"{prefix}@test.local", full_name=prefix, status="ACTIVE"
    )
    pg_session.add(user)
    vendor = Vendor(tenant_id=tenant.id, name=f"{prefix} Vendor", status="ACTIVE")
    pg_session.add(vendor)
    pg_session.flush()

    doc = Document(
        tenant_id=tenant.id,
        vendor_id=vendor.id,
        uploaded_by_user_id=user.id,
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
        embedded_text="Contract commitments and SLA terms.",
        extracted_text="Contract commitments and SLA terms.",
        character_count=35,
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
        obligations_count=1,
        started_at=now,
        completed_at=now,
    )
    pg_session.add(run)
    pg_session.commit()
    return tenant, user, vendor, doc, page, run


def _add_obligation(
    pg_session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    doc_id: uuid.UUID,
    page_id: uuid.UUID,
    run_id: uuid.UUID,
    obligation_type: str,
    extracted_value: str | None,
    normalized_value: dict[str, Any] | None = None,
    validation_status: str = "VALIDATED",
    is_active: bool = True,
) -> ContractObligation:
    now = datetime.now(UTC)
    ob = ContractObligation(
        tenant_id=tenant_id,
        document_id=doc_id,
        document_page_id=page_id,
        extraction_run_id=run_id,
        obligation_type=obligation_type,
        extracted_value=extracted_value,
        normalized_value=normalized_value,
        source_attribution="EXPLICIT",
        page_number=1,
        evidence_text="Contract commitments and SLA terms.",
        source_extraction_method="DIRECT_TEXT",
        confidence_score=0.96,
        validation_status=validation_status,
        is_active=is_active,
        validated_by_user_id=user_id if validation_status == "VALIDATED" else None,
        validated_at=now if validation_status == "VALIDATED" else None,
        extracted_at=now,
    )
    pg_session.add(ob)
    pg_session.commit()
    return ob


@pytest.mark.asyncio
async def test_compile_supported_obligations_and_preserve_traceability(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Validated obligations compile deterministically into PENDING_APPROVAL policy versions."""
    tenant, user, vendor, doc, page, run = _setup_tenant_user_vendor(pg_session, "p4ok")
    token = _make_token(user.id, tenant.id)

    ob_seats = _add_obligation(
        pg_session,
        tenant_id=tenant.id,
        user_id=user.id,
        doc_id=doc.id,
        page_id=page.id,
        run_id=run.id,
        obligation_type="MIN_SEAT_COMMITMENT",
        extracted_value="20 seats",
        normalized_value={"seats": 20},
    )
    ob_val = _add_obligation(
        pg_session,
        tenant_id=tenant.id,
        user_id=user.id,
        doc_id=doc.id,
        page_id=page.id,
        run_id=run.id,
        obligation_type="CONTRACT_VALUE",
        extracted_value="USD 120,000",
        normalized_value={"amount_minor": 12000000, "currency": "USD"},
    )
    ob_sla = _add_obligation(
        pg_session,
        tenant_id=tenant.id,
        user_id=user.id,
        doc_id=doc.id,
        page_id=page.id,
        run_id=run.id,
        obligation_type="SLA_COMMITMENT",
        extracted_value="99.9% monthly uptime",
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r1 = await client.post(
                f"/api/v1/policies/compile/{ob_seats.id}",
                headers={"Authorization": f"Bearer {token}"},
                json={"effective_from": "2026-01-01", "effective_until": "2026-12-31"},
            )
            assert r1.status_code == 201
            b1 = r1.json()
            assert b1["policy_type"] == "SEAT_COMMITMENT_FLOOR"
            assert b1["status"] == "PENDING_APPROVAL"
            assert b1["version_num"] == 1
            assert b1["parameters_json"] == {"min_seats": 20, "enforce_floor": True}
            assert b1["source_obligation_id"] == str(ob_seats.id)
            assert b1["source_document_id"] == str(doc.id)
            assert b1["source_page_number"] == 1
            assert b1["vendor_id"] == str(vendor.id)
            assert b1["compilation_metadata"]["compiler_version"] == "1.0.0"

            r2 = await client.post(
                f"/api/v1/policies/compile/{ob_val.id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r2.status_code == 201
            assert r2.json()["policy_type"] == "SPEND_CAP"
            assert r2.json()["parameters_json"]["max_amount_minor"] == 12000000
            assert r2.json()["parameters_json"]["currency"] == "USD"

            r3 = await client.post(
                f"/api/v1/policies/compile/{ob_sla.id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r3.status_code == 201
            assert r3.json()["policy_type"] == "SLA_THRESHOLD"
            assert r3.json()["parameters_json"]["uptime_threshold_pct"] == "99.9"

            listed = await client.get(
                "/api/v1/policies",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert listed.status_code == 200
            assert listed.json()["total"] == 3


@pytest.mark.asyncio
async def test_rejects_unvalidated_inactive_ambiguous_and_unsupported_obligations(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Compiler blocks unvalidated, inactive, incomplete, and unsupported obligations."""
    tenant, user, _, doc, page, run = _setup_tenant_user_vendor(pg_session, "p4bad")
    token = _make_token(user.id, tenant.id)

    ob_pending = _add_obligation(
        pg_session,
        tenant_id=tenant.id,
        user_id=user.id,
        doc_id=doc.id,
        page_id=page.id,
        run_id=run.id,
        obligation_type="MIN_SEAT_COMMITMENT",
        extracted_value="20 seats",
        validation_status="PENDING_REVIEW",
    )
    ob_rejected = _add_obligation(
        pg_session,
        tenant_id=tenant.id,
        user_id=user.id,
        doc_id=doc.id,
        page_id=page.id,
        run_id=run.id,
        obligation_type="MIN_SEAT_COMMITMENT",
        extracted_value="20 seats",
        validation_status="REJECTED",
    )
    ob_inactive = _add_obligation(
        pg_session,
        tenant_id=tenant.id,
        user_id=user.id,
        doc_id=doc.id,
        page_id=page.id,
        run_id=run.id,
        obligation_type="MIN_SEAT_COMMITMENT",
        extracted_value="20 seats",
        validation_status="VALIDATED",
        is_active=False,
    )
    ob_ambiguous = _add_obligation(
        pg_session,
        tenant_id=tenant.id,
        user_id=user.id,
        doc_id=doc.id,
        page_id=page.id,
        run_id=run.id,
        obligation_type="CONTRACT_VALUE",
        extracted_value="TBD per schedule",
        validation_status="VALIDATED",
    )
    ob_unsupported = _add_obligation(
        pg_session,
        tenant_id=tenant.id,
        user_id=user.id,
        doc_id=doc.id,
        page_id=page.id,
        run_id=run.id,
        obligation_type="OTHER",
        extracted_value="Custom clause",
        validation_status="VALIDATED",
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            for bad_ob in (ob_pending, ob_rejected, ob_inactive, ob_ambiguous, ob_unsupported):
                resp = await client.post(
                    f"/api/v1/policies/compile/{bad_ob.id}",
                    headers={"Authorization": f"Bearer {token}"},
                )
                assert resp.status_code == 422


@pytest.mark.asyncio
async def test_policy_versioning_approval_activation_supersession_and_deactivation(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Recompilation preserves version history; activation supersedes prior active version."""
    tenant, user, _, doc, page, run = _setup_tenant_user_vendor(pg_session, "p4life")
    token = _make_token(user.id, tenant.id)

    ob = _add_obligation(
        pg_session,
        tenant_id=tenant.id,
        user_id=user.id,
        doc_id=doc.id,
        page_id=page.id,
        run_id=run.id,
        obligation_type="RENEWAL_NOTICE_PERIOD",
        extracted_value="60 days",
        normalized_value={"days": 60},
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Compile v1
            c1 = await client.post(
                f"/api/v1/policies/compile/{ob.id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert c1.status_code == 201
            v1_id = c1.json()["id"]
            policy_id = c1.json()["policy_id"]

            # Cannot activate unapproved v1 -> 422
            bad_act = await client.post(
                f"/api/v1/policies/{policy_id}/versions/{v1_id}/activate",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert bad_act.status_code == 422

            # Approve & activate v1
            ap1 = await client.post(
                f"/api/v1/policies/{policy_id}/versions/{v1_id}/approve",
                headers={"Authorization": f"Bearer {token}"},
                json={"review_notes": "Approved notice policy."},
            )
            assert ap1.status_code == 200
            assert ap1.json()["status"] == "APPROVED"

            ac1 = await client.post(
                f"/api/v1/policies/{policy_id}/versions/{v1_id}/activate",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ac1.status_code == 200
            assert ac1.json()["status"] == "ACTIVE"

            # Recompile same obligation -> creates v2 in PENDING_APPROVAL while v1 stays ACTIVE
            c2 = await client.post(
                f"/api/v1/policies/compile/{ob.id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert c2.status_code == 201
            v2_id = c2.json()["id"]
            assert c2.json()["version_num"] == 2
            assert c2.json()["status"] == "PENDING_APPROVAL"

            # Approve & activate v2 -> v1 becomes SUPERSEDED
            assert (
                await client.post(
                    f"/api/v1/policies/{policy_id}/versions/{v2_id}/approve",
                    headers={"Authorization": f"Bearer {token}"},
                )
            ).status_code == 200
            assert (
                await client.post(
                    f"/api/v1/policies/{policy_id}/versions/{v2_id}/activate",
                    headers={"Authorization": f"Bearer {token}"},
                )
            ).status_code == 200

            versions = await client.get(
                f"/api/v1/policies/{policy_id}/versions",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert versions.status_code == 200
            vlist = versions.json()["versions"]
            assert [v["version_num"] for v in vlist] == [2, 1]
            assert vlist[0]["status"] == "ACTIVE"
            assert vlist[1]["status"] == "SUPERSEDED"

            # Deactivate policy
            deact = await client.post(
                f"/api/v1/policies/{policy_id}/deactivate",
                headers={"Authorization": f"Bearer {token}"},
                json={"review_notes": "Contract expired."},
            )
            assert deact.status_code == 200
            assert deact.json()["policy"]["status"] == "INACTIVE"
            assert deact.json()["policy"]["active_version_id"] is None
            assert deact.json()["versions"][0]["status"] == "INACTIVE"


@pytest.mark.asyncio
async def test_policy_endpoints_enforce_auth_tenant_isolation_and_locking(
    pg_engine: Any,
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Enforce JWT auth (401), tenant isolation (404), and row-lock concurrency (409)."""
    t_a, u_a, _, doc_a, page_a, run_a = _setup_tenant_user_vendor(pg_session, "p4ta")
    t_b, u_b, _, _, _, _ = _setup_tenant_user_vendor(pg_session, "p4tb")
    tok_a = _make_token(u_a.id, t_a.id)
    tok_b = _make_token(u_b.id, t_b.id)

    ob_a = _add_obligation(
        pg_session,
        tenant_id=t_a.id,
        user_id=u_a.id,
        doc_id=doc_a.id,
        page_id=page_a.id,
        run_id=run_a.id,
        obligation_type="PURCHASED_SEAT_QUANTITY",
        extracted_value="50 seats",
        normalized_value={"seats": 50},
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            assert (await client.get("/api/v1/policies")).status_code == 401

            comp = await client.post(
                f"/api/v1/policies/compile/{ob_a.id}",
                headers={"Authorization": f"Bearer {tok_a}"},
            )
            assert comp.status_code == 201
            policy_id = uuid.UUID(comp.json()["policy_id"])
            version_id = comp.json()["id"]

            # Tenant B cannot compile Tenant A's obligation or access/mutate Tenant A's policy.
            assert (
                await client.post(
                    f"/api/v1/policies/compile/{ob_a.id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.get(
                    f"/api/v1/policies/{policy_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.post(
                    f"/api/v1/policies/{policy_id}/versions/{version_id}/approve",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404

    # Concurrent row lock on Policy returns 409 Conflict.
    pg_session.execute(select(Policy).where(Policy.id == policy_id).with_for_update()).scalar_one()
    factory2 = create_session_factory(pg_engine)
    session2 = factory2()
    try:
        ctx_a = AuthenticatedContext(user_id=u_a.id, tenant_id=t_a.id, subject=str(u_a.id))
        svc2 = PolicyService(session=session2, context=ctx_a)
        with pytest.raises(PolicyServiceError) as lock_err:
            svc2.approve_version(policy_id, uuid.UUID(version_id))
        assert lock_err.value.status_code == 409
    finally:
        session2.close()
        pg_session.rollback()
