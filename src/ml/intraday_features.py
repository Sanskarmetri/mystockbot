"""Trailing-only 5-minute intraday features and next-N-bars target.

Leakage contract
----------------
Every feature at bar ``t`` uses only bars from the same IST session at or
before ``t``. Rolling returns, RSI, session VWAP distance and volatility are
computed **inside each session group** so nothing spans an overnight, weekend
or holiday gap. Time-of-day is known from the current bar's timestamp. The
only forward-looking values are ``forward_return`` (close-to-close over the
next N bars, same session only) and its binary ``label``; rows without a full
N-bar forward window inside their session are dropped, never filled.
"""
from __future__ import annotations

from datetime import time
from typing import Any

import numpy as np
import pandas as pd

from src.analysis import indicators as ind
from src.marketdata.trading_calendar import IST

INTRADAY_RETURN_WINDOWS: tuple[int, ...] = (1, 2, 3, 6, 12)
INTRADAY_RSI_PERIOD = 14
INTRADAY_VOLATILITY_WINDOW = 6
DEFAULT_INTRADAY_HORIZON_BARS = 6
NSE_SESSION_MINUTES = 375.0
SESSION_OPEN_IST = time(9, 15)
SESSION_CLOSE_IST = time(15, 30)

INTRADAY_FEATURE_COLUMNS: list[str] = (
    [f"ret_{w}" for w in INTRADAY_RETURN_WINDOWS]
    + [
        "rsi_14",
        "vwap_dist",
        "volatility_6",
        "minutes_since_open",
        "time_of_day_sin",
        "time_of_day_cos",
    ]
)

INTRADAY_FEATURE_DESCRIPTIONS: dict[str, str] = {
    "ret_1": "Close-to-close return over the previous 1 bar (5 minutes), within session",
    "ret_2": "Close-to-close return over the previous 2 bars (10 minutes), within session",
    "ret_3": "Close-to-close return over the previous 3 bars (15 minutes), within session",
    "ret_6": "Close-to-close return over the previous 6 bars (30 minutes), within session",
    "ret_12": "Close-to-close return over the previous 12 bars (60 minutes), within session",
    "rsi_14": "Wilder RSI over the last 14 one-bar price changes, reset each session",
    "vwap_dist": "Close versus session-anchored VWAP so far (typical price x volume cumsum)",
    "volatility_6": "Rolling std of 1-bar returns over 6 bars (30 minutes), within session",
    "minutes_since_open": "Minutes since 09:15 IST session open (known at bar time)",
    "time_of_day_sin": "Sine encoding of session elapsed fraction (0 to 375 minutes)",
    "time_of_day_cos": "Cosine encoding of session elapsed fraction (0 to 375 minutes)",
}

_REQUIRED_INPUT = ("timestamp_utc", "open", "high", "low", "close", "volume")


def _empty_feature_frame() -> pd.DataFrame:
    return pd.DataFrame(columns=[
        "timestamp", "session_date_ist", "bar_index_in_session",
        "open", "high", "low", "close", "volume",
        *INTRADAY_FEATURE_COLUMNS,
        "forward_return", "label", "forward_end_timestamp",
    ])


def _clean_input(bars: pd.DataFrame) -> pd.DataFrame:
    if not isinstance(bars, pd.DataFrame):
        raise TypeError("bars must be a pandas DataFrame from the 5m Parquet store")
    if bars.empty:
        return _empty_feature_frame()
    df = bars.copy()
    if "timestamp_utc" not in df.columns and "timestamp" in df.columns:
        df = df.rename(columns={"timestamp": "timestamp_utc"})
    missing = [c for c in _REQUIRED_INPUT if c not in df.columns]
    if missing:
        raise ValueError(f"intraday bars missing required column(s): {missing}")
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True, errors="coerce")
    for col in ("open", "high", "low", "close", "volume"):
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.replace([np.inf, -np.inf], np.nan)
    df = df.dropna(subset=list(_REQUIRED_INPUT))
    if df.empty:
        return _empty_feature_frame()
    if "symbol" in df.columns and df["symbol"].astype(str).str.upper().nunique() > 1:
        raise ValueError("build_intraday_feature_frame expects one symbol at a time")
    if "frequency" in df.columns:
        freqs = set(df["frequency"].dropna().astype(str).unique())
        if freqs and freqs != {"5m"}:
            raise ValueError(f"expected only 5m bars; got frequencies {sorted(freqs)}")
    df = (
        df.sort_values("timestamp_utc")
        .drop_duplicates("timestamp_utc", keep="last")
        .reset_index(drop=True)
    )
    return df


