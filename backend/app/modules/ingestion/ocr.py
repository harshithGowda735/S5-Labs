"""OCR engine abstraction, subprocess-isolated RapidOCR adapter, and PDF page renderer."""

from __future__ import annotations

import multiprocessing
import threading
import time
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from multiprocessing.process import BaseProcess
from typing import Any, Protocol

import fitz  # PyMuPDF

EXTRACTION_METHOD_OCR = "OCR"


class OCRError(Exception):
    """Typed domain error raised when OCR execution fails or times out."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True, slots=True)
class OCRTextRegion:
    """Single recognized text region with optional bounding box and confidence."""

    text: str
    confidence: float | None
    bbox: list[list[float]] | None = None


@dataclass(frozen=True, slots=True)
class OCRPageResult:
    """Structured OCR output for a single rendered PDF page."""

    text: str
    confidence: float | None
    duration_ms: int
    regions: list[OCRTextRegion]
    warnings: list[str]


class OCREngine(Protocol):
    """Engine-agnostic OCR interface so RapidOCR can be swapped cleanly."""

    def extract_text(self, image_bytes: bytes, *, timeout_seconds: float) -> OCRPageResult:
        """Recognize text from a single page image within timeout_seconds."""
        ...


def render_pdf_page_to_png(doc: fitz.Document, page_number: int, dpi: int) -> bytes:
    """Render a single 1-based PDF page to PNG bytes and release pixmap resources."""
    pix: fitz.Pixmap | None = None
    try:
        page = doc.load_page(page_number - 1)
        pix = page.get_pixmap(dpi=dpi, alpha=False)
        return bytes(pix.tobytes("png"))
    finally:
        pix = None


def _parse_rapidocr_output(
    raw_output: Any,
) -> tuple[str, float | None, list[tuple[str, float | None, list[list[float]] | None]]]:
    """Normalize RapidOCR raw output into pure-Python structures for IPC."""
    # RapidOCR returns (results_list, elapse) where results_list may be None or empty.
    items: list[Any] = []
    if isinstance(raw_output, tuple) and len(raw_output) >= 1 and raw_output[0]:
        items = list(raw_output[0])

    regions: list[tuple[str, float | None, list[list[float]] | None]] = []
    lines: list[str] = []
    scores: list[float] = []

    for item in items:
        if not isinstance(item, (list, tuple)) or len(item) < 2:
            continue
        raw_bbox = item[0]
        raw_text = str(item[1]) if item[1] is not None else ""
        raw_score = item[2] if len(item) >= 3 else None

        conf: float | None = None
        if raw_score is not None:
            try:
                conf = float(raw_score)
                scores.append(conf)
            except (TypeError, ValueError):
                conf = None

        bbox: list[list[float]] | None = None
        if isinstance(raw_bbox, list):
            try:
                bbox = [[float(pt[0]), float(pt[1])] for pt in raw_bbox]
            except (TypeError, ValueError, IndexError):
                bbox = None

        cleaned_line = unicodedata.normalize("NFKC", raw_text).strip()
        if cleaned_line:
            lines.append(cleaned_line)
            regions.append((cleaned_line, conf, bbox))

    full_text = "\n".join(lines).strip()
    mean_confidence = (sum(scores) / len(scores)) if scores else None
    return full_text, mean_confidence, regions


class _PipeConn(Protocol):
    """Minimal cross-platform IPC pipe interface for mypy strict mode."""

    def send(self, obj: Any) -> None: ...
    def recv(self) -> Any: ...
    def poll(self, timeout: float | None = None) -> bool: ...
    def close(self) -> None: ...


def _ocr_worker_loop(
    conn: _PipeConn,
    worker_fn: Callable[[bytes], Any] | None = None,
) -> None:
    """Dedicated subprocess loop that initializes RapidOCR once and processes page images."""
    engine: Callable[[bytes], Any] | None = worker_fn
    try:
        while True:
            try:
                image_bytes = conn.recv()
            except (EOFError, OSError):
                break

            if image_bytes is None:
                break

            try:
                if engine is None:
                    from rapidocr_onnxruntime import RapidOCR

                    engine = RapidOCR()
                raw_output = engine(image_bytes)
                parsed = _parse_rapidocr_output(raw_output)
                conn.send(("ok", parsed))
            except Exception as exc:
                try:
                    conn.send(("err", exc.__class__.__name__))
                except (EOFError, OSError):
                    break
    finally:
        conn.close()


class RapidOCREngine:
    """Subprocess-isolated RapidOCR implementation of OCREngine.

    Keeps one bounded worker process alive across pages/requests to avoid repeated
    ONNX model initialization while guaranteeing hard termination (`kill()`) on timeout
    and automatic worker respawn on subsequent calls.
    """

    def __init__(self, *, worker_fn: Callable[[bytes], Any] | None = None) -> None:
        self._worker_fn = worker_fn
        self._mp_ctx = multiprocessing.get_context("spawn")
        self._lock = threading.Lock()
        self._process: BaseProcess | None = None
        self._conn: _PipeConn | None = None

    def _start_worker_locked(self) -> None:
        parent_conn, child_conn = self._mp_ctx.Pipe(duplex=True)
        process = self._mp_ctx.Process(
            target=_ocr_worker_loop,
            args=(child_conn, self._worker_fn),
            daemon=True,
        )
        process.start()
        child_conn.close()
        self._process = process
        self._conn = parent_conn

    def _ensure_worker_locked(self) -> _PipeConn:
        if self._process is None or not self._process.is_alive() or self._conn is None:
            self._terminate_worker_locked()
            self._start_worker_locked()
        assert self._conn is not None
        return self._conn

    def _terminate_worker_locked(self) -> None:
        proc = self._process
        conn = self._conn
        self._process = None
        self._conn = None

        if conn is not None:
            try:
                conn.close()
            except OSError:
                pass

        if proc is not None:
            if proc.is_alive():
                proc.kill()
            proc.join(timeout=2.0)

    def is_worker_alive(self) -> bool:
        """Return whether the underlying OCR worker subprocess is currently alive."""
        with self._lock:
            return self._process is not None and self._process.is_alive()

    def close(self) -> None:
        """Gracefully shut down the OCR worker subprocess, killing it if unresponsive."""
        with self._lock:
            if self._process is not None and self._process.is_alive() and self._conn is not None:
                try:
                    self._conn.send(None)
                    self._process.join(timeout=1.0)
                except (EOFError, BrokenPipeError, OSError):
                    pass
            self._terminate_worker_locked()

    def extract_text(self, image_bytes: bytes, *, timeout_seconds: float) -> OCRPageResult:
        """Run RapidOCR in the isolated worker process with hard timeout enforcement."""
        start = time.monotonic()
        if not self._lock.acquire(timeout=timeout_seconds):
            raise OCRError(
                "OCR_TIMEOUT",
                f"OCR timed out waiting for worker after {timeout_seconds:.1f}s",
            )

        try:
            remaining = timeout_seconds - (time.monotonic() - start)
            if remaining <= 0:
                raise OCRError(
                    "OCR_TIMEOUT",
                    f"OCR timed out after {timeout_seconds:.1f}s",
                )

            conn = self._ensure_worker_locked()
            conn.send(image_bytes)

            if not conn.poll(remaining):
                self._terminate_worker_locked()
                raise OCRError(
                    "OCR_TIMEOUT",
                    f"OCR timed out after {timeout_seconds:.1f}s",
                )

            status, payload = conn.recv()
        except OCRError:
            raise
        except (EOFError, BrokenPipeError, OSError) as exc:
            self._terminate_worker_locked()
            raise OCRError(
                "OCR_ENGINE_ERROR",
                f"OCR worker terminated unexpectedly: {exc.__class__.__name__}",
            ) from exc
        except Exception as exc:
            raise OCRError(
                "OCR_ENGINE_ERROR",
                f"OCR engine failed: {exc.__class__.__name__}",
            ) from exc
        finally:
            self._lock.release()

        if status == "err":
            raise OCRError("OCR_ENGINE_ERROR", f"OCR engine failed: {payload}")

        duration_ms = int((time.monotonic() - start) * 1000)
        full_text, mean_confidence, raw_regions = payload
        regions = [
            OCRTextRegion(text=text, confidence=conf, bbox=bbox) for text, conf, bbox in raw_regions
        ]
        warnings: list[str] = []
        if not full_text:
            warnings.append("OCR completed but produced no recognizable text.")

        return OCRPageResult(
            text=full_text,
            confidence=mean_confidence,
            duration_ms=duration_ms,
            regions=regions,
            warnings=warnings,
        )
