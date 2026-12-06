import math
import pandas as pd
import pytest

from app.graph import builder
from app.graph.quant_summary import summarize_indicators
from app.graph.routing import route_next
from app.graph.schemas import Plan
from app.mcp_client import ToolCallError
from app.mcp_server import server as mcp_server
from app.quant.indicators import (
    bollinger_bands,
    compute_indicators,
    ema,
    generate_observations,
    macd,
    rsi,
    sma,
)


# --- SMA ---


def test_sma_hand_computed():
    assert sma([10.0, 20.0, 30.0, 40.0, 50.0], period=3) == pytest.approx(40.0)
    assert sma([float(x) for x in range(1, 21)], period=20) == pytest.approx(10.5)
    assert sma([float(x) for x in range(1, 51)], period=50) == pytest.approx(25.5)


def test_sma_insufficient_data_returns_none():
    assert sma([10.0, 20.0], period=3) is None
    assert sma([1.0] * 19, period=20) is None
    assert sma([1.0] * 49, period=50) is None


# --- EMA ---


def test_ema_hand_computed():
    # k = 2/(3+1) = 0.5; seed=(10+12+14)/3=12; next=16*0.5 + 12*0.5 = 14
    assert ema([10.0, 12.0, 14.0, 16.0], period=3) == pytest.approx(14.0)
    # period=12: seed=10.0, next=20*(2/13) + 10*(11/13) = 150/13
    assert ema([10.0] * 12 + [20.0], period=12) == pytest.approx(150.0 / 13.0)
    assert ema([100.0] * 26, period=26) == pytest.approx(100.0)


def test_ema_insufficient_data_returns_none():
    assert ema([1.0] * 11, period=12) is None
    assert ema([1.0] * 25, period=26) is None


# --- RSI (Wilder smoothing) ---


def test_rsi_wilder_hand_computed():
    # Deltas: +2, -1, +3, -1; N=3
    # Initial avg_gain=5/3, avg_loss=1/3
    # Step 4 (g=0, l=1): avg_gain=(5/3*2+0)/3=10/9, avg_loss=(1/3*2+1)/3=5/9
    # RS=2.0 -> RSI = 100 - 100/3 = 66.666666...
    val = rsi([10.0, 12.0, 11.0, 14.0, 13.0], period=3)
    assert val == pytest.approx(100.0 - 100.0 / 3.0)


def test_rsi_edge_cases():
    assert rsi([float(x) for x in range(1, 16)], period=14) == pytest.approx(100.0)
    assert rsi([float(x) for x in range(15, 0, -1)], period=14) == pytest.approx(0.0)
    assert rsi([50.0] * 15, period=14) == pytest.approx(50.0)


def test_rsi_insufficient_data_returns_none():
    assert rsi([float(x) for x in range(14)], period=14) is None


# --- MACD ---


def test_macd_hand_computed():
    # fast=2, slow=3, signal=2 on [10, 12, 14, 18]
    # MACD_2 = 1.0, MACD_3 = 4/3, Signal_3 = 7/6, Hist_3 = 1/6
    res = macd([10.0, 12.0, 14.0, 18.0], fast=2, slow=3, signal=2)
    assert res is not None
    assert res["macd"] == pytest.approx(4.0 / 3.0)
    assert res["signal"] == pytest.approx(7.0 / 6.0)
    assert res["histogram"] == pytest.approx(1.0 / 6.0)


def test_macd_constant_series_is_zero():
    res = macd([100.0] * 34, fast=12, slow=26, signal=9)
    assert res == {"macd": 0.0, "signal": 0.0, "histogram": 0.0}


def test_macd_insufficient_data_returns_none():
    assert macd([100.0] * 33, fast=12, slow=26, signal=9) is None


# --- Bollinger Bands ---


