"""Parquet partition store for 5-minute intraday bars (research-only).

Layout (under the gitignored ``data/intraday`` directory by default)::

    data/intraday/frequency=5m/symbol=<SYMBOL>/month=YYYY-MM/part-00000.parquet

The existing SQLite ``market_bars`` schema is deliberately untouched: this
store is isolated from the daily app. Every row carries UTC bar-start
timestamps plus an IST session date, and writes are validated + atomic so a
failed refresh can never leave a truncated partition. No data is fabricated
or gap-filled.
"""
from __future__ import annotations

import os
import re
import uuid
from datetime import time, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np
import pandas as pd

from src.marketdata.trading_calendar import IST
from src.validation import PriceBar

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_INTRADAY_PARQUET_DIR = "data/intraday"
INTRADAY_FREQUENCY = "5m"
INTRADAY_BAR_SECONDS = 300
SESSION_OPEN_IST = time(9, 15)
SESSION_CLOSE_IST = time(15, 30)
FREQUENCIES = ("5m",)
_MONTH_RE = re.compile(r"^\d{4}-\d{2}$")
_SYMBOL_RE = re.compile(r"^[A-Z0-9&._-]+$")

PARQUET_COLUMNS: tuple[str, ...] = (
    "symbol",
    "exchange",
    "frequency",
    "timestamp_utc",
    "session_date_ist",
    "month",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "source",
)


