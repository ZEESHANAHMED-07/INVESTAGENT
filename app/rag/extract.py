"""Per-page PDF text extraction using pypdf."""

from __future__ import annotations

import io
from dataclasses import dataclass

from pypdf import PdfReader
from pypdf.errors import PdfReadError


class PdfExtractionError(ValueError):
    """Raised when a PDF is encrypted, corrupt, exceeds page limits, or has no text."""


@dataclass(frozen=True)
class ExtractedPdf:
    """Result of extracting non-empty text pages from a PDF."""

    total_pages: int
    pages: list[tuple[int, str]]


def extract_pdf_with_page_count(
    file_bytes: bytes,
    max_pages: int | None = None,
) -> ExtractedPdf:
    """Extract 1-indexed ``(page_number, text)`` pairs and total page count.

    Skips pages with no extractable text. Raises ``PdfExtractionError`` if the
    PDF is encrypted, corrupt, exceeds ``max_pages``, or yields zero text.
    """
    if not file_bytes:
        raise PdfExtractionError("PDF file is empty.")

    try:
        reader = PdfReader(io.BytesIO(file_bytes))
    except PdfReadError as e:
        raise PdfExtractionError(f"Corrupt or invalid PDF: {e}") from e
    except Exception as e:
        raise PdfExtractionError(f"Unable to read PDF: {e}") from e

    if reader.is_encrypted:
        raise PdfExtractionError("Encrypted PDFs are not supported.")

    total_pages = len(reader.pages)
    if total_pages == 0:
        raise PdfExtractionError("PDF has zero pages.")
    if max_pages is not None and total_pages > max_pages:
        raise PdfExtractionError(
            f"PDF has {total_pages} pages, exceeding the limit of {max_pages}."
        )

    pages: list[tuple[int, str]] = []
    for idx, page in enumerate(reader.pages, start=1):
        try:
            text = (page.extract_text() or "").strip()
        except Exception as e:
            raise PdfExtractionError(f"Failed to extract text on page {idx}: {e}") from e
        if text:
            pages.append((idx, text))

    if not pages:
        raise PdfExtractionError(
            "PDF contains no extractable text (possibly scanned or image-only)."
        )

    return ExtractedPdf(total_pages=total_pages, pages=pages)


def extract_pages(
    file_bytes: bytes,
    max_pages: int | None = None,
) -> list[tuple[int, str]]:
    """Extract non-empty ``(page_number, text)`` pairs from PDF bytes."""
    return extract_pdf_with_page_count(file_bytes, max_pages=max_pages).pages
