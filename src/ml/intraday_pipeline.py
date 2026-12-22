"""5-minute intraday research track: Parquet load, session-safe features,
purged walk-forward validation, cost drag and family-wide correction.

Research/analysis only: no orders, broker, live-trading code, SQLite schema
change or existing API/report contract change. The track uses the first five
watchlist symbols, 5m bars fetched within the provider's verified 60-day
window, and stores them as partitioned Parquet under the gitignored ``data/``
directory. Reuses ``expanding_walk_forward_splits`` (purge gap sized to the
target horizon), ``fit_predict``, ``classification_metrics``,
``non_overlapping_accuracy`` and the configured p-value correction.
"""
from __future__ import annotations

import argparse
import json
import logging
import math
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from src.ml.constants import ML_DISCLAIMER
from src.ml.hardening import (
    non_overlapping_accuracy,
    multiple_testing_control,
    summarize_walk_forward_windows,
)
from src.ml.intraday_config import (
    INTRADAY_FREQUENCY,
    INTRADAY_MAX_LOOKBACK_DAYS,
    get_intraday_settings,
    intraday_watchlist_symbols,
    resolve_intraday_parquet_dir,
    resolve_intraday_report_path,
)
from src.ml.intraday_costs import simulate_intraday_strategy
from src.ml.intraday_features import (
    DEFAULT_INTRADAY_HORIZON_BARS,
    INTRADAY_FEATURE_COLUMNS,
    INTRADAY_FEATURE_DESCRIPTIONS,
    build_intraday_feature_frame,
)
from src.ml.intraday_fetch import display_path, fetch_intraday_history
from src.ml.intraday_store import load_intraday_bars
from src.ml.models import fit_predict
from src.ml.profiling import (
    INTRADAY_STAGES,
    PipelineProfiler,
    resolve_profile_path,
    stage_ctx,
    write_pipeline_profile,
)
from src.ml.validation import (
    classification_metrics,
    expanding_walk_forward_splits,
    rebalance_schedule,
    select_best_model,
)

ROOT = Path(__file__).resolve().parent.parent.parent
LOGGER_NAME = "mystockbot.ml.intraday"
logger = logging.getLogger(LOGGER_NAME)

INTRADAY_DISCLAIMER = (
    ML_DISCLAIMER
    + " 5-minute intraday research is an analysis-only experiment; no orders are placed."
)
INTRADAY_BASELINE_KEYS: tuple[str, ...] = ("always_long", "cash")


def _json_safe(value: Any) -> Any:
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


def _split_windows(frame: pd.DataFrame, splits: list[Any]) -> list[dict[str, Any]]:
    out = []
    for s in splits:
        out.append({
            "fold": s.fold,
            "train_start_timestamp": str(frame["timestamp"].iloc[s.train_start]),
            "train_end_timestamp": str(frame["timestamp"].iloc[s.train_end - 1]),
            "test_start_timestamp": str(frame["timestamp"].iloc[s.test_start]),
            "test_end_timestamp": str(frame["timestamp"].iloc[s.test_end - 1]),
            "train_size": s.train_size,
            "gap_size": s.gap_size,
            "test_size": s.test_size,
        })
    return out


def _beats_all_intraday_baselines(
    metrics: dict[str, Any] | None,
    baselines: dict[str, dict[str, Any]] | None,
) -> bool:
    if not metrics or not isinstance(baselines, dict):
        return False
    try:
        ret = float(metrics.get("return_pct"))
    except (TypeError, ValueError):
        return False
    if not math.isfinite(ret):
        return False
    for key in INTRADAY_BASELINE_KEYS:
        base = baselines.get(key)
        if not isinstance(base, dict) or "return_pct" not in base:
            return False
        try:
            base_ret = float(base["return_pct"])
        except (TypeError, ValueError):
            return False
        if not math.isfinite(base_ret) or not (ret > base_ret):
            return False
    return True


