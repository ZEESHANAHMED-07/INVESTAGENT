"""Deterministic price summary. No LLM: all numbers are computed here."""


def summarize_prices(data: dict, include_indicators_note: bool = True) -> str:
    rows = data["rows"]
    first, last = rows[0], rows[-1]
    change_pct = (last["close"] - first["close"]) / first["close"] * 100
    period_high = max(r["high"] for r in rows)
    period_low = min(r["low"] for r in rows)
    avg_volume = sum(r["volume"] for r in rows) / len(rows)
    note = (
        " No technical indicators (RSI, MACD, moving averages) have been calculated yet."
        if include_indicators_note
        else ""
    )
    return (
        f"Ticker {data['ticker']}, {data['first_date']} to {data['last_date']} "
        f"({data['row_count']} trading days). "
        f"First close {first['close']}, last close {last['close']} "
        f"({change_pct:+.2f}% over the period). "
        f"Period high {period_high}, period low {period_low}. "
        f"Average daily volume {avg_volume:,.0f}. "
        f"Source: {data['source']}; fetched {data['fetched_at']}."
        f"{note}"
    )