"""FastAPI router and Pydantic schemas for financial PDF upload and search."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel, Field

from app.auth import current_user
from app.config import settings
from app.db.repository import UserRecord
from app.rag.extract import PdfExtractionError
from app.rag.service import (
    FileTooLargeError,
    RagService,
    UploadValidationError,
    get_rag_service,
)
from app.rate_limit import daily_quota, rate_limit

logger = logging.getLogger("investagent.api.documents") 

router = APIRouter(prefix="/documents", tags=["documents"])


class DocumentInfo(BaseModel):
    id: str
    filename: str
    uploaded_at: str
    page_count: int
    chunk_count: int


class DocumentListResponse(BaseModel):
    documents: list[DocumentInfo]


class DeleteDocumentResponse(BaseModel):
    id: str
    deleted: bool


class DocumentSearchRequest(BaseModel):
    query: str = Field(min_length=1, max_length=500)
    document_id: str | None = Field(default=None, min_length=1, max_length=64)
    top_k: int = Field(default=5, ge=1, le=10)


class DocumentChunkResult(BaseModel):
    document_id: str
    filename: str
    page_number: int
    chunk_index: int
    text: str
    score: float


class DocumentSearchResponse(BaseModel):
    query: str
    results: list[DocumentChunkResult]


@router.post("", response_model=DocumentInfo, status_code=201)
async def upload_document(
    file: UploadFile = File(...),
    user: UserRecord = Depends(current_user),
    service: RagService = Depends(get_rag_service),
    _: None = Depends(rate_limit("documents_upload", lambda: settings.rate_limit_upload_per_window)),
    __: None = Depends(daily_quota("documents_upload", lambda: settings.daily_upload_quota)),
) -> DocumentInfo:
    """Upload and index a financial PDF document owned by the current user."""
    filename = file.filename or ""
    limit = service.max_file_bytes
    chunks_read = bytearray()
    while True:
        chunk = await file.read(64 * 1024)
        if not chunk:
            break
        chunks_read.extend(chunk)
        if len(chunks_read) > limit:
            raise HTTPException(
                status_code=413,
                detail=f"File exceeds maximum allowed size of {limit} bytes.",
            )

    try:
        record = service.ingest_pdf(bytes(chunks_read), filename, user_id=user.id)
    except FileTooLargeError as e:
        raise HTTPException(status_code=413, detail=str(e)) from e
    except (UploadValidationError, PdfExtractionError) as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception:
        logger.exception("Document ingestion failed")
        raise HTTPException(status_code=502, detail="Document ingestion failed. Please try again.")

    return DocumentInfo(
        id=record.id,
        filename=record.filename,
        uploaded_at=record.uploaded_at,
        page_count=record.page_count,
        chunk_count=record.chunk_count,
    )


@router.get("", response_model=DocumentListResponse)
def list_documents(
    user: UserRecord = Depends(current_user),
    service: RagService = Depends(get_rag_service),
) -> DocumentListResponse:
    """List uploaded financial documents owned by the current user."""
    docs = [
        DocumentInfo(
            id=d.id,
            filename=d.filename,
            uploaded_at=d.uploaded_at,
            page_count=d.page_count,
            chunk_count=d.chunk_count,
        )
        for d in service.list_documents(user_id=user.id)
    ]
    return DocumentListResponse(documents=docs)


@router.delete("/{document_id}", response_model=DeleteDocumentResponse)
def delete_document(
    document_id: str,
    user: UserRecord = Depends(current_user),
    service: RagService = Depends(get_rag_service),
) -> DeleteDocumentResponse:
    """Delete an uploaded document owned by the current user."""
    deleted = service.delete_document(document_id, user_id=user.id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"Document '{document_id}' not found.")
    return DeleteDocumentResponse(id=document_id, deleted=True)


@router.post("/search", response_model=DocumentSearchResponse)
def search_documents(
    req: DocumentSearchRequest,
    user: UserRecord = Depends(current_user),
    service: RagService = Depends(get_rag_service),
    _: None = Depends(rate_limit("documents_search", lambda: settings.rate_limit_search_per_window)),
) -> DocumentSearchResponse:
    """Search indexed document chunks owned by the current user."""
    if req.document_id is not None and not service.document_exists(req.document_id, user_id=user.id):
        raise HTTPException(status_code=404, detail=f"Document '{req.document_id}' not found.")

    try:
        hits = service.retrieve(
            query=req.query,
            user_id=user.id,
            top_k=req.top_k,
            document_id=req.document_id,
        )
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception:
        logger.exception("Document search failed")
        raise HTTPException(status_code=502, detail="Document search failed. Please try again.")

    return DocumentSearchResponse(
        query=req.query,
        results=[
            DocumentChunkResult(
                document_id=h.document_id,
                filename=h.filename,
                page_number=h.page_number,
                chunk_index=h.chunk_index,
                text=h.text,
                score=round(h.score, 4),
            )
            for h in hits
        ],
    )
