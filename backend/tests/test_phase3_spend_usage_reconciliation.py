"""Tests for Phase 3: Vendor CRUD, Spend/Usage CSV imports, and Deterministic Reconciliation."""

import time
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from app.core.config import Settings
from app.database.models import Document, DocumentPage, Tenant, User
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.main import create_app
from app.modules.reconciliation.analytics import compute_license_metrics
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


def _setup_tenant_user(pg_session: Session, prefix: str) -> tuple[Tenant, User]:
    tenant = Tenant(name=f"{prefix} Co", slug=f"{prefix}-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()
    user = User(
        tenant_id=tenant.id, email=f"{prefix}@test.local", full_name=prefix, status="ACTIVE"
    )
    pg_session.add(user)
    pg_session.commit()
    return tenant, user


def _seed_contract_obligations(
    pg_session: Session,
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    vendor_id: uuid.UUID,
    obligations_spec: list[dict[str, Any]],
) -> None:
    now = datetime.now(UTC)
    doc = Document(
        tenant_id=tenant_id,
        vendor_id=vendor_id,
        uploaded_by_user_id=user_id,
        original_filename="msa.pdf",
        content_type="application/pdf",
        file_size_bytes=1024,
        sha256_hash=uuid.uuid4().hex + uuid.uuid4().hex,
        storage_backend="local",
        storage_key=f"{tenant_id}/{uuid.uuid4()}.pdf",
        extraction_status="EXTRACTED",
        page_count=1,
    )
    pg_session.add(doc)
    pg_session.flush()

    page = DocumentPage(
        tenant_id=tenant_id,
        document_id=doc.id,
        page_number=1,
        extraction_method="DIRECT_TEXT",
        embedded_text="Contract terms and seat commitments.",
        extracted_text="Contract terms and seat commitments.",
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
        tenant_id=tenant_id,
        document_id=doc.id,
        status="COMPLETED",
        provider_name="mock",
        model_name="mock-v1",
        input_page_count=1,
        obligations_count=len(obligations_spec),
        started_at=now,
        completed_at=now,
    )
    pg_session.add(run)
    pg_session.flush()

    for spec in obligations_spec:
        ob = ContractObligation(
            tenant_id=tenant_id,
            document_id=doc.id,
            document_page_id=page.id,
            extraction_run_id=run.id,
            obligation_type=spec["obligation_type"],
            extracted_value=spec.get("extracted_value"),
            normalized_value=spec.get("normalized_value"),
            source_attribution="EXPLICIT",
            page_number=1,
            evidence_text="Contract terms and seat commitments.",
            source_extraction_method="DIRECT_TEXT",
            confidence_score=0.95,
            validation_status=spec["validation_status"],
            validated_by_user_id=user_id if spec["validation_status"] == "VALIDATED" else None,
            validated_at=now if spec["validation_status"] == "VALIDATED" else None,
            extracted_at=now,
        )
        pg_session.add(ob)
    pg_session.commit()


def test_deterministic_license_reconciliation_formula() -> None:
    """Verify safe_reduction = max(0, purchased - max(active, min_seats))."""
    m1 = compute_license_metrics(
        purchased_seats=25,
        assigned_seats=22,
        active_users=16,
        dormant_users=6,
        contractual_min_seats=20,
    )
    assert m1.effective_seat_floor == 20
    assert m1.potential_seat_reduction == 5
    assert m1.unassigned_seats == 3

    m2 = compute_license_metrics(
        purchased_seats=25,
        assigned_seats=24,
        active_users=22,
        dormant_users=2,
        contractual_min_seats=20,
    )
    assert m2.effective_seat_floor == 22
    assert m2.potential_seat_reduction == 3

    m3 = compute_license_metrics(
        purchased_seats=20,
        assigned_seats=18,
        active_users=16,
        dormant_users=2,
        contractual_min_seats=20,
    )
    assert m3.potential_seat_reduction == 0


@pytest.mark.asyncio
async def test_vendor_crud_duplicate_prevention_and_tenant_isolation(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Vendor CRUD prevents duplicates within tenant and isolates across tenants."""
    t_a, u_a = _setup_tenant_user(pg_session, "va")
    t_b, u_b = _setup_tenant_user(pg_session, "vb")
    tok_a = _make_token(u_a.id, t_a.id)
    tok_b = _make_token(u_b.id, t_b.id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Unauthenticated -> 401
            assert (await client.get("/api/v1/vendors")).status_code == 401

            # Create Vendor A
            r1 = await client.post(
                "/api/v1/vendors",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={
                    "name": "Acme SaaS",
                    "legal_name": "Acme SaaS Inc.",
                    "external_ref": "VEND-001",
                    "category": "CRM",
                },
            )
            assert r1.status_code == 201
            v_id = r1.json()["id"]

            # Case-insensitive duplicate in Tenant A -> 409
            dup = await client.post(
                "/api/v1/vendors",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={"name": "acme saas"},
            )
            assert dup.status_code == 409

            # Same name in Tenant B -> 201 (tenant-isolated)
            r_b = await client.post(
                "/api/v1/vendors",
                headers={"Authorization": f"Bearer {tok_b}"},
                json={"name": "Acme SaaS"},
            )
            assert r_b.status_code == 201

            # Update Vendor A
            upd = await client.patch(
                f"/api/v1/vendors/{v_id}",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={"category": "Enterprise CRM"},
            )
            assert upd.status_code == 200
            assert upd.json()["category"] == "Enterprise CRM"

            # Tenant B cannot read or update Tenant A's vendor -> 404
            assert (
                await client.get(
                    f"/api/v1/vendors/{v_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.patch(
                    f"/api/v1/vendors/{v_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                    json={"name": "Hijacked"},
                )
            ).status_code == 404


@pytest.mark.asyncio
async def test_spend_csv_import_validation_and_duplicate_invoice_detection(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Spend CSV import isolates invalid rows and flags duplicate invoices."""
    t_a, u_a = _setup_tenant_user(pg_session, "spenda")
    t_b, u_b = _setup_tenant_user(pg_session, "spendb")
    tok_a = _make_token(u_a.id, t_a.id)
    tok_b = _make_token(u_b.id, t_b.id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            v = await client.post(
                "/api/v1/vendors",
                headers={"Authorization": f"Bearer {tok_a}"},
                json={"name": "CloudBox", "legal_name": "CloudBox LLC", "external_ref": "CB-1"},
            )
            vendor_id = v.json()["id"]

            csv_content = (
                b"vendor,invoice_number,amount,currency,invoice_date,due_date,payment_status\n"
                b"CloudBox,INV-1001,1200.50,USD,2026-01-15,2026-02-14,PAID\n"
                b"CloudBox,INV-1001,1200.50,USD,2026-01-15,2026-02-14,PENDING\n"
                b"CloudBox,INV-BAD,-50.00,USD,2026-01-20,,PAID\n"
                b"UnknownVendor,INV-9999,100.00,USD,2026-01-20,,PAID\n"
            )

            imp = await client.post(
                "/api/v1/spend/import",
                headers={"Authorization": f"Bearer {tok_a}"},
                files={"file": ("jan_spend.csv", csv_content, "text/csv")},
            )
            assert imp.status_code == 201
            body = imp.json()
            assert body["batch"]["status"] == "PARTIAL"
            assert body["batch"]["total_rows"] == 4
            assert body["batch"]["imported_rows"] == 2
            assert body["batch"]["duplicate_rows"] == 1
            assert body["batch"]["invalid_rows"] == 2
            assert body["records"][0]["amount_minor"] == 120050
            assert body["records"][0]["is_potential_duplicate"] is False
            assert body["records"][1]["is_potential_duplicate"] is True
            assert body["records"][1]["duplicate_of_record_id"] == body["records"][0]["id"]

            # Tenant B sees zero records and 404 on Tenant A's batch
            b_recs = await client.get(
                "/api/v1/spend/records",
                headers={"Authorization": f"Bearer {tok_b}"},
            )
            assert b_recs.status_code == 200
            assert b_recs.json()["total"] == 0

            assert (
                await client.get(
                    f"/api/v1/spend/batches/{body['batch']['id']}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404

            # Tenant A can filter duplicates
            dups = await client.get(
                f"/api/v1/spend/records?vendor_id={vendor_id}&is_potential_duplicate=true",
                headers={"Authorization": f"Bearer {tok_a}"},
            )
            assert dups.status_code == 200
            assert dups.json()["total"] == 1


@pytest.mark.asyncio
async def test_usage_csv_import_validation_and_historical_preservation(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Usage CSV import validates seat relationships and preserves historical snapshots."""
    tenant, user = _setup_tenant_user(pg_session, "usage")
    token = _make_token(user.id, tenant.id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            await client.post(
                "/api/v1/vendors",
                headers={"Authorization": f"Bearer {token}"},
                json={"name": "SlackOps"},
            )

            csv1 = (
                b"vendor,product,purchased_seats,assigned_seats,active_users,dormant_users,snapshot_date\n"
                b"SlackOps,Slack Enterprise,25,22,18,4,2026-01-01\n"
                b"SlackOps,Slack Bad,10,15,5,0,2026-01-01\n"
            )
            r1 = await client.post(
                "/api/v1/usage/import",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("usage_jan.csv", csv1, "text/csv")},
            )
            assert r1.status_code == 201
            assert r1.json()["batch"]["status"] == "PARTIAL"
            assert r1.json()["batch"]["imported_rows"] == 1
            assert r1.json()["batch"]["invalid_rows"] == 1

            # Import newer snapshot on 2026-02-01 -> preserves 2026-01-01 snapshot too.
            csv2 = (
                b"vendor,product,purchased_seats,assigned_seats,active_users,dormant_users,snapshot_date\n"
                b"SlackOps,Slack Enterprise,25,22,16,6,2026-02-01\n"
            )
            r2 = await client.post(
                "/api/v1/usage/import",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("usage_feb.csv", csv2, "text/csv")},
            )
            assert r2.status_code == 201

            hist = await client.get(
                "/api/v1/usage/snapshots",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert hist.status_code == 200
            assert hist.json()["total"] == 2
            assert hist.json()["snapshots"][0]["snapshot_date"] == "2026-02-01"
            assert hist.json()["snapshots"][1]["snapshot_date"] == "2026-01-01"


@pytest.mark.asyncio
async def test_contract_reconciliation_ignores_unvalidated_and_detects_discrepancies(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Reconciliation uses only VALIDATED obligations and detects spend/seat discrepancies."""
    tenant, user = _setup_tenant_user(pg_session, "recon")
    token = _make_token(user.id, tenant.id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            v_unval_resp = await client.post(
                "/api/v1/vendors",
                headers={"Authorization": f"Bearer {token}"},
                json={"name": "UnvalVendor"},
            )
            v_unval_id = uuid.UUID(v_unval_resp.json()["id"])

            v_val_resp = await client.post(
                "/api/v1/vendors",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "name": "ValVendor",
                    "legal_name": "ValVendor Corp",
                    "external_ref": "VAL-1",
                },
            )
            v_val_id = uuid.UUID(v_val_resp.json()["id"])

            # Seed unvalidated obligations for UnvalVendor -> must NOT be trusted.
            _seed_contract_obligations(
                pg_session,
                tenant_id=tenant.id,
                user_id=user.id,
                vendor_id=v_unval_id,
                obligations_spec=[
                    {
                        "obligation_type": "MIN_SEAT_COMMITMENT",
                        "extracted_value": "50 seats",
                        "normalized_value": {"seats": 50},
                        "validation_status": "PENDING_REVIEW",
                    }
                ],
            )

            # Seed VALIDATED obligations for ValVendor: min 20 seats, USD 10,000 contract value.
            _seed_contract_obligations(
                pg_session,
                tenant_id=tenant.id,
                user_id=user.id,
                vendor_id=v_val_id,
                obligations_spec=[
                    {
                        "obligation_type": "MIN_SEAT_COMMITMENT",
                        "extracted_value": "20 seats",
                        "normalized_value": {"seats": 20},
                        "validation_status": "VALIDATED",
                    },
                    {
                        "obligation_type": "CONTRACT_VALUE",
                        "extracted_value": "USD 10,000",
                        "normalized_value": {"amount_minor": 1000000, "currency": "USD"},
                        "validation_status": "VALIDATED",
                    },
                ],
            )

            # Import spend exceeding USD 10,000 (USD 12,000 + duplicate USD 1,000 = USD 13,000)
            spend_csv = (
                b"vendor,invoice_number,amount,currency,invoice_date,due_date,payment_status\n"
                b"ValVendor,INV-1,12000.00,USD,2026-01-10,,PAID\n"
                b"ValVendor,INV-1,1000.00,USD,2026-01-11,,PENDING\n"
            )
            assert (
                await client.post(
                    "/api/v1/spend/import",
                    headers={"Authorization": f"Bearer {token}"},
                    files={"file": ("spend.csv", spend_csv, "text/csv")},
                )
            ).status_code == 201

            # Import usage: purchased=25, active=16 -> safe reduction = 5 (min=20)
            usage_csv = (
                b"vendor,product,purchased_seats,assigned_seats,active_users,dormant_users,snapshot_date\n"
                b"ValVendor,Core Suite,25,22,16,6,2026-02-01\n"
            )
            assert (
                await client.post(
                    "/api/v1/usage/import",
                    headers={"Authorization": f"Bearer {token}"},
                    files={"file": ("usage.csv", usage_csv, "text/csv")},
                )
            ).status_code == 201

            # Check UnvalVendor report: unvalidated obligations ignored!
            r_unval = await client.get(
                f"/api/v1/reconciliation/vendors/{v_unval_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r_unval.status_code == 200
            u_body = r_unval.json()
            assert u_body["contract_authority_status"] == "UNVALIDATED_ONLY"
            assert u_body["validated_obligations_count"] == 0
            assert u_body["unvalidated_obligations_ignored_count"] == 1
            assert any(f["code"] == "UNVALIDATED_CONTRACT_OBLIGATIONS" for f in u_body["findings"])

            # Check ValVendor report: deterministic math & discrepancy detection!
            r_val = await client.get(
                f"/api/v1/reconciliation/vendors/{v_val_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r_val.status_code == 200
            v_body = r_val.json()
            assert v_body["contract_authority_status"] == "VALIDATED_CONTRACTS_PRESENT"
            assert v_body["spend_by_currency"][0]["total_spend_minor"] == 1300000
            assert v_body["spend_by_currency"][0]["variance_minor"] == 300000
            lic = v_body["license_reconciliations"][0]
            assert lic["contractual_min_seats"] == 20
            assert lic["effective_seat_floor"] == 20
            assert lic["potential_seat_reduction"] == 5
            assert lic["savings_status"] == "DISCREPANCY_DETECTED_UNCONFIRMED"
            assert lic["confirmed_savings_minor"] is None
            codes = {f["code"] for f in v_body["findings"]}
            assert {"DUPLICATE_INVOICE", "SPEND_EXCEEDS_CONTRACT", "OVER_PURCHASED_SEATS"} <= codes

            # Tenant-wide summary
            summary = await client.get(
                "/api/v1/reconciliation/summary",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert summary.status_code == 200
            s_body = summary.json()
            assert s_body["total_vendors"] == 2
            assert s_body["total_potential_seat_reduction"] == 5
            assert s_body["total_dormant_users"] == 6
            assert s_body["total_duplicate_invoices"] == 1
