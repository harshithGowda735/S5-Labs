"""Unit and PostgreSQL integration tests for P2-003 conditional OCR integration."""

import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
import httpx
import jwt
import pytest
from app.api.documents import get_ocr_engine
from app.core.auth import AuthenticatedContext
from app.core.config import Settings
from app.database.models import Document, Tenant, User
from app.database.session import create_session_factory
from app.main import create_app
from app.modules.ingestion.ocr import (
    OCRError,
    OCRPageResult,
    OCRTextRegion,
    RapidOCREngine,
    render_pdf_page_to_png,
)
from app.modules.ingestion.service import IngestionError, IngestionService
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
        S5_OCR_ENABLED=True,
        S5_OCR_MIN_CONFIDENCE=0.70,
    )


def _build_pdf(pages_text: list[str | None]) -> bytes:
    doc = fitz.open()
    try:
        for text in pages_text:
            page = doc.new_page()
            if text is not None:
                page.insert_text((72, 72), text)
        return bytes(doc.tobytes())
    finally:
        doc.close()


class FakeOCREngine:
    """Deterministic mock OCREngine recording invocation count and scripted responses."""

    def __init__(self, responses: list[OCRPageResult | OCRError]) -> None:
        self._responses = list(responses)
        self.calls: int = 0

    def extract_text(self, image_bytes: bytes, *, timeout_seconds: float) -> OCRPageResult:
        assert image_bytes.startswith(b"\x89PNG")
        assert timeout_seconds > 0
        self.calls += 1
        outcome = self._responses.pop(0)
        if isinstance(outcome, OCRError):
            raise outcome
        return outcome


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


# ---------------------------------------------------------------------------
# 1. Unit Tests: Renderer & RapidOCR Timeout/Failure Wrapper
# ---------------------------------------------------------------------------


def test_render_pdf_page_to_png_produces_valid_png() -> None:
    """Single-page renderer emits valid PNG bytes for a 1-based page number."""
    pdf_bytes = _build_pdf(["Page one", "Page two"])
    doc = fitz.open(stream=pdf_bytes, filetype="pdf")
    try:
        png = render_pdf_page_to_png(doc, page_number=2, dpi=150)
        assert png.startswith(b"\x89PNG")
    finally:
        doc.close()


def _timeout_or_ok_worker(img: bytes) -> tuple[list[Any], float]:
    """Top-level picklable worker: sleeps on short input to trigger timeout, else returns OCR."""
    if len(img) < 10:
        time.sleep(0.5)
        return [], 0.5
    return [([[0, 0], [10, 0], [10, 10], [0, 10]], "Recovered OCR", 0.96)], 0.01


def _broken_worker(_img: bytes) -> tuple[list[Any], float]:
    """Top-level picklable worker that raises an internal error."""
    raise RuntimeError("ONNX failure")


def test_rapidocr_engine_handles_timeout_recovery_and_engine_error() -> None:
    """RapidOCREngine kills timed-out workers, recovers cleanly, and maps engine errors."""
    engine = RapidOCREngine(worker_fn=_timeout_or_ok_worker)
    try:
        with pytest.raises(OCRError) as timeout_exc:
            engine.extract_text(b"short", timeout_seconds=0.1)
        assert timeout_exc.value.code == "OCR_TIMEOUT"
        assert not engine.is_worker_alive()

        # Subsequent call spawns a fresh worker and succeeds.
        recovered = engine.extract_text(b"\x89PNG-valid-payload", timeout_seconds=5.0)
        assert recovered.text == "Recovered OCR"
        assert recovered.confidence == pytest.approx(0.96)
        assert engine.is_worker_alive()
    finally:
        engine.close()
        assert not engine.is_worker_alive()

    broken_engine = RapidOCREngine(worker_fn=_broken_worker)
    try:
        with pytest.raises(OCRError) as err_exc:
            broken_engine.extract_text(b"\x89PNG...", timeout_seconds=5.0)
        assert err_exc.value.code == "OCR_ENGINE_ERROR"
    finally:
        broken_engine.close()


