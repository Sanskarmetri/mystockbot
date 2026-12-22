"""Fair ML research pipeline: 5-year fetch, features, walk-forward comparison.

CLI (research-only; no broker, no orders, DB stays gitignored):

    python -m src.ml.pipeline --fetch --report
    python -m src.ml.pipeline --report --config config.yaml --db data/mystockbot.db

``--fetch`` retrieves ~5 years of daily bars for the configured watchlist, the
configurable ``ml.universe`` (NSE/BSE symbols, e.g. Nifty constituents) and the
benchmark index (default ``^NSEI``) through the existing market-data provider,
``fetch_and_store`` path and ``market_bars`` schema (2-session upsert). Requests
are spaced (default 3 s) with retries/backoff; failures never abort the run.

``--report`` builds the leakage-free feature frame, runs expanding purged
walk-forward validation for logistic regression, random forest and gradient
boosting, compares each model OOS (accuracy, precision, net strategy return
after configurable costs, drawdown, win rate) against the 6-rule engine,
buy-and-hold and Nifty, and writes the JSON model comparison report.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
import os
import time
from collections.abc import Callable
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np

from src import storage
from src.config import get_watchlist, load_config
from src.marketdata import fetch_and_store, get_provider
from src.marketdata.base import MarketDataProvider
from src.ml.constants import (
    ML_DISCLAIMER,
    NO_ML_EDGE_MESSAGE,
    SURVIVORSHIP_BIAS_WARNING,
)
from src.ml.failure_diagnostics import failure_diagnostic
from src.ml.features import build_feature_frame
from src.ml.hardening import (
    apply_multiple_testing_gate,
    normalize_correction_method,
    summarize_walk_forward_windows,
)
from src.ml.models import MODEL_NAMES
from src.ml.profiling import (
    DEFAULT_PROFILE_RELATIVE_PATH,
    PipelineProfiler,
    resolve_profile_path,
    stage_ctx,
    write_pipeline_profile,
)
from src.ml.report import DEFAULT_REPORT_RELATIVE_PATH, resolve_report_path
from src.ml.validation import (
    beats_all_baselines,
    evaluate_models_and_baselines,
    expanding_walk_forward_splits,
    select_best_model,
    walk_forward_windows,
)
from src.strategy.models import StrategyConfig

ROOT = Path(__file__).resolve().parent.parent.parent
LOGGER_NAME = "mystockbot.ml"
logger = logging.getLogger(LOGGER_NAME)

ANALYSIS_DEFAULTS: dict[str, int] = {
    "sma_short": 20,
    "sma_long": 50,
    "rsi_period": 14,
    "macd_fast": 12,
    "macd_slow": 26,
    "macd_signal": 9,
    "atr_period": 14,
    "volume_window": 20,
}

DEFAULT_SETTINGS: dict[str, Any] = {
    "lookback_days": 1825,  # ~5 years of daily history
    "benchmark_symbol": "^NSEI",
    "benchmark_exchange": "NSE",
    "target_horizon_days": 10,
    "min_train_days": 252,
    "test_days": 126,
    "gap_days": 10,
    "transaction_cost_pct": 0.2,
    "report_path": DEFAULT_REPORT_RELATIVE_PATH,
    "multiple_testing_correction": "benjamini_hochberg",
    "multiple_testing_alpha": 0.05,
    "frozen_model_path": "reports/ml_frozen_models.joblib",
    "frozen_metadata_path": "reports/ml_frozen_models.json",
    "profile_path": DEFAULT_PROFILE_RELATIVE_PATH,
    "explainability_symbol": "RELIANCE",
    "explainability_path": "reports/ml_explainability.json",
    "leakage_demo_path": "reports/leakage_demo.json",
    "scale_benchmark_path": "reports/scale_benchmark.json",
}


def _resolve_db(cfg: dict[str, Any], db_path: str | Path | None) -> Path:
    if db_path is not None:
        return Path(db_path)
    env = os.getenv("MYSTOCKBOT_DB")
    if env:
        return Path(env)
    p = Path(cfg.get("storage", {}).get("sqlite_path", "data/mystockbot.db"))
    return p if p.is_absolute() else ROOT / p


def _int_setting(value: Any, name: str, default: int, *, minimum: int = 1) -> int:
    if value is None:
        value = default
    if isinstance(value, bool):
        raise ValueError(f"ml.{name} must be an integer >= {minimum}")
    try:
        out = int(value)
    except (TypeError, ValueError) as e:
        raise ValueError(f"ml.{name} must be an integer >= {minimum}") from e
    if float(value) != float(out) or out < minimum:
        raise ValueError(f"ml.{name} must be an integer >= {minimum}")
    return out


def _float_setting(value: Any, name: str, default: float, *, minimum: float = 0.0) -> float:
    if value is None:
        value = default
    if isinstance(value, bool):
        raise ValueError(f"ml.{name} must be a finite number >= {minimum}")
    try:
        out = float(value)
    except (TypeError, ValueError) as e:
        raise ValueError(f"ml.{name} must be a finite number >= {minimum}") from e
    if not math.isfinite(out) or out < minimum:
        raise ValueError(f"ml.{name} must be a finite number >= {minimum}")
    return out


def _normalize_universe(raw: Any, default_exchange: str) -> list[dict[str, str]]:
    if raw is None:
        return []
    if not isinstance(raw, list):
        raise ValueError("ml.universe must be a list of symbols or {symbol, exchange} items")
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for item in raw:
        if isinstance(item, str):
            symbol = item.strip().upper()
            exchange = default_exchange
        elif isinstance(item, dict):
            symbol = str(item.get("symbol", "")).strip().upper()
            exchange = str(item.get("exchange", default_exchange)).strip().upper()
        else:
            raise ValueError("ml.universe entries must be strings or {symbol, exchange} mappings")
        if not symbol:
            raise ValueError("ml.universe entry has an empty symbol")
        if exchange not in ("NSE", "BSE"):
            raise ValueError(f"ml.universe exchange for {symbol} must be NSE or BSE")
        key = (symbol, exchange)
        if key not in seen:
            seen.add(key)
            out.append({"symbol": symbol, "exchange": exchange})
    return out


def get_ml_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Validate and normalize the ``ml:`` config section (clear ValueErrors)."""
    cfg = cfg or {}
    ml_cfg = cfg.get("ml") or {}
    if not isinstance(ml_cfg, dict):
        raise ValueError("ml config section must be a mapping")

    fetch_cfg = ml_cfg.get("fetch") or {}
    if not isinstance(fetch_cfg, dict):
        raise ValueError("ml.fetch must be a mapping")
    refresh_cfg = cfg.get("refresh") or {}

    lookback_raw = ml_cfg.get("lookback_days", ml_cfg.get("lookback_years"))
    if lookback_raw is None:
        lookback_days = DEFAULT_SETTINGS["lookback_days"]
    elif "lookback_days" not in ml_cfg and "lookback_years" in ml_cfg:
        years = _float_setting(ml_cfg.get("lookback_years"), "lookback_years", 5.0, minimum=0.1)
        lookback_days = int(round(years * 365))
    else:
        lookback_days = _int_setting(lookback_raw, "lookback_days", 1825, minimum=1)

    bench_symbol = str(ml_cfg.get("benchmark_symbol", DEFAULT_SETTINGS["benchmark_symbol"])).strip().upper()
    if not bench_symbol:
        raise ValueError("ml.benchmark_symbol must be non-empty")
    bench_exchange = str(
        ml_cfg.get("benchmark_exchange", DEFAULT_SETTINGS["benchmark_exchange"])
    ).strip().upper()
    if bench_exchange not in ("NSE", "BSE"):
        raise ValueError("ml.benchmark_exchange must be NSE or BSE")

    target_horizon = _int_setting(
        ml_cfg.get("target_horizon_days"), "target_horizon_days", 10, minimum=1
    )
    min_train = _int_setting(ml_cfg.get("min_train_days"), "min_train_days", 252, minimum=1)
    test_days = _int_setting(ml_cfg.get("test_days"), "test_days", 126, minimum=1)
    gap_days = _int_setting(ml_cfg.get("gap_days"), "gap_days", 10, minimum=0)
    cost_pct = _float_setting(
        ml_cfg.get("transaction_cost_pct"), "transaction_cost_pct", 0.2, minimum=0.0
    )

    raw_models = ml_cfg.get("models")
    if raw_models is None:
        models = list(MODEL_NAMES)
    else:
        if not isinstance(raw_models, list) or not raw_models:
            raise ValueError("ml.models must be a non-empty list")
        models = []
        for name in raw_models:
            if not isinstance(name, str) or name not in MODEL_NAMES:
                raise ValueError(
                    f"unknown ML model {name!r}; available: {', '.join(MODEL_NAMES)}"
                )
            if name not in models:
                models.append(name)

    universe_exchange = str(ml_cfg.get("universe_exchange", "NSE")).strip().upper()
    if universe_exchange not in ("NSE", "BSE"):
        raise ValueError("ml.universe_exchange must be NSE or BSE")
    universe = _normalize_universe(ml_cfg.get("universe"), universe_exchange)

    spacing = _float_setting(
        fetch_cfg.get("spacing_seconds", refresh_cfg.get("spacing_seconds")),
        "fetch.spacing_seconds",
        3.0,
        minimum=0.0,
    )
    max_attempts = _int_setting(
        fetch_cfg.get("max_attempts", refresh_cfg.get("max_attempts")),
        "fetch.max_attempts",
        3,
        minimum=1,
    )
    backoff = _float_setting(
        fetch_cfg.get("backoff_seconds", refresh_cfg.get("backoff_seconds")),
        "fetch.backoff_seconds",
        2.0,
        minimum=0.0,
    )
    report_path = str(ml_cfg.get("report_path", DEFAULT_REPORT_RELATIVE_PATH)).strip()
    if not report_path:
        raise ValueError("ml.report_path must be non-empty")

    mt_raw = ml_cfg.get("multiple_testing") or {}
    if not isinstance(mt_raw, dict):
        raise ValueError("ml.multiple_testing must be a mapping")
    try:
        mt_correction = normalize_correction_method(
            mt_raw.get("correction", DEFAULT_SETTINGS["multiple_testing_correction"])
        )
    except ValueError as e:
        raise ValueError(f"invalid ml.multiple_testing: {e}") from e
    mt_alpha = _float_setting(
        mt_raw.get("alpha", DEFAULT_SETTINGS["multiple_testing_alpha"]),
        "multiple_testing.alpha",
        0.05,
        minimum=0.0,
    )
    if not (0.0 < mt_alpha <= 1.0):
        raise ValueError("ml.multiple_testing.alpha must be in (0, 1]")

    frozen_path_raw = ml_cfg.get("frozen_model_path")
    if frozen_path_raw is None:
        frozen_model_path = str(Path(report_path).with_name("ml_frozen_models.joblib"))
    else:
        frozen_model_path = str(frozen_path_raw).strip()
        if not frozen_model_path:
            raise ValueError("ml.frozen_model_path must be non-empty")
    frozen_meta_raw = ml_cfg.get("frozen_metadata_path")
    if frozen_meta_raw is None:
        frozen_metadata_path = str(Path(frozen_model_path).with_suffix(".json"))
    else:
        frozen_metadata_path = str(frozen_meta_raw).strip()
        if not frozen_metadata_path:
            raise ValueError("ml.frozen_metadata_path must be non-empty")

    profile_path = str(
        ml_cfg.get("profile_path", DEFAULT_SETTINGS["profile_path"])
    ).strip()
    if not profile_path:
        raise ValueError("ml.profile_path must be non-empty")
    explainability_symbol = str(
        ml_cfg.get("explainability_symbol", DEFAULT_SETTINGS["explainability_symbol"])
    ).strip().upper()
    if not explainability_symbol:
        raise ValueError("ml.explainability_symbol must be non-empty")
    explainability_path = str(
        ml_cfg.get("explainability_path", DEFAULT_SETTINGS["explainability_path"])
    ).strip()
    if not explainability_path:
        raise ValueError("ml.explainability_path must be non-empty")
    leakage_demo_path = str(
        ml_cfg.get("leakage_demo_path", DEFAULT_SETTINGS["leakage_demo_path"])
    ).strip()
    if not leakage_demo_path:
        raise ValueError("ml.leakage_demo_path must be non-empty")
    scale_benchmark_path = str(
        ml_cfg.get("scale_benchmark_path", DEFAULT_SETTINGS["scale_benchmark_path"])
    ).strip()
    if not scale_benchmark_path:
        raise ValueError("ml.scale_benchmark_path must be non-empty")

    return {
        "lookback_days": lookback_days,
        "benchmark_symbol": bench_symbol,
        "benchmark_exchange": bench_exchange,
        "target_horizon_days": target_horizon,
        "min_train_days": min_train,
        "test_days": test_days,
        "gap_days": gap_days,
        "effective_gap_days": max(gap_days, target_horizon),
        "transaction_cost_pct": cost_pct,
        "models": models,
        "universe": universe,
        "spacing_seconds": spacing,
        "max_attempts": max_attempts,
        "backoff_seconds": backoff,
        "report_path": report_path,
        "multiple_testing": {"correction": mt_correction, "alpha": mt_alpha},
        "frozen_model_path": frozen_model_path,
        "frozen_metadata_path": frozen_metadata_path,
        "profile_path": profile_path,
        "explainability_symbol": explainability_symbol,
        "explainability_path": explainability_path,
        "leakage_demo_path": leakage_demo_path,
        "scale_benchmark_path": scale_benchmark_path,
    }


