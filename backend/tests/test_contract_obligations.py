"""Unit and PostgreSQL integration tests for P2-004 contract obligation extraction."""

import time
import uuid
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
import httpx
import jwt
import pytest
from app.api.obligations import get_llm_provider
from app.core.auth import AuthenticatedContext
from app.core.config import Settings
from app.database.models import Document, Tenant, User
from app.database.models.obligation import ContractObligation, ObligationExtractionRun
from app.database.session import create_session_factory
from app.main import create_app
from app.modules.contract_intelligence.llm import MockLLMProvider, UnconfiguredLLMProvider
from app.modules.contract_intelligence.schemas import (
    ContractObligationExtractionOutput,
    ExtractedObligationCandidate,
)
from app.modules.contract_intelligence.service import (
    ContractIntelligenceError,
    ContractIntelligenceService,
)
from app.modules.ingestion.ocr import OCRPageResult, OCRTextRegion
from app.modules.ingestion.service import IngestionService
from app.modules.ingestion.storage import LocalDocumentStorage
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
        S5_OBLIGATION_MIN_CONFIDENCE=0.80,
    )


def _build_pdf(pages_text: list[str | None]) -> bytes:
    doc = fitz.open()
    try:
        for text in pages_text:
            page = doc.new_page()
            if text is not None:
                page.insert_textbox(fitz.Rect(72, 72, 540, 720), text)
        return bytes(doc.tobytes())
    finally:
        doc.close()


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


def _upload_and_extract_pdf(
    *,
    pg_session: Session,
    tmp_path: Path,
    tenant: Tenant,
    user: User,
    pages_text: list[str | None],
    ocr_engine: Any = None,
) -> Document:
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))
    storage = LocalDocumentStorage(tmp_path)
    ingestion = IngestionService(
        session=pg_session,
        storage=storage,
        context=ctx,
        max_upload_size_mb=5,
        ocr_engine=ocr_engine,
        ocr_enabled=ocr_engine is not None,
    )
    doc, _ = ingestion.upload_pdf(
        filename="contract.pdf",
        content_type="application/pdf",
        data=_build_pdf(pages_text),
    )
    extracted_doc, _, _ = ingestion.extract_document_text(doc.id)
    return extracted_doc


class _StubOCR:
    def extract_text(self, image_bytes: bytes, *, timeout_seconds: float) -> OCRPageResult:
        return OCRPageResult(
            text="Customer commits to 99.9% monthly uptime SLA and Net 30 payment terms.",
            confidence=0.92,
            duration_ms=10,
            regions=[OCRTextRegion(text="99.9% monthly uptime SLA", confidence=0.92, bbox=None)],
            warnings=[],
        )


