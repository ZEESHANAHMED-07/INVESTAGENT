import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field

from app.config import settings
from app.documents_router import router as documents_router
from app.graph.builder import graph, llm
from app.logging_config import setup_logging
from app.rag.service import log_rag_settings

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
    yield


app = FastAPI(title="InvestAgent", lifespan=lifespan)
app.include_router(documents_router)


class ResearchRequest(BaseModel):
    query: str = Field(min_length=3, max_length=500)


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/research")
def research(req: ResearchRequest):
    start = time.perf_counter()
    try:
        result = graph.invoke({"query": req.query})
    except Exception as e:
        logger.exception("Research request failed")
        raise HTTPException(status_code=502, detail=f"Graph execution failed: {e}")
    logger.info("research ok total=%.2fs", time.perf_counter() - start)
    return result