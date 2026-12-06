from app.graph.pricing import summarize_prices


def fake_data():
    rows = [
        {"date": "2026-11-03", "open": 100, "high": 105, "low": 98, "close": 100, "volume": 1000},
        {"date": "2026-11-04", "open": 101, "high": 112, "low": 99, "close": 110, "volume": 3000},
    ]
    return {
        "ticker": "TEST.NS", "period": "1mo", "source": "unit test",
        "fetched_at": "2026-12-05T00:00:00+00:00",
        "first_date": "2026-11-03", "last_date": "2026-11-04",
        "row_count": 2, "rows": rows,
    }


def test_summary_contains_computed_numbers():
    s = summarize_prices(fake_data())
    assert "+10.00%" in s
    assert "Period high 112" in s
    assert "period low 98" in s
    assert "Average daily volume 2,000" in s
    assert "TEST.NS" in s


def test_summary_states_no_indicators_yet():
    assert "No technical indicators" in summarize_prices(fake_data())