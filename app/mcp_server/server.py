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

logger = logging.getLogger("investagent.mcp")

YFINANCE_SOURCE = "Yahoo Finance via yfinance (unofficial, may be delayed)"

mcp = MCPServer("investagent-tools", version="0.1.0")

TICKER_RE = re.compile(r"^[A-Z0-9.&-]{1,20}$")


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


class BearerAuthMiddleware(BaseHTTPMiddleware):
    async def dispatch(self, request, call_next):
        supplied = request.headers.get("authorization", "")
        expected = f"Bearer {settings.mcp_api_key}"
        if not hmac.compare_digest(supplied.encode(), expected.encode()):
            logger.warning("auth denied path=%s", request.url.path)
            return JSONResponse({"error": "unauthorized"}, status_code=401)
        return await call_next(request)


def create_app():
    app = mcp.streamable_http_app()
    app.add_middleware(BearerAuthMiddleware)
    return app


if __name__ == "__main__":
    setup_logging()
    if not settings.mcp_api_key:
        raise SystemExit("MCP_API_KEY is empty. Set it in .env before starting the MCP server.")
    uvicorn.run(create_app(), host="127.0.0.1", port=8001)