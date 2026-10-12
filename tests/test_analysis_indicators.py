"""Indicator unit tests — deterministic synthetic data, no network."""
import math

import pandas as pd
import pytest

from src.analysis import indicators as ind


def test_sma_exact_and_warmup():
    s = ind.sma([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 3)
    assert pd.isna(s.iloc[0]) and pd.isna(s.iloc[1])
    assert s.iloc[2] == pytest.approx(2.0)
    assert s.iloc[-1] == pytest.approx(9.0)


def test_sma_insufficient_history_all_nan():
    s = ind.sma([1, 2, 3], 20)
    assert s.isna().all()


def test_sma_rejects_bad_window():
    with pytest.raises(ValueError):
        ind.sma([1, 2, 3], 0)


def test_rsi_rising_near_100():
    closes = [100 + i for i in range(30)]
    r = ind.rsi_wilder(closes, 14)
    assert pd.isna(r.iloc[13])  # needs 14 changes
    assert r.iloc[14] == pytest.approx(100.0)
    assert r.iloc[-1] == pytest.approx(100.0)


def test_rsi_falling_near_0():
    closes = [200 - i for i in range(30)]
    r = ind.rsi_wilder(closes, 14)
    assert r.iloc[-1] == pytest.approx(0.0)


def test_rsi_flat_is_50():
    r = ind.rsi_wilder([100.0] * 30, 14)
    assert pd.isna(r.iloc[13])
    assert r.iloc[-1] == pytest.approx(50.0)


def test_macd_warmup_and_relation():
    closes = [100 + i for i in range(60)]
    m = ind.macd_lines(closes, 12, 26, 9)
    assert pd.isna(m["macd"].iloc[24])  # slow EMA needs 26 bars
    assert not pd.isna(m["macd"].iloc[25])
    assert pd.isna(m["signal"].iloc[32])  # signal needs 9 MACD values
    assert not pd.isna(m["signal"].iloc[33])
    assert m["macd"].iloc[-1] > 0  # rising prices -> positive MACD
    assert m["histogram"].iloc[-1] == pytest.approx(
        m["macd"].iloc[-1] - m["signal"].iloc[-1]
    )


def test_macd_flat_series_is_zero():
    m = ind.macd_lines([50.0] * 60, 12, 26, 9)
    assert m["macd"].iloc[-1] == pytest.approx(0.0)
    assert m["histogram"].iloc[-1] == pytest.approx(0.0)


def test_atr_constant_range():
    n = 30
    high = [101.0] * n
    low = [99.0] * n
    close = [100.0] * n
    a = ind.atr_wilder(high, low, close, 14)
    assert pd.isna(a.iloc[12])  # needs 14 TR values
    assert a.iloc[13] == pytest.approx(2.0)
    assert a.iloc[-1] == pytest.approx(2.0)


def test_atr_accounts_for_gaps():
    # Prior close 100, today high 110 / low 108 -> TR = 10 (gap), not 2.
    high = [101.0, 110.0]
    low = [99.0, 108.0]
    close = [100.0, 109.0]
    a = ind.atr_wilder(high, low, close, 2)
    assert a.iloc[0] != a.iloc[0]  # NaN until 2 TR values
    assert a.iloc[1] == pytest.approx((2.0 + 10.0) / 2)


def test_volume_ratio_exact():
    vols = [100] * 20 + [300]
    ratio, avg = ind.latest_volume_ratio(vols, 20)
    assert avg == pytest.approx(100.0)
    assert ratio == pytest.approx(3.0)


def test_volume_ratio_insufficient():
    assert ind.latest_volume_ratio([100] * 10, 20) == (None, None)


def test_volume_ratio_zero_average_safe():
    ratio, avg = ind.latest_volume_ratio([0] * 21, 20)
    assert ratio is None and avg is None  # never divides by zero


def test_missing_values_never_fabricated():
    s = ind.sma([1.0, 2.0, None, 4.0, 5.0], 3)
    assert s.isna().all()  # no window has 3 valid closes
    assert ind.last_valid(s) is None


def test_last_valid_skips_nan():
    assert ind.last_valid(pd.Series([1.0, float("nan"), 3.0])) == pytest.approx(3.0)
    assert ind.last_valid(pd.Series([float("nan")])) is None
    assert ind.last_valid(pd.Series([], dtype=float)) is None