def ml_symbols(cfg: dict[str, Any], settings: dict[str, Any] | None = None) -> list[dict[str, str]]:
    """Ordered deduplicated fetch list: watchlist, configured universe, benchmark."""
    s = settings or get_ml_settings(cfg)
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()

    def add(symbol: str, exchange: str) -> None:
        sym = str(symbol or "").strip().upper()
        exch = str(exchange or "NSE").strip().upper()
        if not sym:
            return
        key = (sym, exch)
        if key not in seen:
            seen.add(key)
            out.append({"symbol": sym, "exchange": exch})

    for item in get_watchlist(cfg):
        if isinstance(item, dict):
            add(item.get("symbol", ""), item.get("exchange", "NSE"))
    for item in s["universe"]:
        add(item["symbol"], item["exchange"])
    add(s["benchmark_symbol"], s["benchmark_exchange"])
    return out


def fetch_ml_history(
    cfg: dict[str, Any],
    db_path: str | Path | None = None,
    *,
    provider: MarketDataProvider | None = None,
    sleep: Callable[[float], None] = time.sleep,
    log: logging.Logger | None = None,
    profiler: PipelineProfiler | None = None,
) -> dict[str, Any]:
    """Fetch ~5y daily bars for watchlist + universe + benchmark via existing provider.

    Uses ``fetch_and_store`` (existing ``market_bars`` schema, 2-session upsert).
    Requests are spaced by ``ml.fetch.spacing_seconds`` (default 3 s) with
    ``ml.fetch.max_attempts`` tries and exponential retry backoff. A failed
    symbol is recorded and never aborts the rest.
    """
    lg = log or logger
    settings = get_ml_settings(cfg)
    db = _resolve_db(cfg, db_path)
    data_cfg = cfg.get("data", {}) or {}
    frequency = str(data_cfg.get("default_frequency", "1d"))
    lookback = int(settings["lookback_days"])
    spacing = float(settings["spacing_seconds"])
    backoff = float(settings["backoff_seconds"])
    max_attempts = int(settings["max_attempts"])
    symbols = ml_symbols(cfg, settings)
    fetch_begin = (
        profiler.begin(
            "fetch",
            rows_in=len(symbols),
            operation="provider_fetch",
            row_counts={"symbols_requested": len(symbols)},
        )
        if profiler is not None else None
    )

    prov = provider or get_provider(str(data_cfg.get("provider", "yahoo")), data_cfg)
    prov_name = str(getattr(prov, "name", "") or data_cfg.get("default_source", ""))
    report: dict[str, Any] = {
        "status": "ok",
        "provider": prov_name,
        "lookback_days": lookback,
        "spacing_seconds": spacing,
        "max_attempts": max_attempts,
        "backoff_seconds": backoff,
        "benchmark": {
            "symbol": settings["benchmark_symbol"],
            "exchange": settings["benchmark_exchange"],
        },
        "results": [],
        "failed_symbols": [],
        "failure_diagnostics": {},
        "warnings": [],
    }
    if not symbols:
        report["status"] = "skipped"
        report["warnings"].append("ML symbol list is empty — nothing to fetch.")
        if profiler is not None and fetch_begin is not None:
            profiler.end(
                fetch_begin,
                rows_in=0,
                rows_out=0,
                row_counts={
                    "symbols_requested": 0,
                    "symbols_ok": 0,
                    "symbols_failed": 0,
                    "rows_fetched": 0,
                    "rows_saved": 0,
                },
            )
        return report

    lg.info(
        "ML history fetch START provider=%s symbols=%d lookback=%dd spacing=%.1fs max_attempts=%d",
        prov_name, len(symbols), lookback, spacing, max_attempts,
    )
    requests_made = 0
    for item in symbols:
        sym, exch = item["symbol"], item["exchange"]
        entry: dict[str, Any] = {
            "symbol": sym, "exchange": exch, "status": "failed", "attempts": 0,
            "fetched": 0, "saved": 0, "errors": [], "warnings": [],
            "is_benchmark": sym == settings["benchmark_symbol"]
            and exch == settings["benchmark_exchange"],
        }
        for attempt in range(1, max_attempts + 1):
            if requests_made:
                delay = spacing if attempt == 1 else max(
                    spacing, backoff * (2 ** (attempt - 2))
                )
                if delay > 0:
                    sleep(delay)
            requests_made += 1
            entry["attempts"] = attempt
            try:
                summary = fetch_and_store(
                    sym, exch, frequency, prov, db, lookback_days=lookback
                )
            except Exception as e:  # noqa: BLE001 — one symbol must not abort others
                summary = {
                    "fetched": 0, "saved": 0,
                    "errors": [f"unexpected fetch error: {e}"], "warnings": [],
                }
            errors = list(summary.get("errors") or [])
            fetched = int(summary.get("fetched") or 0)
            if not errors and fetched <= 0:
                errors = ["provider returned no usable bars"]
            entry["fetched"] = fetched
            entry["saved"] = int(summary.get("saved") or 0)
            entry["errors"] = errors
            entry["warnings"] = list(summary.get("warnings") or [])
            if not errors:
                entry["status"] = "ok"
                lg.info(
                    "ML fetch %s %s: ok attempt %d/%d fetched=%d saved=%d",
                    sym, exch, attempt, max_attempts, fetched, entry["saved"],
                )
                break
            if attempt < max_attempts:
                nxt = max(spacing, backoff * (2 ** (attempt - 1)))
                lg.warning(
                    "ML fetch %s %s: attempt %d/%d failed (%s); retrying in %.1fs",
                    sym, exch, attempt, max_attempts, "; ".join(errors), nxt,
                )
            else:
                lg.error(
                    "ML fetch %s %s: failed after %d attempts (%s)",
                    sym, exch, attempt, "; ".join(errors),
                )
        report["results"].append(entry)

    failed = [r for r in report["results"] if r["status"] != "ok"]
    ok = [r for r in report["results"] if r["status"] == "ok"]
    report["failed_symbols"] = [r["symbol"] for r in failed]
    for r in failed:
        diag = failure_diagnostic(r["symbol"], r.get("exchange", "NSE"))
        if diag:
            r["failure_diagnostics"] = diag
            report["failure_diagnostics"][r["symbol"]] = diag
    if failed and ok:
        report["status"] = "partial_failure"
    elif failed:
        report["status"] = "failed"
    if profiler is not None and fetch_begin is not None:
        rows_fetched = sum(int(r.get("fetched") or 0) for r in report["results"])
        rows_saved = sum(int(r.get("saved") or 0) for r in report["results"])
        profiler.end(
            fetch_begin,
            rows_in=len(symbols),
            rows_out=rows_fetched,
            row_counts={
                "symbols_requested": len(symbols),
                "symbols_ok": len(ok),
                "symbols_failed": len(failed),
                "rows_fetched": rows_fetched,
                "rows_saved": rows_saved,
                "attempts": sum(int(r.get("attempts") or 0) for r in report["results"]),
            },
        )
    return report


