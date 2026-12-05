"""Unit and PostgreSQL integration tests for Phase 2 Task 1 document ingestion."""

import hashlib
import time
import uuid
from pathlib import Path
from typing import Any

import httpx
import jwt
import pytest
from app.api.documents import _read_bounded_upload
from app.core.auth import AuthenticatedContext
from app.core.config import Settings
from app.database.models import Tenant, User, Vendor
from app.main import create_app
from app.modules.ingestion.service import (
    DuplicateDocumentError,
    IngestionService,
    sanitize_filename,
)
from app.modules.ingestion.storage import LocalDocumentStorage
from fastapi import HTTPException
from sqlalchemy.orm import Session

TEST_JWT_SECRET = "test-only-hs256-secret-key-minimum-32-bytes"
TEST_ISSUER = "s5-auth-test"
TEST_AUDIENCE = "s5-api-test"
SAMPLE_PDF = b"%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF\n"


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


def _test_settings(
    test_database_url: str,
    storage_dir: Path,
    max_upload_mb: int = 25,
) -> Settings:
    return Settings(
        APP_ENV="test",
        DATABASE_URL=test_database_url,
        JWT_SECRET_KEY=TEST_JWT_SECRET,
        JWT_ISSUER=TEST_ISSUER,
        JWT_AUDIENCE=TEST_AUDIENCE,
        JWT_ALLOWED_ALGORITHMS=["HS256"],
        S5_DOCUMENT_STORAGE_PATH=str(storage_dir),
        S5_MAX_UPLOAD_SIZE_MB=max_upload_mb,
    )


def test_local_storage_blocks_path_traversal(tmp_path: Path) -> None:
    """LocalDocumentStorage must reject any storage_key escaping root_dir."""
    storage = LocalDocumentStorage(tmp_path)
    with pytest.raises(ValueError, match="outside configured storage root"):
        storage.save("../escape.pdf", SAMPLE_PDF)


def test_sanitize_filename_strips_directory_parts() -> None:
    """Display filename sanitization strips traversal segments and unsafe characters."""
    assert sanitize_filename("../../etc/passwd") == "passwd"
    assert sanitize_filename(r"C:\fakepath\MSA 2026 (Final).pdf") == "MSA_2026_Final_.pdf"
    assert sanitize_filename(None) == "document.pdf"