@pytest.mark.asyncio
async def test_successful_structured_extraction_and_evidence_endpoints(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Structured extraction persists evidence-backed obligations in PENDING_REVIEW state."""
    tenant, user = _setup_tenant_user(pg_session, "obok")
    token = _make_token(user.id, tenant.id)
    page1 = (
        "Master Services Agreement effective 2026-01-01 through 2026-12-31. "
        "Annual contract value is USD 120,000 billed quarterly, Net 30."
    )
    page2 = (
        "Customer purchases 100 seats with a minimum seat commitment of 75 seats. "
        "Non-renewal notice must be provided 60 days prior to expiration."
    )
    doc = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=tenant,
        user=user,
        pages_text=[page1, page2],
    )

    mock_llm = MockLLMProvider(
        response=ContractObligationExtractionOutput(
            obligations=[
                ExtractedObligationCandidate(
                    obligation_type="CONTRACT_VALUE",
                    extracted_value="USD 120,000",
                    normalized_value={"amount_minor": 12000000, "currency": "USD"},
                    source_attribution="EXPLICIT",
                    page_number=1,
                    evidence_text="Annual contract value is USD 120,000 billed quarterly",
                    confidence_score=0.96,
                ),
                ExtractedObligationCandidate(
                    obligation_type="MIN_SEAT_COMMITMENT",
                    extracted_value="75 seats",
                    normalized_value={"seats": 75},
                    source_attribution="EXPLICIT",
                    page_number=2,
                    evidence_text="minimum seat commitment of 75 seats",
                    confidence_score=0.94,
                ),
                ExtractedObligationCandidate(
                    obligation_type="RENEWAL_NOTICE_PERIOD",
                    extracted_value="60 days",
                    normalized_value={"days": 60},
                    source_attribution="EXPLICIT",
                    page_number=2,
                    evidence_text="Non-renewal notice must be provided 60 days prior to expiration",
                    confidence_score=0.95,
                ),
            ],
            unresolved_fields=["SLA_COMMITMENT"],
        )
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_llm_provider] = lambda: mock_llm
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post(
                f"/api/v1/documents/{doc.id}/obligations/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp.status_code == 200
            body = resp.json()
            assert body["reused_existing"] is False
            assert body["run"]["status"] == "COMPLETED"
            assert body["run"]["obligations_count"] == 3
            assert body["run"]["unresolved_fields"] == ["SLA_COMMITMENT"]
            assert len(body["obligations"]) == 3
            assert all(o["validation_status"] == "PENDING_REVIEW" for o in body["obligations"])
            assert body["obligations"][0]["page_number"] == 1
            assert body["obligations"][1]["page_number"] == 2

            # Duplicate/repeated request reuses completed extraction without calling LLM again.
            resp2 = await client.post(
                f"/api/v1/documents/{doc.id}/obligations/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert resp2.status_code == 200
            assert resp2.json()["reused_existing"] is True
            assert mock_llm.calls == 1

            # List & Evidence endpoints.
            ob_id = next(
                o["id"]
                for o in body["obligations"]
                if o["obligation_type"] == "MIN_SEAT_COMMITMENT"
            )
            listed = await client.get(
                f"/api/v1/documents/{doc.id}/obligations?obligation_type=MIN_SEAT_COMMITMENT",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert listed.status_code == 200
            assert listed.json()["total"] == 1

            evidence = await client.get(
                f"/api/v1/obligations/{ob_id}/evidence",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert evidence.status_code == 200
            ev_body = evidence.json()
            assert ev_body["document_id"] == str(doc.id)
            assert ev_body["page_number"] == 2
            assert ev_body["source_extraction_method"] == "DIRECT_TEXT"
            assert "75 seats" in ev_body["evidence_text"]


def test_low_confidence_inferred_unresolved_ocr_and_invalid_page_handling(
    pg_session: Session,
    tmp_path: Path,
) -> None:
    """Ambiguous, OCR-sourced, ungrounded, or unresolved values route to NEEDS_CORRECTION."""
    tenant, user = _setup_tenant_user(pg_session, "obgate")
    doc = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=tenant,
        user=user,
        pages_text=[
            "Standard agreement with 30-day termination notice for convenience.",
            None,  # Scanned page -> OCR
        ],
        ocr_engine=_StubOCR(),
    )
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))
    mock_llm = MockLLMProvider(
        response=ContractObligationExtractionOutput(
            obligations=[
                # Unresolved value -> must not fabricate, routes to NEEDS_CORRECTION
                ExtractedObligationCandidate(
                    obligation_type="CONTRACT_VALUE",
                    extracted_value=None,
                    source_attribution="UNRESOLVED",
                    page_number=1,
                    evidence_text="Standard agreement",
                    confidence_score=0.40,
                ),
                # Inferred + non-verbatim excerpt -> NEEDS_CORRECTION
                ExtractedObligationCandidate(
                    obligation_type="TERMINATION_CONDITION",
                    extracted_value="30 days written notice",
                    source_attribution="INFERRED",
                    page_number=1,
                    evidence_text="non-verbatim paraphrase not in page text",
                    confidence_score=0.88,
                ),
                # OCR-sourced page -> NEEDS_CORRECTION even with high confidence
                ExtractedObligationCandidate(
                    obligation_type="SLA_COMMITMENT",
                    extracted_value="99.9% monthly uptime",
                    source_attribution="EXPLICIT",
                    page_number=2,
                    evidence_text="99.9% monthly uptime SLA",
                    confidence_score=0.95,
                ),
                # Invalid page_number -> dropped with warning, never fabricated
                ExtractedObligationCandidate(
                    obligation_type="PAYMENT_TERMS",
                    extracted_value="Net 45",
                    source_attribution="EXPLICIT",
                    page_number=99,
                    evidence_text="Net 45",
                    confidence_score=0.99,
                ),
            ],
        )
    )
    service = ContractIntelligenceService(
        session=pg_session,
        context=ctx,
        llm_provider=mock_llm,
        min_confidence=0.80,
    )
    run, obligations, _ = service.extract_obligations(doc.id)
    assert run.status == "COMPLETED"
    assert len(obligations) == 3
    assert any("invalid page_number=99" in w for w in run.warnings)
    assert all(o.validation_status == "NEEDS_CORRECTION" for o in obligations)
    by_type = {o.obligation_type: o for o in obligations}
    assert by_type["CONTRACT_VALUE"].extracted_value is None
    assert by_type["CONTRACT_VALUE"].source_attribution == "UNRESOLVED"
    assert by_type["SLA_COMMITMENT"].source_extraction_method == "OCR"


@pytest.mark.asyncio
async def test_human_validation_and_correction_workflow(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Authorized user can validate, correct, or reject obligations; unresolved cannot validate."""
    tenant, user = _setup_tenant_user(pg_session, "obval")
    token = _make_token(user.id, tenant.id)
    doc = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=tenant,
        user=user,
        pages_text=[
            "Agreement price is listed as TBD pending final schedule "
            "and commercial order form execution."
        ],
    )
    mock_llm = MockLLMProvider(
        response=ContractObligationExtractionOutput(
            obligations=[
                ExtractedObligationCandidate(
                    obligation_type="CONTRACT_VALUE",
                    extracted_value=None,
                    source_attribution="UNRESOLVED",
                    page_number=1,
                    evidence_text="Agreement price is listed as TBD",
                    confidence_score=0.50,
                )
            ]
        )
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_llm_provider] = lambda: mock_llm
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            ext = await client.post(
                f"/api/v1/documents/{doc.id}/obligations/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            ob_id = ext.json()["obligations"][0]["id"]

            # Cannot validate an unresolved obligation without providing corrected_value.
            bad_val = await client.patch(
                f"/api/v1/obligations/{ob_id}/validation",
                headers={"Authorization": f"Bearer {token}"},
                json={"validation_status": "VALIDATED"},
            )
            assert bad_val.status_code == 422

            # Provide human correction and validate.
            good_val = await client.patch(
                f"/api/v1/obligations/{ob_id}/validation",
                headers={"Authorization": f"Bearer {token}"},
                json={
                    "validation_status": "VALIDATED",
                    "corrected_value": "USD 50,000",
                    "review_notes": "Confirmed from signed order form.",
                },
            )
            assert good_val.status_code == 200
            vbody = good_val.json()
            assert vbody["validation_status"] == "VALIDATED"
            assert vbody["corrected_value"] == "USD 50,000"
            assert vbody["effective_value"] == "USD 50,000"
            assert vbody["validated_by_user_id"] == str(user.id)
            assert vbody["validated_at"] is not None


@pytest.mark.asyncio
async def test_malformed_llm_output_and_unconfigured_provider_fail_safely(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Malformed model JSON returns 502 and marks run FAILED; disabled LLM returns 503."""
    tenant, user = _setup_tenant_user(pg_session, "obbad")
    token = _make_token(user.id, tenant.id)
    doc = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=tenant,
        user=user,
        pages_text=[
            "Master Services Agreement: Net 30 payment terms apply "
            "to all undisputed invoices issued hereunder."
        ],
    )

    bad_llm = MockLLMProvider(response='{"obligations": [{"obligation_type": "BOGUS"}]}')
    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_llm_provider] = lambda: bad_llm
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r_bad = await client.post(
                f"/api/v1/documents/{doc.id}/obligations/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r_bad.status_code == 502

            runs = (
                pg_session.execute(
                    select(ObligationExtractionRun).where(
                        ObligationExtractionRun.document_id == doc.id
                    )
                )
                .scalars()
                .all()
            )
            assert any(
                r.status == "FAILED" and r.error_code == "LLM_RESPONSE_INVALID" for r in runs
            )

    app.dependency_overrides[get_llm_provider] = lambda: UnconfiguredLLMProvider()
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r_unconf = await client.post(
                f"/api/v1/documents/{doc.id}/obligations/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r_unconf.status_code == 503


@pytest.mark.asyncio
async def test_obligation_endpoints_enforce_auth_tenant_isolation_and_preconditions(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Enforce JWT auth (401), tenant isolation (404), and unextracted document guard (422)."""
    t_a, u_a = _setup_tenant_user(pg_session, "obta")
    t_b, u_b = _setup_tenant_user(pg_session, "obtb")
    tok_a = _make_token(u_a.id, t_a.id)
    tok_b = _make_token(u_b.id, t_b.id)

    doc_a = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=t_a,
        user=u_a,
        pages_text=[
            "Master Services Agreement commercial schedule: Payment frequency is annual in advance."
        ],
    )
    # Create an unextracted PENDING document for Tenant A.
    ctx_a = AuthenticatedContext(user_id=u_a.id, tenant_id=t_a.id, subject=str(u_a.id))
    pending_doc, _ = IngestionService(
        session=pg_session,
        storage=LocalDocumentStorage(tmp_path),
        context=ctx_a,
        max_upload_size_mb=5,
    ).upload_pdf(
        filename="pending.pdf",
        content_type="application/pdf",
        data=_build_pdf(["Pending extraction text."]),
    )

    mock_llm = MockLLMProvider(
        response=ContractObligationExtractionOutput(
            obligations=[
                ExtractedObligationCandidate(
                    obligation_type="PAYMENT_FREQUENCY",
                    extracted_value="annual in advance",
                    source_attribution="EXPLICIT",
                    page_number=1,
                    evidence_text="Payment frequency is annual in advance",
                    confidence_score=0.95,
                )
            ]
        )
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_llm_provider] = lambda: mock_llm
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # Unauthenticated request -> 401
            unauth = await client.post(f"/api/v1/documents/{doc_a.id}/obligations/extract")
            assert unauth.status_code == 401

            # Pending document -> 422
            not_ready = await client.post(
                f"/api/v1/documents/{pending_doc.id}/obligations/extract",
                headers={"Authorization": f"Bearer {tok_a}"},
            )
            assert not_ready.status_code == 422

            # Tenant A extracts successfully
            ok = await client.post(
                f"/api/v1/documents/{doc_a.id}/obligations/extract",
                headers={"Authorization": f"Bearer {tok_a}"},
            )
            assert ok.status_code == 200
            ob_id = ok.json()["obligations"][0]["id"]

            # Tenant B cannot extract, list, get, inspect evidence, or validate Tenant A's data.
            assert (
                await client.post(
                    f"/api/v1/documents/{doc_a.id}/obligations/extract",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.get(
                    f"/api/v1/documents/{doc_a.id}/obligations",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.get(
                    f"/api/v1/obligations/{ob_id}",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.get(
                    f"/api/v1/obligations/{ob_id}/evidence",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.patch(
                    f"/api/v1/obligations/{ob_id}/validation",
                    headers={"Authorization": f"Bearer {tok_b}"},
                    json={"validation_status": "REJECTED"},
                )
            ).status_code == 404


def test_concurrent_obligation_extraction_blocked_with_409(
    pg_engine: Any,
    pg_session: Session,
    tmp_path: Path,
) -> None:
    """Concurrent obligation extraction on the same document fails fast with 409 Conflict."""
    tenant, user = _setup_tenant_user(pg_session, "oblock")
    doc = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=tenant,
        user=user,
        pages_text=["Net 30 payment terms apply."],
    )
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))

    pg_session.execute(select(Document).where(Document.id == doc.id).with_for_update()).scalar_one()

    factory2 = create_session_factory(pg_engine)
    session2 = factory2()
    try:
        svc2 = ContractIntelligenceService(
            session=session2,
            context=ctx,
            llm_provider=MockLLMProvider(),
        )
        with pytest.raises(ContractIntelligenceError) as err:
            svc2.extract_obligations(doc.id)
        assert err.value.status_code == 409
    finally:
        session2.close()
        pg_session.rollback()


def test_concurrent_inflight_extraction_blocked_and_expired_run_recovered(
    pg_engine: Any,
    pg_session: Session,
    tmp_path: Path,
) -> None:
    """Active RUNNING run blocks concurrent requests with 409; expired lease is recovered."""
    tenant, user = _setup_tenant_user(pg_session, "obrunlease")
    doc = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=tenant,
        user=user,
        pages_text=[
            "Master Services Agreement: minimum seat commitment is 20 seats per billing cycle."
        ],
    )
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))

    # Worker 1 claims a lease and is in flight (Stage 1 committed, Stage 2 running).
    svc1 = ContractIntelligenceService(
        session=pg_session,
        context=ctx,
        llm_provider=MockLLMProvider(),
        lease_seconds=60.0,
    )
    run1_id, lease1, snapshots1, reused1 = svc1._claim_obligation_run(doc.id, force=False)
    assert reused1 is None

    factory2 = create_session_factory(pg_engine)
    session2 = factory2()
    try:
        svc2 = ContractIntelligenceService(
            session=session2,
            context=ctx,
            llm_provider=MockLLMProvider(
                response=ContractObligationExtractionOutput(
                    obligations=[
                        ExtractedObligationCandidate(
                            obligation_type="MIN_SEAT_COMMITMENT",
                            extracted_value="20 seats",
                            source_attribution="EXPLICIT",
                            page_number=1,
                            evidence_text="minimum seat commitment is 20 seats",
                            confidence_score=0.95,
                        )
                    ]
                )
            ),
            lease_seconds=60.0,
        )
        # Concurrent request while run1 is active -> 409 Conflict.
        with pytest.raises(ContractIntelligenceError) as active_err:
            svc2.extract_obligations(doc.id)
        assert active_err.value.status_code == 409

        # Expire run1's lease -> Worker 2 reclaims and completes cleanly.
        from datetime import UTC, datetime, timedelta

        run1_row = pg_session.execute(
            select(ObligationExtractionRun).where(ObligationExtractionRun.id == run1_id)
        ).scalar_one()
        run1_row.lease_expires_at = datetime.now(UTC) - timedelta(seconds=5)
        pg_session.commit()

        run2, obligations2, reused2 = svc2.extract_obligations(doc.id)
        assert reused2 is False
        assert run2.status == "COMPLETED"
        assert len(obligations2) == 1

        pg_session.expire_all()
        refreshed_run1 = pg_session.execute(
            select(ObligationExtractionRun).where(ObligationExtractionRun.id == run1_id)
        ).scalar_one()
        assert refreshed_run1.status == "FAILED"
        assert refreshed_run1.error_code == "LEASE_EXPIRED"

        # Stale Worker 1 cannot persist results with expired lease1 -> 409 LEASE_LOST.
        with pytest.raises(ContractIntelligenceError) as stale_err:
            svc1._persist_obligation_results(
                document_id=doc.id,
                run_id=run1_id,
                lease_id=lease1,
                pages_by_num={p.page_number: p for p in snapshots1},
                llm_output=ContractObligationExtractionOutput(obligations=[]),
                force=False,
            )
        assert stale_err.value.status_code == 409
        assert stale_err.value.code == "LEASE_LOST"
    finally:
        session2.close()


