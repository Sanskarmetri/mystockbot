"""Validation and path resolution for the additive 5-minute intraday track."""
from __future__ import annotations

import math
import os
from pathlib import Path
from typing import Any

from src.config import get_watchlist
from src.ml.models import MODEL_NAMES

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_INTRADAY_REPORT_PATH = "reports/ml_intraday_report.json"
DEFAULT_INTRADAY_PARQUET_DIR = "data/intraday"
INTRADAY_FREQUENCY = "5m"
# Verified against the provider chart API on 2026-12-22: 5m requests must be
# within the last 60 days (61d returns HTTP 422). The provider adds a 1h guard.
INTRADAY_MAX_LOOKBACK_DAYS = 60

DEFAULT_INTRADAY_SETTINGS: dict[str, Any] = {
    "frequency": INTRADAY_FREQUENCY,
    "lookback_days": 60,
    "max_symbols": 5,
    "parquet_dir": DEFAULT_INTRADAY_PARQUET_DIR,
    "report_path": DEFAULT_INTRADAY_REPORT_PATH,
    "target_horizon_bars": 6,
    "min_train_bars": 1000,
    "test_bars": 500,
    "gap_bars": 6,
    "fetch": {
        "spacing_seconds": 3.0,
        "max_attempts": 3,
        "backoff_seconds": 2.0,
    },
    "costs": {
        "trade_notional_inr": 100_000.0,
        "brokerage_flat_per_order_inr": 20.0,
        "brokerage_pct_per_order": 0.0,
        "stt_sell_pct": 0.025,
        "slippage_bps_per_side": 5.0,
    },
}


def _int(value: Any, name: str, default: int, *, minimum: int = 1) -> int:
    if value is None:
        value = default
    if isinstance(value, bool):
        raise ValueError(f"ml.intraday.{name} must be an integer >= {minimum}")
    try:
        out = int(value)
    except (TypeError, ValueError) as e:
        raise ValueError(f"ml.intraday.{name} must be an integer >= {minimum}") from e
    if float(value) != float(out) or out < minimum:
        raise ValueError(f"ml.intraday.{name} must be an integer >= {minimum}")
    return out


def _float(value: Any, name: str, default: float, *, minimum: float = 0.0) -> float:
    if value is None:
        value = default
    if isinstance(value, bool):
        raise ValueError(f"ml.intraday.{name} must be a finite number >= {minimum}")
    try:
        out = float(value)
    except (TypeError, ValueError) as e:
        raise ValueError(f"ml.intraday.{name} must be a finite number >= {minimum}") from e
    if not math.isfinite(out) or out < minimum:
        raise ValueError(f"ml.intraday.{name} must be a finite number >= {minimum}")
    return out


def _mapping(raw: Any, name: str) -> dict[str, Any]:
    if raw is None:
        return {}
    if not isinstance(raw, dict):
        raise ValueError(f"ml.intraday.{name} must be a mapping")
    return raw