def _analysis_params(cfg: dict[str, Any]) -> dict[str, int]:
    a_cfg = cfg.get("analysis", {}) or {}
    out: dict[str, int] = {}
    for key, default in ANALYSIS_DEFAULTS.items():
        raw = a_cfg.get(key, default)
        try:
            val = int(raw)
        except (TypeError, ValueError):
            val = default
        out[key] = val if val >= 1 else default
    return out


def _json_safe(value: Any) -> Any:
    """Recursively convert numpy/datetime values and reject NaN/Inf in JSON."""
    if isinstance(value, dict):
        return {str(k): _json_safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(v) for v in value]
    if isinstance(value, (np.bool_,)):
        return bool(value)
    if isinstance(value, (np.integer,)):
        return int(value)
    if isinstance(value, (np.floating, float)):
        f = float(value)
        return f if math.isfinite(f) else None
    if value is None or isinstance(value, (str, int, bool)):
        return value
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return str(value)


def _public_settings(settings: dict[str, Any]) -> dict[str, Any]:
    h = settings["target_horizon_days"]
    mt = dict(settings["multiple_testing"])
    return {
        "lookback_days": settings["lookback_days"],
        "benchmark_symbol": settings["benchmark_symbol"],
        "benchmark_exchange": settings["benchmark_exchange"],
        "target_horizon_days": h,
        "min_train_days": settings["min_train_days"],
        "test_days": settings["test_days"],
        "gap_days": settings["gap_days"],
        "effective_gap_days": settings["effective_gap_days"],
        "transaction_cost_pct": settings["transaction_cost_pct"],
        "models": list(settings["models"]),
        "universe": list(settings["universe"]),
        "multiple_testing": mt,
        "frozen_model_path": settings["frozen_model_path"],
        "frozen_metadata_path": settings["frozen_metadata_path"],
        "survivorship_bias_warning": SURVIVORSHIP_BIAS_WARNING,
        "walk_forward": (
            "expanding chronological windows; no random shuffle; train/test gap "
            f">= max(gap_days, horizon) = {settings['effective_gap_days']} bars"
        ),
        "target_definition": (
            f"label=1 when the stock's {h}-day forward close-to-close return "
            f"strictly beats {settings['benchmark_symbol']}'s {h}-day forward return"
        ),
        "cost_note": (
            "Round-trip transaction_cost_pct is deducted from every active long "
            "trade for all ML models, the 6-rule engine, buy-and-hold and Nifty."
        ),
        "strategy_note": (
            "ML and 6-rule strategies are long-or-cash on non-overlapping horizon-"
            "spaced rebalance dates; classifications (accuracy/precision) use all "
            "walk-forward OOS test predictions; significance uses only the "
            "non-overlapping horizon-spaced OOS rows."
        ),
        "multiple_testing_note": (
            "Before a symbol may pass the show-view gate, every evaluated symbol x "
            "model directional-accuracy p-value is corrected across the whole "
            "family using the configured correction and alpha."
        ),
    }