def test_retry_after_failure_and_safe_force_reprocessing_preserves_validated(
    pg_session: Session,
    tmp_path: Path,
) -> None:
    """Retry after failure succeeds; force=true preserves VALIDATED obligations and history."""
    tenant, user = _setup_tenant_user(pg_session, "obforce")
    doc = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=tenant,
        user=user,
        pages_text=[
            "Master Services Agreement: Annual value is USD 90,000 and Net 30 payment terms apply."
        ],
    )
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))

    # First attempt fails due to malformed LLM JSON.
    bad_svc = ContractIntelligenceService(
        session=pg_session,
        context=ctx,
        llm_provider=MockLLMProvider(response="not-json"),
    )
    with pytest.raises(ContractIntelligenceError) as err1:
        bad_svc.extract_obligations(doc.id)
    assert err1.value.status_code == 502

    # Retry succeeds.
    good_svc = ContractIntelligenceService(
        session=pg_session,
        context=ctx,
        llm_provider=MockLLMProvider(
            response=ContractObligationExtractionOutput(
                obligations=[
                    ExtractedObligationCandidate(
                        obligation_type="CONTRACT_VALUE",
                        extracted_value="USD 90,000",
                        normalized_value={"amount_minor": 9000000, "currency": "USD"},
                        source_attribution="EXPLICIT",
                        page_number=1,
                        evidence_text="Annual value is USD 90,000",
                        confidence_score=0.95,
                    ),
                    ExtractedObligationCandidate(
                        obligation_type="PAYMENT_TERMS",
                        extracted_value="Net 30",
                        source_attribution="EXPLICIT",
                        page_number=1,
                        evidence_text="Net 30 payment terms apply",
                        confidence_score=0.94,
                    ),
                ]
            )
        ),
    )
    _, obs1, _ = good_svc.extract_obligations(doc.id)
    assert len(obs1) == 2

    # Human validates CONTRACT_VALUE with a correction.
    val_ob = next(o for o in obs1 if o.obligation_type == "CONTRACT_VALUE")
    validated = good_svc.validate_obligation(
        val_ob.id,
        validation_status="VALIDATED",
        corrected_value="USD 95,000",
        review_notes="Amended via Order Form #2.",
    )
    assert validated.normalized_value is None  # stale normalized_value cleared on correction

    # Failed force=true must NOT destroy existing obligations.
    with pytest.raises(ContractIntelligenceError):
        bad_svc.extract_obligations(doc.id, force=True)
    still_there = good_svc.list_document_obligations(doc.id)
    assert len(still_there) == 2

    # Successful force=true preserves VALIDATED CONTRACT_VALUE and archives prior unvalidated rows.
    force_svc = ContractIntelligenceService(
        session=pg_session,
        context=ctx,
        llm_provider=MockLLMProvider(
            response=ContractObligationExtractionOutput(
                obligations=[
                    ExtractedObligationCandidate(
                        obligation_type="CONTRACT_VALUE",
                        extracted_value="USD 90,000",
                        source_attribution="EXPLICIT",
                        page_number=1,
                        evidence_text="Annual value is USD 90,000",
                        confidence_score=0.96,
                    ),
                    ExtractedObligationCandidate(
                        obligation_type="PAYMENT_TERMS",
                        extracted_value="Net 30",
                        source_attribution="EXPLICIT",
                        page_number=1,
                        evidence_text="Net 30 payment terms apply",
                        confidence_score=0.97,
                    ),
                ]
            )
        ),
    )
    _, active_after_force, reused_force = force_svc.extract_obligations(doc.id, force=True)
    assert reused_force is False
    assert len(active_after_force) == 2
    active_cv = next(o for o in active_after_force if o.obligation_type == "CONTRACT_VALUE")
    assert active_cv.id == val_ob.id
    assert active_cv.validation_status == "VALIDATED"
    assert active_cv.corrected_value == "USD 95,000"

    all_history = force_svc.list_document_obligations(doc.id, include_inactive=True)
    assert len(all_history) == 4