def get_intraday_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Validate ``ml.intraday`` settings with additive defaults."""
    cfg = cfg or {}
    ml_cfg = cfg.get("ml") or {}
    if not isinstance(ml_cfg, dict):
        raise ValueError("ml config section must be a mapping")
    raw = _mapping(ml_cfg.get("intraday"), "intraday")
    d = DEFAULT_INTRADAY_SETTINGS

    frequency = str(raw.get("frequency", d["frequency"])).strip()
    if frequency != INTRADAY_FREQUENCY:
        raise ValueError(
            f"ml.intraday.frequency must be {INTRADAY_FREQUENCY!r}; got {frequency!r}"
        )
    lookback = _int(raw.get("lookback_days"), "lookback_days", d["lookback_days"], minimum=1)
    if lookback > INTRADAY_MAX_LOOKBACK_DAYS:
        raise ValueError(
            f"ml.intraday.lookback_days must be <= {INTRADAY_MAX_LOOKBACK_DAYS} "
            f"(verified provider 5m limit); got {lookback}"
        )
    max_symbols = _int(raw.get("max_symbols"), "max_symbols", d["max_symbols"], minimum=1)
    horizon = _int(
        raw.get("target_horizon_bars"), "target_horizon_bars",
        d["target_horizon_bars"], minimum=1,
    )
    min_train = _int(raw.get("min_train_bars"), "min_train_bars", d["min_train_bars"], minimum=1)
    test_bars = _int(raw.get("test_bars"), "test_bars", d["test_bars"], minimum=1)
    gap_bars = _int(raw.get("gap_bars"), "gap_bars", d["gap_bars"], minimum=0)

    fetch_raw = _mapping(raw.get("fetch"), "fetch")
    fetch_defaults = d["fetch"]
    fetch = {
        "spacing_seconds": _float(
            fetch_raw.get("spacing_seconds"), "fetch.spacing_seconds",
            fetch_defaults["spacing_seconds"], minimum=0.0,
        ),
        "max_attempts": _int(
            fetch_raw.get("max_attempts"), "fetch.max_attempts",
            fetch_defaults["max_attempts"], minimum=1,
        ),
        "backoff_seconds": _float(
            fetch_raw.get("backoff_seconds"), "fetch.backoff_seconds",
            fetch_defaults["backoff_seconds"], minimum=0.0,
        ),
    }

    cost_raw = _mapping(raw.get("costs"), "costs")
    cost_defaults = d["costs"]
    costs = {
        "trade_notional_inr": _float(
            cost_raw.get("trade_notional_inr"), "costs.trade_notional_inr",
            cost_defaults["trade_notional_inr"], minimum=1e-9,
        ),
        "brokerage_flat_per_order_inr": _float(
            cost_raw.get("brokerage_flat_per_order_inr"),
            "costs.brokerage_flat_per_order_inr",
            cost_defaults["brokerage_flat_per_order_inr"], minimum=0.0,
        ),
        "brokerage_pct_per_order": _float(
            cost_raw.get("brokerage_pct_per_order"),
            "costs.brokerage_pct_per_order",
            cost_defaults["brokerage_pct_per_order"], minimum=0.0,
        ),
        "stt_sell_pct": _float(
            cost_raw.get("stt_sell_pct"), "costs.stt_sell_pct",
            cost_defaults["stt_sell_pct"], minimum=0.0,
        ),
        "slippage_bps_per_side": _float(
            cost_raw.get("slippage_bps_per_side"), "costs.slippage_bps_per_side",
            cost_defaults["slippage_bps_per_side"], minimum=0.0,
        ),
    }

    parquet_dir = str(raw.get("parquet_dir", d["parquet_dir"])).strip()
    if not parquet_dir:
        raise ValueError("ml.intraday.parquet_dir must be non-empty")
    report_path = str(raw.get("report_path", d["report_path"])).strip()
    if not report_path:
        raise ValueError("ml.intraday.report_path must be non-empty")

    raw_models = raw.get("models", ml_cfg.get("models"))
    if raw_models is None:
        models = list(MODEL_NAMES)
    else:
        if not isinstance(raw_models, list) or not raw_models:
            raise ValueError("ml.intraday.models must be a non-empty list")
        models = []
        for name in raw_models:
            if not isinstance(name, str) or name not in MODEL_NAMES:
                raise ValueError(
                    f"unknown intraday ML model {name!r}; available: {', '.join(MODEL_NAMES)}"
                )
            if name not in models:
                models.append(name)

    mt_raw = _mapping(ml_cfg.get("multiple_testing"), "multiple_testing")
    correction = str(mt_raw.get("correction", "benjamini_hochberg")).strip().lower()
    if correction in ("bh", "benjamini-hochberg", "benjamini hochberg", "fdr_bh"):
        correction = "benjamini_hochberg"
    if correction not in ("benjamini_hochberg", "bonferroni"):
        raise ValueError(
            f"unknown multiple-testing correction {correction!r}; "
            "available: benjamini_hochberg, bonferroni"
        )
    alpha = _float(
        mt_raw.get("alpha"), "multiple_testing.alpha", 0.05, minimum=0.0
    )
    if not (0.0 < alpha <= 1.0):
        raise ValueError("ml.multiple_testing.alpha must be in (0, 1]")

    return {
        "frequency": frequency,
        "lookback_days": lookback,
        "max_symbols": max_symbols,
        "parquet_dir": parquet_dir,
        "report_path": report_path,
        "target_horizon_bars": horizon,
        "min_train_bars": min_train,
        "test_bars": test_bars,
        "gap_bars": gap_bars,
        "effective_gap_bars": max(gap_bars, horizon),
        "fetch": fetch,
        "costs": costs,
        "models": models,
        "multiple_testing": {"correction": correction, "alpha": alpha},
    }


def intraday_watchlist_symbols(cfg: dict[str, Any], settings: dict[str, Any]) -> list[dict[str, str]]:
    """First ``max_symbols`` unique watchlist symbols (default five) in order."""
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in get_watchlist(cfg):
        if isinstance(item, dict):
            sym = str(item.get("symbol", "")).strip().upper()
            exch = str(item.get("exchange", "NSE")).strip().upper()
        else:
            sym = str(item).strip().upper()
            exch = "NSE"
        if not sym or exch not in ("NSE", "BSE"):
            continue
        key = (sym, exch)
        if key not in seen:
            seen.add(key)
            out.append({"symbol": sym, "exchange": exch})
        if len(out) >= int(settings["max_symbols"]):
            break
    return out


def _resolve_path(raw: str, env_name: str | None = None) -> Path:
    env_val = os.getenv(env_name) if env_name else None
    p = Path(env_val or raw)
    return p if p.is_absolute() else ROOT / p


def resolve_intraday_parquet_dir(
    cfg: dict[str, Any] | None = None, path: str | Path | None = None
) -> Path:
    if path is not None:
        p = Path(path)
        return p if p.is_absolute() else ROOT / p
    raw = None
    if cfg:
        ml_cfg = cfg.get("ml") or {}
        intraday = ml_cfg.get("intraday") if isinstance(ml_cfg, dict) else None
        if isinstance(intraday, dict):
            raw = intraday.get("parquet_dir")
    return _resolve_path(str(raw or DEFAULT_INTRADAY_PARQUET_DIR), "MYSTOCKBOT_INTRADAY_DIR")


def resolve_intraday_report_path(
    cfg: dict[str, Any] | None = None, path: str | Path | None = None
) -> Path:
    if path is not None:
        p = Path(path)
        return p if p.is_absolute() else ROOT / p
    raw = None
    if cfg:
        ml_cfg = cfg.get("ml") or {}
        intraday = ml_cfg.get("intraday") if isinstance(ml_cfg, dict) else None
        if isinstance(intraday, dict):
            raw = intraday.get("report_path")
    return _resolve_path(str(raw or DEFAULT_INTRADAY_REPORT_PATH), "MYSTOCKBOT_INTRADAY_REPORT")


__all__ = [
    "DEFAULT_INTRADAY_PARQUET_DIR",
    "DEFAULT_INTRADAY_REPORT_PATH",
    "INTRADAY_FREQUENCY",
    "INTRADAY_MAX_LOOKBACK_DAYS",
    "get_intraday_settings",
    "intraday_watchlist_symbols",
    "resolve_intraday_parquet_dir",
    "resolve_intraday_report_path",
]
