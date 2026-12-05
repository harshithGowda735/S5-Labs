"""Tests for Phase 5: Deterministic Policy Decision Engine and immutable decision log."""

import time
import uuid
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
from app.main import create_app
from app.modules.policy_engine.service import PolicyService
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


def _setup_active_policies(
    pg_session: Session,
    prefix: str,
    specs: list[dict[str, Any]],
) -> tuple[Tenant, User, Vendor, list[tuple[uuid.UUID, uuid.UUID]]]:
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
        embedded_text="Policy source commitments.",
        extracted_text="Policy source commitments.",
        character_count=26,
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
        obligations_count=len(specs),
        started_at=now,
        completed_at=now,
    )
    pg_session.add(run)
    pg_session.flush()

    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))
    policy_svc = PolicyService(session=pg_session, context=ctx)
    compiled_pairs: list[tuple[uuid.UUID, uuid.UUID]] = []

    for spec in specs:
        ob = ContractObligation(
            tenant_id=tenant.id,
            document_id=doc.id,
            document_page_id=page.id,
            extraction_run_id=run.id,
            obligation_type=spec["obligation_type"],
            extracted_value=spec["extracted_value"],
            normalized_value=spec.get("normalized_value"),
            source_attribution="EXPLICIT",
            page_number=1,
            evidence_text="Policy source commitments.",
            source_extraction_method="DIRECT_TEXT",
            confidence_score=0.98,
            validation_status="VALIDATED",
            validated_by_user_id=user.id,
            validated_at=now,
            extracted_at=now,
        )
        pg_session.add(ob)
        pg_session.commit()

        ver = policy_svc.compile_obligation(
            ob.id,
            effective_from=spec.get("effective_from"),
            effective_until=spec.get("effective_until"),
        )
        if spec.get("activate", True):
            policy_svc.approve_version(ver.policy_id, ver.id)
            policy_svc.activate_version(ver.policy_id, ver.id)
        compiled_pairs.append((ver.policy_id, ver.id))

    pg_session.commit()
    return tenant, user, vendor, compiled_pairs