# ---------------------------------------------------------------------------
# 2. Conditional OCR Pipeline & Provenance Integration Tests (PostgreSQL)
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_text_only_pdf_does_not_invoke_ocr(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Digital text-only PDFs skip OCR completely."""
    tenant, user = _setup_tenant_user(pg_session, "textonly")
    fake_ocr = FakeOCREngine([])
    pdf_bytes = _build_pdf(
        [
            "Master Service Agreement minimum seat commitment is 20 seats per billing cycle.",
            "Non-renewal notice must be delivered 90 calendar days prior to expiration.",
        ]
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_ocr_engine] = lambda: fake_ocr
    token = _make_token(user.id, tenant.id)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("digital.pdf", pdf_bytes, "application/pdf")},
            )
            doc_id = up.json()["document_id"]
            ext = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ext.status_code == 200
            assert ext.json()["extraction_status"] == "EXTRACTED"
            assert ext.json()["latest_job"]["ocr_pages_count"] == 0
            assert fake_ocr.calls == 0


@pytest.mark.asyncio
async def test_mixed_pdf_invokes_ocr_selectively_and_preserves_provenance(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Mixed PDF runs OCR only on eligible page, preserving embedded_text and provenance."""
    tenant, user = _setup_tenant_user(pg_session, "mixed")
    ocr_text = "Exhibit A: Minimum committed seats = 20, annual contract value = INR 24,00,000."
    fake_ocr = FakeOCREngine(
        [
            OCRPageResult(
                text=ocr_text,
                confidence=0.94,
                duration_ms=42,
                regions=[
                    OCRTextRegion(
                        text=ocr_text,
                        confidence=0.94,
                        bbox=[[10.0, 10.0], [200.0, 10.0], [200.0, 30.0], [10.0, 30.0]],
                    )
                ],
                warnings=[],
            )
        ]
    )
    # Page 1: digital; Page 2: sparse embedded header ("Page 2"); Page 3: digital
    pdf_bytes = _build_pdf(
        [
            "Page 1: Standard commercial terms and payment schedule for SaaS subscription.",
            "Page 2",
            "Page 3: Governing law and confidentiality obligations between both parties.",
        ]
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_ocr_engine] = lambda: fake_ocr
    token = _make_token(user.id, tenant.id)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("mixed.pdf", pdf_bytes, "application/pdf")},
            )
            doc_id = up.json()["document_id"]
            ext = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ext.status_code == 200
            assert ext.json()["extraction_status"] == "EXTRACTED"
            assert ext.json()["latest_job"]["ocr_pages_count"] == 1
            assert fake_ocr.calls == 1

            pages_resp = await client.get(
                f"/api/v1/documents/{doc_id}/pages",
                headers={"Authorization": f"Bearer {token}"},
            )
            pages = pages_resp.json()["pages"]
            assert [p["page_number"] for p in pages] == [1, 2, 3]
            assert pages[0]["extraction_method"] == "DIRECT_TEXT"
            assert pages[1]["extraction_method"] == "OCR"
            assert pages[1]["embedded_text"] == "Page 2"
            assert pages[1]["ocr_text"] == ocr_text
            assert pages[1]["extracted_text"] == ocr_text
            assert pages[1]["confidence_score"] == pytest.approx(0.94)
            assert pages[1]["ocr_metadata"]["duration_ms"] == 42
            assert pages[2]["extraction_method"] == "DIRECT_TEXT"

            # Repeated processing with reprocess_ocr=False must NOT repeat successful OCR
            ext_repeat = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ext_repeat.status_code == 200
            assert fake_ocr.calls == 1

            # Explicit reprocess_ocr=True re-runs OCR only on OCR-eligible page
            fake_ocr._responses.append(
                OCRPageResult(
                    text=ocr_text,
                    confidence=0.95,
                    duration_ms=30,
                    regions=[],
                    warnings=[],
                )
            )
            ext_reprocess = await client.post(
                f"/api/v1/documents/{doc_id}/extract?reprocess_ocr=true",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ext_reprocess.status_code == 200
            assert fake_ocr.calls == 2


@pytest.mark.asyncio
async def test_empty_ocr_output_marks_low_confidence_without_fabricating_text(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Empty OCR output is recorded as LOW_CONFIDENCE with warning."""
    tenant, user = _setup_tenant_user(pg_session, "emptyocr")
    fake_ocr = FakeOCREngine(
        [
            OCRPageResult(
                text="",
                confidence=None,
                duration_ms=15,
                regions=[],
                warnings=["OCR completed but produced no recognizable text."],
            )
        ]
    )
    pdf_bytes = _build_pdf([None])

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_ocr_engine] = lambda: fake_ocr
    token = _make_token(user.id, tenant.id)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("blank_scan.pdf", pdf_bytes, "application/pdf")},
            )
            doc_id = up.json()["document_id"]
            await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            pages = (
                await client.get(
                    f"/api/v1/documents/{doc_id}/pages",
                    headers={"Authorization": f"Bearer {token}"},
                )
            ).json()["pages"]
            assert pages[0]["extraction_method"] == "OCR"
            assert pages[0]["extraction_status"] == "LOW_CONFIDENCE"
            assert pages[0]["ocr_text"] == ""
            assert pages[0]["confidence_score"] is None
            assert pages[0]["warnings"]


@pytest.mark.asyncio
async def test_partial_ocr_failure_preserves_other_pages_and_supports_retry(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """One failed OCR page yields PARTIAL without corrupting other pages; retry fixes it."""
    tenant, user = _setup_tenant_user(pg_session, "retry")
    recovered_text = "Recovered Clause: SLA uptime guarantee 99.95% monthly availability."
    fake_ocr = FakeOCREngine(
        [
            OCRError("OCR_TIMEOUT", "OCR timed out after 15.0s"),
            OCRPageResult(
                text="Page 3 scanned text with enough meaningful content to pass threshold.",
                confidence=0.91,
                duration_ms=25,
                regions=[],
                warnings=[],
            ),
            # Retry response (only page 2 should be retried!)
            OCRPageResult(
                text=recovered_text,
                confidence=0.92,
                duration_ms=28,
                regions=[],
                warnings=[],
            ),
        ]
    )
    pdf_bytes = _build_pdf(
        [
            "Page 1 digital text: Master Services Agreement between Retry Co and Vendor.",
            None,
            None,
        ]
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_ocr_engine] = lambda: fake_ocr
    token = _make_token(user.id, tenant.id)

    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("partial.pdf", pdf_bytes, "application/pdf")},
            )
            doc_id = up.json()["document_id"]

            r1 = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r1.status_code == 200
            assert r1.json()["extraction_status"] == "PARTIAL"
            assert r1.json()["latest_job"]["status"] == "PARTIAL"
            assert r1.json()["latest_job"]["failed_pages_count"] == 1
            assert r1.json()["latest_job"]["ocr_pages_count"] == 1
            assert fake_ocr.calls == 2

            # Retry: only failed page 2 runs OCR; page 1 and page 3 are skipped
            r2 = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r2.status_code == 200
            assert r2.json()["extraction_status"] == "EXTRACTED"
            assert r2.json()["latest_job"]["status"] == "COMPLETED"
            assert r2.json()["latest_job"]["failed_pages_count"] == 0
            assert r2.json()["latest_job"]["ocr_pages_count"] == 2
            assert fake_ocr.calls == 3


def test_concurrent_extraction_blocked_by_row_lock(
    pg_engine: Any,
    pg_session: Session,
    tmp_path: Path,
) -> None:
    """A concurrent extraction on the same document fails fast with 409 Conflict."""
    tenant, user = _setup_tenant_user(pg_session, "lock")
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))
    storage = LocalDocumentStorage(tmp_path)
    svc1 = IngestionService(session=pg_session, storage=storage, context=ctx, max_upload_size_mb=5)
    doc, _ = svc1.upload_pdf(
        filename="lock.pdf",
        content_type="application/pdf",
        data=_build_pdf(["Digital text for concurrency lock test."]),
    )

    # Hold FOR UPDATE row lock in session 1
    pg_session.execute(select(Document).where(Document.id == doc.id).with_for_update()).scalar_one()

    factory2 = create_session_factory(pg_engine)
    session2 = factory2()
    try:
        svc2 = IngestionService(
            session=session2, storage=storage, context=ctx, max_upload_size_mb=5
        )
        with pytest.raises(IngestionError) as exc_info:
            svc2.extract_document_text(doc.id)
        assert exc_info.value.status_code == 409
    finally:
        session2.close()
        pg_session.rollback()


@pytest.mark.asyncio
async def test_ocr_endpoints_enforce_tenant_isolation(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Tenant B cannot trigger OCR or view OCR pages of Tenant A's document."""
    t_a, u_a = _setup_tenant_user(pg_session, "ocra")
    _, u_b = _setup_tenant_user(pg_session, "ocrb")
    tok_a = _make_token(u_a.id, t_a.id)
    tok_b = _make_token(u_b.id, _.id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_ocr_engine] = lambda: FakeOCREngine([])
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok_a}"},
                files={"file": ("ta.pdf", _build_pdf([None]), "application/pdf")},
            )
            doc_id = up.json()["document_id"]
            r = await client.post(
                f"/api/v1/documents/{doc_id}/extract?reprocess_ocr=true",
                headers={"Authorization": f"Bearer {tok_b}"},
            )
            assert r.status_code == 404