def _insufficient_entry(
    symbol: str,
    exchange: str,
    reason: str,
    *,
    stored_rows: int,
    feature_rows: int = 0,
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "exchange": exchange,
        "status": "insufficient_data",
        "show_ml_view": False,
        "raw_show_ml_view": False,
        "best_model": None,
        "message": NO_ML_EDGE_MESSAGE,
        "detail": reason,
        "data": {
            "stored_rows": stored_rows,
            "feature_rows": feature_rows,
        },
        "models": {},
        "baselines": {},
        "disclaimer": ML_DISCLAIMER,
    }


def _not_frozen_metadata() -> dict[str, Any]:
    return {
        "status": "not_frozen",
        "frozen_on": None,
        "frozen_at": None,
        "message": "No frozen model metadata attached to this report run.",
    }


def run_ml_research(
    cfg: dict[str, Any],
    db_path: str | Path | None = None,
    *,
    now: Any = None,
    include_curves: bool = False,
    freeze_models: bool = False,
    frozen_on: Any = None,
    profiler: PipelineProfiler | None = None,
    write_profile: bool = False,
    profile_path: str | Path | None = None,
) -> dict[str, Any]:
    """Evaluate all stored watchlist + universe symbols vs baselines (OOS).

    Reads stored bars only (never fetches, never invents data). Per symbol the
    feature frame, walk-forward splits, three models, 6-rule engine baseline and
    passive baselines are computed from historical rows. A symbol earns
    ``show_ml_view: true`` only when the best model's net OOS strategy return
    strictly beats all three baselines AND survives the family-wide
    multiple-testing correction over every tested symbol x model combination.
    """
    prof = profiler if profiler is not None else (
        PipelineProfiler() if write_profile else None
    )
    settings = get_ml_settings(cfg)
    db = _resolve_db(cfg, db_path)
    data_cfg = cfg.get("data", {}) or {}
    source = data_cfg.get("default_source") or None
    frequency = str(data_cfg.get("default_frequency", "1d"))
    analysis_params = _analysis_params(cfg)
    strategy_cfg = StrategyConfig.from_app_config(cfg)
    lookback_rows = 10000  # plenty for ~5 years of daily bars

    bench_symbol = settings["benchmark_symbol"]
    bench_exchange = settings["benchmark_exchange"]
    bench_load = (
        prof.begin(
            "fetch", rows_in=1, operation="stored_db_load",
            row_counts={"symbols": 1, "stored_bars": 0},
        )
        if prof is not None else None
    )
    bench_rows = storage.get_bars(
        bench_symbol, bench_exchange, source, frequency, lookback_rows, db
    )
    if prof is not None and bench_load is not None:
        prof.end(
            bench_load,
            rows_in=1,
            rows_out=len(bench_rows),
            row_counts={"symbols": 1, "stored_bars": len(bench_rows)},
        )

    fetch_list = ml_symbols(cfg, settings)
    candidates = [
        item for item in fetch_list
        if not (
            item["symbol"] == bench_symbol
            and item["exchange"] == bench_exchange
        )
    ]

    generated_at = now.isoformat() if hasattr(now, "isoformat") else (
        now if isinstance(now, str) and now else datetime.now(timezone.utc).isoformat()
    )
    report: dict[str, Any] = {
        "generated_at": generated_at,
        "disclaimer": ML_DISCLAIMER,
        "survivorship_bias_warning": SURVIVORSHIP_BIAS_WARNING,
        "warnings": [SURVIVORSHIP_BIAS_WARNING],
        "settings": _public_settings(settings),
        "benchmark": {
            "symbol": bench_symbol,
            "exchange": bench_exchange,
            "stored_rows": len(bench_rows),
            "first_date": str(bench_rows[0]["timestamp"])[:10] if bench_rows else None,
            "last_date": str(bench_rows[-1]["timestamp"])[:10] if bench_rows else None,
        },
        "fetch_failure_diagnostics": {},
        "multiple_testing": None,
        "frozen_forward_test": _not_frozen_metadata(),
        "symbols": {},
    }

    for item in candidates:
        sym, exch = item["symbol"], item["exchange"]
        if not bench_rows:
            entry = _insufficient_entry(
                sym, exch,
                f"benchmark {bench_symbol} ({bench_exchange}) has no stored daily bars; "
                "relative strength and forward relative target cannot be computed",
                stored_rows=0,
            )
            report["symbols"][sym] = entry
            continue
        row_load = (
            prof.begin(
                "fetch", rows_in=1, operation="stored_db_load",
                row_counts={"symbols": 1, "stored_bars": 0},
            )
            if prof is not None else None
        )
        rows = storage.get_bars(sym, exch, source, frequency, lookback_rows, db)
        if prof is not None and row_load is not None:
            prof.end(
                row_load,
                rows_in=1,
                rows_out=len(rows),
                row_counts={"symbols": 1, "stored_bars": len(rows)},
            )
        if not rows:
            report["symbols"][sym] = _insufficient_entry(
                sym, exch, "no stored daily bars — fetch history before evaluating",
                stored_rows=0,
            )
            continue
        try:
            with stage_ctx(
                prof, "feature_build",
                rows_in=len(rows),
                row_counts={"symbols": 1, "feature_rows": 0},
            ) as feat_stage:
                frame = build_feature_frame(
                    rows, bench_rows,
                    horizon_days=settings["target_horizon_days"],
                    **analysis_params,
                )
                feat_stage.rows_out = len(frame)
                feat_stage.row_counts["feature_rows"] = len(frame)
            if frame.empty:
                report["symbols"][sym] = _insufficient_entry(
                    sym, exch,
                    "insufficient aligned history after warm-up indicators and "
                    f"{settings['target_horizon_days']}-day forward labels",
                    stored_rows=len(rows), feature_rows=0,
                )
                continue
            with stage_ctx(
                prof, "walk_forward",
                rows_in=len(frame),
                row_counts={
                    "symbols": 1,
                    "folds": 0,
                    "train_rows": 0,
                    "test_rows": 0,
                },
            ) as wf_stage:
                splits = expanding_walk_forward_splits(
                    len(frame),
                    min_train_size=settings["min_train_days"],
                    test_size=settings["test_days"],
                    gap_days=settings["gap_days"],
                    horizon_days=settings["target_horizon_days"],
                )
                wf_stage.rows_out = sum(int(s.test_size) for s in splits)
                wf_stage.row_counts["folds"] = len(splits)
                wf_stage.row_counts["train_rows"] = sum(
                    int(s.train_size) for s in splits
                )
                wf_stage.row_counts["test_rows"] = wf_stage.rows_out
            if not splits:
                report["symbols"][sym] = _insufficient_entry(
                    sym, exch,
                    f"only {len(frame)} labeled feature rows; not enough for "
                    f"min_train_days={settings['min_train_days']} + "
                    f"effective gap {settings['effective_gap_days']} + test window",
                    stored_rows=len(rows), feature_rows=len(frame),
                )
                continue
            evaluated = evaluate_models_and_baselines(
                frame, splits,
                model_names=settings["models"],
                horizon_days=settings["target_horizon_days"],
                cost_pct=settings["transaction_cost_pct"],
                strategy_cfg=strategy_cfg,
                symbol=sym, exchange=exch,
                analysis_params=analysis_params,
                include_curves=include_curves,
                profiler=prof,
            )
        except ValueError as e:
            report["symbols"][sym] = _insufficient_entry(
                sym, exch, f"ML evaluation could not run: {e}",
                stored_rows=len(rows),
            )
            continue
        except Exception as e:  # noqa: BLE001 — per-symbol isolation
            entry = _insufficient_entry(
                sym, exch, f"unexpected ML evaluation error: {e}",
                stored_rows=len(rows),
            )
            entry["status"] = "error"
            report["symbols"][sym] = entry
            continue

        best_name, best_metrics = select_best_model(
            evaluated["models"], model_order=settings["models"]
        )
        window_robustness = summarize_walk_forward_windows(
            evaluated["fold_results"],
            best_name,
            effective_sample_size=evaluated["effective_sample_size"],
            horizon_days=settings["target_horizon_days"],
        )
        entry = {
            "symbol": sym,
            "exchange": exch,
            "status": "evaluated",
            "show_ml_view": False,
            "raw_show_ml_view": False,
            "best_model": best_name,
            "message": NO_ML_EDGE_MESSAGE,
            "detail": "",
            "data": {
                "stored_rows": len(rows),
                "aligned_feature_rows": len(frame),
                "feature_start_date": str(frame["date"].iloc[0]),
                "feature_end_date": str(frame["date"].iloc[-1]),
                "positive_label_rate": round(float(frame["label"].mean()), 6),
            },
            "walk_forward": {
                "folds": len(splits),
                "min_train_days": settings["min_train_days"],
                "test_days": settings["test_days"],
                "gap_days": settings["gap_days"],
                "effective_gap_days": settings["effective_gap_days"],
                "horizon_days": settings["target_horizon_days"],
                "windows": walk_forward_windows(frame, splits),
            },
            "window_robustness": window_robustness,
            "models": evaluated["models"],
            "baselines": evaluated["baselines"],
            "best_model_metrics": best_metrics,
            "first_test_date": evaluated["first_test_date"],
            "last_test_date": evaluated["last_test_date"],
            "rebalance_periods": evaluated["rebalance_periods"],
            "disclaimer": ML_DISCLAIMER,
        }
        if not include_curves:
            for metrics in list(entry["models"].values()) + list(entry["baselines"].values()):
                metrics.pop("equity_curve", None)
        report["symbols"][sym] = entry

    symbols = report["symbols"]
    gate_begin = (
        prof.begin(
            "evaluation",
            rows_in=1,
            operation="multiple_testing_and_summary",
            row_counts={"multiple_testing_tests": 0, "symbols_evaluated": 0},
        )
        if prof is not None else None
    )
    # Family-wide correction across every tested symbol x model combination,
    # applied BEFORE a symbol may pass the show-view gate.
    mt_cfg = settings["multiple_testing"]
    control = apply_multiple_testing_gate(
        symbols,
        model_order=settings["models"],
        method=mt_cfg["correction"],
        alpha=mt_cfg["alpha"],
    )
    report["multiple_testing"] = control
    for sym, entry in symbols.items():
        if entry.get("status") != "evaluated":
            diag = failure_diagnostic(sym, entry.get("exchange", "NSE"))
            if diag:
                entry["failure_diagnostics"] = diag
                report["fetch_failure_diagnostics"][sym] = diag
            continue
        mt = entry.get("multiple_testing") or {}
        raw_pass = bool(mt.get("raw_gate_pass"))
        corrected_pass = bool(mt.get("corrected_gate_pass"))
        entry["show_ml_view"] = corrected_pass
        entry["raw_show_ml_view"] = raw_pass
        best_name = entry.get("best_model")
        best_metrics = entry.get("best_model_metrics") or {}
        if corrected_pass:
            entry["message"] = (
                "Best model beat all OOS baselines and multiple-testing correction "
                "in this research run."
            )
            entry["detail"] = (
                f"{best_name} net OOS return after costs "
                f"({float(best_metrics.get('return_pct', 0.0)):.3f}%) strictly exceeded "
                "the 6-rule engine, buy-and-hold and Nifty baselines; directional "
                f"accuracy p-value survived {mt.get('method')} correction "
                f"(raw p={mt.get('best_model_p_value_raw'):.6g}, adjusted "
                f"p={mt.get('best_model_p_value_adjusted'):.6g}, alpha={mt.get('alpha')}, "
                f"{mt.get('family_size')} symbol x model tests)."
            )
        elif raw_pass:
            entry["message"] = NO_ML_EDGE_MESSAGE
            entry["detail"] = (
                "Best model's net OOS return beat the 6-rule engine, buy-and-hold and "
                "Nifty after costs, but it did not survive the "
                f"{mt.get('method')} multiple-testing correction across "
                f"{mt.get('family_size')} symbol x model combinations "
                f"(raw p={mt.get('best_model_p_value_raw'):.6g}, adjusted "
                f"p={mt.get('best_model_p_value_adjusted'):.6g} > alpha="
                f"{mt.get('alpha')}); no ML view is shown."
            )
        else:
            entry["message"] = NO_ML_EDGE_MESSAGE
            entry["detail"] = (
                "Best model did not strictly beat every OOS baseline after costs; "
                "no ML view is shown for this symbol."
            )

    evaluated_syms = [s for s, e in symbols.items() if e.get("status") == "evaluated"]
    with_edge = [s for s in evaluated_syms if symbols[s].get("show_ml_view")]
    raw_with_edge = [s for s in evaluated_syms if symbols[s].get("raw_show_ml_view")]
    withheld = [s for s in raw_with_edge if s not in with_edge]
    without_edge = [s for s in evaluated_syms if not symbols[s].get("show_ml_view")]
    insufficient = [s for s, e in symbols.items() if e.get("status") != "evaluated"]
    model_counts: dict[str, int] = {}
    for s in evaluated_syms:
        best = symbols[s].get("best_model")
        if best:
            model_counts[best] = model_counts.get(best, 0) + 1
    report["summary"] = {
        "symbols_total": len(candidates),
        "evaluated_symbols": len(evaluated_syms),
        "symbols_with_ml_edge": with_edge,
        "symbols_with_ml_edge_raw": raw_with_edge,
        "symbols_withheld_after_correction": withheld,
        "symbols_without_ml_edge": without_edge,
        "insufficient_or_error_symbols": insufficient,
        "best_model_counts": model_counts,
        "combinations_tested": control["combinations_tested"],
        "multiple_testing": {
            "method": control["method"],
            "alpha": control["alpha"],
            "combinations_tested": control["combinations_tested"],
            "raw_passing_count": control["raw_passing_count"],
            "corrected_passing_count": control["corrected_passing_count"],
            "raw_passing_symbols": control["raw_passing_symbols"],
            "corrected_passing_symbols": control["corrected_passing_symbols"],
        },
        "survivorship_bias_warning": SURVIVORSHIP_BIAS_WARNING,
        "no_edge_message": NO_ML_EDGE_MESSAGE,
        "message": (
            NO_ML_EDGE_MESSAGE if not with_edge else
            f"{len(with_edge)} of {len(evaluated_syms)} evaluated symbol(s) beat all "
            f"OOS baselines and the {control['method']} correction "
            f"(alpha={control['alpha']}, {control['combinations_tested']} tests); "
            f"others show '{NO_ML_EDGE_MESSAGE}'."
        ),
    }

    if prof is not None and gate_begin is not None:
        prof.end(
            gate_begin,
            rows_in=len(symbols),
            rows_out=len(evaluated_syms),
            row_counts={
                "multiple_testing_tests": int(control["combinations_tested"]),
                "symbols_evaluated": len(evaluated_syms),
            },
        )

    if freeze_models:
        from src.ml.frozen import freeze_trained_models
        report["frozen_forward_test"] = freeze_trained_models(
            cfg, db, report=report, frozen_on=frozen_on
        )
    if write_profile and prof is not None:
        write_pipeline_profile(prof, cfg=cfg, path=profile_path)
    return report


