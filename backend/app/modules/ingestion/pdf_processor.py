"""PyMuPDF-based PDF structural validation and embedded-text extraction."""

import unicodedata
from dataclasses import dataclass
from datetime import UTC, datetime

import fitz  # PyMuPDF

from app.modules.ingestion.quality import PageQualityAssessment, TextQualityAssessor

EXTRACTION_METHOD_DIRECT_TEXT = "DIRECT_TEXT"


class PDFProcessingError(Exception):
    """Typed domain error for structural or readable PDF failures."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class ExtractedPageResult:
    """Structured extraction result for a single 1-based PDF page."""

    page_number: int
    extraction_method: str
    extracted_text: str
    character_count: int
    extraction_status: str
    quality_status: str
    ocr_required: bool
    confidence_score: float | None
    warnings: list[str]
    processed_at: datetime


@dataclass(frozen=True, slots=True)
class PDFExtractionResult:
    """Complete page-by-page extraction output for a validated PDF document."""

    page_count: int
    pages: list[ExtractedPageResult]


def _compute_image_coverage_ratio(page: fitz.Page) -> float:
    """Estimate fraction of page area covered by embedded raster images."""
    page_area = float(page.rect.get_area())
    if page_area <= 0.0:
        return 0.0

    image_area = 0.0
    for info in page.get_image_info(xrefs=False):
        bbox = info.get("bbox")
        if bbox and len(bbox) == 4:
            rect = fitz.Rect(bbox) & page.rect
            if not rect.is_empty:
                image_area += float(rect.get_area())

    return min(1.0, image_area / page_area)


class PDFProcessor:
    """Validates PDF structure and extracts embedded text page by page using PyMuPDF."""

    def __init__(
        self,
        *,
        quality_assessor: TextQualityAssessor | None = None,
        max_pages: int = 500,
        max_page_text_chars: int = 200_000,
    ) -> None:
        self._assessor = quality_assessor or TextQualityAssessor()
        self._max_pages = max_pages
        self._max_page_text_chars = max_page_text_chars

    def extract(self, pdf_bytes: bytes) -> PDFExtractionResult:
        """Open, structurally validate, and extract embedded text from PDF bytes."""
        if not pdf_bytes:
            raise PDFProcessingError("EMPTY_PDF", "PDF content is empty")

        doc: fitz.Document | None = None
        try:
            try:
                doc = fitz.open(stream=pdf_bytes, filetype="pdf")
            except (fitz.FileDataError, RuntimeError, ValueError) as exc:
                raise PDFProcessingError(
                    "CORRUPTED_PDF",
                    "Uploaded PDF is corrupted or unreadable",
                ) from exc

            if doc.needs_pass or doc.is_encrypted:
                raise PDFProcessingError(
                    "PASSWORD_PROTECTED",
                    "Password-protected or encrypted PDFs are not supported",
                )

            page_count = doc.page_count
            if page_count <= 0:
                raise PDFProcessingError("EMPTY_PDF", "PDF contains zero pages")

            if page_count > self._max_pages:
                raise PDFProcessingError(
                    "PAGE_LIMIT_EXCEEDED",
                    f"PDF exceeds maximum allowed page limit of {self._max_pages}",
                )

            pages: list[ExtractedPageResult] = []
            for zero_idx in range(page_count):
                page = doc.load_page(zero_idx)
                raw_text = page.get_text("text")
                normalized = unicodedata.normalize("NFKC", raw_text).strip()

                extra_warnings: list[str] = []
                if len(normalized) > self._max_page_text_chars:
                    normalized = normalized[: self._max_page_text_chars]
                    extra_warnings.append(
                        f"Extracted page text truncated to {self._max_page_text_chars} characters"
                    )

                coverage = _compute_image_coverage_ratio(page)
                assessment: PageQualityAssessment = self._assessor.assess(
                    normalized,
                    image_coverage_ratio=coverage,
                    extra_warnings=extra_warnings,
                )

                extraction_status = "NEEDS_OCR" if assessment.ocr_required else "SUCCEEDED"
                confidence = 1.0 if not assessment.ocr_required else None

                pages.append(
                    ExtractedPageResult(
                        page_number=zero_idx + 1,
                        extraction_method=EXTRACTION_METHOD_DIRECT_TEXT,
                        extracted_text=normalized,
                        character_count=assessment.character_count,
                        extraction_status=extraction_status,
                        quality_status=assessment.quality_status,
                        ocr_required=assessment.ocr_required,
                        confidence_score=confidence,
                        warnings=assessment.warnings,
                        processed_at=datetime.now(UTC),
                    )
                )

            return PDFExtractionResult(page_count=page_count, pages=pages)
        finally:
            if doc is not None:
                doc.close()