def intraday_walk_forward_splits(
    n_rows: int,
    settings: dict[str, Any],
) -> list[Any]:
    """Reuse the daily purged walk-forward splitter on 5m feature rows.

    The target horizon is expressed in bars. ``expanding_walk_forward_splits``
    enforces an effective gap of ``max(gap_days, horizon_days)``, so the last
    training target cannot overlap the first test row's period.
    """
    return expanding_walk_forward_splits(
        int(n_rows),
        min_train_size=int(settings["min_train_bars"]),
        test_size=int(settings["test_bars"]),
        gap_days=int(settings["gap_bars"]),
        horizon_days=int(settings["target_horizon_bars"]),
    )


def _insufficient_intraday_entry(
    symbol: str,
    exchange: str,
    detail: str,
    *,
    bars_rows: int = 0,
    feature_rows: int = 0,
) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "exchange": exchange,
        "status": "insufficient_data",
        "best_model": None,
        "detail": detail,
        "data": {
            "bars_rows": int(bars_rows),
            "feature_rows": int(feature_rows),
            "feature_columns": list(INTRADAY_FEATURE_COLUMNS),
        },
        "message": "Insufficient 5m data for the configured intraday walk-forward.",
        "disclaimer": INTRADAY_DISCLAIMER,
    }


def evaluate_intraday_symbol(
    symbol: str,
    exchange: str,
    bars: pd.DataFrame,
    settings: dict[str, Any],
    *,
    profiler: PipelineProfiler | None = None,
    include_curves: bool = False,
) -> dict[str, Any]:
    """Build 5m session-safe features and evaluate one symbol OOS."""
    sym = symbol.strip().upper()
    horizon = int(settings["target_horizon_bars"])
    feature_cols = list(INTRADAY_FEATURE_COLUMNS)
    bars_rows = int(len(bars))
    sessions = int(bars["session_date_ist"].nunique()) if (
        bars_rows and "session_date_ist" in bars.columns
    ) else 0

    with stage_ctx(
        profiler, "feature_build",
        rows_in=bars_rows,
        operation=f"feature_build_5m:{sym}",
        row_counts={"symbols": 1, "bars_rows": bars_rows, "sessions": sessions},
    ) as feat_stage:
        frame = build_intraday_feature_frame(bars, horizon_bars=horizon)
        feat_stage.rows_out = int(len(frame))
        feat_stage.row_counts["feature_rows"] = int(len(frame))
    if frame.empty:
        return _insufficient_intraday_entry(
            sym, exchange,
            "insufficient intraday history after session-boundary warm-up and "
            f"{horizon}-bar target windows",
            bars_rows=bars_rows,
        )

    with stage_ctx(
        profiler, "walk_forward",
        rows_in=len(frame),
        operation=f"walk_forward_5m:{sym}",
        row_counts={"symbols": 1, "folds": 0, "train_rows": 0, "test_rows": 0},
    ) as wf_stage:
        splits = intraday_walk_forward_splits(len(frame), settings)
        wf_stage.rows_out = sum(int(s.test_size) for s in splits)
        wf_stage.row_counts["folds"] = len(splits)
        wf_stage.row_counts["train_rows"] = sum(int(s.train_size) for s in splits)
        wf_stage.row_counts["test_rows"] = wf_stage.rows_out
    if not splits:
        return _insufficient_intraday_entry(
            sym, exchange,
            f"only {len(frame)} labeled 5m feature rows; not enough for "
            f"min_train_bars={settings['min_train_bars']} + effective gap "
            f"{settings['effective_gap_bars']} + test_bars={settings['test_bars']}",
            bars_rows=bars_rows, feature_rows=len(frame),
        )

    x = frame[feature_cols].to_numpy(dtype=float)
    y = frame["label"].to_numpy(dtype=int)
    test_positions = np.concatenate(
        [np.arange(s.test_start, s.test_end, dtype=int) for s in splits]
    )
    models_cfg = list(settings["models"])
    model_predictions: dict[str, np.ndarray] = {}
    for name in models_cfg:
        preds = np.full(len(frame), -1, dtype=int)
        for split in splits:
            x_train = x[split.train_start:split.train_end]
            y_train = y[split.train_start:split.train_end]
            x_test = x[split.test_start:split.test_end]
            with stage_ctx(
                profiler, "training",
                rows_in=len(x_train), rows_out=len(x_test),
                row_counts={
                    "model_fits": 1,
                    "train_rows": len(x_train),
                    "test_rows": len(x_test),
                },
                operation=f"fold_fit:{name}",
                trace_python=False,
            ):
                preds[split.test_start:split.test_end] = fit_predict(
                    name, x_train, y_train, x_test
                )
        if np.any(preds[test_positions] < 0):
            raise ValueError(f"unpredicted OOS rows for {name}")
        model_predictions[name] = preds

    first_test = int(splits[0].test_start)
    test_set = set(int(p) for p in test_positions)
    schedule = [
        int(p) for p in rebalance_schedule(len(frame), first_test, horizon)
        if int(p) in test_set
    ]
    if not schedule:
        raise ValueError("no non-overlapping OOS schedule rows available")

    cost_cfg = settings["costs"]
    models: dict[str, dict[str, Any]] = {}
    for name, preds in model_predictions.items():
        with stage_ctx(
            profiler, "evaluation",
            rows_in=len(test_positions), rows_out=len(schedule),
            row_counts={
                "models_evaluated": 1,
                "oos_rows": len(test_positions),
                "rebalance_periods": len(schedule),
            },
            operation=f"model_metrics:{name}",
        ):
            cls = classification_metrics(y[test_positions], preds[test_positions])
            signals = {pos: bool(preds[pos] == 1) for pos in schedule}
            metrics = simulate_intraday_strategy(
                frame, signals, horizon, cost_cfg, schedule=schedule,
                include_curve=include_curves,
            )
            metrics.update(cls)
            effective = non_overlapping_accuracy(y, preds, schedule)
            metrics.update(effective)
            metrics.update({
                "model": name,
                "folds": len(splits),
                "long_signals_in_schedule": int(sum(signals.values())),
            })
            models[name] = metrics

    with stage_ctx(
        profiler, "evaluation",
        rows_in=len(schedule), rows_out=len(schedule),
        row_counts={"baseline_evaluations": 2, "rebalance_periods": len(schedule)},
        operation="baselines",
    ):
        always_long_signals = {pos: True for pos in schedule}
        always_long = simulate_intraday_strategy(
            frame, always_long_signals, horizon, cost_cfg, schedule=schedule,
            include_curve=include_curves,
        )
        always_long.update({
            "label": "Always long (same costs every period)",
            "trades": len(schedule),
        })
        cash = simulate_intraday_strategy(
            frame, {pos: False for pos in schedule}, horizon, cost_cfg,
            schedule=schedule, include_curve=include_curves,
        )
        cash["label"] = "Cash (no trades)"
        baselines = {"always_long": always_long, "cash": cash}

    fold_results: list[dict[str, Any]] = []
    with stage_ctx(
        profiler, "evaluation",
        rows_in=len(splits), row_counts={"folds_evaluated": len(splits)},
        operation="fold_robustness",
    ) as fold_stage:
        for split in splits:
            fold_schedule = [
                int(p) for p in rebalance_schedule(split.test_end, split.test_start, horizon)
                if split.test_start <= int(p) < split.test_end
            ]
            if not fold_schedule:
                continue
            fold_stage.rows_out += len(fold_schedule)
            fold_model_returns = {}
            for name, preds in model_predictions.items():
                fold_signals = {p: bool(preds[p] == 1) for p in fold_schedule}
                fold_metrics = simulate_intraday_strategy(
                    frame, fold_signals, horizon, cost_cfg,
                    schedule=fold_schedule, include_curve=False,
                )
                fold_model_returns[name] = float(fold_metrics["return_pct"])
            fold_always = simulate_intraday_strategy(
                frame, {p: True for p in fold_schedule}, horizon, cost_cfg,
                schedule=fold_schedule, include_curve=False,
            )
            fold_cash = simulate_intraday_strategy(
                frame, {p: False for p in fold_schedule}, horizon, cost_cfg,
                schedule=fold_schedule, include_curve=False,
            )
            fold_results.append({
                "fold": split.fold,
                "test_start_date": str(frame["timestamp"].iloc[split.test_start]),
                "test_end_date": str(frame["timestamp"].iloc[split.test_end - 1]),
                "rebalance_periods": len(fold_schedule),
                "models_return_pct": fold_model_returns,
                "baselines_return_pct": {
                    "always_long": float(fold_always["return_pct"]),
                    "cash": float(fold_cash["return_pct"]),
                },
            })

    best_name, best_metrics = select_best_model(models, model_order=models_cfg)
    window_robustness = summarize_walk_forward_windows(
        fold_results, best_name,
        effective_sample_size=len(schedule),
        horizon_days=horizon,
        baseline_keys=INTRADAY_BASELINE_KEYS,
    )
    window_robustness["effective_sample_size_definition"] = (
        "non-overlapping horizon-spaced OOS periods; overlapping "
        f"{horizon}-bar targets are not counted as independent samples"
    )

    entry = {
        "symbol": sym,
        "exchange": exchange,
        "status": "evaluated",
        "best_model": best_name,
        "best_model_metrics": best_metrics,
        "message": "Intraday research evaluated; gate applied after all symbols.",
        "data": {
            "bars_rows": bars_rows,
            "sessions": sessions,
            "first_timestamp": str(bars["timestamp_utc"].min()) if bars_rows else None,
            "last_timestamp": str(bars["timestamp_utc"].max()) if bars_rows else None,
            "feature_rows": int(len(frame)),
            "first_feature_timestamp": str(frame["timestamp"].iloc[0]),
            "last_feature_timestamp": str(frame["timestamp"].iloc[-1]),
            "positive_label_rate": round(float(frame["label"].mean()), 6),
            "feature_columns": feature_cols,
        },
        "walk_forward": {
            "folds": len(splits),
            "min_train_bars": int(settings["min_train_bars"]),
            "test_bars": int(settings["test_bars"]),
            "gap_bars": int(settings["gap_bars"]),
            "effective_gap_bars": int(settings["effective_gap_bars"]),
            "target_horizon_bars": horizon,
            "effective_sample_size": len(schedule),
            "windows": _split_windows(frame, splits),
        },
        "models": models,
        "baselines": baselines,
        "fold_results": fold_results,
        "window_robustness": window_robustness,
        "first_test_timestamp": str(frame["timestamp"].iloc[int(test_positions[0])]),
        "last_test_timestamp": str(frame["timestamp"].iloc[int(test_positions[-1])]),
        "rebalance_periods": len(schedule),
        "disclaimer": INTRADAY_DISCLAIMER,
    }
    if not include_curves:
        for metrics in list(entry["models"].values()) + list(entry["baselines"].values()):
            metrics.pop("equity_curve", None)
    return entry