@pytest.mark.asyncio
async def test_all_four_outcomes_and_hard_block_precedence(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Verify ALLOW, STEP_UP, RETRIEVE_MORE, and non-overridable BLOCK outcomes."""
    tenant, user, vendor, _ = _setup_active_policies(
        pg_session,
        "p5all",
        [
            {
                "obligation_type": "MIN_SEAT_COMMITMENT",
                "extracted_value": "20 seats",
                "normalized_value": {"seats": 20},
            },
            {
                "obligation_type": "PURCHASED_SEAT_QUANTITY",
                "extracted_value": "25 seats",
                "normalized_value": {"seats": 25},
            },
            {
                "obligation_type": "CONTRACT_VALUE",
                "extracted_value": "USD 10,000",
                "normalized_value": {"amount_minor": 1000000, "currency": "USD"},
            },
        ],
    )
    token = _make_token(user.id, tenant.id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. ALLOW: target_seats=22 is within [20, 25]
            r_allow = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "usage_agent",
                    "actor_type": "AGENT",
                    "action_type": "SEAT_MODIFICATION",
                    "vendor_id": str(vendor.id),
                    "resource_type": "subscription",
                    "resource_id": "sub-1",
                    "proposed_parameters": {"target_seats": 22},
                },
            )
            assert r_allow.status_code == 201
            assert r_allow.json()["outcome"] == "ALLOW"
            assert len(r_allow.json()["evaluated_policies"]) == 2
            assert len(r_allow.json()["evidence_references"]) == 2

            # 2. STEP_UP: target_seats=30 exceeds purchased_seats=25 (while >= min=20)
            r_step = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "usage_agent",
                    "actor_type": "AGENT",
                    "action_type": "SEAT_MODIFICATION",
                    "vendor_id": str(vendor.id),
                    "resource_type": "subscription",
                    "resource_id": "sub-1",
                    "proposed_parameters": {"target_seats": 30},
                },
            )
            assert r_step.status_code == 201
            assert r_step.json()["outcome"] == "STEP_UP"
            assert "EXCEEDS_PURCHASED_SEATS" in r_step.json()["reason_codes"]

            # 3. BLOCK: target_seats=16 violates min_seats=20 (cannot be overridden by ALLOW)
            r_block = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "usage_agent",
                    "actor_type": "AGENT",
                    "action_type": "SEAT_MODIFICATION",
                    "vendor_id": str(vendor.id),
                    "resource_type": "subscription",
                    "resource_id": "sub-1",
                    "proposed_parameters": {"target_seats": 16},
                },
            )
            assert r_block.status_code == 201
            assert r_block.json()["outcome"] == "BLOCK"
            assert "BELOW_MIN_SEAT_COMMITMENT" in r_block.json()["reason_codes"]

            # 4. BLOCK overrides STEP_UP on INVOICE_PAYMENT when duplicate or over cap
            r_pay_block = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "spend_agent",
                    "actor_type": "AGENT",
                    "action_type": "INVOICE_PAYMENT",
                    "vendor_id": str(vendor.id),
                    "resource_type": "invoice",
                    "resource_id": "inv-dup",
                    "proposed_parameters": {"amount_minor": 50000, "currency": "USD"},
                    "context_data": {"is_potential_duplicate": True, "requires_step_up": True},
                },
            )
            assert r_pay_block.status_code == 201
            assert r_pay_block.json()["outcome"] == "BLOCK"
            assert "DUPLICATE_INVOICE_BLOCKED" in r_pay_block.json()["reason_codes"]

            # 5. RETRIEVE_MORE: missing vendor_id or missing required parameters
            r_ret = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "spend_agent",
                    "actor_type": "AGENT",
                    "action_type": "INVOICE_PAYMENT",
                    "vendor_id": None,
                    "resource_type": "invoice",
                    "resource_id": "inv-missing",
                    "proposed_parameters": {"amount_minor": 50000, "currency": "USD"},
                },
            )
            assert r_ret.status_code == 201
            assert r_ret.json()["outcome"] == "RETRIEVE_MORE"
            assert "MISSING_VENDOR_CONTEXT" in r_ret.json()["reason_codes"]


@pytest.mark.asyncio
async def test_renewal_sla_stale_policy_and_deterministic_repeatability(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Verify renewal deadlines, SLA thresholds, stale policy handling, and determinism."""
    tenant, user, vendor, _ = _setup_active_policies(
        pg_session,
        "p5ren",
        [
            {
                "obligation_type": "RENEWAL_NOTICE_PERIOD",
                "extracted_value": "60 days",
                "normalized_value": {"days": 60},
                "effective_from": date(2026, 1, 1),
                "effective_until": date(2026, 12, 31),
            },
            {
                "obligation_type": "RENEWAL_DATE",
                "extracted_value": "2026-12-31",
                "effective_from": date(2026, 1, 1),
                "effective_until": date(2026, 12, 31),
            },
            {
                "obligation_type": "SLA_COMMITMENT",
                "extracted_value": "99.9% uptime",
                "effective_from": date(2026, 1, 1),
                "effective_until": date(2026, 12, 31),
            },
        ],
    )
    token = _make_token(user.id, tenant.id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Renewal notice before deadline (2026-11-01) -> STEP_UP
            r1 = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "renewal_agent",
                    "actor_type": "AGENT",
                    "action_type": "RENEWAL_NOTICE",
                    "vendor_id": str(vendor.id),
                    "resource_type": "contract",
                    "resource_id": "c-1",
                    "proposed_parameters": {"notice_date": "2026-10-15"},
                    "evaluation_date": "2026-10-15",
                },
            )
            assert r1.status_code == 201
            assert r1.json()["outcome"] == "STEP_UP"

            # Repeat identical evaluation -> identical outcome, reason_codes, input_digest
            r1_repeat = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "renewal_agent",
                    "actor_type": "AGENT",
                    "action_type": "RENEWAL_NOTICE",
                    "vendor_id": str(vendor.id),
                    "resource_type": "contract",
                    "resource_id": "c-1",
                    "proposed_parameters": {"notice_date": "2026-10-15"},
                    "evaluation_date": "2026-10-15",
                },
            )
            assert r1_repeat.json()["outcome"] == r1.json()["outcome"]
            assert r1_repeat.json()["reason_codes"] == r1.json()["reason_codes"]
            assert r1_repeat.json()["input_digest"] == r1.json()["input_digest"]
            assert r1_repeat.json()["id"] != r1.json()["id"]

            # Renewal notice after deadline (2026-11-15 > 2026-11-01) -> BLOCK
            r_late = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "renewal_agent",
                    "actor_type": "AGENT",
                    "action_type": "RENEWAL_NOTICE",
                    "vendor_id": str(vendor.id),
                    "resource_type": "contract",
                    "resource_id": "c-1",
                    "proposed_parameters": {"notice_date": "2026-11-15"},
                    "evaluation_date": "2026-11-15",
                },
            )
            assert r_late.json()["outcome"] == "BLOCK"

            # SLA breach (99.5 < 99.9) -> STEP_UP; no breach (99.95 >= 99.9) -> BLOCK
            r_sla_ok = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "sla_agent",
                    "actor_type": "AGENT",
                    "action_type": "SLA_CREDIT_CLAIM",
                    "vendor_id": str(vendor.id),
                    "resource_type": "sla_report",
                    "resource_id": "sla-1",
                    "proposed_parameters": {"observed_uptime_pct": "99.5"},
                    "evaluation_date": "2026-06-01",
                },
            )
            assert r_sla_ok.json()["outcome"] == "STEP_UP"

            r_sla_no_breach = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "sla_agent",
                    "actor_type": "AGENT",
                    "action_type": "SLA_CREDIT_CLAIM",
                    "vendor_id": str(vendor.id),
                    "resource_type": "sla_report",
                    "resource_id": "sla-2",
                    "proposed_parameters": {"observed_uptime_pct": "99.95"},
                    "evaluation_date": "2026-06-01",
                },
            )
            assert r_sla_no_breach.json()["outcome"] == "BLOCK"

            # Expired policy (evaluation_date in 2027) -> RETRIEVE_MORE
            r_stale = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "actor_id": "sla_agent",
                    "actor_type": "AGENT",
                    "action_type": "SLA_CREDIT_CLAIM",
                    "vendor_id": str(vendor.id),
                    "resource_type": "sla_report",
                    "resource_id": "sla-3",
                    "proposed_parameters": {"observed_uptime_pct": "99.5"},
                    "evaluation_date": "2027-02-01",
                },
            )
            assert r_stale.json()["outcome"] == "RETRIEVE_MORE"
            assert "EXPIRED_OR_NOT_YET_EFFECTIVE_POLICY" in r_stale.json()["reason_codes"]


