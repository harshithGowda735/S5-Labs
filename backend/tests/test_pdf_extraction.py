"""Unit and PostgreSQL integration tests for P2-002 PDF validation & extraction."""

import time
import uuid
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
import httpx
import jwt
import pytest
from app.core.config import Settings
from app.database.models import DocumentPage, Tenant, User
from app.main import create_app
from app.modules.ingestion.pdf_processor import PDFProcessingError, PDFProcessor
from app.modules.ingestion.quality import QualityThresholds, TextQualityAssessor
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


def _build_pdf(
    pages_text: list[str | None],
    *,
    encrypt_password: str | None = None,
) -> bytes:
    """Generate an in-memory PDF with PyMuPDF for deterministic testing."""
    doc = fitz.open()
    try:
        for text in pages_text:
            page = doc.new_page()
            if text is not None:
                page.insert_text((72, 72), text)
        if encrypt_password is not None:
            return bytes(
                doc.tobytes(
                    encryption=fitz.PDF_ENCRYPT_AES_256,
                    user_pw=encrypt_password,
                    owner_pw="owner-secret",
                )
            )
        return bytes(doc.tobytes())
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# 1. Pure Unit Tests: Quality Assessment & PDFProcessor
# ---------------------------------------------------------------------------


def test_quality_assessor_classifies_empty_low_garbled_and_pass() -> None:
    """TextQualityAssessor deterministically flags empty, low-text, and garbled pages."""
    assessor = TextQualityAssessor(
        QualityThresholds(min_meaningful_chars=50, max_garbled_ratio=0.05)
    )

    empty_res = assessor.assess("   \n\t  ")
    assert empty_res.quality_status == "EMPTY"
    assert empty_res.ocr_required is True

    low_res = assessor.assess("Page 1")
    assert low_res.quality_status == "LOW_TEXT"
    assert low_res.ocr_required is True

    garbled_res = assessor.assess("\ufffd" * 20 + "abc" * 20)
    assert garbled_res.quality_status == "GARBLED"
    assert garbled_res.ocr_required is True

    good_text = "Master Service Agreement minimum seat commitment is 20 seats per year."
    pass_res = assessor.assess(good_text)
    assert pass_res.quality_status == "PASS"
    assert pass_res.ocr_required is False
    assert pass_res.warnings == []


def test_pdf_processor_rejects_corrupted_encrypted_and_page_limit() -> None:
    """PDFProcessor detects corrupted, password-protected, and oversized page counts."""
    processor = PDFProcessor(max_pages=2)

    with pytest.raises(PDFProcessingError) as corrupt_exc:
        processor.extract(b"%PDF-1.4\nnot-a-valid-xref-structure")
    assert corrupt_exc.value.code == "CORRUPTED_PDF"

    encrypted_bytes = _build_pdf(["Confidential agreement text"], encrypt_password="secret")
    with pytest.raises(PDFProcessingError) as enc_exc:
        processor.extract(encrypted_bytes)
    assert enc_exc.value.code == "PASSWORD_PROTECTED"

    three_page_pdf = _build_pdf(["Page 1 text", "Page 2 text", "Page 3 text"])
    with pytest.raises(PDFProcessingError) as limit_exc:
        processor.extract(three_page_pdf)
    assert limit_exc.value.code == "PAGE_LIMIT_EXCEEDED"


def test_pdf_processor_rejects_empty_bytes() -> None:
    """PDFProcessor rejects empty byte streams."""
    with pytest.raises(PDFProcessingError) as exc:
        PDFProcessor().extract(b"")
    assert exc.value.code == "EMPTY_PDF"