@pytest.mark.asyncio
async def test_upload_pdf_persists_metadata_job_and_file(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Valid PDF upload stores file under <tenant_id>/<document_id>.pdf and creates job."""
    tenant = Tenant(name="Acme", slug=f"acme-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()
    user = User(tenant_id=tenant.id, email="u@acme.test", full_name="Acme User", status="ACTIVE")
    vendor = Vendor(tenant_id=tenant.id, name="CloudVendor")
    pg_session.add_all([user, vendor])
    pg_session.commit()

    token = _make_token(user.id, tenant.id)
    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            resp = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {token}"},
                files={"file": ("../msa_contract.pdf", SAMPLE_PDF, "application/pdf")},
                data={"vendor_id": str(vendor.id)},
            )
            assert resp.status_code == 201
            body = resp.json()
            doc_id = body["document_id"]
            assert body["tenant_id"] == str(tenant.id)
            assert body["vendor_id"] == str(vendor.id)
            assert body["original_filename"] == "msa_contract.pdf"
            assert body["sha256_hash"] == hashlib.sha256(SAMPLE_PDF).hexdigest()
            assert body["extraction_status"] == "PENDING"
            assert body["job"]["status"] == "PENDING"

            stored_file = tmp_path / str(tenant.id) / f"{doc_id}.pdf"
            assert stored_file.exists()
            assert stored_file.read_bytes() == SAMPLE_PDF

            detail = await client.get(
                f"/api/v1/documents/{doc_id}",
                headers={"Authorization": f"Bearer {token}"},
            )
            assert detail.status_code == 200
            assert detail.json()["latest_job"]["id"] == body["job"]["id"]


@pytest.mark.asyncio
async def test_duplicate_pdf_blocked_per_tenant_but_isolated_across_tenants(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Same SHA-256 is 409 within one tenant, but allowed for a different tenant."""
    t_a = Tenant(name="Tenant A", slug=f"ta-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    t_b = Tenant(name="Tenant B", slug=f"tb-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add_all([t_a, t_b])
    pg_session.flush()
    u_a = User(tenant_id=t_a.id, email="a@a.test", full_name="A", status="ACTIVE")
    u_b = User(tenant_id=t_b.id, email="b@b.test", full_name="B", status="ACTIVE")
    v_b = Vendor(tenant_id=t_b.id, name="Vendor B")
    pg_session.add_all([u_a, u_b, v_b])
    pg_session.commit()

    tok_a = _make_token(u_a.id, t_a.id)
    tok_b = _make_token(u_b.id, t_b.id)
    app = create_app(settings=_test_settings(test_database_url, tmp_path))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r1 = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok_a}"},
                files={"file": ("contract.pdf", SAMPLE_PDF, "application/pdf")},
            )
            assert r1.status_code == 201
            doc_a_id = r1.json()["document_id"]

            # Duplicate in Tenant A -> 409
            r_dup = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok_a}"},
                files={"file": ("contract_copy.pdf", SAMPLE_PDF, "application/pdf")},
            )
            assert r_dup.status_code == 409

            # Same PDF in Tenant B -> 201
            r2 = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok_b}"},
                files={"file": ("contract.pdf", SAMPLE_PDF, "application/pdf")},
            )
            assert r2.status_code == 201

            # Tenant B cannot read Tenant A's document -> 404
            r_cross = await client.get(
                f"/api/v1/documents/{doc_a_id}",
                headers={"Authorization": f"Bearer {tok_b}"},
            )
            assert r_cross.status_code == 404

            # Tenant A cannot attach Tenant B's vendor_id -> 404
            r_vendor = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok_a}"},
                files={"file": ("other.pdf", SAMPLE_PDF + b" ", "application/pdf")},
                data={"vendor_id": str(v_b.id)},
            )
            assert r_vendor.status_code == 404


@pytest.mark.asyncio
async def test_upload_rejects_empty_oversized_wrong_mime_spoofed_and_unauth(
    pg_session: Session,
    test_database_url: str,
    tmp_path: Path,
) -> None:
    """Rejects unauthenticated, empty, oversized, non-PDF MIME, and non-PDF magic bytes."""
    tenant = Tenant(name="Val Co", slug=f"val-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()
    user = User(tenant_id=tenant.id, email="v@val.test", full_name="Val", status="ACTIVE")
    pg_session.add(user)
    pg_session.commit()

    tok = _make_token(user.id, tenant.id)
    app = create_app(settings=_test_settings(test_database_url, tmp_path, max_upload_mb=1))
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            r_unauth = await client.post(
                "/api/v1/documents",
                files={"file": ("c.pdf", SAMPLE_PDF, "application/pdf")},
            )
            assert r_unauth.status_code == 401

            r_empty = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok}"},
                files={"file": ("empty.pdf", b"", "application/pdf")},
            )
            assert r_empty.status_code == 422

            r_big = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok}"},
                files={"file": ("big.pdf", b"%PDF-" + b"x" * (1024 * 1024 + 1), "application/pdf")},
            )
            assert r_big.status_code == 413

            r_mime = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok}"},
                files={"file": ("notes.txt", b"hello", "text/plain")},
            )
            assert r_mime.status_code == 415

            r_spoof = await client.post(
                "/api/v1/documents",
                headers={"Authorization": f"Bearer {tok}"},
                files={"file": ("evil.pdf", b"<html>not a pdf</html>", "application/pdf")},
            )
            assert r_spoof.status_code == 422


