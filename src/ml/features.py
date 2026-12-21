"""Trailing-only feature engineering and forward relative-return labels.

Leakage contract
----------------
Every feature at row ``t`` is computed from bars at or before ``t`` using
trailing windows only (returns, RSI, MACD, ATR, volatility, MA distances,
volume change, relative strength vs the Nifty benchmark). The target at row
``t`` uses future closes ``t .. t + horizon`` and is never used as a feature.
The final ``horizon`` rows have no known label and are dropped.
"""
from __future__ import annotations

from typing import Any

import numpy as np
import pandas as pd

from src.analysis import indicators as ind

DEFAULT_HORIZON_DAYS = 10

FEATURE_COLUMNS: list[str] = [
    "ret_1d",
    "ret_5d",
    "ret_10d",
    "ret_20d",
    "ret_60d",
    "rsi_14",
    "macd_line",
    "macd_signal",
    "macd_histogram",
    "atr_pct",
    "volatility_20d",
    "ma20_dist",
    "ma50_dist",
    "ma20_ma50_spread",
    "volume_change",
    "rs_5d",
    "rs_20d",
    "rs_60d",
]

RETURN_WINDOWS = (1, 5, 10, 20, 60)
# Raw columns retained for reusing the existing 6-rule engine baseline.
RAW_RULE_COLUMNS = [
    "raw_sma_short",
    "raw_sma_long",
    "raw_rsi",
    "raw_macd",
    "raw_macd_signal",
    "raw_macd_histogram",
    "raw_atr",
    "raw_volume_ratio",
]


def _clean_rows(rows: list[dict[str, Any]] | None) -> pd.DataFrame:
    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(list(rows))
    needed = {"timestamp", "open", "high", "low", "close", "volume"}
    if not needed.issubset(df.columns):
        return pd.DataFrame()
    out = pd.DataFrame()
    try:
        out["timestamp"] = pd.to_datetime(df["timestamp"], utc=True)
    except (TypeError, ValueError):
        return pd.DataFrame()
    for col in ("open", "high", "low", "close", "volume"):
        out[col] = pd.to_numeric(df[col], errors="coerce")
    out["date_key"] = out["timestamp"].dt.tz_localize(None).dt.normalize()
    out = out.replace([np.inf, -np.inf], np.nan).dropna(
        subset=["timestamp", "date_key", "open", "high", "low", "close", "volume"]
    )
    out = out.sort_values("timestamp").drop_duplicates("date_key", keep="last")
    return out.reset_index(drop=True)


def _pct_change(series: pd.Series, window: int) -> pd.Series:
    return series / series.shift(window) - 1.0