def test_bollinger_bands_hand_computed():
    # [10, 12, 14, 16, 18]: mean=14, variance=40/5=8, std=sqrt(8)
    bb = bollinger_bands([10.0, 12.0, 14.0, 16.0, 18.0], period=5, num_std=2.0)
    assert bb is not None
    std = math.sqrt(8.0)
    assert bb["middle"] == pytest.approx(14.0)
    assert bb["upper"] == pytest.approx(14.0 + 2.0 * std)
    assert bb["lower"] == pytest.approx(14.0 - 2.0 * std)


def test_bollinger_bands_insufficient_data_returns_none():
    assert bollinger_bands([100.0] * 19, period=20) is None


# --- compute_indicators & observation rules ---


def test_compute_indicators_partial_history():
    # 22 closes: enough for SMA(20), EMA(12), RSI(14), BB(20); not enough for EMA(26), SMA(50), MACD
    closes = [100.0 + i for i in range(22)]
    out = compute_indicators(closes)
    assert out["sma_20"] is not None
    assert out["ema_12"] is not None
    assert out["rsi_14"] == 100.0
    assert out["bollinger_bands"] is not None
    assert out["sma_50"] is None
    assert out["ema_26"] is None
    assert out["macd"] is None


def test_observations_above_70_and_above_bands():
    indicators = {
        "sma_20": 150.0,
        "sma_50": 140.0,
        "rsi_14": 72.4,
        "macd": {"macd": 2.5, "signal": 1.2, "histogram": 1.3},
        "bollinger_bands": {"upper": 160.0, "middle": 150.0, "lower": 140.0},
    }
    obs = generate_observations(165.0, indicators)
    joined = " ".join(obs)
    assert "above SMA(20)" in joined
    assert "above SMA(50)" in joined
    assert "SMA(20) (150.00) is above SMA(50) (140.00)" in joined
    assert "RSI(14) is 72.40, above the commonly used 70 threshold." in joined
    assert "MACD line (2.50) is above the signal line (1.20)" in joined
    assert "above the upper Bollinger Band (160.00)" in joined
    for forbidden in ("buy", "sell", "target", "predict"):
        assert forbidden not in joined.lower()


def test_observations_below_30_and_below_bands():
    indicators = {
        "sma_20": 150.0,
        "sma_50": 160.0,
        "rsi_14": 25.0,
        "macd": {"macd": -2.0, "signal": -1.0, "histogram": -1.0},
        "bollinger_bands": {"upper": 160.0, "middle": 150.0, "lower": 140.0},
    }
    obs = generate_observations(135.0, indicators)
    joined = " ".join(obs)
    assert "below SMA(20)" in joined
    assert "below SMA(50)" in joined
    assert "RSI(14) is 25.00, below the commonly used 30 threshold." in joined
    assert "MACD line (-2.00) is below the signal line (-1.00)" in joined
    assert "below the lower Bollinger Band (140.00)" in joined


# --- Summarizer, Schema, Routing, Worker ---


def test_summarize_indicators_includes_values_and_disclaimer():
    payload = {
        "ticker": "INFY.NS",
        "period": "1y",
        "source": "unit test",
        "fetched_at": "2026-12-06T00:00:00+00:00",
        "first_date": "2025-12-06",
        "last_date": "2026-12-06",
        "row_count": 250,
        "latest_close": 1800.5,
        "sma_20": 1780.0,
        "sma_50": 1750.0,
        "ema_12": 1790.0,
        "ema_26": 1770.0,
        "rsi_14": 61.2,
        "macd": {"macd": 20.0, "signal": 15.0, "histogram": 5.0},
        "bollinger_bands": {"upper": 1820.0, "middle": 1780.0, "lower": 1740.0},
        "observations": ["RSI(14) is 61.20, within the 30-70 range."],
    }
    summary = summarize_indicators(payload)
    assert "INFY.NS" in summary
    assert "1800.50" in summary
    assert "SMA(20): 1780.00" in summary
    assert "RSI(14): 61.20" in summary
    assert "not predictions" in summary


