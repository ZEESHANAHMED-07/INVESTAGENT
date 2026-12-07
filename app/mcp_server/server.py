import hmac
import logging
import re
import time
from datetime import datetime, timezone
from typing import Literal

import uvicorn
import yfinance as yf
from mcp.server.mcpserver import MCPServer
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.config import settings
from app.logging_config import setup_logging
from app.quant.indicators import compute_indicators, generate_observations
from app.rag.service import get_rag_service, log_rag_settings
from app.rag.store import LEGACY_OWNER_ID

logger = logging.getLogger("investagent.mcp")

YFINANCE_SOURCE = "Yahoo Finance via yfinance (unofficial, may be delayed)"

mcp = MCPServer("investagent-tools", version="0.1.0")

TICKER_RE = re.compile(r"^[A-Z0-9.&-]{1,20}$")
DOC_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")


def normalize_ticker(raw: str) -> str:
    ticker = raw.strip().upper()
    if not TICKER_RE.match(ticker):
        raise ValueError(
            "Invalid ticker. Use letters, digits, '.', '&' or '-', max 20 chars (e.g. INFY.NS)."
        )
    return ticker


def _fetch_history(ticker: str, period: str, tool_name: str):
    ticker = normalize_ticker(ticker)
    try:
        df = yf.Ticker(ticker).history(period=period)
    except Exception as e:
        logger.error("tool=%s ticker=%s period=%s error=%s", tool_name, ticker, period, e)
        raise ValueError(f"Price data provider failed: {e}") from e
    if df.empty:
        logger.warning("tool=%s ticker=%s period=%s empty", tool_name, ticker, period)
        raise ValueError(f"No price data found for '{ticker}'. Check the ticker symbol.")
    return ticker, df


@mcp.tool()
def get_historical_prices(
    ticker: str,
    period: Literal["1mo", "3mo", "6mo", "1y", "2y"] = "6mo",
) -> dict:
    """Get daily historical price data (open, high, low, close, volume) for a stock.

    Use NSE tickers with the .NS suffix (e.g. INFY.NS, RELIANCE.NS). Data comes from
    Yahoo Finance via an unofficial library and may be delayed or incomplete.
    """
    start = time.perf_counter()
    ticker, df = _fetch_history(ticker, period, "get_historical_prices")

    rows = [
        {
            "date": idx.strftime("%Y-%m-%d"),
            "open": round(float(r["Open"]), 2),
            "high": round(float(r["High"]), 2),
            "low": round(float(r["Low"]), 2),
            "close": round(float(r["Close"]), 2),
            "volume": int(r["Volume"]),
        }
        for idx, r in df.iterrows()
    ]
    logger.info(
        "tool=get_historical_prices ticker=%s period=%s rows=%d duration=%.2fs",
        ticker, period, len(rows), time.perf_counter() - start,
    )
    return {
        "ticker": ticker,
        "period": period,
        "source": YFINANCE_SOURCE,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "first_date": rows[0]["date"],
        "last_date": rows[-1]["date"],
        "row_count": len(rows),
        "rows": rows,
    }


@mcp.tool()
def calculate_technical_indicators(
    ticker: str,
    period: Literal["6mo", "1y", "2y"] = "1y",
) -> dict:
    """Calculate historical technical indicators (SMA, EMA, RSI, MACD, Bollinger Bands).

    Use NSE tickers with the .NS suffix (e.g. INFY.NS, RELIANCE.NS). All values are
    computed deterministically from historical Yahoo Finance closing prices and are
    not predictions or investment advice.
    """
    if period not in ("6mo", "1y", "2y"):
        raise ValueError("Invalid period. Use one of: 6mo, 1y, 2y.")
    start = time.perf_counter()
    ticker, df = _fetch_history(ticker, period, "calculate_technical_indicators")

    valid_df = df.dropna(subset=["Close"])
    if valid_df.empty:
        logger.warning("tool=calculate_technical_indicators ticker=%s period=%s empty_closes", ticker, period)
        raise ValueError(f"No closing price data found for '{ticker}'.")

    closes = [float(x) for x in valid_df["Close"]]
    first_date = valid_df.index[0].strftime("%Y-%m-%d")
    last_date = valid_df.index[-1].strftime("%Y-%m-%d")
    latest_close = round(closes[-1], 2)
    indicators = compute_indicators(closes)
    observations = generate_observations(latest_close, indicators)

    logger.info(
        "tool=calculate_technical_indicators ticker=%s period=%s rows=%d duration=%.2fs",
        ticker, period, len(closes), time.perf_counter() - start,
    )
    return {
        "ticker": ticker,
        "period": period,
        "source": YFINANCE_SOURCE,
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "first_date": first_date,
        "last_date": last_date,
        "row_count": len(closes),
        "latest_close": latest_close,
        **indicators,
        "observations": observations,
    }


# Trust boundary: this MCP server is an internal backend service protected by
# BearerAuthMiddleware (shared MCP_API_KEY) and is never exposed directly to end users.
# It trusts the authenticated InvestAgent API to forward the caller's verified user_id
# and enforces per-user document isolation in the RAG store via that user_id.
@mcp.tool()
def search_financial_documents(
    query: str,
    user_id: str,
    document_id: str | None = None,
    top_k: int = 5,
) -> dict:
    """Search uploaded financial PDFs owned by ``user_id`` (read-only).

    Returns matching chunks with document name, page number, and similarity score,
    or a neutral note when no passages exceed the similarity threshold.
    """
    start = time.perf_counter()
    cleaned_query = query.strip() if isinstance(query, str) else ""
    if not cleaned_query or len(cleaned_query) > 500:
        raise ValueError("Query must be between 1 and 500 characters.")
    if not isinstance(user_id, str) or not DOC_ID_RE.match(user_id) or user_id == LEGACY_OWNER_ID:
        raise ValueError("Invalid user_id format.")
    if isinstance(top_k, bool) or not isinstance(top_k, int) or top_k < 1 or top_k > 10:
        raise ValueError("top_k must be an integer between 1 and 10.")
    if document_id is not None and (not isinstance(document_id, str) or not DOC_ID_RE.match(document_id)):
        raise ValueError("Invalid document_id format.")

    hits = get_rag_service().retrieve(
        query=cleaned_query,
        user_id=user_id,
        top_k=top_k,
        document_id=document_id,
    )
    formatted = [
        {
            "document_id": h.document_id,
            "document": h.filename,
            "page": h.page_number,
            "chunk_index": h.chunk_index,
            "score": round(h.score, 4),
            "text": h.text,
        }
        for h in hits
    ]
    note = (
        ""
        if formatted
        else "No relevant passages were found in the uploaded financial documents."
    )
    logger.info(
        "tool=search_financial_documents user_id=%s query_len=%d top_k=%d results=%d duration=%.2fs",
        user_id,
        len(cleaned_query),
        top_k,
        len(formatted),
        time.perf_counter() - start,
    )
    return {
        "document_id": document_id,
        "result_count": len(formatted),
        "results": formatted,
        "note": note,
    }


class BearerAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        supplied = request.headers.get("authorization", "")
        expected = f"Bearer {settings.mcp_api_key}"
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            logger.warning("auth denied path=%s", request.url.path)
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)


def create_app():
    log_rag_settings(logger)
    app = mcp.streamable_http_app()
    app.add_middleware(BearerAuthMiddleware)
    return app


if __name__ == "__main__":
    setup_logging()
    if not settings.mcp_api_key:
        raise SystemExit("MCP_API_KEY is empty. Set it in .env before starting the MCP server.")
    uvicorn.run(create_app(), host="127.0.0.1", port=8001)