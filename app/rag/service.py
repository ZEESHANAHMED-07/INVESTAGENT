"""RAG ingestion and retrieval orchestration with security validation."""

from __future__ import annotations

import logging
import re
import uuid
from datetime import datetime, timezone
from functools import lru_cache

from app.config import settings
from app.rag.chunking import chunk_document
from app.rag.embeddings import Embedder, GeminiEmbedder
from app.rag.extract import extract_pdf_with_page_count
from app.rag.store import (
    LEGACY_OWNER_ID,
    DocumentRecord,
    LocalVectorStore,
    SearchResult,
    VectorStore,
)

logger = logging.getLogger("investagent.rag")

_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_MAX_FILENAME_LEN = 120


class UploadValidationError(ValueError):
    """Raised when an uploaded PDF fails security or format validation."""


class FileTooLargeError(UploadValidationError):
    """Raised when an uploaded file exceeds the configured byte limit."""


def sanitize_filename(raw: str) -> str:
    """Validate and sanitize a user-supplied PDF filename against path traversal."""
    if not raw or "\x00" in raw:
        raise UploadValidationError("Invalid filename.")

    if "/" in raw or "\\" in raw or ".." in raw:
        raise UploadValidationError("Filename must not contain path separators or '..'.")

    cleaned = _SAFE_FILENAME_RE.sub("_", raw.strip()).strip("._")
    if not cleaned.lower().endswith(".pdf") or len(cleaned) <= 4:
        raise UploadValidationError("Only .pdf files are supported.")

    if len(cleaned) > _MAX_FILENAME_LEN:
        stem = cleaned[:-4][: _MAX_FILENAME_LEN - 4]
        cleaned = f"{stem}.pdf"
    return cleaned


def validate_pdf_upload(
    file_bytes: bytes,
    filename: str,
    max_bytes: int,
) -> str:
    """Validate upload filename, size limit, and PDF magic bytes."""
    safe_name = sanitize_filename(filename)
    if not file_bytes:
        raise UploadValidationError("Uploaded file is empty.")
    if len(file_bytes) > max_bytes:
        raise FileTooLargeError(
            f"File size ({len(file_bytes)} bytes) exceeds maximum ({max_bytes} bytes)."
        )
    if not file_bytes.startswith(b"%PDF-"):
        raise UploadValidationError("File does not have valid PDF magic bytes (%PDF-).")
    return safe_name