def test_openai_compatible_provider_handles_oversized_non_json_utf8_http_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """OpenAICompatibleLLMProvider bounds reads and translates all HTTP/parse failures safely."""
    import io
    import urllib.error
    import urllib.request

    from app.modules.contract_intelligence.llm import (
        LLMProviderError,
        OpenAICompatibleLLMProvider,
    )

    provider = OpenAICompatibleLLMProvider(
        api_key="sk-test-secret",
        model_name="gpt-4o-mini",
        max_response_bytes=64,
    )

    class _FakeResp:
        def __init__(self, data: bytes) -> None:
            self._buf = io.BytesIO(data)

        def read(self, amt: int = -1) -> bytes:
            return self._buf.read(amt)

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *args: object) -> None:
            return None

    # 1. Oversized response (> 64 bytes)
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: _FakeResp(b"x" * 100))
    with pytest.raises(LLMProviderError) as err_big:
        provider.extract_structured(
            system_prompt="s",
            user_prompt="u",
            response_schema=ContractObligationExtractionOutput,
        )
    assert err_big.value.code == "LLM_RESPONSE_TOO_LARGE"

    # 2. Non-JSON 200 OK body
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: _FakeResp(b"<html>502</html>"))
    with pytest.raises(LLMProviderError) as err_html:
        provider.extract_structured(
            system_prompt="s",
            user_prompt="u",
            response_schema=ContractObligationExtractionOutput,
        )
    assert err_html.value.code == "LLM_RESPONSE_INVALID"

    # 3. Invalid UTF-8
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **kw: _FakeResp(b"\xff\xfe\xfd"))
    with pytest.raises(LLMProviderError) as err_utf8:
        provider.extract_structured(
            system_prompt="s",
            user_prompt="u",
            response_schema=ContractObligationExtractionOutput,
        )
    assert err_utf8.value.code == "LLM_RESPONSE_INVALID"

    # 4. HTTP error
    def _raise_http(*_a: object, **_kw: object) -> None:
        raise urllib.error.HTTPError("http://x", 429, "Rate limited", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(urllib.request, "urlopen", _raise_http)
    with pytest.raises(LLMProviderError) as err_http:
        provider.extract_structured(
            system_prompt="s",
            user_prompt="u",
            response_schema=ContractObligationExtractionOutput,
        )
    assert err_http.value.code == "LLM_REQUEST_FAILED"

    # 5. Timeout
    def _raise_timeout(*_a: object, **_kw: object) -> None:
        raise TimeoutError("timed out")

    monkeypatch.setattr(urllib.request, "urlopen", _raise_timeout)
    with pytest.raises(LLMProviderError) as err_to:
        provider.extract_structured(
            system_prompt="s",
            user_prompt="u",
            response_schema=ContractObligationExtractionOutput,
        )
    assert err_to.value.code == "LLM_TIMEOUT"
    assert err_to.value.status_code == 504


def test_validation_transitions_type_checks_rejected_cleanup_and_version_conflict(
    pg_engine: Any,
    pg_session: Session,
    tmp_path: Path,
) -> None:
    """Enforce validation state transitions, value checks, normalized cleanup, and concurrency."""
    tenant, user = _setup_tenant_user(pg_session, "obvalhard")
    doc = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=tenant,
        user=user,
        pages_text=[
            "Master Services Agreement: Contract end date is 2026-12-31 with 30-day renewal notice."
        ],
    )
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))
    svc = ContractIntelligenceService(
        session=pg_session,
        context=ctx,
        llm_provider=MockLLMProvider(
            response=ContractObligationExtractionOutput(
                obligations=[
                    ExtractedObligationCandidate(
                        obligation_type="CONTRACT_END_DATE",
                        extracted_value="2026-12-31",
                        normalized_value={"date": "2026-12-31"},
                        source_attribution="EXPLICIT",
                        page_number=1,
                        evidence_text="Contract end date is 2026-12-31",
                        confidence_score=0.95,
                    )
                ]
            )
        ),
    )
    _, obs, _ = svc.extract_obligations(doc.id)
    ob = obs[0]

    # Invalid corrected_value for CONTRACT_END_DATE leaves record unchanged.
    with pytest.raises(ContractIntelligenceError) as bad_date:
        svc.validate_obligation(
            ob.id,
            validation_status="VALIDATED",
            corrected_value="not-a-date",
        )
    assert bad_date.value.status_code == 422
    assert svc.get_obligation(ob.id).validation_status == "PENDING_REVIEW"

    # Reject clears normalized_value and increments version.
    rejected = svc.validate_obligation(ob.id, validation_status="REJECTED")
    assert rejected.normalized_value is None
    assert rejected.version == 2

    # Direct transition REJECTED -> VALIDATED is blocked.
    with pytest.raises(ContractIntelligenceError) as bad_trans:
        svc.validate_obligation(ob.id, validation_status="VALIDATED")
    assert bad_trans.value.code == "INVALID_VALIDATION_TRANSITION"

    # Stale expected_version fails with 409 VERSION_CONFLICT.
    with pytest.raises(ContractIntelligenceError) as ver_err:
        svc.validate_obligation(
            ob.id,
            validation_status="NEEDS_CORRECTION",
            expected_version=1,
        )
    assert ver_err.value.status_code == 409
    assert ver_err.value.code == "VERSION_CONFLICT"

    # Concurrent row lock during validation fails with 409.
    pg_session.execute(
        select(ContractObligation).where(ContractObligation.id == ob.id).with_for_update()
    ).scalar_one()
    factory2 = create_session_factory(pg_engine)
    session2 = factory2()
    try:
        svc2 = ContractIntelligenceService(
            session=session2,
            context=ctx,
            llm_provider=MockLLMProvider(),
        )
        with pytest.raises(ContractIntelligenceError) as lock_err:
            svc2.validate_obligation(ob.id, validation_status="NEEDS_CORRECTION")
        assert lock_err.value.status_code == 409
    finally:
        session2.close()
        pg_session.rollback()


