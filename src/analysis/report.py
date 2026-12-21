"""Analysis report: typed, Streamlit-independent technical summary.

`analyze_bars` is pure (rows in, report out). `analyze_symbol` loads rows
from SQLite then delegates. Indicator values are None until warm-up is
met — never invented. Interpretations are descriptive only, never trading
signals; every report carries an explicit not-a-signal disclaimer.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
from pydantic import BaseModel, Field

from src import storage
from src.analysis import indicators as ind
from src.marketdata.trading_calendar import is_provisional_bar, provisional_warning
from src.validation import PriceBar, freshness_label, is_stale

DISCLAIMER = (
    "Descriptive research only — indicators describe past price action "
    "and must not be read as a profitable trading strategy. Signal: NO-TRADE."
)


class AnalysisReport(BaseModel):
    symbol: str
    exchange: str = "NSE"
    data_source: str = ""
    frequency: str = "1d"
    bar_count: int = 0
    latest_timestamp: datetime | None = None
    latest_close: float | None = None
    data_freshness: str = "no data"
    stale: bool = True
    sma_short: float | None = None
    sma_long: float | None = None
    rsi: float | None = None
    macd: float | None = None
    macd_signal: float | None = None
    macd_histogram: float | None = None
    atr: float | None = None
    volume_ratio: float | None = None
    volume_average: float | None = None
    trend: str = "Insufficient data for trend read."
    momentum: str = "Insufficient data for momentum read."
    warnings: list[str] = Field(default_factory=list)
    parameters: dict[str, int] = Field(default_factory=dict)
    analysis_timestamp: datetime = Field(
        default_factory=lambda: datetime.now(timezone.utc)
    )
    disclaimer: str = DISCLAIMER


def format_value(value: float | None, digits: int = 2, need: str = "") -> str:
    """Dashboard display helper: number or explicit n/a reason (unit-tested)."""
    if value is None:
        return f"n/a ({need})" if need else "n/a"
    return f"{value:.{digits}f}"


def _parse_rows(rows: list[dict[str, Any]]) -> tuple[list[PriceBar], list[str]]:
    """Validate stored dict rows into PriceBars; collect warnings, skip bad rows."""
    bars: list[PriceBar] = []
    warnings: list[str] = []
    for i, r in enumerate(rows):
        try:
            ts = r.get("timestamp")
            ts_dt = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts))
            bars.append(
                PriceBar(
                    symbol=str(r.get("symbol", "")).upper(),
                    exchange=r.get("exchange", "NSE"),
                    timestamp=ts_dt,
                    open=float(r["open"]),
                    high=float(r["high"]),
                    low=float(r["low"]),
                    close=float(r["close"]),
                    volume=int(float(r["volume"])),
                    source=str(r.get("source", "")),
                    frequency=str(r.get("frequency", "1d")),
                )
            )
        except Exception as e:
            warnings.append(f"stored row {i}: invalid ({e}); skipped")
    return bars, warnings


def analyze_bars(
    rows: list[dict[str, Any]],
    symbol: str = "",
    exchange: str = "NSE",
    source: str = "",
    frequency: str = "1d",
    ttl_minutes: int = 1440,
    sma_short: int = ind.DEFAULT_SMA_SHORT,
    sma_long: int = ind.DEFAULT_SMA_LONG,
    rsi_period: int = ind.DEFAULT_RSI_PERIOD,
    macd_fast: int = ind.DEFAULT_MACD_FAST,
    macd_slow: int = ind.DEFAULT_MACD_SLOW,
    macd_signal: int = ind.DEFAULT_MACD_SIGNAL,
    atr_period: int = ind.DEFAULT_ATR_PERIOD,
    volume_window: int = ind.DEFAULT_VOLUME_WINDOW,
    now: datetime | None = None,
) -> AnalysisReport:
    ref = now or datetime.now(timezone.utc)
    params = {
        "sma_short": sma_short, "sma_long": sma_long, "rsi_period": rsi_period,
        "macd_fast": macd_fast, "macd_slow": macd_slow,
        "macd_signal": macd_signal, "atr_period": atr_period,
        "volume_window": volume_window,
    }
    report = AnalysisReport(
        symbol=(symbol or (str(rows[0].get("symbol", "")).upper() if rows else "")),
        exchange=exchange, data_source=source, frequency=frequency,
        parameters=params, analysis_timestamp=ref,
    )
    bars, parse_warnings = _parse_rows(rows)
    report.warnings.extend(parse_warnings)
    if not bars:
        report.warnings.append("no valid OHLCV observations available for analysis")
        return report

    bars.sort(key=lambda b: b.timestamp)
    seen: set[str] = set()
    deduped: list[PriceBar] = []
    dupes: list[str] = []
    for b in bars:
        key = b.timestamp.isoformat()
        if key in seen:
            dupes.append(key)
            continue
        seen.add(key)
        deduped.append(b)
    if dupes:
        report.warnings.append(
            f"{len(dupes)} duplicate timestamp(s) ignored: {', '.join(sorted(set(dupes))[:3])}"
            + (" ..." if len(set(dupes)) > 3 else "")
        )
    bars = deduped
    n = len(bars)
    report.bar_count = n

    closes = pd.Series([b.close for b in bars], dtype=float)
    highs = pd.Series([b.high for b in bars], dtype=float)
    lows = pd.Series([b.low for b in bars], dtype=float)
    vols = pd.Series([b.volume for b in bars], dtype=float)

    latest = bars[-1]
    report.latest_timestamp = latest.timestamp
    report.latest_close = latest.close
    report.data_freshness = freshness_label(latest.timestamp, ttl_minutes, ref)
    report.stale = is_stale(latest.timestamp, ttl_minutes, ref)
    if report.stale:
        report.warnings.append(
            f"latest observation {latest.timestamp.isoformat()} is STALE "
            f"(TTL {ttl_minutes} min) — research history, not a live quote"
        )

    # Calendar gaps in daily data (weekends expected; flag >5-day breaks).
    max_gap = 0
    for a, b in zip(bars, bars[1:]):
        gap = (b.timestamp - a.timestamp).days
        max_gap = max(max_gap, gap)
    if max_gap > 5:
        report.warnings.append(
            f"largest gap between observations is {max_gap} days; "
            "indicators span the gap without adjustment"
        )

    s_short = ind.sma(closes, sma_short)
    s_long = ind.sma(closes, sma_long)
    rsi = ind.rsi_wilder(closes, rsi_period)
    macd_df = ind.macd_lines(closes, macd_fast, macd_slow, macd_signal)
    atr = ind.atr_wilder(highs, lows, closes, atr_period)
    vratio, vavg = ind.latest_volume_ratio(vols, volume_window)

    report.sma_short = ind.last_valid(s_short)
    report.sma_long = ind.last_valid(s_long)
    report.rsi = ind.last_valid(rsi)
    report.macd = ind.last_valid(macd_df["macd"])
    report.macd_signal = ind.last_valid(macd_df["signal"])
    report.macd_histogram = ind.last_valid(macd_df["histogram"])
    report.atr = ind.last_valid(atr)
    report.volume_ratio = vratio
    report.volume_average = vavg

    needs = {
        "sma_short": (report.sma_short is None, f"SMA{sma_short} needs {sma_short} closes"),
        "sma_long": (report.sma_long is None, f"SMA{sma_long} needs {sma_long} closes"),
        "rsi": (report.rsi is None, f"RSI{rsi_period} needs {rsi_period + 1} closes"),
        "macd": (report.macd_signal is None,
                 f"full MACD needs {macd_slow + macd_signal - 1} closes"),
        "atr": (report.atr is None, f"ATR{atr_period} needs {atr_period} bars"),
        "volume": (report.volume_ratio is None,
                   f"volume ratio needs {volume_window + 1} bars"),
    }
    for missing, msg in needs.values():
        if missing:
            report.warnings.append(f"insufficient history: {msg} (have {n})")

    # Descriptive interpretations (not signals).
    if report.sma_short is not None and report.sma_long is not None and report.latest_close is not None:
        c, s, lo = report.latest_close, report.sma_short, report.sma_long
        if c > s > lo:
            report.trend = "Price above both averages with SMA short above SMA long (uptrend-leaning)"
        elif c < s < lo:
            report.trend = "Price below both averages with SMA short below SMA long (downtrend-leaning)"
        else:
            report.trend = "Mixed / sideways relative to the moving averages"
    if report.rsi is not None or report.macd_histogram is not None:
        parts = []
        if report.rsi is not None:
            zone = ("overbought zone (>70)" if report.rsi > 70
                    else "oversold zone (<30)" if report.rsi < 30 else "neutral zone")
            parts.append(f"RSI {report.rsi:.1f} ({zone})")
        if report.macd_histogram is not None:
            parts.append("MACD histogram " + ("positive" if report.macd_histogram > 0 else
                                              "negative" if report.macd_histogram < 0 else "flat"))
        report.momentum = "; ".join(parts) + " — past momentum only, not a trading signal"
    return report


def _mark_provisional(report: AnalysisReport, rows: list[dict[str, Any]]) -> None:
    """Append a provisional-bar warning when the latest valid bar was fetched
    before 3:30 PM IST on its own session date.

    Annotation only: indicators, data gates and signal logic are unchanged.
    """
    if report.latest_timestamp is None:
        return
    for r in rows:
        ts = r.get("timestamp")
        try:
            ts_dt = ts if isinstance(ts, datetime) else datetime.fromisoformat(str(ts))
        except (TypeError, ValueError):
            continue
        if ts_dt.tzinfo is None:
            ts_dt = ts_dt.replace(tzinfo=timezone.utc)
        if ts_dt != report.latest_timestamp:
            continue
        retrieved_at = r.get("retrieved_at")
        if is_provisional_bar(report.latest_timestamp, retrieved_at):
            report.warnings.append(provisional_warning(report.latest_timestamp, retrieved_at))
        return


def analyze_symbol(
    symbol: str,
    exchange: str = "NSE",
    source: str | None = None,
    frequency: str = "1d",
    db_path: str | Path = "data/mystockbot.db",
    ttl_minutes: int = 1440,
    limit: int = 400,
    **params: Any,
) -> AnalysisReport:
    """Load stored bars from SQLite and analyze. No network, no Streamlit.

    The latest bar is marked provisional in `warnings` if it was fetched
    before the NSE close on its own session date (see trading_calendar).
    """
    rows = storage.get_bars(symbol, exchange, source, frequency, limit, db_path)
    report = analyze_bars(
        rows, symbol=symbol.strip().upper(), exchange=exchange,
        source=source or "", frequency=frequency,
        ttl_minutes=ttl_minutes, **params,
    )
    _mark_provisional(report, rows)
    return report


def analysis_series(
    rows: list[dict[str, Any]], **params: Any,
) -> dict[str, pd.Series]:
    """Full-length indicator series for charting (NaN before warm-up).

    Returns dict with close/high/low/volume/timestamps plus sma_short,
    sma_long, rsi, macd, macd_signal, macd_hist, atr, vol_avg series.
    Invalid rows are skipped with the same rules as analyze_bars.
    """
    sma_short = params.get("sma_short", ind.DEFAULT_SMA_SHORT)
    sma_long = params.get("sma_long", ind.DEFAULT_SMA_LONG)
    rsi_period = params.get("rsi_period", ind.DEFAULT_RSI_PERIOD)
    macd_fast = params.get("macd_fast", ind.DEFAULT_MACD_FAST)
    macd_slow = params.get("macd_slow", ind.DEFAULT_MACD_SLOW)
    macd_signal = params.get("macd_signal", ind.DEFAULT_MACD_SIGNAL)
    atr_period = params.get("atr_period", ind.DEFAULT_ATR_PERIOD)
    volume_window = params.get("volume_window", ind.DEFAULT_VOLUME_WINDOW)
    bars, _ = _parse_rows(rows)
    bars.sort(key=lambda b: b.timestamp)
    out: dict[str, pd.Series] = {}
    if not bars:
        return out
    closes = pd.Series([b.close for b in bars], dtype=float)
    out["timestamps"] = pd.Series([b.timestamp for b in bars])
    out["close"] = closes
    out["high"] = pd.Series([b.high for b in bars], dtype=float)
    out["low"] = pd.Series([b.low for b in bars], dtype=float)
    out["volume"] = pd.Series([b.volume for b in bars], dtype=float)
    out["sma_short"] = ind.sma(closes, sma_short)
    out["sma_long"] = ind.sma(closes, sma_long)
    out["rsi"] = ind.rsi_wilder(closes, rsi_period)
    m = ind.macd_lines(closes, macd_fast, macd_slow, macd_signal)
    out["macd"], out["macd_signal"], out["macd_hist"] = m["macd"], m["signal"], m["histogram"]
    out["atr"] = ind.atr_wilder(out["high"], out["low"], closes, atr_period)
    out["vol_avg"] = ind.volume_prior_average(out["volume"], volume_window)
    return out