class RagService:
    """High-level service for PDF ingestion, listing, deletion, and retrieval."""

    def __init__(
        self,
        store: VectorStore,
        embedder: Embedder,
        max_file_bytes: int = 10 * 1024 * 1024,
        max_pages: int = 200,
        min_similarity: float = 0.35,
        relative_margin: float = 0.05,
    ) -> None:
        if relative_margin < 0.0:
            raise ValueError("relative_margin must be non-negative")
        self.store = store
        self.embedder = embedder
        self.max_file_bytes = max_file_bytes
        self.max_pages = max_pages
        self.min_similarity = min_similarity
        self.relative_margin = relative_margin

    def ingest_pdf(self, file_bytes: bytes, filename: str, user_id: str) -> DocumentRecord:
        """Validate, extract, chunk, embed, and store a financial PDF for ``user_id``."""
        if not user_id or not user_id.strip() or user_id.strip() == LEGACY_OWNER_ID:
            raise ValueError("A valid user_id is required to ingest a document.")
        owner = user_id.strip()
        safe_name = validate_pdf_upload(file_bytes, filename, max_bytes=self.max_file_bytes)
        extracted = extract_pdf_with_page_count(file_bytes, max_pages=self.max_pages)

        doc_id = uuid.uuid4().hex[:12]
        chunks = chunk_document(doc_id, extracted.pages)
        if not chunks:
            raise UploadValidationError("PDF produced zero text chunks.")

        vectors = self.embedder.embed_documents([c.text for c in chunks])
        record = DocumentRecord(
            id=doc_id,
            filename=safe_name,
            uploaded_at=datetime.now(timezone.utc).isoformat(),
            page_count=extracted.total_pages,
            chunk_count=len(chunks),
            embedding_model=getattr(self.embedder, "model", ""),
            embedding_task_type=getattr(self.embedder, "document_task_type", ""),
            user_id=owner,
        )
        self.store.add_chunks(record, chunks, vectors)
        logger.info(
            "rag ingest ok user_id=%s doc_id=%s filename=%s pages=%d chunks=%d",
            owner,
            record.id,
            record.filename,
            record.page_count,
            record.chunk_count,
        )
        return record

    def retrieve(
        self,
        query: str,
        *,
        user_id: str,
        top_k: int = 5,
        document_id: str | None = None,
        min_score: float | None = None,
        relative_margin: float | None = None,
    ) -> list[SearchResult]:
        """Embed query, search user-owned chunks, and apply score filters."""
        if not user_id or not user_id.strip() or user_id.strip() == LEGACY_OWNER_ID:
            raise ValueError("A valid user_id is required to search documents.")
        owner = user_id.strip()

        cleaned_query = query.strip()
        if not cleaned_query:
            raise ValueError("Search query must not be empty.")
        if top_k < 1 or top_k > 20:
            raise ValueError("top_k must be between 1 and 20.")

        threshold = self.min_similarity if min_score is None else min_score
        margin = self.relative_margin if relative_margin is None else relative_margin
        if margin < 0.0:
            raise ValueError("relative_margin must be non-negative")

        expected_model = getattr(self.embedder, "model", "")
        expected_task = getattr(self.embedder, "document_task_type", "")
        if expected_model or expected_task:
            for doc in self.store.list_documents(owner):
                if document_id is not None and doc.id != document_id:
                    continue
                if doc.embedding_model != expected_model or doc.embedding_task_type != expected_task:
                    logger.warning(
                        "rag embedding config mismatch doc_id=%s stored=(%s,%s) active=(%s,%s); re-ingest recommended",
                        doc.id,
                        doc.embedding_model or "unset",
                        doc.embedding_task_type or "unset",
                        expected_model or "unset",
                        expected_task or "unset",
                    )

        q_vec = self.embedder.embed_query(cleaned_query)
        candidates = self.store.search(
            q_vec,
            top_k=top_k,
            user_id=owner,
            document_id=document_id,
        )
        above_min = [r for r in candidates if r.score >= threshold]
        if above_min:
            top_score = above_min[0].score
            filtered = [
                r for r in above_min if (top_score - r.score) <= margin + 1e-6
            ][:top_k]
        else:
            filtered = []

        logger.info(
            "rag retrieve user_id=%s query_len=%d top_k=%d candidates=%d returned=%d",
            owner,
            len(cleaned_query),
            top_k,
            len(candidates),
            len(filtered),
        )
        return filtered

    def list_documents(self, user_id: str) -> list[DocumentRecord]:
        return self.store.list_documents(user_id)

    def document_exists(self, document_id: str, user_id: str) -> bool:
        return self.store.get_document(document_id, user_id) is not None

    def delete_document(self, document_id: str, user_id: str) -> bool:
        deleted = self.store.delete_document(document_id, user_id)
        logger.info("rag delete user_id=%s doc_id=%s deleted=%s", user_id, document_id, deleted)
        return deleted


def log_rag_settings(target_logger: logging.Logger) -> None:
    """Log effective non-secret RAG configuration at startup."""
    target_logger.info(
        "RAG settings: embedding_model=%s rag_min_similarity=%.4f "
        "rag_relative_margin=%.4f rag_db_path=%s",
        settings.embedding_model,
        settings.rag_min_similarity,
        settings.rag_relative_margin,
        settings.rag_db_path,
    )


@lru_cache(maxsize=1)
def get_rag_service() -> RagService:
    """Create the process-local RagService backed by the shared SQLite store."""
    store = LocalVectorStore(db_path=settings.rag_db_path)
    embedder = GeminiEmbedder(
        model=settings.embedding_model,
        api_key=settings.google_api_key,
        timeout_seconds=settings.llm_timeout_seconds,
        max_retries=settings.llm_max_retries,
    )
    return RagService(
        store=store,
        embedder=embedder,
        max_file_bytes=settings.rag_max_file_bytes,
        max_pages=settings.rag_max_pages,
        min_similarity=settings.rag_min_similarity,
        relative_margin=settings.rag_relative_margin,
    )
