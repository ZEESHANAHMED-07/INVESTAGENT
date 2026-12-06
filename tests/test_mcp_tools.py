import pytest

from app.mcp_server.server import normalize_ticker


def test_normalizes_case_and_whitespace():
    assert normalize_ticker("  infy.ns ") == "INFY.NS"


def test_accepts_ampersand_tickers():
    assert normalize_ticker("m&m.ns") == "M&M.NS"


@pytest.mark.parametrize("bad", ["", "bad ticker!", "A" * 30, "../etc/passwd", "INFY.NS;DROP"])
def test_rejects_invalid_tickers(bad):
    with pytest.raises(ValueError):
        normalize_ticker(bad)