def _apply_intraday_multiple_testing(
    symbols: dict[str, dict[str, Any]],
    settings: dict[str, Any],
) -> dict[str, Any]:
    method = str(settings["multiple_testing"]["correction"])
    alpha = float(settings["multiple_testing"]["alpha"])
    model_order = list(settings["models"])
    combos: list[dict[str, Any]] = []
    best_by_symbol: dict[str, str | None] = {}
    for sym, entry in symbols.items():
        if not isinstance(entry, dict) or entry.get("status") != "evaluated":
            continue
        models = entry.get("models") or {}
        if not isinstance(models, dict) or not models:
            best_by_symbol[sym] = None
            continue
        ordered = [n for n in model_order if n in models]
        ordered += [n for n in models if n not in ordered]
        best_name = entry.get("best_model")
        if best_name not in models:
            best_name = sorted(
                ordered,
                key=lambda n: (-float(models[n].get("return_pct", 0.0)), ordered.index(n)),
            )[0]
        best_by_symbol[sym] = best_name
        for name in ordered:
            metrics = models[name]
            p_raw = float(metrics.get("p_value_raw", 1.0))
            combos.append({
                "symbol": sym,
                "model": name,
                "is_best_model": bool(name == best_name),
                "return_pct": metrics.get("return_pct"),
                "gross_return_pct": metrics.get("gross_return_pct"),
                "cost_drag_pct": metrics.get("cost_drag_pct"),
                "oos_accuracy": metrics.get("oos_accuracy"),
                "effective_sample_size": metrics.get("effective_sample_size"),
                "effective_correct": metrics.get("effective_correct"),
                "p_value_raw": p_raw,
                "raw_beats_all_baselines": _beats_all_intraday_baselines(
                    metrics, entry.get("baselines")
                ),
            })
    control = multiple_testing_control(
        [c["p_value_raw"] for c in combos], method=method, alpha=alpha
    )
    adjusted = control["adjusted_p_values"]
    for combo, q in zip(combos, adjusted):
        sym = combo["symbol"]
        entry = symbols[sym]
        name = combo["model"]
        best_name = best_by_symbol.get(sym)
        significant = bool(q <= alpha)
        combo["p_value_adjusted"] = float(q)
        combo["p_value_corrected"] = float(q)
        combo["significant_after_correction"] = significant
        raw_symbol_gate = bool(
            combo["is_best_model"] and combo["raw_beats_all_baselines"]
        )
        corrected = bool(raw_symbol_gate and significant)
        combo["raw_symbol_gate_pass"] = raw_symbol_gate
        combo["corrected_symbol_gate_pass"] = corrected
        combo["raw_result"] = "pass" if raw_symbol_gate else "fail"
        combo["corrected_result"] = "pass" if corrected else "fail"
        metrics = entry["models"][name]
        metrics["p_value_adjusted"] = float(q)
        metrics["p_value_corrected"] = float(q)
        metrics["significant_after_correction"] = significant

    raw_passing: list[str] = []
    corrected_passing: list[str] = []
    for sym, entry in symbols.items():
        if not isinstance(entry, dict) or entry.get("status") != "evaluated":
            continue
        best_name = best_by_symbol.get(sym)
        models = entry.get("models") if isinstance(entry.get("models"), dict) else {}
        best_metrics = models.get(best_name) if best_name else None
        raw_beats = _beats_all_intraday_baselines(best_metrics, entry.get("baselines"))
        if best_metrics is None:
            best_p_raw = 1.0
            best_p_adj = 1.0
            significant = False
        else:
            best_p_raw = float(best_metrics.get("p_value_raw", 1.0))
            best_p_adj = float(best_metrics.get("p_value_adjusted", 1.0))
            significant = bool(best_metrics.get("significant_after_correction", False))
        corrected = bool(raw_beats and significant)
        if raw_beats:
            raw_passing.append(sym)
        if corrected:
            corrected_passing.append(sym)
        entry["raw_gate_pass"] = raw_beats
        entry["corrected_gate_pass"] = corrected
        entry["show_intraday_view"] = corrected
        entry["multiple_testing"] = {
            "method": control["method"],
            "correction": control["method"],
            "alpha": alpha,
            "family_size": len(combos),
            "raw_gate_pass": raw_beats,
            "corrected_gate_pass": corrected,
            "best_model": best_name,
            "best_model_p_value_raw": best_p_raw,
            "best_model_p_value_adjusted": best_p_adj,
            "significant_after_correction": significant,
            "raw": {
                "gate_pass": raw_beats,
                "best_model": best_name,
                "p_value_raw": best_p_raw,
            },
            "corrected": {
                "gate_pass": corrected,
                "best_model": best_name,
                "p_value_adjusted": best_p_adj,
                "significant_after_correction": significant,
            },
        }
        if corrected:
            entry["message"] = (
                "Best intraday model beat both baselines after costs and survived "
                f"{control['method']} correction."
            )
        elif raw_beats:
            entry["message"] = (
                "Best intraday model beat both baselines after costs but did not "
                f"survive {control['method']} correction across {len(combos)} tests."
            )
        else:
            entry["message"] = (
                "No intraday model beat both baselines after costs; no intraday edge claimed."
            )
    return {
        "method": control["method"],
        "correction": control["method"],
        "alpha": alpha,
        "family": "symbol x model",
        "family_definition": "all evaluated intraday symbol x model combinations",
        "test": (
            "one-sided exact binomial test of non-overlapping same-session OOS "
            "directional accuracy > 0.5; overlapping horizon-spaced rows excluded"
        ),
        "combinations_tested": len(combos),
        "n_tests": len(combos),
        "raw_passing_symbols": raw_passing,
        "corrected_passing_symbols": corrected_passing,
        "raw_passing_count": len(raw_passing),
        "corrected_passing_count": len(corrected_passing),
        "withheld_after_correction": [s for s in raw_passing if s not in corrected_passing],
        "results": combos,
    }