def test_failed_document_reruns_phase_a_on_retry(
    pg_session: Session,
    tmp_path: Path,
) -> None:
    """M-1: A document previously marked FAILED re-runs Phase A PyMuPDF extraction on retry."""
    tenant, user = _setup_tenant_user(pg_session, "m1failed")
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))
    storage = LocalDocumentStorage(tmp_path)
    svc = IngestionService(session=pg_session, storage=storage, context=ctx, max_upload_size_mb=5)

    doc, _ = svc.upload_pdf(
        filename="retry_phase_a.pdf",
        content_type="application/pdf",
        data=b"%PDF-1.4 corrupted payload",
    )

    with pytest.raises(IngestionError) as err:
        svc.extract_document_text(doc.id)
    assert err.value.status_code == 422

    # Replace stored file with a valid digital PDF and retry extraction.
    valid_pdf = _build_pdf(
        [
            "Master Services Agreement: minimum seat commitment is 25 seats per month.",
        ]
    )
    storage.save(doc.storage_key, valid_pdf)

    updated_doc, job, pages = svc.extract_document_text(doc.id)
    assert updated_doc.extraction_status == "EXTRACTED"
    assert job.status == "COMPLETED"
    assert len(pages) == 1
    assert "25 seats" in pages[0].extracted_text


