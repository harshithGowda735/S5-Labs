# S5 Contract Ingestion & Hybrid OCR Architecture

> **Status:** Architectural Specification (`P2-001` upload/storage, `P2-002` PyMuPDF validation/quality assessment, and `P2-003` conditional RapidOCR integration implemented and in review; `P2-004`/`P2-005` LLM & `ContractAgent` `NOT_STARTED`).

---

## 1. Why OCR Is Required

S5 ingests vendor Master Service Agreements (MSAs), Order Forms, Statements of Work (SOWs), and invoices. In enterprise procurement, documents arrive in three forms:

1. **Digital (Text-Based) PDFs**: Generated electronically with embedded Unicode character streams. Extractable directly via PyMuPDF (`fitz`).
2. **Scanned (Image-Based) PDFs**: Paper contracts scanned to PDF where pages are raster images with zero embedded text. Direct text extraction returns empty or near-empty strings.
3. **Hybrid / Mixed-Content PDFs**: Digital MSA body pages combined with scanned, wet-ink signature pages, exhibits, or appended rate cards.

Without conditional OCR, S5 would silently miss critical clauses on scanned pages (e.g., signature dates, minimum seat schedules, or SLA exhibits) or misclassify a scanned PDF as empty.

---

## 2. Digital vs. Scanned PDFs

| Characteristic | Digital (Text-Based) PDF | Scanned (Image-Based) PDF |
| :--- | :--- | :--- |
| **Underlying Representation** | Vector fonts, text objects, coordinates | Raster images (JPEG/PNG/TIFF streams) |
| **PyMuPDF Direct Extraction** | Fast, exact character & bounding-box output | Empty string, whitespace, or garbled OCR layer |
| **OCR Needed?** | No (avoids latency and OCR character noise) | Yes (render page to image, then recognize text) |
| **Confidence** | Deterministic (`1.0` for valid Unicode) | Probabilistic (`0.0..1.0` per engine output) |

---

## 3. Hybrid Extraction Architecture

```mermaid
flowchart TD
    UP["PDF Upload (React -> FastAPI)"] --> VAL["File Validation<br/>(MIME, Magic Bytes, Size, SHA-256)"]
    VAL -->|"Invalid / Encrypted"| FAIL["Fail Safely & Log<br/>(CORRUPTED / PASSWORD_PROTECTED)"]
    VAL -->|"Valid PDF"| CLS["Open with PyMuPDF & Classify Pages"]
    CLS --> LOOP["For Each Page (1..N)"]
    LOOP --> EXT["Direct Text Extraction (PyMuPDF)"]
    EXT --> QUAL["Text Quality Assessment<br/>(Density, Whitespace, Garbled Chars, Image Coverage)"]
    QUAL -->|"Sufficient Quality"| NORM_D["Normalize Text<br/>method = DIRECT_TEXT"]
    QUAL -->|"Insufficient / Scanned"| REND["Render Page to Image (DPI Configurable)"]
    REND --> OCR["Conditional OCR (OCREngine Abstraction)"]
    OCR -->|"OCR Failed / Empty"| WARN["Record Failure / Warning<br/>(Never Silent Success)"]
    OCR -->|"OCR Succeeded"| NORM_O["Normalize Text + Confidence<br/>method = OCR"]
    NORM_D --> META["Persist document_pages & extraction_evidence"]
    NORM_O --> META
    META --> CA["Contract Intelligence Agent<br/>(Clause Extraction + Page Evidence)"]
    CA -->|"Critical / OCR-Derived / Low Confidence"| REV["Human Validation Queue"]
    REV -->|"APPROVED"| COMP["Contract-to-Policy Compiler"]
```

---

## 4. Page-Level Extraction Algorithm

For every page $p \in [1, N]$ of a validated PDF:

1. Attempt direct text extraction via PyMuPDF (`page.get_text("text")`) and inspect embedded images (`page.get_images()`).
2. Run **Text Quality Assessment** (Section 5) on the extracted string and page image metadata.
3. If quality passes all configured thresholds:
   - Normalize whitespace/Unicode (NFKC).
   - Store `extraction_method = DIRECT_TEXT`, `extraction_status = SUCCEEDED`, `confidence_score = 1.0`.
