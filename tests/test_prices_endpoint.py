"""Offline tests for GET /prices/{ticker}."""

from fastapi.testclient import TestClient

from app import prices_router
from app.auth import current_user, hash_api_key
from app.config import settings
from app.db.connection import get_repository
from app.db.repository import SqliteRepository
from app.main import app
from app.rate_limit import SlidingWindowRateLimiter, get_rate_limiter

KEY = "ia_prices_test_0000000000000000000"


def test_prices_requires_auth():
    app.dependency_overrides.pop(current_user, None)
    r = TestClient(app).get("/prices/INFY.NS")
    assert r.status_code == 401


def test_prices_validates_ticker_computes_sma_and_rate_limits(tmp_path, monkeypatch):
    app.dependency_overrides.pop(current_user, None)
    repo = SqliteRepository(str(tmp_path / "prices.sqlite"))
    repo.create_user("alice", hash_api_key(KEY))
    limiter = SlidingWindowRateLimiter()

    app.dependency_overrides[get_repository] = lambda: repo
    app.dependency_overrides[get_rate_limiter] = lambda: limiter
    monkeypatch.setattr(settings, "rate_limit_search_per_window", 2)

    fake_rows = [
        {"date": f"2026-01-{(i % 28) + 1:02d}", "open": 100.0, "high": 105.0, "low": 95.0, "close": 100.0 + i, "volume": 1000}
        for i in range(60)
    ]
    monkeypatch.setattr(
        prices_router,
        "get_historical_prices",
        lambda ticker, period="1y": {
            "ticker": ticker,
            "period": period,
            "source": "mock yfinance",
            "rows": fake_rows,
        },
    )

    client = TestClient(app)
    headers = {"X-API-Key": KEY}
    try:
        bad = client.get("/prices/bad ticker!", headers=headers)
        assert bad.status_code == 400

        ok = client.get("/prices/infy.ns?period=1mo", headers=headers)
        assert ok.status_code == 200
        body = ok.json()
        assert body["ticker"] == "INFY.NS"
        assert body["period"] == "1mo"
        assert len(body["points"]) == 22
        assert body["points"][-1]["sma_20"] is not None
        assert body["points"][-1]["sma_50"] is not None

        limited = client.get("/prices/infy.ns?period=1mo", headers=headers)
        assert limited.status_code == 429
        assert int(limited.headers["Retry-After"]) >= 1
    finally:
        app.dependency_overrides.pop(get_repository, None)
        app.dependency_overrides.pop(get_rate_limiter, None)