@pytest.mark.asyncio
async def test_historical_decisions_immutable_on_policy_change_and_tenant_isolated(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Policy version updates do not rewrite historical decisions; cross-tenant returns 404."""
    t_a, u_a, v_a, pairs_a = _setup_active_policies(
        pg_session,
        "p5imm",
        [
            {
                "obligation_type": "MIN_SEAT_COMMITMENT",
                "extracted_value": "10 seats",
                "normalized_value": {"seats": 10},
            }
        ],
    )
    t_b, u_b, _, _ = _setup_active_policies(pg_session, "p5tb", [])
    tok_a = _make_token(u_a.id, t_a.id)
    tok_b = _make_token(u_b.id, t_b.id)
    policy_id_a, v1_id_a = pairs_a[0]

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Evaluate under v1 (min_seats=10): target_seats=12 -> ALLOW
            d1 = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={
                    "actor_id": "usage_agent",
                    "actor_type": "AGENT",
                    "action_type": "SEAT_MODIFICATION",
                    "vendor_id": str(v_a.id),
                    "resource_type": "subscription",
                    "resource_id": "sub-imm",
                    "proposed_parameters": {"target_seats": 12},
                },
            )
            assert d1.status_code == 201
            d1_id = d1.json()["id"]
            assert d1.json()["outcome"] == "ALLOW"
            assert d1.json()["evaluated_policies"][0]["policy_version_id"] == str(v1_id_a)

            # Deactivate v1 -> new evaluation sees no active policy -> RETRIEVE_MORE
            assert (
                await client.post(
                    f"/api/v1/policies/{policy_id_a}/deactivate",
                    headers={"Authorization": f"Bearer {tok_a}"},
                )
            ).status_code == 200

            d2 = await client.post(
                "/api/v1/policies/evaluate",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={
                    "actor_id": "usage_agent",
                    "actor_type": "AGENT",
                    "action_type": "SEAT_MODIFICATION",
                    "vendor_id": str(v_a.id),
                    "resource_type": "subscription",
                    "resource_id": "sub-imm",
                    "proposed_parameters": {"target_seats": 12},
                },
            )
            assert d2.json()["outcome"] == "RETRIEVE_MORE"

            # Historical decision d1 remains ALLOW referencing v1!
            hist = await client.get(
                f"/api/v1/policies/decisions/{d1_id}",
                headers={"Authorization": f"Bearer {tok_a}"},
            )
            assert hist.status_code == 200
            assert hist.json()["outcome"] == "ALLOW"
            assert hist.json()["evaluated_policies"][0]["policy_version_id"] == str(v1_id_a)

            # Tenant B cannot evaluate Tenant A's vendor or read Tenant A's decision -> 404
            assert (
                await client.post(
                    "/api/v1/policies/evaluate",
                    headers={"Authorization": f"Bearer {tok_b}"},
                    json={
                        "actor_id": "agent_b",
                        "actor_type": "AGENT",
                        "action_type": "SEAT_MODIFICATION",
                        "vendor_id": str(v_a.id),
                        "resource_type": "subscription",
                        "resource_id": "sub-x",
                        "proposed_parameters": {"target_seats": 12},
                    },
                )
            ).status_code == 404
            assert (
                await client.get(
                    f"/api/v1/policies/decisions/{d1_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (await client.get("/api/v1/policies/decisions")).status_code == 401