4. If quality fails (insufficient or unusable text):
   - Render page $p$ to an image at configurable DPI (default `200–300 DPI`).
   - Invoke the configured `OCREngine` implementation within a per-page timeout.
   - If OCR succeeds and meets minimum confidence: normalize text and store `extraction_method = OCR`, `extraction_status = SUCCEEDED` (or `LOW_CONFIDENCE` with warning), and `confidence_score`.
   - If OCR fails or times out: store `extraction_status = FAILED` with explicit warning—never emit an empty `SUCCEEDED` result. When `reprocess_ocr=true` fails on a previously succeeded OCR page, clear stale `ocr_text`, `confidence_score`, and `ocr_metadata`, restore `extracted_text` to `embedded_text`, set `ocr_required = true`, and re-assess fallback quality so a `FAILED` page never exposes stale `SUCCEEDED` OCR output.
5. Preserve `document_id`, `page_number`, `extraction_method`, `extracted_text`, `extraction_status`, `confidence_score`, `warnings`, and `processing_timestamp`.

---

## 5. Text Quality Assessment

A simplistic character-count threshold alone fails on watermarks, headers/footers, or garbled font encodings. Quality assessment evaluates:

- **Empty / whitespace-only check**: `len(stripped_text) == 0`.
- **Minimum meaningful character density**: `alnum_chars / page_area` or `alnum_chars >= min_chars_per_page` (configurable, e.g., `50` non-whitespace alphanumeric chars).
- **Garbled / replacement character ratio**: Ratio of Unicode replacement characters (`\ufffd`) or non-printable control characters exceeding `max_garbled_ratio` (e.g., `0.05`).
- **Image-dominant page heuristic**: Page contains large embedded raster images covering > `min_image_coverage_ratio` (e.g., `0.70`) while extracted text is sparse (e.g., only a page number `"Page 4"`).
- **Mixed-content pages**: Pages with partial digital headers plus scanned tables/signatures trigger OCR when image coverage is high and meaningful text density is low.
- **OCR confidence**: When `extraction_method == OCR`, average token/line confidence below `min_ocr_confidence` (e.g., `0.70`) attaches a `LOW_OCR_CONFIDENCE` warning and forces human review.

All thresholds are loaded from configuration (`S5_OCR_*` settings), never hardcoded.

---

## 6. OCR Fallback Logic & Technology Trade-Offs

### Engine Comparison

| Criterion | **RapidOCR (`rapidocr-onnxruntime`)** *(Selected Initial Default)* | **Tesseract OCR (`pytesseract` + `tesseract-ocr`)** |
| :--- | :--- | :--- |
| **Deployment Complexity** | Pure Python + ONNX Runtime (`pip install`); no OS binary/apt package required | Requires OS-level `tesseract-ocr` binary and `.traineddata` language packs in Docker |
| **Accuracy on Clean/Mixed Scans** | Strong on modern layout & mixed tables | Strong on clean 300-DPI English prose; weaker on complex layouts without tuning |
| **Language Support** | Good Latin/CJK models; fewer niche languages out of the box | 100+ languages via `tesseract-ocr-*` packages |
| **Performance** | Fast CPU inference via ONNX Runtime | Moderate CPU speed; single-page process spawn overhead per `pytesseract` call |
| **Maintenance** | Active Python package; behind `OCREngine` interface | Mature C++ project; OS package version drift across environments |

**Decision:** S5 selects **RapidOCR** as the initial default behind an abstract `OCREngine` interface (`extract_text(image_bytes, timeout_seconds) -> OCRPageResult`). Do not install multiple OCR engines unless a concrete language or layout requirement justifies adding a second adapter.

### Worker Timeout & Transaction Lease Lifecycle

