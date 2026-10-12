"""Extended validation: missing, duplicates, stale, OHLC edge cases."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from src.validation import (
    PriceBar,
    find_duplicate_timestamps,
    freshness_label,
    is_stale,
)

NOW = datetime(2026, 10, 12, tzinfo=timezone.utc)


def _bar(**kw):
    base = dict(
        symbol="TCS", exchange="NSE", timestamp=NOW,
        open=100.0, high=105.0, low=99.0, close=102.0,
        volume=100, source="stooq", frequency="1d",
    )
    base.update(kw)
    return PriceBar(**base)


def test_missing_close_rejected():
    with pytest.raises(ValidationError):
        PriceBar(
            symbol="TCS", exchange="NSE", timestamp=NOW,
            open=100.0, high=105.0, low=99.0,
            volume=100, source="s", frequency="1d",
        )


def test_negative_volume_rejected():
    with pytest.raises(ValidationError):
        _bar(volume=-1)


def test_open_outside_range_rejected():
    with pytest.raises(ValidationError):
        _bar(open=200.0)


def test_duplicate_detector():
    b1 = _bar()
    b2 = _bar()  # same timestamp
    b3 = _bar(timestamp=NOW + timedelta(days=1))
    assert find_duplicate_timestamps([b1, b2, b3]) == [b1.timestamp.isoformat()]
    assert find_duplicate_timestamps([b1, b3]) == []


def test_stale_logic():
    assert not is_stale(NOW - timedelta(minutes=5), ttl_minutes=1440, now=NOW)
    assert is_stale(NOW - timedelta(days=3), ttl_minutes=1440, now=NOW)
    assert "STALE" in freshness_label(NOW - timedelta(days=3), 1440, NOW)
    assert "fresh" in freshness_label(NOW - timedelta(minutes=5), 1440, NOW)
