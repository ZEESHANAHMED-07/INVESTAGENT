import logging
import time
import uuid
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app.auth import current_user
from app.config import settings
from app.db.connection import DatabaseNotConfiguredError, close_pool, get_repository
from app.db.repository import (
    HistoryRecord,
    Repository,
    UserRecord,
    extract_report_summary,
)
from app.documents_router import router as documents_router
from app.graph.builder import graph, llm
from app.logging_config import setup_logging
from app.me_router import router as me_router
from app.prices_router import router as prices_router
from app.rag.service import log_rag_settings
from app.rate_limit import rate_limit

logger = logging.getLogger("investagent.api")


@asynccontextmanager
async def lifespan(app: FastAPI):
    setup_logging()
    log_rag_settings(logger)
    if settings.startup_check:
        try:
            llm.invoke("Reply with the single word: ok")
            logger.info("Startup check passed for model %s", settings.gemini_model)
        except Exception as e:
            raise RuntimeError(
                f"Startup check failed for model '{settings.gemini_model}'. "
                f"Check GOOGLE_API_KEY and GEMINI_MODEL in .env. Details: {e}"
            ) from e
    try:
        yield
    finally:
        close_pool()


app = FastAPI(title="InvestAgent", lifespan=lifespan)
_allowed_origins = [o.strip() for o in settings.frontend_origin.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_allowed_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
    allow_headers=["Content-Type", "X-API-Key"],
    expose_headers=["Retry-After"],
)
app.include_router(documents_router)
app.include_router(me_router)
app.include_router(prices_router)


@app.exception_handler(DatabaseNotConfiguredError)
def _db_not_configured_handler(request: Request, exc: DatabaseNotConfiguredError):
    return JSONResponse(status_code=503, content={"detail": str(exc)})


class ResearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=500)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/research")
def research(
    req: ResearchRequest,
    user: UserRecord = Depends(current_user),
    repo: Repository = Depends(get_repository),
    _: None = Depends(rate_limit("research", lambda: settings.rate_limit_research_per_window)),
):
    start = time.perf_counter()
    thread_id = uuid.uuid4().hex
    preferences = repo.get_preferences(user.id)
    past_runs = repo.find_relevant_history(user.id, query=req.query, limit=3)
    history_context = [
        {
            "created_at": h.created_at,
            "company": h.company,
            "ticker": h.ticker,
            "query": h.query,
            "report_summary": h.report_summary,
        }
        for h in past_runs
    ]

    try:
        result = graph.invoke(
            {
                "query": req.query,
                "user_id": user.id,
                "thread_id": thread_id,
                "preferences": preferences,
                "history_context": history_context,
                "document_ids": [],
            }
        )
    except Exception as e:
        logger.exception("Research request failed user_id=%s thread_id=%s", user.id, thread_id)
        raise HTTPException(status_code=502, detail=f"Graph execution failed: {e}")

    plan = result.get("plan") or {}
    history_entry = HistoryRecord(
        id=uuid.uuid4().hex[:12],
        user_id=user.id,
        thread_id=thread_id,
        query=req.query,
        company=str(plan.get("company") or "the uploaded document"),
        ticker=plan.get("ticker"),
        sources_used=[str(s) for s in (result.get("completed") or [])],
        report_summary=extract_report_summary(str(result.get("report") or "")),
        document_ids=[str(d) for d in (result.get("document_ids") or [])],
        created_at=datetime.now(timezone.utc).isoformat(),
    )
    repo.add_history(history_entry)
    logger.info(
        "research ok user_id=%s thread_id=%s total=%.2fs",
        user.id,
        thread_id,
        time.perf_counter() - start,
    )
    return {**result, "thread_id": thread_id}
