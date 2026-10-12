"""Analysis-report tests — synthetic rows/DBs, no network."""
from datetime import datetime, timedelta, timezone

import pytest

from src import storage
from src.analysis.report import (
    analysis_series,
    analyze_bars,
    analyze_symbol,
    format_value,
)
from src.validation import PriceBar

BASE = datetime(2026, 1, 5, tzinfo=timezone.utc)


def _rows(n, start=100.0, step=1.0, symbol="T", day_step=1, volume=1000):
    out = []
    for i in range(n):
        c = start + i * step
        out.append({
            "symbol": symbol, "exchange": "NSE",
            "timestamp": (BASE + timedelta(days=i * day_step)).isoformat(),
            "open": c, "high": c + 1.0, "low": c - 1.0, "close": c,
            "volume": volume, "source": "test", "frequency": "1d",
            "retrieved_at": BASE.isoformat(),
        })
    return out


def test_insufficient_data_reports_nothing_invented():
    rep = analyze_bars(_rows(5), symbol="T", source="test", ttl_minutes=10**6)
    assert rep.bar_count == 5
    assert rep.sma_short is None and rep.sma_long is None
    assert rep.rsi is None and rep.macd_signal is None and rep.atr is None
    assert rep.volume_ratio is None
    assert any("insufficient history" in w for w in rep.warnings)
    assert rep.trend.startswith("Insufficient")
    assert "NO-TRADE" in rep.disclaimer


def test_sufficient_data_populates_indicators():
    rows = _rows(80)
    now = datetime.fromisoformat(rows[-1]["timestamp"]) + timedelta(hours=1)
    rep = analyze_bars(rows, symbol="T", source="test", ttl_minutes=1440, now=now)
    assert rep.latest_close == pytest.approx(rows[-1]["close"])
    assert rep.sma_short is not None and rep.sma_long is not None
    assert rep.rsi is not None and rep.rsi > 70  # steady rise
    assert rep.macd is not None and rep.macd_histogram is not None
    assert rep.atr is not None and rep.atr > 0
    assert rep.volume_ratio == pytest.approx(1.0)  # flat volume
    assert not rep.stale
    assert "uptrend-leaning" in rep.trend
    assert "past momentum only" in rep.momentum


def test_invalid_rows_skipped_with_warnings():
    rows = _rows(60)
    rows.append({"symbol": "T", "exchange": "NSE", "timestamp": "not-a-date",
                 "open": 1, "high": 2, "low": 0.5, "close": 1.5,
                 "volume": 10, "source": "test", "frequency": "1d"})
    rows.append({"symbol": "T", "exchange": "NSE",
                 "timestamp": (BASE + timedelta(days=200)).isoformat(),
                 "open": 5, "high": 4, "low": 3, "close": 99.0,  # close outside range
                 "volume": 10, "source": "test", "frequency": "1d"})
    rep = analyze_bars(rows, symbol="T", source="test", ttl_minutes=10**9)
    assert rep.bar_count == 60
    assert len([w for w in rep.warnings if "invalid" in w]) == 2
    assert rep.sma_short is not None  # valid rows still analyzed


def test_duplicate_timestamps_warned_and_ignored():
    rows = _rows(60)
    rows.append(dict(rows[10]))  # exact duplicate timestamp
    rep = analyze_bars(rows, symbol="T", source="test", ttl_minutes=10**9)
    assert rep.bar_count == 60
    assert any("duplicate" in w for w in rep.warnings)


def test_stale_data_flagged():
    rows = _rows(60)
    now = datetime.fromisoformat(rows[-1]["timestamp"]) + timedelta(days=30)
    rep = analyze_bars(rows, symbol="T", source="test", ttl_minutes=1440, now=now)
    assert rep.stale
    assert "STALE" in rep.data_freshness
    assert any("STALE" in w for w in rep.warnings)


def test_empty_input():
    rep = analyze_bars([], symbol="T", source="test")
    assert rep.bar_count == 0 and rep.latest_close is None
    assert any("no valid" in w for w in rep.warnings)


def test_analyze_symbol_reads_db(tmp_path):
    db = tmp_path / "a.db"
    bars = [
        PriceBar(symbol="INFY", exchange="NSE",
                 timestamp=BASE + timedelta(days=i),
                 open=100 + i, high=101 + i, low=99 + i, close=100 + i,
                 volume=500, source="test", frequency="1d")
        for i in range(80)
    ]
    assert storage.save_bars(bars, db) == 80
    rep = analyze_symbol("INFY", "NSE", source="test", db_path=db, ttl_minutes=10**9)
    assert rep.bar_count == 80
    assert rep.sma_short is not None and rep.rsi is not None


def test_analyze_symbol_no_data(tmp_path):
    rep = analyze_symbol("NOPE", "NSE", db_path=tmp_path / "a.db")
    assert rep.bar_count == 0 and rep.latest_close is None


def test_format_value():
    assert format_value(102.456) == "102.46"
    assert format_value(None, need="SMA20 needs 20 closes") == "n/a (SMA20 needs 20 closes)"
    assert format_value(None) == "n/a"


def test_analysis_series_alignment():
    rows = _rows(60)
    s = analysis_series(rows)
    assert len(s["close"]) == 60 and len(s["sma_short"]) == 60
    assert s["sma_short"].isna().iloc[18] and not s["sma_short"].isna().iloc[19]
    assert s["rsi"].isna().iloc[13] and not s["rsi"].isna().iloc[14]
    assert len(s["timestamps"]) == 60


def test_analysis_series_empty():
    assert analysis_series([]) == {}