def run_intraday_research(
    cfg: dict[str, Any],
    *,
    parquet_dir: str | Path | None = None,
    profiler: PipelineProfiler | None = None,
    write_profile: bool = False,
    profile_path: str | Path | None = None,
    write_report: bool = False,
    report_path: str | Path | None = None,
    generated_at: str | None = None,
    fetch_report: dict[str, Any] | None = None,
    include_curves: bool = False,
) -> dict[str, Any]:
    """Load stored 5m Parquet bars, evaluate watchlist symbols, apply gate."""
    settings = get_intraday_settings(cfg)
    root = Path(parquet_dir) if parquet_dir is not None else resolve_intraday_parquet_dir(cfg)
    prof = profiler if profiler is not None else PipelineProfiler(
        stage_order=INTRADAY_STAGES, track="intraday_5m"
    )
    symbols_cfg = intraday_watchlist_symbols(cfg, settings)
    generated = generated_at or datetime.now(timezone.utc).isoformat()
    report: dict[str, Any] = {
        "schema_version": 1,
        "generated_at": generated,
        "disclaimer": INTRADAY_DISCLAIMER,
        "provider": {
            "name": str((cfg.get("data") or {}).get("provider", "yahoo")),
            "frequency": INTRADAY_FREQUENCY,
            "lookback_days": int(settings["lookback_days"]),
            "verified_max_lookback_days": INTRADAY_MAX_LOOKBACK_DAYS,
            "provider_limit_note": (
                "Queried Yahoo chart API 2026-12-22: 5m window must be within last "
                "60 days; 61-day request returned HTTP 422."
            ),
        },
        "settings": {
            "frequency": settings["frequency"],
            "lookback_days": settings["lookback_days"],
            "symbols": symbols_cfg,
            "target_horizon_bars": settings["target_horizon_bars"],
            "min_train_bars": settings["min_train_bars"],
            "test_bars": settings["test_bars"],
            "gap_bars": settings["gap_bars"],
            "effective_gap_bars": settings["effective_gap_bars"],
            "models": list(settings["models"]),
            "costs": dict(settings["costs"]),
            "multiple_testing": dict(settings["multiple_testing"]),
            "feature_columns": list(INTRADAY_FEATURE_COLUMNS),
            "feature_descriptions": dict(INTRADAY_FEATURE_DESCRIPTIONS),
            "target_definition": (
                f"label=1 when next-{settings['target_horizon_bars']}-bar same-session "
                "close-to-close return > 0; rows without a full same-session horizon dropped"
            ),
            "walk_forward_note": (
                "Chronological expanding folds; effective purge gap = "
                f"max(gap_bars, target_horizon_bars) = {settings['effective_gap_bars']} "
                "feature rows; no random shuffle; features/targets never cross sessions"
            ),
            "cost_model_note": (
                "Per active long trade: brokerage flat+pct on entry and exit, STT on "
                "sell turnover only, slippage bps per side on entry and exit; fixed "
                "configured notional; costs deducted from each active period's return; "
                "cash periods cost zero."
            ),
        },
        "data_source": {
            "format": "Parquet partitioned by frequency, symbol and month",
            "parquet_dir": display_path(root),
            "sqlite_schema_touched": False,
        },
        "fetch": fetch_report,
        "symbols": {},
        "multiple_testing": None,
    }
    if not symbols_cfg:
        report["summary"] = {
            "symbols_requested": 0,
            "evaluated_symbols": 0,
            "symbols_with_intraday_edge": [],
            "combinations_tested": 0,
        }
        report["multiple_testing"] = _apply_intraday_multiple_testing({}, settings)
        prof.metadata.update({
            "frequency": INTRADAY_FREQUENCY,
            "symbols_requested": 0,
            "evaluated_symbols": 0,
        })
        if write_profile:
            write_pipeline_profile(prof, cfg=cfg, path=profile_path)
        if write_report:
            write_intraday_report(report, cfg=cfg, path=report_path)
        return report

    for item in symbols_cfg:
        sym, exch = item["symbol"], item["exchange"]
        with stage_ctx(
            prof, "fetch",
            rows_in=1,
            operation="parquet_load",
            row_counts={"symbols": 1, "bars_rows": 0},
        ) as load_stage:
            try:
                bars = load_intraday_bars(root, symbol=sym, frequency=INTRADAY_FREQUENCY)
            except Exception as e:  # noqa: BLE001 — per-symbol isolation
                report["symbols"][sym] = _insufficient_intraday_entry(
                    sym, exch, f"failed to load Parquet bars: {e}"
                )
                load_stage.row_counts["bars_rows"] = 0
                continue
            if bars.empty:
                load_stage.row_counts["bars_rows"] = 0
                report["symbols"][sym] = _insufficient_intraday_entry(
                    sym, exch,
                    "no stored 5m Parquet bars for this symbol — run "
                    "`python -m src.ml.intraday_pipeline --fetch` first",
                )
                continue
            bars = bars[bars["exchange"] == exch] if "exchange" in bars.columns else bars
            if bars.empty:
                load_stage.row_counts["bars_rows"] = 0
                report["symbols"][sym] = _insufficient_intraday_entry(
                    sym, exch, "stored 5m bars exist only for a different exchange"
                )
                continue
            load_stage.rows_out = int(len(bars))
            load_stage.row_counts["bars_rows"] = int(len(bars))
        try:
            entry = evaluate_intraday_symbol(
                sym, exch, bars, settings, profiler=prof,
                include_curves=include_curves,
            )
        except ValueError as e:
            entry = _insufficient_intraday_entry(
                sym, exch, f"intraday evaluation could not run: {e}",
                bars_rows=len(bars),
            )
        except Exception as e:  # noqa: BLE001
            entry = _insufficient_intraday_entry(
                sym, exch, f"unexpected intraday evaluation error: {e}",
                bars_rows=len(bars),
            )
            entry["status"] = "error"
        report["symbols"][sym] = entry

    with stage_ctx(
        prof, "evaluation",
        rows_in=len(symbols_cfg),
        operation="multiple_testing_and_summary",
        row_counts={"multiple_testing_tests": 0},
    ) as gate_stage:
        control = _apply_intraday_multiple_testing(report["symbols"], settings)
        gate_stage.rows_out = int(control["combinations_tested"])
        gate_stage.row_counts["multiple_testing_tests"] = int(control["combinations_tested"])
    report["multiple_testing"] = control

    evaluated = [
        s for s, e in report["symbols"].items()
        if isinstance(e, dict) and e.get("status") == "evaluated"
    ]
    with_edge = [
        s for s in evaluated
        if report["symbols"][s].get("corrected_gate_pass")
    ]
    raw_with_edge = [
        s for s in evaluated
        if report["symbols"][s].get("raw_gate_pass")
    ]
    insufficient = [
        s for s, e in report["symbols"].items() if e.get("status") != "evaluated"
    ]
    aggregate: dict[str, dict[str, Any]] = {}
    for model_name in settings["models"]:
        entries = [
            report["symbols"][s]["models"][model_name]
            for s in evaluated
            if model_name in report["symbols"][s].get("models", {})
        ]
        if not entries:
            aggregate[model_name] = {"symbols": 0}
            continue
        aggregate[model_name] = {
            "symbols": len(entries),
            "mean_oos_accuracy": round(float(np.mean([m["oos_accuracy"] for m in entries])), 6),
            "mean_return_pct": round(float(np.mean([m["return_pct"] for m in entries])), 6),
            "mean_gross_return_pct": round(
                float(np.mean([m["gross_return_pct"] for m in entries])), 6
            ),
            "mean_cost_drag_pct": round(
                float(np.mean([m["cost_drag_pct"] for m in entries])), 6
            ),
            "total_trades": int(sum(int(m["trades"]) for m in entries)),
            "total_turnover_inr": round(float(sum(float(m["turnover_inr"]) for m in entries)), 2),
            "mean_effective_sample_size": round(
                float(np.mean([m["effective_sample_size"] for m in entries])), 2
            ),
        }
    report["summary"] = {
        "symbols_requested": len(symbols_cfg),
        "evaluated_symbols": len(evaluated),
        "insufficient_or_error_symbols": insufficient,
        "symbols_with_intraday_edge_raw": raw_with_edge,
        "symbols_with_intraday_edge": with_edge,
        "withheld_after_correction": [s for s in raw_with_edge if s not in with_edge],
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
        "by_model": aggregate,
        "message": (
            "No intraday edge survived costs and multiple-testing correction."
            if not with_edge else
            f"{len(with_edge)} symbol(s) passed intraday cost, baseline and "
            f"{control['method']} correction gates."
        ),
    }

    prof.metadata.update({
        "frequency": INTRADAY_FREQUENCY,
        "lookback_days": int(settings["lookback_days"]),
        "symbols_requested": len(symbols_cfg),
        "evaluated_symbols": len(evaluated),
        "insufficient_or_error_symbols": insufficient,
        "target_horizon_bars": int(settings["target_horizon_bars"]),
        "effective_gap_bars": int(settings["effective_gap_bars"]),
        "combinations_tested": int(control["combinations_tested"]),
        "target_horizon_definition": "bars (same-session next-N-bars return)",
        "note": "Additive 5m research track; daily profile stages remain in this file.",
    })
    if write_profile:
        write_pipeline_profile(prof, cfg=cfg, path=profile_path)
    if write_report:
        write_intraday_report(report, cfg=cfg, path=report_path)
    return report


