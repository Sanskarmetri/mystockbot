"""Validation tests: OHLC, bad prices, symbols."""
from datetime import datetime, timezone

import pytest
from pydantic import ValidationError

from src.validation import Instrument, PriceBar


def _bar(**kw):
    base = dict(
        symbol="RELIANCE",
        exchange="NSE",
        timestamp=datetime.now(timezone.utc),
        open=100.0, high=105.0, low=99.0, close=102.0,
        volume=1000, source="test", frequency="1d",
    )
    base.update(kw)
    return PriceBar(**base)


def test_valid_bar():
    assert _bar().close == 102.0


def test_reject_negative_price():
    with pytest.raises(ValidationError):
        _bar(close=-5)


def test_reject_high_below_low():
    with pytest.raises(ValidationError):
        _bar(high=90.0, low=99.0)


def test_reject_close_outside_range():
    with pytest.raises(ValidationError):
        _bar(close=200.0)


def test_symbol_uppercase():
    assert Instrument(symbol=" reliance ", exchange="NSE").symbol == "RELIANCE"
