"""Deterministic, explainable page-level text quality assessment.

Treats low or garbled embedded text as a signal (`ocr_required=True`) for
conditional OCR in P2-003—never claims low text proves a page is scanned,
and never invokes an LLM.
"""

from dataclasses import dataclass
from typing import Literal

QualityStatus = Literal["PASS", "EMPTY", "LOW_TEXT", "GARBLED"]


@dataclass(frozen=True, slots=True)
class QualityThresholds:
    """Centralized, configurable thresholds for page text quality checks."""

    min_meaningful_chars: int = 50
    max_garbled_ratio: float = 0.05
    image_coverage_threshold: float = 0.70


@dataclass(frozen=True, slots=True)
class PageQualityAssessment:
    """Structured outcome of evaluating embedded text on a single PDF page."""

    quality_status: QualityStatus
    character_count: int
    meaningful_char_count: int
    ocr_required: bool
    warnings: list[str]


def _is_garbled_char(ch: str) -> bool:
    if ch == "\ufffd":
        return True
    code = ord(ch)
    return code < 32 and ch not in ("\n", "\r", "\t")


class TextQualityAssessor:
    """Deterministic heuristic evaluator for extracted PDF page text."""

    def __init__(self, thresholds: QualityThresholds | None = None) -> None:
        self._thresholds = thresholds or QualityThresholds()

    def assess(
        self,
        text: str,
        *,
        image_coverage_ratio: float = 0.0,
        extra_warnings: list[str] | None = None,
    ) -> PageQualityAssessment:
        """Assess extracted embedded text and return an OCR recommendation."""
        warnings = list(extra_warnings or [])
        stripped = text.strip()
        char_count = len(stripped)

        if char_count == 0:
            msg = "No embedded text found on page; OCR may be required."
            if image_coverage_ratio >= self._thresholds.image_coverage_threshold:
                msg = (
                    "No embedded text found and page is predominantly covered by images; "
                    "OCR may be required."
                )
            warnings.append(msg)
            return PageQualityAssessment(
                quality_status="EMPTY",
                character_count=0,
                meaningful_char_count=0,
                ocr_required=True,
                warnings=warnings,
            )

        non_ws = [ch for ch in stripped if not ch.isspace()]
        total_non_ws = len(non_ws)
        garbled_count = sum(1 for ch in non_ws if _is_garbled_char(ch))
        garbled_ratio = (garbled_count / total_non_ws) if total_non_ws > 0 else 0.0

        meaningful_count = sum(1 for ch in non_ws if ch.isalnum())

        if garbled_ratio > self._thresholds.max_garbled_ratio:
            warnings.append(
                f"Excessive unreadable/replacement characters detected "
                f"(ratio={garbled_ratio:.2f}); OCR may be required."
            )
            return PageQualityAssessment(
                quality_status="GARBLED",
                character_count=char_count,
                meaningful_char_count=meaningful_count,
                ocr_required=True,
                warnings=warnings,
            )

        if meaningful_count < self._thresholds.min_meaningful_chars:
            if image_coverage_ratio >= self._thresholds.image_coverage_threshold:
                warnings.append("Sparse embedded text on image-heavy page; OCR may be required.")
            else:
                warnings.append(
                    f"Insufficient meaningful embedded text ({meaningful_count} alphanumeric "
                    f"chars < {self._thresholds.min_meaningful_chars}); OCR may be required."
                )
            return PageQualityAssessment(
                quality_status="LOW_TEXT",
                character_count=char_count,
                meaningful_char_count=meaningful_count,
                ocr_required=True,
                warnings=warnings,
            )

        return PageQualityAssessment(
            quality_status="PASS",
            character_count=char_count,
            meaningful_char_count=meaningful_count,
            ocr_required=False,
            warnings=warnings,
        )