def write_intraday_report(
    report: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    out_path = Path(path) if path is not None else resolve_intraday_report_path(cfg)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(_json_safe(report), indent=2, allow_nan=False) + "\n"
    out_path.write_text(text, encoding="utf-8")
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Research-only 5-minute intraday track: fetch/store Parquet, build "
            "session-safe features, run purged walk-forward evaluation with costs."
        )
    )
    parser.add_argument("--fetch", action="store_true", help="fetch 5m bars for first 5 watchlist symbols")
    parser.add_argument("--report", action="store_true", help="evaluate stored 5m Parquet bars")
    parser.add_argument("--config", default=None, help="path to config.yaml")
    args = parser.parse_args(argv)
    if not args.fetch and not args.report:
        parser.error("choose --fetch and/or --report")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    from src.config import load_config

    cfg = load_config(args.config)
    profiler = PipelineProfiler(stage_order=INTRADAY_STAGES, track="intraday_5m")
    fetch_report = None
    if args.fetch:
        fetch_report = fetch_intraday_history(cfg, profiler=profiler)
        print(json.dumps(_json_safe({
            "fetch_status": fetch_report["status"],
            "provider": fetch_report["provider"],
            "frequency": fetch_report["frequency"],
            "lookback_days": fetch_report["lookback_days"],
            "rows_fetched": fetch_report["rows_fetched"],
            "rows_saved": fetch_report["rows_saved"],
            "failed_symbols": fetch_report["failed_symbols"],
            "parquet_dir": fetch_report["parquet_dir"],
        }), indent=2))
        if not args.report:
            write_pipeline_profile(profiler, cfg=cfg)
    if args.report:
        report = run_intraday_research(
            cfg,
            profiler=profiler,
            write_profile=True,
            write_report=True,
            fetch_report=fetch_report,
        )
        print(json.dumps(_json_safe({
            "status": report["summary"]["message"],
            "summary": report["summary"],
            "report_path": display_path(resolve_intraday_report_path(cfg)),
            "profile_path": display_path(resolve_profile_path(cfg)),
        }), indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
