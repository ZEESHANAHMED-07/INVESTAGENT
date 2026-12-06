"""Deterministic technical indicator summary. No LLM: all numbers come from tool output."""


def _fmt(val: float | None) -> str:
    return f"{val:.2f}" if val is not None else "N/A (insufficient data)"


def summarize_indicators(data: dict) -> str:
    """Format calculated technical indicators and observations into a factual summary."""
    macd = data.get("macd")
    macd_str = (
        f"MACD {macd['macd']:.2f}, signal {macd['signal']:.2f}, histogram {macd['histogram']:+.2f}"
        if macd is not None
        else "N/A (insufficient data)"
    )

    bb = data.get("bollinger_bands")
    bb_str = (
        f"lower {bb['lower']:.2f}, middle {bb['middle']:.2f}, upper {bb['upper']:.2f}"
        if bb is not None
        else "N/A (insufficient data)"
    )

    obs = data.get("observations") or []
    obs_str = " ".join(obs) if obs else "No observations generated."

    return (
        f"Ticker {data['ticker']}, {data['first_date']} to {data['last_date']} "
        f"({data['row_count']} trading days, period {data['period']}). "
        f"Latest close: {data['latest_close']:.2f}. "
        f"SMA(20): {_fmt(data.get('sma_20'))}; SMA(50): {_fmt(data.get('sma_50'))}; "
        f"EMA(12): {_fmt(data.get('ema_12'))}; EMA(26): {_fmt(data.get('ema_26'))}; "
        f"RSI(14): {_fmt(data.get('rsi_14'))}; "
        f"MACD(12,26,9): {macd_str}; "
        f"Bollinger Bands(20,2): {bb_str}. "
        f"Observations: {obs_str} "
        f"Source: {data['source']}; fetched {data['fetched_at']}. "
        "These indicators are historical calculations from past prices, not predictions."
    )