# ---------------------------------------------------------------------------
# 2. PostgreSQL + FastAPI Integration Tests
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_extract_valid_multipage_pdf_and_idempotent_rerun(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Extracts multi-page text PDF, preserves 1-based pages, and avoids duplicates on rerun."""
    tenant = Tenant(name="Acme", slug=f"acme-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()
    user = User(tenant_id=tenant.id, email="u@acme.test", full_name="User", status="ACTIVE")
    pg_session.add(user)
    pg_session.commit()

    pdf_bytes = _build_pdf(
        [
            (
                "Page One: Master Service Agreement between Acme Corp and CloudCRM Inc. "
                "Minimum 20 seats."
            ),
            "Page Two: Renewal notice period is 90 calendar days prior to expiration date.",
            None,  # Blank page requiring OCR signal
        ]
    )

    token = _make_token(user.id, tenant.id)
    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("msa.pdf", pdf_bytes, "application/pdf")},
            )
            assert up.status_code == 201
            doc_id = up.json()["document_id"]

            ext1 = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ext1.status_code == 200
            body1 = ext1.json()
            assert body1["page_count"] == 3
            assert body1["extraction_status"] == "OCR_REQUIRED"
            assert body1["latest_job"]["status"] == "COMPLETED"
            assert body1["latest_job"]["ocr_pages_count"] == 0

            pages_resp = await client.get(
                f"/api/v1/documents/{doc_id}/pages",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert pages_resp.status_code == 200
            pages = pages_resp.json()["pages"]
            assert [p["page_number"] for p in pages] == [1, 2, 3]
            assert pages[0]["extraction_method"] == "DIRECT_TEXT"
            assert pages[0]["quality_status"] == "PASS"
            assert pages[0]["ocr_required"] is False
            assert pages[2]["quality_status"] == "EMPTY"
            assert pages[2]["extraction_status"] == "NEEDS_OCR"
            assert pages[2]["ocr_required"] is True

            # Re-run extraction: must remain exactly 3 rows in PostgreSQL
            ext2 = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ext2.status_code == 200

            db_pages = list(
                pg_session.execute(
                    select(DocumentPage).where(DocumentPage.document_id == uuid.UUID(doc_id))
                )
                .scalars()
                .all()
            )
            assert len(db_pages) == 3


@pytest.mark.asyncio
async def test_extract_clean_text_only_pdf_sets_extracted_status(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Text-only PDF with all passing pages sets document extraction_status=EXTRACTED."""
    tenant = Tenant(name="CleanCo", slug=f"clean-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()
    user = User(tenant_id=tenant.id, email="c@clean.test", full_name="Clean", status="ACTIVE")
    pg_session.add(user)
    pg_session.commit()

    pdf_bytes = _build_pdf(
        [
            "This agreement defines a binding annual fee of twenty-four lakh rupees and 25 seats.",
        ]
    )
    token = _make_token(user.id, tenant.id)
    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("clean.pdf", pdf_bytes, "application/pdf")},
            )
            doc_id = up.json()["document_id"]
            ext = await client.post(
                f"/api/v1/documents/{doc_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ext.status_code == 200
            assert ext.json()["extraction_status"] == "EXTRACTED"
            assert ext.json()["latest_job"]["ocr_pages_count"] == 0


@pytest.mark.asyncio
async def test_extract_corrupted_and_missing_file_record_safe_failure_state(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Corrupted PDF and missing storage file mark job FAILED without leaking paths."""
    tenant = Tenant(name="ErrCo", slug=f"err-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()
    user = User(tenant_id=tenant.id, email="e@err.test", full_name="Err", status="ACTIVE")
    pg_session.add(user)
    pg_session.commit()

    token = _make_token(user.id, tenant.id)
    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            # 1. Corrupted PDF (has %PDF- magic bytes so upload passes, fails PyMuPDF)
            up_corrupt = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("corrupt.pdf", b"%PDF-1.4\nbroken", "application/pdf")},
            )
            corrupt_id = up_corrupt.json()["document_id"]

            ext_corrupt = await client.post(
                f"/api/v1/documents/{corrupt_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ext_corrupt.status_code == 422

            status_corrupt = await client.get(
                f"/api/v1/documents/{corrupt_id}/extraction-status",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert status_corrupt.status_code == 200
            assert status_corrupt.json()["extraction_status"] == "FAILED"
            assert status_corrupt.json()["latest_job"]["error_code"] == "CORRUPTED_PDF"

            # 2. Missing stored file on disk
            valid_pdf = _build_pdf(["Valid contract clause with enough text to pass quality."])
            up_missing = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("missing.pdf", valid_pdf, "application/pdf")},
            )
            missing_id = up_missing.json()["document_id"]
            stored_path = tmp_path / str(tenant.id) / f"{missing_id}.pdf"
            stored_path.unlink()

            ext_missing = await client.post(
                f"/api/v1/documents/{missing_id}/extract",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert ext_missing.status_code == 500
            # Must not leak internal filesystem path
            assert str(tmp_path) not in ext_missing.text

            status_missing = await client.get(
                f"/api/v1/documents/{missing_id}/extraction-status",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert status_missing.status_code == 200
            assert status_missing.json()["latest_job"]["error_code"] == "STORAGE_FILE_MISSING"


@pytest.mark.asyncio
async def test_extraction_endpoints_enforce_tenant_isolation(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Tenant B cannot trigger extraction, read pages, or read status of Tenant A's doc."""
    t_a = Tenant(name="Tenant A", slug=f"ta-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    t_b = Tenant(name="Tenant B", slug=f"tb-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add_all([t_a, t_b])
    pg_session.flush()
    u_a = User(tenant_id=t_a.id, email="a@a.test", full_name="A", status="ACTIVE")
    u_b = User(tenant_id=t_b.id, email="b@b.test", full_name="B", status="ACTIVE")
    pg_session.add_all([u_a, u_b])
    pg_session.commit()

    tok_a = _make_token(u_a.id, t_a.id)
    tok_b = _make_token(u_b.id, t_b.id)
    pdf_bytes = _build_pdf(["Tenant A confidential contract terms and conditions."])

    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            up = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok_a}"},
                files={"file": ("ta.pdf", pdf_bytes, "application/pdf")},
            )
            doc_id = up.json()["document_id"]

            assert (
                await client.post(
                    f"/api/v1/documents/{doc_id}/extract",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.get(
                    f"/api/v1/documents/{doc_id}/pages",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
            assert (
                await client.get(
                    f"/api/v1/documents/{doc_id}/extraction-status",
                    headers={"Authorization": f"Bearer {tok_b}"},
                )
            ).status_code == 404