def write_ml_report(
    report: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    """Write a strict JSON (no NaN/Inf) model comparison report."""
    out_path = Path(path) if path is not None else resolve_report_path(cfg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_json_safe(report), indent=2, allow_nan=False) + "\n"
    out_path.write_text(text, encoding="utf-8")
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Research-only ML pipeline: fetch 5y history and write OOS model report."
    )
    parser.add_argument("--fetch", action="store_true", help="fetch ~5y history for watchlist+universe+benchmark")
    parser.add_argument("--report", action="store_true", help="run walk-forward comparison and write JSON report")
    parser.add_argument(
        "--freeze", action="store_true",
        help="save trained models and freeze date (default with --report unless --no-freeze)",
    )
    parser.add_argument(
        "--no-freeze", action="store_true",
        help="skip saving frozen models with --report",
    )
    parser.add_argument(
        "--frozen-on", default=None,
        help="YYYY-MM-DD training cutoff/freeze date (default: latest stored session)",
    )
    parser.add_argument("--config", default=None, help="path to config.yaml")
    parser.add_argument("--db", default=None, help="path to SQLite DB (default: config/env)")
    args = parser.parse_args(argv)
    if not args.fetch and not args.report and not args.freeze:
        parser.error("choose --fetch, --report and/or --freeze")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    cfg = load_config(args.config)
    db = _resolve_db(cfg, args.db)
    profiler = PipelineProfiler() if (args.fetch or args.report) else None

    if args.fetch:
        fetched = fetch_ml_history(cfg, db, profiler=profiler)
        print(json.dumps(_json_safe({
            "status": fetched["status"],
            "provider": fetched["provider"],
            "lookback_days": fetched["lookback_days"],
            "spacing_seconds": fetched["spacing_seconds"],
            "max_attempts": fetched["max_attempts"],
            "result_count": len(fetched["results"]),
            "failed_symbols": fetched["failed_symbols"],
            "failure_diagnostics": fetched.get("failure_diagnostics", {}),
            "warnings": fetched["warnings"],
            "profile_path": (
                str(resolve_profile_path(cfg)) if profiler is not None else None
            ),
        }), indent=2))
        if not args.report and profiler is not None:
            write_pipeline_profile(profiler, cfg=cfg)

    if args.report:
        should_freeze = not args.no_freeze
        report = run_ml_research(
            cfg, db, freeze_models=should_freeze, frozen_on=args.frozen_on,
            profiler=profiler, write_profile=True,
        )
        out_path = write_ml_report(report, cfg=cfg)
        print(json.dumps(_json_safe({
            "report_path": str(out_path),
            "profile_path": str(resolve_profile_path(cfg)),
            "generated_at": report["generated_at"],
            "summary": report["summary"],
            "frozen_forward_test": report.get("frozen_forward_test"),
        }), indent=2))
    elif args.freeze:
        from src.ml.frozen import freeze_trained_models
        from src.ml.report import load_ml_report
        loaded = load_ml_report(cfg)
        if not loaded:
            parser.error("--freeze requires an existing report; run --report first")
        loaded["frozen_forward_test"] = freeze_trained_models(
            cfg, db, report=loaded, frozen_on=args.frozen_on
        )
        out_path = write_ml_report(loaded, cfg=cfg)
        print(json.dumps(_json_safe({
            "report_path": str(out_path),
            "frozen_forward_test": loaded["frozen_forward_test"],
        }), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
