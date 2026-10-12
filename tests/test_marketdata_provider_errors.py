"""Provider error-classification tests — every response mocked, no network.

Covers: valid CSV/JSON, HTML page, JS bot-check page, empty response,
HTTP 429, HTTP 500, network timeout, malformed payloads. Asserts that no
invalid response can yield price bars.
"""
from unittest.mock import patch

import requests as rq

from src.marketdata import get_provider
from src.marketdata.stooq import StooqProvider
from src.marketdata.yahoo import YahooProvider, range_for_lookback, to_yahoo_symbol

VALID_CSV = """Date,Open,High,Low,Close,Volume
2026-09-01,100,105,99,102,1000000
"""

BOT_CHECK_HTML = """<!DOCTYPE html><html><head><meta charset="utf-8"></head><body><noscript>This site requires JavaScript to verify your browser. Please enable JavaScript and reload.</noscript></body></html>"""

GENERIC_HTML = """<html><head><title>Access Denied</title></head><body>Access Denied</body></html>"""

YAHOO_OK = {
    "chart": {
        "result": [{
            "meta": {"symbol": "RELIANCE.NS"},
            "timestamp": [1789443900, 1789530300, 1789616700],
            "indicators": {"quote": [{
                "open": [100.0, 101.0, None],
                "high": [105.0, 106.0, None],
                "low": [99.0, 100.0, None],
                "close": [102.0, 104.0, None],
                "volume": [1000, 1200, None],
            }]},
        }],
        "error": None,
    }
}

YAHOO_CHART_ERROR = {
    "chart": {"result": None,
              "error": {"code": "Not Found", "description": "No data found, symbol may be delisted"}}
}


def _resp(status=200, text=""):
    from unittest.mock import MagicMock
    m = MagicMock()
    m.status_code = status
    m.text = text
    return m


def _stooq(text, status=200):
    with patch("src.marketdata.stooq.requests.get", return_value=_resp(status, text)):
        return StooqProvider().get_history("RELIANCE")


def _yahoo(text=None, payload=None, status=200):
    import json as _json
    body = text if text is not None else _json.dumps(payload)
    with patch("src.marketdata.yahoo.requests.get", return_value=_resp(status, body)):
        return YahooProvider().get_history("RELIANCE")


# ---- Stooq classification ----
def test_stooq_valid_csv_yields_bars():
    res = _stooq(VALID_CSV)
    assert len(res.bars) == 1 and not res.errors


def test_stooq_bot_check_is_blocked_not_data():
    res = _stooq(BOT_CHECK_HTML)
    assert res.bars == []
    assert any("blocked" in e for e in res.errors)


def test_stooq_generic_html_is_blocked():
    res = _stooq(GENERIC_HTML)
    assert res.bars == []
    assert any("blocked" in e for e in res.errors)


def test_stooq_empty_body_is_empty_error():
    res = _stooq("   ")
    assert res.bars == []
    assert any("empty response" in e for e in res.errors)


def test_stooq_429_is_rate_limit():
    res = _stooq("", status=429)
    assert res.bars == []
    assert any("rate limited" in e for e in res.errors)


def test_stooq_500_is_server_error():
    res = _stooq("oops", status=500)
    assert res.bars == []
    assert any("server error" in e and "500" in e for e in res.errors)


def test_stooq_timeout_is_network_error():
    with patch("src.marketdata.stooq.requests.get", side_effect=rq.Timeout("timed out")):
        res = StooqProvider().get_history("RELIANCE")
    assert res.bars == []
    assert any("network error" in e for e in res.errors)


def test_stooq_malformed_csv_rejected():
    res = _stooq("foo,bar\n1,2\n")
    assert res.bars == []
    assert res.errors


# ---- Yahoo classification ----
def test_yahoo_valid_json_yields_bars_skips_nulls():
    res = _yahoo(payload=YAHOO_OK)
    assert len(res.bars) == 2
    assert not res.errors
    assert any("missing value" in w for w in res.warnings)
    assert res.bars[0].source == "yahoo" and res.bars[0].symbol == "RELIANCE"


def test_yahoo_html_is_blocked():
    res = _yahoo(text=BOT_CHECK_HTML)
    assert res.bars == []
    assert any("blocked" in e for e in res.errors)


def test_yahoo_chart_error_is_explicit():
    res = _yahoo(payload=YAHOO_CHART_ERROR)
    assert res.bars == []
    assert any("provider error" in e for e in res.errors)


def test_yahoo_empty_result_is_empty_error():
    res = _yahoo(payload={"chart": {"result": None, "error": None}})
    assert res.bars == []
    assert any("empty response" in e for e in res.errors)


def test_yahoo_429_500_timeout():
    assert any("rate limited" in e for e in _yahoo(text="{}", status=429).errors)
    assert any("server error" in e for e in _yahoo(text="x", status=503).errors)
    with patch("src.marketdata.yahoo.requests.get",
               side_effect=rq.ConnectionError("down")):
        res = YahooProvider().get_history("RELIANCE")
    assert res.bars == [] and any("network error" in e for e in res.errors)


def test_yahoo_malformed_json_rejected():
    res = _yahoo(text="{not json")
    assert res.bars == []
    assert any("malformed" in e for e in res.errors)


# ---- Mapping, ranges, factory ----
def test_symbol_mapping():
    assert to_yahoo_symbol("RELIANCE", "NSE")[0] == "RELIANCE.NS"
    assert to_yahoo_symbol("RELIANCE", "BSE")[0] == "RELIANCE.BO"


def test_range_grid():
    assert range_for_lookback(3) == "5d"
    assert range_for_lookback(30) == "1mo"
    assert range_for_lookback(90) == "3mo"
    assert range_for_lookback(180) == "6mo"
    assert range_for_lookback(365) == "1y"
    assert range_for_lookback(1000) == "5y"


def test_factory_selects_and_rejects():
    assert get_provider("yahoo", {}).name == "yahoo"
    assert get_provider("stooq", {}).name == "stooq"
    try:
        get_provider("bogus", {})
    except ValueError as e:
        assert "unknown market-data provider" in str(e)
    else:
        raise AssertionError("expected ValueError")