def build_feature_frame(
    symbol_rows: list[dict[str, Any]],
    benchmark_rows: list[dict[str, Any]],
    *,
    horizon_days: int = DEFAULT_HORIZON_DAYS,
    sma_short: int = ind.DEFAULT_SMA_SHORT,
    sma_long: int = ind.DEFAULT_SMA_LONG,
    rsi_period: int = ind.DEFAULT_RSI_PERIOD,
    macd_fast: int = ind.DEFAULT_MACD_FAST,
    macd_slow: int = ind.DEFAULT_MACD_SLOW,
    macd_signal: int = ind.DEFAULT_MACD_SIGNAL,
    atr_period: int = ind.DEFAULT_ATR_PERIOD,
    volume_window: int = ind.DEFAULT_VOLUME_WINDOW,
) -> pd.DataFrame:
    """Build chronological feature/label rows from aligned stored bars.

    Benchmark bars are inner-joined by session date so relative-strength and
    target comparisons use the same sessions. Rows with incomplete trailing
    warm-up indicators or no known forward label are dropped (never filled).
    """
    horizon = int(horizon_days)
    if horizon < 1:
        raise ValueError("horizon_days must be >= 1")
    if sma_short < 1 or sma_long < 1 or rsi_period < 1 or atr_period < 1 or volume_window < 1:
        raise ValueError("indicator windows must be >= 1")

    sym = _clean_rows(symbol_rows)
    bench = _clean_rows(benchmark_rows)
    if sym.empty or bench.empty:
        return pd.DataFrame()

    b = bench[["date_key", "close"]].rename(columns={"close": "benchmark_close"})
    df = sym.merge(b, on="date_key", how="inner").sort_values("date_key").reset_index(drop=True)
    if len(df) < max(sma_long, macd_slow + macd_signal, volume_window + 1) + horizon:
        # Still return a correctly-shaped empty result; caller reports insufficient data.
        return pd.DataFrame()

    close = df["close"].astype(float)
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    volume = df["volume"].astype(float)
    benchmark_close = df["benchmark_close"].astype(float)

    sma_s = ind.sma(close, sma_short)
    sma_l = ind.sma(close, sma_long)
    rsi = ind.rsi_wilder(close, rsi_period)
    macd_df = ind.macd_lines(close, macd_fast, macd_slow, macd_signal)
    atr = ind.atr_wilder(high, low, close, atr_period)
    prior_vol = ind.volume_prior_average(volume, volume_window)

    rets: dict[int, pd.Series] = {w: _pct_change(close, w) for w in RETURN_WINDOWS}
    bench_rets: dict[int, pd.Series] = {w: _pct_change(benchmark_close, w) for w in RETURN_WINDOWS}

    df["timestamp"] = df["timestamp"].dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    df["date"] = df["date_key"].dt.strftime("%Y-%m-%d")
    df["bar_number"] = np.arange(1, len(df) + 1)

    for w in RETURN_WINDOWS:
        df[f"ret_{w}d"] = rets[w]
    df["rsi_14"] = rsi
    df["macd_line"] = macd_df["macd"] / close
    df["macd_signal"] = macd_df["signal"] / close
    df["macd_histogram"] = macd_df["histogram"] / close
    df["atr_pct"] = atr / close * 100.0
    df["volatility_20d"] = rets[1].rolling(20, min_periods=20).std()
    df["ma20_dist"] = close / sma_s - 1.0
    df["ma50_dist"] = close / sma_l - 1.0
    df["ma20_ma50_spread"] = sma_s / sma_l - 1.0
    vol_ratio = volume / prior_vol.replace(0.0, np.nan)
    df["volume_change"] = vol_ratio - 1.0
    for w in (5, 20, 60):
        df[f"rs_{w}d"] = rets[w] - bench_rets[w]

    # Raw indicator columns for the existing rules engine baseline (no leakage:
    # each is the trailing indicator value at this row).
    df["raw_sma_short"] = sma_s
    df["raw_sma_long"] = sma_l
    df["raw_rsi"] = rsi
    df["raw_macd"] = macd_df["macd"]
    df["raw_macd_signal"] = macd_df["signal"]
    df["raw_macd_histogram"] = macd_df["histogram"]
    df["raw_atr"] = atr
    df["raw_volume_ratio"] = vol_ratio

    # Forward target: ONLY here is future data used.
    fwd = close.shift(-horizon) / close - 1.0
    bench_fwd = benchmark_close.shift(-horizon) / benchmark_close - 1.0
    df["forward_return"] = fwd
    df["benchmark_forward_return"] = bench_fwd
    df["forward_end_close"] = close.shift(-horizon)
    df["benchmark_forward_end_close"] = benchmark_close.shift(-horizon)
    valid_target = fwd.notna() & bench_fwd.notna()
    df["label"] = np.where(valid_target, (fwd > bench_fwd).astype(float), np.nan)

    df = df.replace([np.inf, -np.inf], np.nan)
    required = FEATURE_COLUMNS + RAW_RULE_COLUMNS + [
        "label", "forward_return", "benchmark_forward_return",
        "forward_end_close", "benchmark_forward_end_close",
    ]
    df = df.dropna(subset=required).reset_index(drop=True)
    if df.empty:
        return df
    df["label"] = df["label"].astype(int)
    df["bar_number"] = df["bar_number"].astype(int)
    keep = (
        ["timestamp", "date", "bar_number", "open", "high", "low", "close", "volume",
         "benchmark_close"]
        + RAW_RULE_COLUMNS
        + FEATURE_COLUMNS
        + ["forward_return", "benchmark_forward_return",
           "forward_end_close", "benchmark_forward_end_close", "label"]
    )
    return df[keep].copy()
