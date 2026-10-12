"""Stooq provider tests — all network mocked, no live calls."""
from unittest.mock import MagicMock, patch

from src.marketdata.base import ProviderResult
from src.marketdata.stooq import StooqProvider, to_stooq_symbol

VALID_CSV = """Date,Open,High,Low,Close,Volume
2026-09-01,100,105,99,102,1000000
2026-09-02,102,108,101,107,1200000
"""

MALFORMED_CSV = """Date,Open,High,Low,Close,Volume
2026-09-01,100,105,99,102,1000000
2026-09-02,,108,101,107,1200000
2026-09-03,102,101,101,101.5,500
2026-09-04,103,110,102,108,-10
2026-09-01,102,108,101,107,1200000
bad-date,102,108,101,107,100
2026-09-05,104,110,103,109,800000
"""

HEADER_ONLY = "Date,Open,High,Low,Close,Volume\n"

BAD_COLUMNS = "foo,bar\n1,2\n"


def _resp(status=200, text=""):
    m = MagicMock()
    m.status_code = status
    m.text = text
    return m


def test_symbol_mapping():
    t, w = to_stooq_symbol("RELIANCE", "NSE")
    assert t == "reliance.in"
    assert w == []
    t2, w2 = to_stooq_symbol("RELIANCE", "BSE")
    assert t2 == "reliance.in"
    assert w2 and "BSE" in w2[0]


def test_parse_valid_csv():
    p = StooqProvider()
    res = p.parse_csv(VALID_CSV, "RELIANCE", "NSE", "1d")
    assert not res.errors
    assert len(res.bars) == 2
    assert res.bars[0].close == 102.0
    assert res.bars[0].source == "stooq"
    assert res.bars[0].symbol == "RELIANCE"


def test_parse_skips_malformed_without_fabrication():
    p = StooqProvider()
    res = p.parse_csv(MALFORMED_CSV, "INFY", "NSE", "1d")
    # Only rows 1 and last are fully valid. Skipped: missing open,
    # close-outside-range, negative volume, duplicate date, bad date.
    assert len(res.bars) == 2
    assert len(res.warnings) >= 5
    assert not res.errors


def test_parse_header_only_is_error():
    p = StooqProvider()
    res = p.parse_csv(HEADER_ONLY, "FAKE", "NSE", "1d")
    assert res.bars == []
    assert res.errors


def test_parse_bad_columns_is_error():
    p = StooqProvider()
    res = p.parse_csv(BAD_COLUMNS, "X", "NSE", "1d")
    assert res.errors


def test_get_history_network_error():
    p = StooqProvider()
    import requests as rq
    with patch("src.marketdata.stooq.requests.get", side_effect=rq.ConnectionError("down")):
        res = p.get_history("RELIANCE")
        assert res.bars == []
        assert res.errors and "network error" in res.errors[0]


def test_get_history_rate_limit_429():
    p = StooqProvider()
    with patch("src.marketdata.stooq.requests.get", return_value=_resp(429, "")):
        res = p.get_history("RELIANCE")
        assert "rate limited" in res.errors[0].lower()


def test_get_history_daily_limit_text():
    p = StooqProvider()
    with patch("src.marketdata.stooq.requests.get",
               return_value=_resp(200, "Exceeded the daily hits limit")):
        res = p.get_history("RELIANCE")
        assert res.errors and "rate limited" in res.errors[0].lower()


def test_get_history_empty_symbol_and_bad_exchange():
    p = StooqProvider()
    assert p.get_history("").errors
    assert p.get_history("RELIANCE", exchange="NYSE").errors
    assert p.get_history("RELIANCE", frequency="1h").errors


def test_get_history_success_uses_mapping():
    p = StooqProvider()
    with patch("src.marketdata.stooq.requests.get", return_value=_resp(200, VALID_CSV)) as g:
        res = p.get_history("RELIANCE", "NSE", "1d")
        assert len(res.bars) == 2
        _, kwargs = g.call_args
        assert kwargs["params"] == {"s": "reliance.in", "i": "d"}