def build_intraday_feature_frame(
    bars: pd.DataFrame,
    *,
    horizon_bars: int = DEFAULT_INTRADAY_HORIZON_BARS,
    rsi_period: int = INTRADAY_RSI_PERIOD,
    volatility_window: int = INTRADAY_VOLATILITY_WINDOW,
    drop_incomplete: bool = True,
) -> pd.DataFrame:
    """Build session-safe trailing 5m features and next-N-bars target.

    Each session is processed independently. The first bars of every session
    have ``NaN`` trailing features until their within-session windows warm up,
    and the final ``horizon_bars`` bars have no target; with the default
    ``drop_incomplete=True`` those rows are dropped rather than filled. Set
    ``drop_incomplete=False`` for inspection/tests of boundary NaNs.
    """
    h = int(horizon_bars)
    if h < 1:
        raise ValueError("horizon_bars must be >= 1")
    if rsi_period < 1 or volatility_window < 1:
        raise ValueError("rsi_period and volatility_window must be >= 1")
    df = _clean_input(bars)
    if df.empty:
        return df

    ts_ist = df["timestamp_utc"].dt.tz_convert(IST)
    minute_of_day = (
        ts_ist.dt.hour.astype(float) * 60.0
        + ts_ist.dt.minute.astype(float)
        + ts_ist.dt.second.astype(float) / 60.0
    )
    minutes_since_open = minute_of_day - (SESSION_OPEN_IST.hour * 60 + SESSION_OPEN_IST.minute)
    if (minutes_since_open < 0).any() or (minutes_since_open >= NSE_SESSION_MINUTES).any():
        bad = df.loc[(minutes_since_open < 0) | (minutes_since_open >= NSE_SESSION_MINUTES), "timestamp_utc"]
        raise ValueError(
            "intraday bars must lie inside regular NSE session 09:15 <= start < 15:30 IST; "
            f"got {bad.iloc[0].isoformat()}"
        )
    epoch = df["timestamp_utc"].map(lambda t: int(t.timestamp()))
    if (epoch % 300 != 0).any():
        raise ValueError("intraday timestamps must align to the 5-minute grid")

    df["session_date_ist"] = ts_ist.dt.strftime("%Y-%m-%d")
    df["minutes_since_open"] = minutes_since_open.astype(float)
    elapsed_fraction = minutes_since_open / NSE_SESSION_MINUTES
    df["time_of_day_sin"] = np.sin(2.0 * np.pi * elapsed_fraction)
    df["time_of_day_cos"] = np.cos(2.0 * np.pi * elapsed_fraction)
    df["bar_index_in_session"] = df.groupby("session_date_ist", sort=False).cumcount().astype(int)

    for col in INTRADAY_FEATURE_COLUMNS + ["forward_return", "label"]:
        if col not in df.columns:
            df[col] = np.nan
    if "forward_end_timestamp" not in df.columns:
        df["forward_end_timestamp"] = pd.Series(
            [np.nan] * len(df), index=df.index, dtype=object
        )
    else:
        df["forward_end_timestamp"] = df["forward_end_timestamp"].astype(object)

    for _, group in df.groupby("session_date_ist", sort=False):
        idx = group.index
        close = group["close"].astype(float)
        high = group["high"].astype(float)
        low = group["low"].astype(float)
        volume = group["volume"].astype(float)

        for w in INTRADAY_RETURN_WINDOWS:
            df.loc[idx, f"ret_{w}"] = (close / close.shift(w) - 1.0).to_numpy()

        rsi = ind.rsi_wilder(close, rsi_period)
        df.loc[idx, "rsi_14"] = rsi.to_numpy()

        typical = (high + low + close) / 3.0
        cum_volume = volume.cumsum()
        cum_pv = (typical * volume).cumsum()
        vwap = cum_pv / cum_volume.replace(0.0, np.nan)
        df.loc[idx, "vwap_dist"] = (close / vwap - 1.0).replace(
            [np.inf, -np.inf], np.nan
        ).to_numpy()

        ret1 = close / close.shift(1) - 1.0
        vol = ret1.rolling(volatility_window, min_periods=volatility_window).std()
        df.loc[idx, "volatility_6"] = vol.to_numpy()

        fwd = close.shift(-h) / close - 1.0
        fwd_end = group["timestamp_utc"].shift(-h)
        valid = fwd.notna()
        labels = pd.Series(np.nan, index=idx, dtype=float)
        labels.loc[valid] = (fwd.loc[valid] > 0.0).astype(float)
        df.loc[idx, "forward_return"] = fwd.to_numpy()
        df.loc[idx, "label"] = labels.to_numpy()
        # ISO string only where a valid same-session forward endpoint exists.
        end_iso = pd.Series(np.nan, index=idx, dtype=object)
        end_iso.loc[valid] = fwd_end.loc[valid].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
        df.loc[idx, "forward_end_timestamp"] = end_iso.to_numpy()

    feature_cols = list(INTRADAY_FEATURE_COLUMNS)
    for col in feature_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    df = df.replace([np.inf, -np.inf], np.nan)
    df["forward_return"] = pd.to_numeric(df["forward_return"], errors="coerce")
    df["label"] = pd.to_numeric(df["label"], errors="coerce")

    if drop_incomplete:
        df = df.dropna(
            subset=feature_cols + ["forward_return", "label", "forward_end_timestamp"]
        ).reset_index(drop=True)
    if df.empty:
        return _empty_feature_frame() if drop_incomplete else df

    if drop_incomplete:
        df["label"] = df["label"].astype(int)
    df["bar_index_in_session"] = df["bar_index_in_session"].astype(int)
    df["timestamp"] = df["timestamp_utc"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    leading = []
    for col in ("symbol", "exchange"):
        if col in df.columns:
            leading.append(col)
    leading += [
        "timestamp", "session_date_ist", "bar_index_in_session",
        "open", "high", "low", "close", "volume",
    ]
    out = df[leading + feature_cols + [
        "forward_return", "label", "forward_end_timestamp",
    ]].copy()
    return out


__all__ = [
    "DEFAULT_INTRADAY_HORIZON_BARS",
    "INTRADAY_FEATURE_COLUMNS",
    "INTRADAY_FEATURE_DESCRIPTIONS",
    "INTRADAY_RETURN_WINDOWS",
    "build_intraday_feature_frame",
]
