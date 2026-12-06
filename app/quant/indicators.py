"""Pure-Python technical indicators computed from historical closing prices.

All functions are deterministic and perform no network or file I/O. Every
indicator returns ``None`` when fewer data points are provided than required
by its lookback window.
"""

from __future__ import annotations

import math
from typing import Sequence


def sma(closes: Sequence[float], period: int = 20) -> float | None:
    """Compute the latest Simple Moving Average (SMA) over ``period`` closes.

    Formula:
        SMA_N = (1 / N) * sum(C_{t-N+1} ... C_t)

    Returns ``None`` if ``len(closes) < period``.
    """
    if period <= 0:
        raise ValueError("period must be positive")
    if len(closes) < period:
        return None
    window = closes[-period:]
    return sum(window) / period


def _ema_series(values: Sequence[float], period: int) -> list[float]:
    """Compute the full EMA series seeded by the SMA of the first ``period`` items.

    Formula:
        k = 2 / (N + 1)
        EMA_0 = mean(values[:N])
        EMA_t = values[t] * k + EMA_{t-1} * (1 - k)
    """
    if period <= 0:
        raise ValueError("period must be positive")
    if len(values) < period:
        return []
    k = 2.0 / (period + 1)
    ema_val = sum(values[:period]) / period
    series = [ema_val]
    for price in values[period:]:
        ema_val = price * k + ema_val * (1.0 - k)
        series.append(ema_val)
    return series


def ema(closes: Sequence[float], period: int = 12) -> float | None:
    """Compute the latest Exponential Moving Average (EMA) over ``period`` closes.

    Formula:
        k = 2 / (N + 1)
        Seeded with SMA of the first N closes, then:
        EMA_t = C_t * k + EMA_{t-1} * (1 - k)

    Returns ``None`` if ``len(closes) < period``.
    """
    series = _ema_series(closes, period)
    return series[-1] if series else None


def rsi(closes: Sequence[float], period: int = 14) -> float | None:
    """Compute the latest Relative Strength Index (RSI) using Wilder smoothing.

    Formula:
        delta_t = C_t - C_{t-1}
        gain_t = max(delta_t, 0), loss_t = max(-delta_t, 0)
        Initial averages:
            avg_gain = mean(gains[:N]), avg_loss = mean(losses[:N])
        Wilder's smoothing for subsequent periods:
            avg_gain_t = (avg_gain_{t-1} * (N - 1) + gain_t) / N
            avg_loss_t = (avg_loss_{t-1} * (N - 1) + loss_t) / N
        RS = avg_gain / avg_loss
        RSI = 100 - (100 / (1 + RS))

    Edge cases:
        - Returns 50.0 when both avg_gain and avg_loss are 0 (flat price series).
        - Returns 100.0 when avg_loss is 0 and avg_gain > 0.
        - Returns ``None`` if ``len(closes) < period + 1``.
    """
    if period <= 0:
        raise ValueError("period must be positive")
    if len(closes) < period + 1:
        return None

    deltas = [closes[i] - closes[i - 1] for i in range(1, len(closes))]
    gains = [max(d, 0.0) for d in deltas]
    losses = [max(-d, 0.0) for d in deltas]

    avg_gain = sum(gains[:period]) / period
    avg_loss = sum(losses[:period]) / period

    for gain, loss in zip(gains[period:], losses[period:]):
        avg_gain = (avg_gain * (period - 1) + gain) / period
        avg_loss = (avg_loss * (period - 1) + loss) / period

    if avg_gain == 0.0 and avg_loss == 0.0:
        return 50.0
    if avg_loss == 0.0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def macd(
    closes: Sequence[float],
    fast: int = 12,
    slow: int = 26,
    signal: int = 9,
) -> dict[str, float] | None:
    """Compute the latest MACD line, signal line, and histogram.

    Formula:
        MACD_t = EMA_fast(C)_t - EMA_slow(C)_t  (for t >= slow - 1)
        Signal_t = EMA_signal(MACD)_t
        Histogram_t = MACD_t - Signal_t

    Requires at least ``slow + signal - 1`` closing prices (34 for 12, 26, 9).
    Returns ``None`` if there is not enough data.
    """
    if fast <= 0 or slow <= 0 or signal <= 0 or fast >= slow:
        raise ValueError("fast, slow, and signal must be positive with fast < slow")
    if len(closes) < slow + signal - 1:
        return None

    fast_series = _ema_series(closes, fast)
    slow_series = _ema_series(closes, slow)
    offset = slow - fast
    macd_series = [
        fast_series[i + offset] - slow_series[i]
        for i in range(len(slow_series))
    ]
    signal_series = _ema_series(macd_series, signal)
    if not signal_series:
        return None

    macd_val = macd_series[-1]
    signal_val = signal_series[-1]
    return {
        "macd": macd_val,
        "signal": signal_val,
        "histogram": macd_val - signal_val,
    }


