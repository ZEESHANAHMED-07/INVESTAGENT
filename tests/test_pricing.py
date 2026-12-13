from app.graph.doc_summary import assemble_grounded_report, build_numeric_key_points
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
    assert "No technical indicators" not in summarize_prices(fake_data(), include_indicators_note=False)


def test_deterministic_key_points_and_no_empty_data_gaps():
    findings = {
        "price_history": "[TOOL DATA via MCP get_historical_prices] Ticker RELIANCE.NS, 2026-06-01 to 2026-12-01 (125 trading days). First close 1263.0, last close 1310.0 (+3.72% over the period). Period high 1350.0, period low 1240.0. Average daily volume 5,000,000.",
    }
    points = build_numeric_key_points(findings)
    assert any("First close 1263.0" in p for p in points)

    llm_hallucinated = (
        "## Summary\nReliance rose.\n\n"
        "## Key Points\n- First close 1284.7\n\n"
        "## Data Gaps\n- None (all sources listed in the prompt were available).\n\n"
        "## Limitations\nEducational only."
    )
    final = assemble_grounded_report(llm_hallucinated, findings)
    assert "1263.0" in final
    assert "1284.7" not in final
    assert "## Data Gaps" not in final