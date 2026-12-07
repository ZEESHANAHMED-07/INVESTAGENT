"""Authenticated /me endpoints for user preferences and research history."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, Depends, HTTPException, Query
from pydantic import BaseModel

from app.auth import current_user
from app.db.connection import get_repository
from app.db.repository import PreferenceValidationError, Repository, UserRecord

router = APIRouter(prefix="/me", tags=["me"])


class PreferencesResponse(BaseModel):
    report_detail: str
    risk_disclaimer_level: str
    default_currency: str
    preferred_sources: list[str]


class HistoryItemResponse(BaseModel):
    id: str
    thread_id: str
    query: str
    company: str
    ticker: str | None
    sources_used: list[str]
    report_summary: str
    document_ids: list[str]
    created_at: str


class HistoryListResponse(BaseModel):
    items: list[HistoryItemResponse]
    total: int
    limit: int
    offset: int


class DeleteHistoryResponse(BaseModel):
    id: str
    deleted: bool


@router.get("/preferences", response_model=PreferencesResponse)
def get_preferences(
    user: UserRecord = Depends(current_user),
    repo: Repository = Depends(get_repository),
) -> PreferencesResponse:
    """Return the authenticated user's validated preferences."""
    return PreferencesResponse(**repo.get_preferences(user.id))


@router.put("/preferences", response_model=PreferencesResponse)
def update_preferences(
    payload: dict[str, Any] = Body(...),
    user: UserRecord = Depends(current_user),
    repo: Repository = Depends(get_repository),
) -> PreferencesResponse:
    """Validate against the allowlist and update the authenticated user's preferences."""
    try:
        updated = repo.set_preferences(user.id, payload)
    except PreferenceValidationError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    return PreferencesResponse(**updated)


@router.get("/history", response_model=HistoryListResponse)
def list_history(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    user: UserRecord = Depends(current_user),
    repo: Repository = Depends(get_repository),
) -> HistoryListResponse:
    """List paginated research history for the authenticated user, newest first."""
    items, total = repo.list_history(user.id, limit=limit, offset=offset)
    return HistoryListResponse(
        items=[
            HistoryItemResponse(
                id=h.id,
                thread_id=h.thread_id,
                query=h.query,
                company=h.company,
                ticker=h.ticker,
                sources_used=h.sources_used,
                report_summary=h.report_summary,
                document_ids=h.document_ids,
                created_at=h.created_at,
            )
            for h in items
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.delete("/history/{history_id}", response_model=DeleteHistoryResponse)
def delete_history(
    history_id: str,
    user: UserRecord = Depends(current_user),
    repo: Repository = Depends(get_repository),
) -> DeleteHistoryResponse:
    """Delete a research history entry owned by the authenticated user."""
    deleted = repo.delete_history(user.id, history_id)
    if not deleted:
        raise HTTPException(status_code=404, detail=f"History entry '{history_id}' not found.")
    return DeleteHistoryResponse(id=history_id, deleted=True)