def bollinger_bands(
    closes: Sequence[float],
    period: int = 20,
    num_std: float = 2.0,
) -> dict[str, float] | None:
    """Compute the latest Bollinger Bands (middle, upper, lower).

    Formula:
        Middle = SMA_N(C)
        sigma = sqrt((1 / N) * sum((C_i - Middle)^2))  (population std dev, ddof=0)
        Upper = Middle + k * sigma
        Lower = Middle - k * sigma

    Returns ``None`` if ``len(closes) < period``.
    """
    if period <= 0 or num_std <= 0:
        raise ValueError("period and num_std must be positive")
    if len(closes) < period:
        return None

    window = closes[-period:]
    middle = sum(window) / period
    variance = sum((price - middle) ** 2 for price in window) / period
    std_dev = math.sqrt(variance)
    return {
        "upper": middle + num_std * std_dev,
        "middle": middle,
        "lower": middle - num_std * std_dev,
    }


def _round_opt(value: float | None, decimals: int = 2) -> float | None:
    return round(value, decimals) if value is not None else None


def compute_indicators(closes: Sequence[float]) -> dict:
    """Compute the standard indicator suite from historical closing prices."""
    macd_raw = macd(closes, fast=12, slow=26, signal=9)
    bb_raw = bollinger_bands(closes, period=20, num_std=2.0)
    return {
        "sma_20": _round_opt(sma(closes, 20)),
        "sma_50": _round_opt(sma(closes, 50)),
        "ema_12": _round_opt(ema(closes, 12)),
        "ema_26": _round_opt(ema(closes, 26)),
        "rsi_14": _round_opt(rsi(closes, 14)),
        "macd": (
            {k: round(v, 2) for k, v in macd_raw.items()}
            if macd_raw is not None
            else None
        ),
        "bollinger_bands": (
            {k: round(v, 2) for k, v in bb_raw.items()}
            if bb_raw is not None
            else None
        ),
    }


def _compare(a: float, b: float) -> str:
    if a > b:
        return "above"
    if a < b:
        return "below"
    return "equal to"


def generate_observations(latest_close: float, indicators: dict) -> list[str]:
    """Generate neutral, factual observations from computed indicator values.

    All rules are deterministic and state historical measurements only,
    with no predictions or investment advice.
    """
    observations: list[str] = []

    sma_20 = indicators.get("sma_20")
    sma_50 = indicators.get("sma_50")
    rsi_14 = indicators.get("rsi_14")
    macd_val = indicators.get("macd")
    bb_val = indicators.get("bollinger_bands")

    if sma_20 is not None:
        rel = _compare(latest_close, sma_20)
        observations.append(f"Latest close ({latest_close:.2f}) is {rel} SMA(20) ({sma_20:.2f}).")

    if sma_50 is not None:
        rel = _compare(latest_close, sma_50)
        observations.append(f"Latest close ({latest_close:.2f}) is {rel} SMA(50) ({sma_50:.2f}).")

    if sma_20 is not None and sma_50 is not None:
        rel = _compare(sma_20, sma_50)
        observations.append(f"SMA(20) ({sma_20:.2f}) is {rel} SMA(50) ({sma_50:.2f}).")

    if rsi_14 is not None:
        if rsi_14 > 70:
            observations.append(
                f"RSI(14) is {rsi_14:.2f}, above the commonly used 70 threshold."
            )
        elif rsi_14 < 30:
            observations.append(
                f"RSI(14) is {rsi_14:.2f}, below the commonly used 30 threshold."
            )
        else:
            observations.append(
                f"RSI(14) is {rsi_14:.2f}, within the 30-70 range."
            )

    if macd_val is not None:
        line = macd_val["macd"]
        sig = macd_val["signal"]
        hist = macd_val["histogram"]
        rel = _compare(line, sig)
        observations.append(
            f"MACD line ({line:.2f}) is {rel} the signal line ({sig:.2f}); "
            f"histogram is {hist:+.2f}."
        )

    if bb_val is not None:
        upper = bb_val["upper"]
        middle = bb_val["middle"]
        lower = bb_val["lower"]
        if latest_close > upper:
            observations.append(
                f"Latest close ({latest_close:.2f}) is above the upper Bollinger Band ({upper:.2f})."
            )
        elif latest_close < lower:
            observations.append(
                f"Latest close ({latest_close:.2f}) is below the lower Bollinger Band ({lower:.2f})."
            )
        else:
            observations.append(
                f"Latest close ({latest_close:.2f}) is within the Bollinger Bands "
                f"({lower:.2f} to {upper:.2f}, middle {middle:.2f})."
            )

    return observations
