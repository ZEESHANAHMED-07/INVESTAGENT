"""Authenticated, rate-limited price chart endpoint."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel

from app.auth import current_user
from app.config import settings
from app.db.repository import UserRecord
from app.mcp_server.server import get_historical_prices, normalize_ticker
from app.quant.indicators import sma
from app.rate_limit import rate_limit

router = APIRouter(prefix="/prices", tags=["prices"])

_RANGE_BARS = {
    "1mo": 22,
    "3mo": 65,
    "6mo": 130,
}


class PricePoint(BaseModel):
    date: str
    close: float
    sma_20: float | None = None
    sma_50: float | None = None


class PriceSeriesResponse(BaseModel):
    ticker: str
    period: str
    source: str
    points: list[PricePoint]


@router.get("/{ticker}", response_model=PriceSeriesResponse)
def get_price_series(
    ticker: str,
    period: Literal["1mo", "3mo", "6mo"] = Query(default="6mo"),
    _user: UserRecord = Depends(current_user),
    _: None = Depends(rate_limit("prices", lambda: settings.rate_limit_search_per_window)),
) -> PriceSeriesResponse:
    """Return daily closing prices with SMA(20) and SMA(50) for a ticker."""
    try:
        clean_ticker = normalize_ticker(ticker)
        data = get_historical_prices(clean_ticker, period="1y")
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e

    rows = data.get("rows") or []
    closes = [float(r["close"]) for r in rows]
    all_points: list[PricePoint] = []
    for idx, row in enumerate(rows):
        window = closes[: idx + 1]
        s20 = sma(window, 20)
        s50 = sma(window, 50)
        all_points.append(
            PricePoint(
                date=row["date"],
                close=round(float(row["close"]), 2),
                sma_20=round(s20, 2) if s20 is not None else None,
                sma_50=round(s50, 2) if s50 is not None else None,
            )
        )

    limit = _RANGE_BARS[period]
    return PriceSeriesResponse(
        ticker=data["ticker"],
        period=period,
        source=data["source"],
        points=all_points[-limit:],
    )