@pytest.mark.asyncio
async def test_reprocess_ocr_success_and_failed_retry_clears_stale_provenance(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """M-2: Failed reprocess_ocr clears stale OCR output and restores embedded-text fallback."""
    tenant, user = _setup_tenant_user(pg_session, "m2reproc")
    token = _make_token(user.id, tenant.id)
    fake_ocr = FakeOCREngine(
        [
            OCRPageResult(
                text="Original OCR contract text with 30-day termination notice requirement.",
                confidence=0.95,
                duration_ms=25,
                regions=[OCRTextRegion(text="Original OCR", confidence=0.95, bbox=[[0, 0]])],
                warnings=[],
            ),
            OCRPageResult(
                text="Updated OCR contract text with 60-day termination notice requirement.",
                confidence=0.97,
                duration_ms=20,
                regions=[OCRTextRegion(text="Updated OCR", confidence=0.97, bbox=[[0, 0]])],
                warnings=[],
            ),
            OCRError("OCR_TIMEOUT", "Simulated timeout during reprocess"),
            OCRPageResult(
                text="Recovered OCR contract text after failed reprocess.",
                confidence=0.93,
                duration_ms=22,
                regions=[OCRTextRegion(text="Recovered OCR", confidence=0.93, bbox=[[0, 0]])],
                warnings=[],
            ),
        ]
    )

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_ocr_engine] = lambda: fake_ocr
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("scan.pdf", _build_pdf([None]), "application/pdf")},
            )
            doc_id = up.json()["document_id"]

            r1 = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r1.status_code == 200
            assert r1.json()["extraction_status"] == "EXTRACTED"

            # Reprocess succeeds and updates OCR text.
            r2 = await client.post(
                f"/api/v1/documents/{doc_id}/extract?reprocess_ocr=true",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r2.status_code == 200
            pages_r2 = await client.get(
                f"/api/v1/documents/{doc_id}/pages",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert "Updated OCR" in pages_r2.json()["pages"][0]["extracted_text"]

            # Reprocess fails: stale OCR text/metadata must be cleared, not left as SUCCEEDED.
            r3 = await client.post(
                f"/api/v1/documents/{doc_id}/extract?reprocess_ocr=true",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r3.status_code == 200
            assert r3.json()["extraction_status"] == "FAILED"
            pages_r3 = await client.get(
                f"/api/v1/documents/{doc_id}/pages",
                headers={"Authorization": f"Bearer {token}"},
            )
            p3 = pages_r3.json()["pages"][0]
            assert p3["extraction_status"] == "FAILED"
            assert p3["ocr_text"] is None
            assert p3["extracted_text"] == ""
            assert p3["confidence_score"] is None
            assert p3["ocr_metadata"] is None
            assert p3["ocr_required"] is True
            assert p3["quality_status"] == "EMPTY"

            # Subsequent normal retry recovers because ocr_required=True was restored.
            r4 = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r4.status_code == 200
            assert r4.json()["extraction_status"] == "EXTRACTED"


@pytest.mark.asyncio
async def test_api_concurrent_processing_lease_returns_409_and_releases_on_failure(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Active processing lease returns HTTP 409; terminal failure releases lock/lease."""
    tenant, user = _setup_tenant_user(pg_session, "leaseapi")
    token = _make_token(user.id, tenant.id)

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    app.dependency_overrides[get_ocr_engine] = lambda: FakeOCREngine([])
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("corrupt.pdf", b"%PDF-1.4 bad", "application/pdf")},
            )
            doc_id = up.json()["document_id"]

            # Simulate an active unexpired lease held by another worker.
            doc_row = pg_session.execute(
                select(Document).where(Document.id == uuid.UUID(doc_id))
            ).scalar_one()
            doc_row.extraction_status = "PROCESSING"
            doc_row.processing_lease_id = uuid.uuid4()
            doc_row.processing_lease_expires_at = datetime.now(UTC) + timedelta(minutes=5)
            pg_session.commit()

            conflict = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert conflict.status_code == 409

            # Expire the lease -> reclaim succeeds and terminal 422 failure clears lease.
            doc_row.processing_lease_expires_at = datetime.now(UTC) - timedelta(seconds=10)
            pg_session.commit()

            failed = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert failed.status_code == 422

            pg_session.expire_all()
            refreshed = pg_session.execute(
                select(Document).where(Document.id == uuid.UUID(doc_id))
            ).scalar_one()
            assert refreshed.extraction_status == "FAILED"
            assert refreshed.processing_lease_id is None

            # Subsequent call is not stuck in 409.
            retry_failed = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert retry_failed.status_code == 422


def test_stale_processing_lease_recovered_and_stale_worker_blocked(
    pg_engine: Any,
    pg_session: Session,
    tmp_path: Path,
) -> None:
    """Expired lease can be reclaimed, and stale worker cannot overwrite newer results."""
    tenant, user = _setup_tenant_user(pg_session, "stalelease")
    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))
    storage = LocalDocumentStorage(tmp_path)

    svc1 = IngestionService(
        session=pg_session,
        storage=storage,
        context=ctx,
        max_upload_size_mb=5,
        extraction_lease_seconds=0.01,
    )
    doc, _ = svc1.upload_pdf(
        filename="lease.pdf",
        content_type="application/pdf",
        data=_build_pdf(["Digital contract clause for stale lease verification test."]),
    )

    # Worker 1 claims lease with a short TTL that immediately expires.
    lease_1, job_1, _, _, working_pages_1 = svc1._claim_extraction_lease(doc.id)
    time.sleep(0.05)

    # Worker 2 reclaims the expired lease and completes extraction.
    factory2 = create_session_factory(pg_engine)
    session2 = factory2()
    try:
        svc2 = IngestionService(
            session=session2,
            storage=storage,
            context=ctx,
            max_upload_size_mb=5,
            extraction_lease_seconds=60.0,
        )
        doc2, job2, pages2 = svc2.extract_document_text(doc.id)
        assert doc2.extraction_status == "EXTRACTED"
        assert job2.status == "COMPLETED"
        assert len(pages2) == 1
    finally:
        session2.close()

    # Stale Worker 1 attempts to persist Stage 3 results with expired lease_1 -> blocked with 409.
    with pytest.raises(IngestionError) as stale_err:
        svc1._persist_extraction_results(
            document_id=doc.id,
            job_id=job_1,
            lease_id=lease_1,
            working_pages=working_pages_1,
            page_count=1,
        )
    assert stale_err.value.status_code == 409


@pytest.mark.asyncio
async def test_ocr_disabled_leaves_scanned_pages_ocr_required(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """L-2: When S5_OCR_ENABLED=False, scanned pages remain NEEDS_OCR and status is OCR_REQUIRED."""
    tenant, user = _setup_tenant_user(pg_session, "ocrdis")
    token = _make_token(user.id, tenant.id)
    settings = _test_settings(test_database_url, tmp_path)
    settings.S5_OCR_ENABLED = False

    app = create_app(settings=settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("scan.pdf", _build_pdf([None]), "application/pdf")},
            )
            doc_id = up.json()["document_id"]
            r = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert r.status_code == 200
            assert r.json()["extraction_status"] == "OCR_REQUIRED"


@pytest.mark.ocr_integration
def test_real_rapidocr_inference_parses_text_confidence_and_bboxes() -> None:
    """L-1: Marker-gated integration test exercising real RapidOCR ONNX inference."""
    doc = fitz.open()
    try:
        page = doc.new_page(width=600, height=200)
        page.insert_text((40, 100), "S5 CONTRACT TERM 90 DAYS", fontsize=28)
        png_bytes = render_pdf_page_to_png(doc, page_number=1, dpi=200)
    finally:
        doc.close()

    engine = RapidOCREngine()
    try:
        result = engine.extract_text(png_bytes, timeout_seconds=30.0)
        assert "CONTRACT" in result.text.upper()
        assert result.confidence is not None
        assert 0.0 <= result.confidence <= 1.0
        assert len(result.regions) >= 1
        assert result.regions[0].bbox is not None
        assert len(result.regions[0].bbox) >= 4
    finally:
        engine.close()
        assert not engine.is_worker_alive()