def test_evidence_grounding_rejects_trivial_fragments_and_handles_db_rollback(
    pg_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Trivial evidence routes to NEEDS_CORRECTION; DB persistence error marks run FAILED."""
    tenant, user = _setup_tenant_user(pg_session, "obground")
    doc = _upload_and_extract_pdf(
        pg_session=pg_session,
        tmp_path=tmp_path,
        tenant=tenant,
        user=user,
        pages_text=[
            "Master Services Agreement: Net 30 payment terms apply to all undisputed invoices."
        ],
    )
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))

    # Trivial 2-char evidence ("30") or punctuation ("...") must route to NEEDS_CORRECTION.
    svc = ContractIntelligenceService(
        session=pg_session,
        context=ctx,
        llm_provider=MockLLMProvider(
            response=ContractObligationExtractionOutput(
                obligations=[
                    ExtractedObligationCandidate(
                        obligation_type="PAYMENT_TERMS",
                        extracted_value="Net 30",
                        source_attribution="EXPLICIT",
                        page_number=1,
                        evidence_text="30",
                        confidence_score=0.99,
                    )
                ]
            )
        ),
    )
    _, obs, _ = svc.extract_obligations(doc.id)
    assert obs[0].validation_status == "NEEDS_CORRECTION"
    assert obs[0].evidence_text == "30"
    assert any("too short" in w for w in obs[0].warnings)

    # DB failure during Stage 3 persistence rolls back and records FAILED run.
    def _boom(_entity: object) -> None:
        raise RuntimeError("Simulated DB flush error")

    monkeypatch.setattr(svc._obligation_repo, "add", _boom)
    with pytest.raises(RuntimeError):
        svc.extract_obligations(doc.id, force=True)

    runs = (
        pg_session.execute(
            select(ObligationExtractionRun)
            .where(ObligationExtractionRun.document_id == doc.id)
            .order_by(ObligationExtractionRun.created_at.desc())
        )
        .scalars()
        .all()
    )
    assert runs[0].status == "FAILED"
    assert runs[0].error_code == "PERSISTENCE_ERROR"