def resolve_intraday_parquet_dir(
    cfg: Mapping[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    """Resolve the intraday Parquet root (config/env/override), from repo root."""
    if path is not None:
        p = Path(path)
        return p if p.is_absolute() else ROOT / p
    ml_cfg = (cfg or {}).get("ml") if isinstance(cfg, Mapping) else None
    intraday_cfg = ml_cfg.get("intraday") if isinstance(ml_cfg, Mapping) else None
    raw = None
    if isinstance(intraday_cfg, Mapping):
        raw = intraday_cfg.get("parquet_dir")
    raw = raw or DEFAULT_INTRADAY_PARQUET_DIR
    p = Path(str(raw))
    return p if p.is_absolute() else ROOT / p


def _empty_frame() -> pd.DataFrame:
    return pd.DataFrame({
        "symbol": pd.Series(dtype="string"),
        "exchange": pd.Series(dtype="string"),
        "frequency": pd.Series(dtype="string"),
        "timestamp_utc": pd.Series(dtype="datetime64[ns, UTC]"),
        "session_date_ist": pd.Series(dtype="string"),
        "month": pd.Series(dtype="string"),
        "open": pd.Series(dtype="float64"),
        "high": pd.Series(dtype="float64"),
        "low": pd.Series(dtype="float64"),
        "close": pd.Series(dtype="float64"),
        "volume": pd.Series(dtype="int64"),
        "source": pd.Series(dtype="string"),
    })


def _check_safe_symbol(symbol: str) -> str:
    sym = str(symbol or "").strip().upper()
    if not sym or not _SYMBOL_RE.match(sym):
        raise ValueError(f"unsafe or empty symbol for Parquet partition: {symbol!r}")
    return sym


def _check_month(month: str) -> str:
    m = str(month or "").strip()
    if not _MONTH_RE.match(m):
        raise ValueError(f"month must be YYYY-MM; got {month!r}")
    return m


def _validate_bar(bar: PriceBar, *, frequency: str = INTRADAY_FREQUENCY) -> dict[str, Any]:
    if bar.frequency != frequency:
        raise ValueError(
            f"bar frequency {bar.frequency!r} does not match store frequency {frequency!r}"
        )
    ts = bar.timestamp
    if ts.tzinfo is None:
        raise ValueError("bar timestamp must be timezone-aware (UTC)")
    ts_utc = ts.astimezone(timezone.utc)
    epoch = ts_utc.timestamp()
    if not float(epoch).is_integer() or int(epoch) % INTRADAY_BAR_SECONDS != 0:
        raise ValueError(f"bar timestamp {ts_utc.isoformat()} is not on the 5m grid")
    ts_ist = ts_utc.astimezone(IST)
    if not (SESSION_OPEN_IST <= ts_ist.time() < SESSION_CLOSE_IST):
        raise ValueError(
            f"bar timestamp {ts_utc.isoformat()} is outside regular session "
            "(09:15 <= start < 15:30 IST)"
        )
    session_date = ts_ist.date().isoformat()
    return {
        "symbol": bar.symbol.strip().upper(),
        "exchange": bar.exchange,
        "frequency": bar.frequency,
        "timestamp_utc": ts_utc,
        "session_date_ist": session_date,
        "month": session_date[:7],
        "open": float(bar.open),
        "high": float(bar.high),
        "low": float(bar.low),
        "close": float(bar.close),
        "volume": int(bar.volume),
        "source": str(bar.source),
    }


def bars_to_frame(
    bars: Sequence[PriceBar | Mapping[str, Any]] | pd.DataFrame,
    *,
    frequency: str = INTRADAY_FREQUENCY,
) -> pd.DataFrame:
    """Validate bars/rows and return the canonical sorted Parquet frame."""
    if frequency not in FREQUENCIES:
        raise ValueError(f"unsupported intraday frequency {frequency!r}; supports {FREQUENCIES}")
    if isinstance(bars, pd.DataFrame):
        if bars.empty:
            return _empty_frame()
        records = bars.to_dict(orient="records")
        objs = []
        for rec in records:
            row = dict(rec)
            row["timestamp"] = row.pop("timestamp_utc", row.get("timestamp"))
            row.setdefault("frequency", frequency)
            allowed = set(PriceBar.model_fields.keys())
            objs.append(PriceBar(**{k: v for k, v in row.items() if k in allowed}))
    else:
        objs = []
        for item in bars or []:
            if isinstance(item, PriceBar):
                objs.append(item)
            elif isinstance(item, Mapping):
                objs.append(PriceBar(**dict(item)))
            else:
                raise TypeError(f"unsupported bar object {type(item).__name__}")
    if not objs:
        return _empty_frame()
    rows = [_validate_bar(bar, frequency=frequency) for bar in objs]
    df = pd.DataFrame(rows, columns=list(PARQUET_COLUMNS))
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
    df["volume"] = df["volume"].astype("int64")
    for col in ("open", "high", "low", "close"):
        df[col] = df[col].astype("float64")
    df = (
        df.sort_values(["symbol", "exchange", "timestamp_utc"])
        .drop_duplicates(["symbol", "exchange", "timestamp_utc"], keep="last")
        .reset_index(drop=True)
    )
    return df[list(PARQUET_COLUMNS)]


def partition_path(
    root: str | Path,
    symbol: str,
    month: str,
    *,
    frequency: str = INTRADAY_FREQUENCY,
) -> Path:
    """Path for one symbol/month Parquet partition."""
    if frequency not in FREQUENCIES:
        raise ValueError(f"unsupported intraday frequency {frequency!r}; supports {FREQUENCIES}")
    sym = _check_safe_symbol(symbol)
    mon = _check_month(month)
    return Path(root) / f"frequency={frequency}" / f"symbol={sym}" / f"month={mon}" / "part-00000.parquet"


def _normalize_loaded(frame: pd.DataFrame) -> pd.DataFrame:
    missing = [c for c in PARQUET_COLUMNS if c not in frame.columns]
    if missing:
        raise ValueError(f"Parquet partition missing column(s): {missing}")
    out = frame[list(PARQUET_COLUMNS)].copy()
    out["timestamp_utc"] = pd.to_datetime(out["timestamp_utc"], utc=True)
    for col in ("open", "high", "low", "close"):
        out[col] = pd.to_numeric(out[col], errors="raise").astype("float64")
    out["volume"] = pd.to_numeric(out["volume"], errors="raise").astype("int64")
    return out


def write_intraday_bars(
    bars: Sequence[PriceBar | Mapping[str, Any]] | pd.DataFrame,
    root: str | Path | None = None,
    *,
    frequency: str = INTRADAY_FREQUENCY,
) -> dict[str, Any]:
    """Atomically merge valid 5m bars into symbol/month Parquet partitions.

    Existing rows are preserved; duplicate ``(symbol, exchange, timestamp_utc)``
    rows are resolved in favor of the newest write (keep current batch last).
    Returns row/partition counts and relative partition names (no absolute
    filesystem paths).
    """
    base = Path(root) if root is not None else resolve_intraday_parquet_dir()
    frame = bars_to_frame(bars, frequency=frequency)
    if frame.empty:
        return {
            "rows_received": 0,
            "rows_written": 0,
            "partitions": [],
            "symbols": [],
            "months": [],
        }
    partition_summaries: list[str] = []
    total_written = 0
    for (sym, month), group in frame.groupby(["symbol", "month"], sort=True):
        path = partition_path(base, str(sym), str(month), frequency=frequency)
        path.parent.mkdir(parents=True, exist_ok=True)
        combined = group.reset_index(drop=True)
        if path.exists():
            existing = _normalize_loaded(pd.read_parquet(path))
            combined = pd.concat([existing, combined], ignore_index=True)
        combined = _normalize_loaded(combined)
        combined = (
            combined.sort_values(["symbol", "exchange", "timestamp_utc"])
            .drop_duplicates(["symbol", "exchange", "timestamp_utc"], keep="last")
            .reset_index(drop=True)
        )
        tmp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
        try:
            combined.to_parquet(tmp, engine="pyarrow", index=False)
            os.replace(tmp, path)
        finally:
            if tmp.exists():
                tmp.unlink()
        total_written += len(combined)
        try:
            rel = path.relative_to(base).as_posix()
        except ValueError:
            rel = path.name
        partition_summaries.append(rel)
    return {
        "rows_received": int(len(frame)),
        "rows_written": int(total_written),
        "partitions": partition_summaries,
        "symbols": sorted({str(s) for s in frame["symbol"].unique()}),
        "months": sorted({str(m) for m in frame["month"].unique()}),
    }


def load_intraday_bars(
    root: str | Path | None = None,
    *,
    symbol: str | None = None,
    symbols: Sequence[str] | None = None,
    month: str | None = None,
    frequency: str = INTRADAY_FREQUENCY,
) -> pd.DataFrame:
    """Load stored 5m bars from Parquet partitions, sorted chronologically.

    Empty/missing partitions return a correctly-shaped empty DataFrame; no
    rows are invented. ``symbol``/``symbols`` may narrow the read.
    """
    if frequency not in FREQUENCIES:
        raise ValueError(f"unsupported intraday frequency {frequency!r}; supports {FREQUENCIES}")
    base = Path(root) if root is not None else resolve_intraday_parquet_dir()
    freq_dir = base / f"frequency={frequency}"
    if not freq_dir.exists():
        return _empty_frame()
    wanted: list[str] | None = None
    if symbol is not None:
        wanted = [_check_safe_symbol(symbol)]
    if symbols is not None:
        more = [_check_safe_symbol(s) for s in symbols]
        wanted = sorted(set((wanted or []) + more))
    mon = _check_month(month) if month is not None else None
    files: list[Path] = []
    if wanted is not None:
        for sym in wanted:
            sym_dir = freq_dir / f"symbol={sym}"
            if not sym_dir.exists():
                continue
            if mon is not None:
                files.extend(sorted(sym_dir.glob(f"month={mon}/part-*.parquet")))
            else:
                files.extend(sorted(sym_dir.glob("month=*/part-*.parquet")))
    else:
        if mon is not None:
            files.extend(sorted(freq_dir.glob(f"symbol=*/month={mon}/part-*.parquet")))
        else:
            files.extend(sorted(freq_dir.glob("symbol=*/month=*/part-*.parquet")))
    frames: list[pd.DataFrame] = []
    for path in files:
        part = _normalize_loaded(pd.read_parquet(path))
        if wanted is not None:
            part = part[part["symbol"].isin(wanted)]
        if mon is not None:
            part = part[part["month"] == mon]
        if not part.empty:
            frames.append(part)
    if not frames:
        return _empty_frame()
    out = pd.concat(frames, ignore_index=True)
    out = out.sort_values(["symbol", "timestamp_utc"]).reset_index(drop=True)
    return out[list(PARQUET_COLUMNS)]


__all__ = [
    "DEFAULT_INTRADAY_PARQUET_DIR",
    "INTRADAY_FREQUENCY",
    "INTRADAY_BAR_SECONDS",
    "PARQUET_COLUMNS",
    "bars_to_frame",
    "load_intraday_bars",
    "partition_path",
    "resolve_intraday_parquet_dir",
    "write_intraday_bars",
]