def test_summarize_indicators_handles_missing_values():
    payload = {
        "ticker": "INFY.NS",
        "period": "6mo",
        "source": "unit test",
        "fetched_at": "2026-12-06T00:00:00+00:00",
        "first_date": "2026-11-01",
        "last_date": "2026-12-01",
        "row_count": 10,
        "latest_close": 1800.0,
        "sma_20": None,
        "sma_50": None,
        "ema_12": None,
        "ema_26": None,
        "rsi_14": None,
        "macd": None,
        "bollinger_bands": None,
        "observations": [],
    }
    summary = summarize_indicators(payload)
    assert "N/A (insufficient data)" in summary


def test_plan_accepts_technical_indicators():
    p = Plan(
        company="Infosys",
        ticker="INFY.NS",
        tasks=["Compute technical indicators"],
        data_needed=["technical_indicators"],
    )
    assert "technical_indicators" in p.data_needed


def test_route_next_routes_technical_indicators():
    state = {"plan": {"data_needed": ["technical_indicators", "news"]}, "completed": []}
    assert route_next(state) == "technical_indicators"
    state["completed"] = ["technical_indicators"]
    assert route_next(state) == "news"


def test_worker_technical_indicators_success_and_degradation(monkeypatch):
    sample = {
        "ticker": "INFY.NS",
        "period": "1y",
        "source": "mock",
        "fetched_at": "2026-12-06T00:00:00+00:00",
        "first_date": "2025-12-06",
        "last_date": "2026-12-06",
        "row_count": 250,
        "latest_close": 1800.0,
        "sma_20": 1780.0,
        "sma_50": 1750.0,
        "ema_12": 1790.0,
        "ema_26": 1770.0,
        "rsi_14": 61.2,
        "macd": {"macd": 20.0, "signal": 15.0, "histogram": 5.0},
        "bollinger_bands": {"upper": 1820.0, "middle": 1780.0, "lower": 1740.0},
        "observations": ["RSI(14) is 61.20, within the 30-70 range."],
    }
    monkeypatch.setattr(builder, "call_tool_sync", lambda name, args: sample)
    out = builder.worker_technical_indicators({"plan": {"ticker": "INFY.NS"}, "findings": {}, "completed": []})
    assert out["findings"]["technical_indicators"].startswith("[TOOL DATA via MCP calculate_technical_indicators]")
    assert "technical_indicators" in out["completed"]

    no_ticker = builder.worker_technical_indicators({"plan": {"ticker": None}, "findings": {}, "completed": []})
    assert no_ticker["findings"]["technical_indicators"].startswith("NOT AVAILABLE:")

    def fail_tool(name, args):
        raise ToolCallError("connection refused")

    monkeypatch.setattr(builder, "call_tool_sync", fail_tool)
    err = builder.worker_technical_indicators({"plan": {"ticker": "INFY.NS"}, "findings": {}, "completed": []})
    assert err["findings"]["technical_indicators"].startswith("NOT AVAILABLE:")


def test_mcp_calculate_technical_indicators_mocked_yfinance(monkeypatch):
    dates = pd.date_range("2026-01-01", periods=55, freq="B")
    df = pd.DataFrame({"Close": [100.0 + i for i in range(55)]}, index=dates)

    class FakeTicker:
        def history(self, period):
            return df

    monkeypatch.setattr(mcp_server.yf, "Ticker", lambda symbol: FakeTicker())
    result = mcp_server.calculate_technical_indicators(" infy.ns ", period="1y")
    assert result["ticker"] == "INFY.NS"
    assert result["period"] == "1y"
    assert result["row_count"] == 55
    assert result["latest_close"] == 154.0
    assert result["sma_20"] is not None
    assert result["sma_50"] is not None
    assert result["macd"] is not None
    assert result["bollinger_bands"] is not None
    assert len(result["observations"]) > 0


def test_mcp_calculate_technical_indicators_rejects_bad_input():
    with pytest.raises(ValueError):
        mcp_server.calculate_technical_indicators("bad ticker!", period="1y")
    with pytest.raises(ValueError):
        mcp_server.calculate_technical_indicators("INFY.NS", period="1mo")  # type: ignore[arg-type]