- **Subprocess-Isolated OCR (`RapidOCREngine`)**: Runs RapidOCR in a dedicated `spawn` worker subprocess (managed per application lifespan) so ONNX models initialize once across pages/requests. On timeout (`S5_OCR_TIMEOUT_SECONDS`), the parent forcefully terminates (`kill()`) and joins the worker process so hung computations cannot leak threads or CPU, then respawns a fresh worker on the next call.
- **Three-Stage Extraction Transactions**:
  1. **Claim transaction**: Acquires `FOR UPDATE NOWAIT` on `documents`, checks for an active unexpired `processing_lease_expires_at`, captures `prior_status`, sets `extraction_status = "PROCESSING"` with a fresh `processing_lease_id` (`S5_EXTRACTION_LEASE_SECONDS`), and commits immediately to release DB locks/connections.
  2. **Compute stage**: Reads storage bytes, runs PyMuPDF (when no pages exist or `prior_status == "FAILED"`), renders eligible pages, and invokes `OCREngine` completely outside DB transactions.
  3. **Persistence transaction**: Re-locks `documents`, verifies `processing_lease_id` still matches (blocking superseded stale workers with `409 Conflict`), persists `document_pages`, updates `documents`/`extraction_jobs`, and clears the lease atomically. Expired leases are reclaimed on subsequent extraction attempts, marking abandoned `RUNNING` jobs as `LEASE_EXPIRED`.

---

## 7. Evidence Preservation

Every obligation extracted by the `ContractAgent` must preserve:
- `document_id` (UUID)
- `page_number` (1-indexed integer)
- `extraction_method` (`DIRECT_TEXT` or `OCR`)
- `excerpt_text` (exact substring / clause text)
- `char_start` / `char_end` or bounding-box coordinates where practical
- `confidence_score` and `validation_status`

**Mandatory Rule:** OCR-derived text must **never** automatically become an active contractual policy. Any critical or ambiguous obligation—and any obligation sourced from an `OCR` page—requires human validation (`APPROVED`) before entering the **Contract-to-Policy Compiler**.

---

## 8. Failure Handling

| Failure Mode | System Behavior |
| :--- | :--- |
| **Corrupted PDF** | PyMuPDF open fails -> job marked `FAILED` (`CORRUPTED_PDF`), HTTP `422` or job error recorded; zero partial policies created. |
| **Password-Protected PDF** | `doc.is_encrypted` / `needs_pass` detected -> job marked `FAILED` (`PASSWORD_PROTECTED`); user prompted for unlocked copy. |
| **Unsupported Document** | Rejected at MIME + magic-byte validation (`415 Unsupported Media Type`). |
| **Empty PDF (0 pages)** | Rejected (`422 EMPTY_DOCUMENT`). |
| **Failed OCR / Timeout** | Page marked `FAILED` (`OCR_TIMEOUT` / `OCR_ERROR`); overall document marked `PARTIAL` or `FAILED`; never silently returns empty `SUCCEEDED`. |
| **Poor-Quality Scan** | Page marked `LOW_CONFIDENCE` with warning; extracted obligations forced into `NEEDS_REVIEW`. |
| **Partially Processed Document** | Successfully extracted pages are persisted with per-page status; failed pages block automatic policy compilation until resolved. |

---

## 9. Security Considerations

- **Untrusted Input**: Both PyMuPDF text and OCR-recognized text from scanned pages are treated as untrusted data, never system instructions (prompt-injection defense).
- **Resource Exhaustion (Zip/Decompression Bombs)**: Enforce max file size (`S5_MAX_UPLOAD_SIZE_MB`), max page count (`S5_MAX_PDF_PAGES`), max render DPI, and per-page OCR timeouts.
- **Tenant Isolation**: Document storage paths and `document_pages` rows are strictly scoped by `tenant_id`.

---

## 10. Testing Strategy

Testing requirements for the hybrid pipeline are defined in [TESTING_STRATEGY.md](TESTING_STRATEGY.md) and cover text-only PDFs (no OCR invoked), scanned PDFs (OCR invoked), mixed PDFs (OCR invoked only on scanned pages), poor text quality fallback, page number & `extraction_method` preservation, corrupted/password-protected PDFs, OCR failure visibility, and page-level evidence retention.