@pytest.mark.asyncio
async def test_bounded_upload_aborts_before_reading_full_stream() -> None:
    """_read_bounded_upload stops reading as soon as max_bytes is exceeded."""

    class _LargeFakeUpload:
        def __init__(self) -> None:
            self.read_calls = 0

        async def read(self, size: int = -1) -> bytes:
            self.read_calls += 1
            return b"A" * (64 * 1024)

    fake = _LargeFakeUpload()
    with pytest.raises(HTTPException) as exc_info:
        await _read_bounded_upload(fake, max_bytes=128 * 1024)  # type: ignore[arg-type]

    assert exc_info.value.status_code == 413
    # 3 reads of 64 KiB = 192 KiB > 128 KiB -> aborted immediately on chunk 3
    assert fake.read_calls == 3


def test_concurrent_duplicate_integrity_error_returns_409_and_cleans_file(
    pg_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Simulated concurrent duplicate upload maps IntegrityError to 409 and deletes file."""
    tenant = Tenant(name="Race Co", slug=f"race-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()
    user = User(tenant_id=tenant.id, email="r@race.test", full_name="Race", status="ACTIVE")
    pg_session.add(user)
    pg_session.commit()

    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))
    storage = LocalDocumentStorage(tmp_path)
    service = IngestionService(
        session=pg_session,
        storage=storage,
        context=ctx,
        max_upload_size_mb=5,
    )

    # First upload succeeds and persists the winning row
    winning_doc, _ = service.upload_pdf(
        filename="race.pdf",
        content_type="application/pdf",
        data=SAMPLE_PDF,
    )

    # Simulate a concurrent second request that bypassed the pre-SELECT check
    # and hits PostgreSQL's unique constraint on flush/commit.
    real_execute = pg_session.execute

    class _NullFirstScalar:
        def scalar_one_or_none(self) -> None:
            return None

    calls = {"n": 0}

    def _racy_execute(*args: Any, **kwargs: Any) -> Any:
        calls["n"] += 1
        if calls["n"] == 1:
            return _NullFirstScalar()
        return real_execute(*args, **kwargs)

    monkeypatch.setattr(pg_session, "execute", _racy_execute)

    with pytest.raises(DuplicateDocumentError) as exc_info:
        service.upload_pdf(
            filename="race.pdf",
            content_type="application/pdf",
            data=SAMPLE_PDF,
        )
    assert exc_info.value.status_code == 409
    assert exc_info.value.existing_document_id == winning_doc.id

    # Only the winning file should exist on disk; the loser's file was cleaned up
    stored_files = list((tmp_path / str(tenant.id)).glob("*.pdf"))
    assert len(stored_files) == 1
    assert stored_files[0].name == f"{winning_doc.id}.pdf"


def test_db_failure_after_save_cleans_up_stored_file(
    pg_session: Session,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """If DB commit fails after storage.save(), the stored file is deleted."""
    tenant = Tenant(name="Fail Co", slug=f"fail-{uuid.uuid4().hex[:8]}", status="ACTIVE")
    pg_session.add(tenant)
    pg_session.flush()
    user = User(tenant_id=tenant.id, email="f@fail.test", full_name="Fail", status="ACTIVE")
    pg_session.add(user)
    pg_session.commit()

    ctx = AuthenticatedContext(user_id=user.id, tenant_id=tenant.id, subject=str(user.id))
    storage = LocalDocumentStorage(tmp_path)
    service = IngestionService(
        session=pg_session,
        storage=storage,
        context=ctx,
        max_upload_size_mb=5,
    )

    def _boom() -> None:
        raise RuntimeError("Simulated DB commit failure")

    monkeypatch.setattr(pg_session, "commit", _boom)

    with pytest.raises(RuntimeError, match="Simulated DB commit failure"):
        service.upload_pdf(
            filename="fail.pdf",
            content_type="application/pdf",
            data=SAMPLE_PDF,
        )

    assert list(tmp_path.rglob("*.pdf")) == []
