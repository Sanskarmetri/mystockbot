"""Deterministic technical indicators on chronological OHLCV series.

Conventions (also documented in README):
- Inputs are chronological (oldest first). Outputs align 1:1 with inputs.
- Missing/non-numeric values coerce to NaN and propagate; NEVER filled.
- An indicator value is NaN until enough valid observations exist:
  - SMA(N): needs N valid closes (first valid at index N-1).
  - RSI(14, Wilder): needs period+1 closes / period price changes
    (first valid at index `period`).
  - MACD(12,26,9): EMA seeds from first close; MACD line valid once the
    slow EMA is valid (index slow-1); signal/histogram need `signal`
    MACD values (first fully valid at index slow+signal-2, i.e. 34 bars
    for 12/26/9).
  - ATR(14, Wilder): TR defined from the first bar; first valid ATR at
    index period-1 (14th bar).
  - Volume ratio: latest volume vs mean of prior `window` volumes;
    needs `window` prior bars.

Pure pandas/numpy. No Streamlit, no network, no strategy logic.
"""
from __future__ import annotations

from collections.abc import Sequence

import numpy as np
import pandas as pd

DEFAULT_SMA_SHORT = 20
DEFAULT_SMA_LONG = 50
DEFAULT_RSI_PERIOD = 14
DEFAULT_MACD_FAST = 12
DEFAULT_MACD_SLOW = 26
DEFAULT_MACD_SIGNAL = 9
DEFAULT_ATR_PERIOD = 14
DEFAULT_VOLUME_WINDOW = 20


def _float_series(values: Sequence | pd.Series) -> pd.Series:
    s = pd.Series(values) if not isinstance(values, pd.Series) else values
    return pd.to_numeric(s, errors="coerce").astype(float).reset_index(drop=True)


def sma(values: Sequence | pd.Series, window: int) -> pd.Series:
    """Simple moving average. NaN until `window` valid closes exist."""
    if window < 1:
        raise ValueError("window must be >= 1")
    s = _float_series(values)
    return s.rolling(window=window, min_periods=window).mean()


def rsi_wilder(values: Sequence | pd.Series, period: int = DEFAULT_RSI_PERIOD) -> pd.Series:
    """Wilder's RSI: 100 - 100/(1+RS), RS = Wilder-avg gain / Wilder-avg loss.

    Flat history (no gains and no losses) yields 50.0 by convention;
    pure gains yield 100.0, pure losses 0.0. NaN until `period` price
    changes (period+1 closes) exist.
    """
    if period < 1:
        raise ValueError("period must be >= 1")
    close = _float_series(values)
    delta = close.diff()
    gain = delta.clip(lower=0.0)
    loss = -delta.clip(upper=0.0)
    avg_gain = gain.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    avg_loss = loss.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()
    rs = avg_gain / avg_loss
    out = 100.0 - (100.0 / (1.0 + rs))
    flat = (avg_gain == 0.0) & (avg_loss == 0.0)
    out = out.where(~flat, 50.0)
    return out


def macd_lines(
    values: Sequence | pd.Series,
    fast: int = DEFAULT_MACD_FAST,
    slow: int = DEFAULT_MACD_SLOW,
    signal: int = DEFAULT_MACD_SIGNAL,
) -> pd.DataFrame:
    """MACD(12,26,9): macd = EMAfast - EMAslow; signal = EMA(macd, 9).

    Returns DataFrame with columns macd/signal/histogram. EMAs use
    adjust=False seeded from the first close. Warm-up documented above.
    """
    if not (1 <= fast < slow and signal >= 1):
        raise ValueError("require 1 <= fast < slow and signal >= 1")
    close = _float_series(values)
    ema_fast = close.ewm(span=fast, min_periods=fast, adjust=False).mean()
    ema_slow = close.ewm(span=slow, min_periods=slow, adjust=False).mean()
    line = ema_fast - ema_slow
    sig = line.ewm(span=signal, min_periods=signal, adjust=False).mean()
    return pd.DataFrame({"macd": line, "signal": sig, "histogram": line - sig})


def atr_wilder(
    high: Sequence | pd.Series,
    low: Sequence | pd.Series,
    close: Sequence | pd.Series,
    period: int = DEFAULT_ATR_PERIOD,
) -> pd.Series:
    """Wilder's ATR: Wilder-smoothed true range.

    TR = max(high-low, |high-prev_close|, |low-prev_close|), with the
    first bar's TR = high-low. NaN until `period` TR values exist.
    """
    if period < 1:
        raise ValueError("period must be >= 1")
    h = _float_series(high)
    lo = _float_series(low)
    c = _float_series(close)
    prev_close = c.shift(1)
    tr = pd.concat(
        [(h - lo), (h - prev_close).abs(), (lo - prev_close).abs()], axis=1
    ).max(axis=1)
    return tr.ewm(alpha=1.0 / period, min_periods=period, adjust=False).mean()


def volume_prior_average(
    volumes: Sequence | pd.Series, window: int = DEFAULT_VOLUME_WINDOW
) -> pd.Series:
    """Mean of the prior `window` volumes (excludes current bar).

    NaN until `window` prior volumes exist (first valid at index `window`).
    """
    if window < 1:
        raise ValueError("window must be >= 1")
    v = _float_series(volumes)
    return v.rolling(window=window, min_periods=window).mean().shift(1)


def latest_volume_ratio(
    volumes: Sequence | pd.Series, window: int = DEFAULT_VOLUME_WINDOW
) -> tuple[float | None, float | None]:
    """(ratio, prior_average) for the latest bar; (None, None) if unavailable.

    Unavailable when history is short or the prior average is 0/NaN.
    Never divides by zero.
    """
    v = _float_series(volumes)
    if len(v) < window + 1:
        return None, None
    avg = volume_prior_average(v, window).iloc[-1]
    last = v.iloc[-1]
    if pd.isna(avg) or pd.isna(last) or avg == 0:
        return None, float(avg) if not pd.isna(avg) and avg != 0 else None
    return float(last / avg), float(avg)


def last_valid(value: pd.Series) -> float | None:
    """Latest finite value of a Series, else None. Never invents data."""
    s = _float_series(value)
    finite = s[np.isfinite(s.to_numpy())]
    if finite.empty:
        return None
    return float(finite.iloc[-1])
