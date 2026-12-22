"""Deliberately leaky ML demonstration — WHAT NOT TO DO.

This script is educational only. It compares an honest purged chronological
walk-forward evaluation against two intentionally broken methods:

1. random row shuffle (destroys time order), and
2. a future-data feature (uses the answer key: the forward excess return).

Any inflated accuracy in the leaky rows is an artifact, not a real ML edge and
never feeds the production gate/report. Run read-only against stored bars:

    python -m src.ml.leakage_demo --symbol RELIANCE
"""
from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.model_selection import train_test_split

from src import storage
from src.ml.features import FEATURE_COLUMNS, build_feature_frame
from src.ml.models import MODEL_NAMES, build_model, fit_predict
from src.ml.validation import (
    classification_metrics,
    expanding_walk_forward_splits,
)

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_LEAKAGE_DEMO_RELATIVE_PATH = "reports/leakage_demo.json"
LEAKAGE_DEMO_WARNING = (
    "DEMONSTRATION ONLY — WHAT NOT TO DO: these deliberately leaky methods "
    "break chronological validation or use future data. Their inflated "
    "accuracy is an artifact, not a real result or an ML edge."
)
LEAKAGE_DEMO_TAKEAWAY = (
    "If an accuracy looks too good, inspect the split and feature timing "
    "first: random shuffles mix across time, and any feature built from a "
    "future close (or the target itself) leaks the answer. Honest evaluation "
    "is chronological, purged, cost-aware and corrected for multiple testing."
)


def resolve_leakage_demo_path(
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    if path is not None:
        p = Path(path)
        return p if p.is_absolute() else ROOT / p
    env = os.getenv("MYSTOCKBOT_ML_LEAKAGE_DEMO")
    ml_cfg = (cfg or {}).get("ml") or {}
    raw = env or (
        ml_cfg.get("leakage_demo_path")
        if isinstance(ml_cfg, dict) else None
    )
    raw = raw or DEFAULT_LEAKAGE_DEMO_RELATIVE_PATH
    p = Path(str(raw))
    return p if p.is_absolute() else ROOT / p


def _exchange_for(cfg: dict[str, Any], symbol: str) -> str:
    sym = symbol.upper()
    candidates: list[dict[str, Any]] = []
    candidates.extend(
        item for item in (cfg.get("watchlist") or []) if isinstance(item, dict)
    )
    ml_cfg = cfg.get("ml") or {}
    if isinstance(ml_cfg, dict):
        for item in ml_cfg.get("universe") or []:
            if isinstance(item, str):
                candidates.append({
                    "symbol": item,
                    "exchange": ml_cfg.get("universe_exchange", "NSE"),
                })
            elif isinstance(item, dict):
                candidates.append(item)
    for item in candidates:
        if str(item.get("symbol", "")).strip().upper() == sym:
            return str(item.get("exchange", "NSE")).strip().upper() or "NSE"
    return "NSE"


def _finite(value: Any) -> float | None:
    try:
        f = float(value)
    except (TypeError, ValueError):
        return None
    return round(f, 6) if np.isfinite(f) else None


def _empty_payload(
    symbol: str,
    exchange: str,
    status: str,
    message: str,
    *,
    generated_at: str,
    model_name: str,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "available": True,
        "status": status,
        "demo": True,
        "what_not_to_do": True,
        "warning": LEAKAGE_DEMO_WARNING,
        "takeaway": LEAKAGE_DEMO_TAKEAWAY,
        "symbol": symbol,
        "exchange": exchange,
        "model": model_name,
        "generated_at": generated_at,
        "data": data or {},
        "results": {},
        "message": message,
    }


def _accuracy_block(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    cls = classification_metrics(y_true, y_pred)
    return {
        "accuracy": cls.get("oos_accuracy"),
        "precision": cls.get("oos_precision"),
        "test_rows": int(cls.get("test_predictions") or 0),
        "predicted_positive": int(cls.get("predicted_positive") or 0),
        "actual_positive": int(cls.get("actual_positive") or 0),
    }


def _fit_predict_generic(
    model_name: str,
    x_train: np.ndarray,
    y_train: np.ndarray,
    x_test: np.ndarray,
) -> tuple[np.ndarray, str]:
    """Fit generic model, falling back honestly on a single-class train set."""
    y = np.asarray(y_train, dtype=int)
    if len(y) == 0:
        return np.array([], dtype=int), "empty_train"
    if len(np.unique(y)) < 2:
        return np.full(len(x_test), int(y[0]), dtype=int), "single_class_majority_fallback"
    model = build_model(model_name)
    model.fit(np.asarray(x_train, dtype=float), y)
    preds = np.asarray(model.predict(np.asarray(x_test, dtype=float)), dtype=int)
    return preds, "fitted"


def run_leakage_demo(
    cfg: dict[str, Any],
    db_path: str | Path | None = None,
    *,
    symbol: str | None = None,
    model_name: str = "logistic_regression",
    random_state: int = 42,
    now: Any = None,
) -> dict[str, Any]:
    """Run honest vs deliberately leaky evaluations on one stored symbol."""
    from src.ml.pipeline import _analysis_params, _resolve_db, get_ml_settings

    if model_name not in MODEL_NAMES:
        raise ValueError(
            f"unknown model {model_name!r}; available: {', '.join(MODEL_NAMES)}"
        )
    settings = get_ml_settings(cfg)
    generated_at = (
        now.isoformat() if hasattr(now, "isoformat") else (
            now if isinstance(now, str) and now else datetime.now(timezone.utc).isoformat()
        )
    )
    sym = str(symbol or settings["explainability_symbol"]).strip().upper()
    exchange = _exchange_for(cfg, sym)
    db = _resolve_db(cfg, db_path)
    data_cfg = cfg.get("data", {}) or {}
    source = data_cfg.get("default_source") or None
    frequency = str(data_cfg.get("default_frequency", "1d"))
    lookback_rows = 10000
    horizon = int(settings["target_horizon_days"])

    bench_rows = storage.get_bars(
        settings["benchmark_symbol"], settings["benchmark_exchange"],
        source, frequency, lookback_rows, db,
    )
    rows = storage.get_bars(sym, exchange, source, frequency, lookback_rows, db)
    if not rows or not bench_rows:
        return _empty_payload(
            sym, exchange, "insufficient_data",
            "No stored bars or benchmark bars for the chosen symbol; no demonstration numbers are fabricated.",
            generated_at=generated_at, model_name=model_name,
            data={"stored_rows": len(rows), "benchmark_rows": len(bench_rows)},
        )

    frame = build_feature_frame(
        rows, bench_rows,
        horizon_days=horizon,
        **_analysis_params(cfg),
    )
    if frame.empty:
        return _empty_payload(
            sym, exchange, "insufficient_data",
            "Insufficient aligned history after indicator warm-up and forward labels.",
            generated_at=generated_at, model_name=model_name,
            data={"stored_rows": len(rows), "feature_rows": 0},
        )

    splits = expanding_walk_forward_splits(
        len(frame),
        min_train_size=settings["min_train_days"],
        test_size=settings["test_days"],
        gap_days=settings["gap_days"],
        horizon_days=horizon,
    )
    if not splits:
        return _empty_payload(
            sym, exchange, "insufficient_data",
            f"Only {len(frame)} labeled feature rows; not enough for walk-forward folds.",
            generated_at=generated_at, model_name=model_name,
            data={"stored_rows": len(rows), "feature_rows": len(frame)},
        )

    x = frame[FEATURE_COLUMNS].to_numpy(dtype=float)
    y = frame["label"].to_numpy(dtype=int)
    data_meta = {
        "stored_rows": len(rows),
        "benchmark_rows": len(bench_rows),
        "feature_rows": len(frame),
        "first_date": str(frame["date"].iloc[0]),
        "last_date": str(frame["date"].iloc[-1]),
        "positive_label_rate": _finite(float(y.mean())),
        "horizon_days": horizon,
        "label_definition": (
            f"1 when the stock's {horizon}-session forward return strictly beats "
            f"{settings['benchmark_symbol']}'s {horizon}-session forward return"
        ),
    }

    # 1) Honest: purged chronological expanding walk-forward, trailing features only.
    honest_true: list[np.ndarray] = []
    honest_pred: list[np.ndarray] = []
    for split in splits:
        x_train = x[split.train_start:split.train_end]
        y_train = y[split.train_start:split.train_end]
        x_test = x[split.test_start:split.test_end]
        preds = fit_predict(model_name, x_train, y_train, x_test)
        honest_true.append(y[split.test_start:split.test_end])
        honest_pred.append(preds)
    y_honest_true = np.concatenate(honest_true)
    y_honest_pred = np.concatenate(honest_pred)
    honest_block = _accuracy_block(y_honest_true, y_honest_pred)
    honest_block.update({
        "label": "Honest: purged chronological walk-forward",
        "rule_followed": (
            "Expanding chronological train windows, a purge gap >= horizon, "
            "trailing-only features, and no random shuffling of rows."
        ),
        "folds": len(splits),
        "model": model_name,
    })
    honest_acc = float(honest_block["accuracy"] or 0.0)

    # 2) LEAKY: random row shuffle (destroys chronology).
    indices = np.arange(len(frame))
    train_idx, test_idx = train_test_split(
        indices, test_size=0.25, random_state=random_state, shuffle=True,
    )
    x_train_shuf, y_train_shuf = x[train_idx], y[train_idx]
    x_test_shuf, y_test_shuf = x[test_idx], y[test_idx]
    pred_shuf, fill_mode = _fit_predict_generic(
        model_name, x_train_shuf, y_train_shuf, x_test_shuf,
    )
    shuffle_block = _accuracy_block(y_test_shuf, pred_shuf)
    publish_shuf_acc = float(shuffle_block["accuracy"] or 0.0)
    shuffle_block.update({
        "label": "Leaky: random row shuffle",
        "rule_broken": (
            "Chronological order is destroyed: rows from the past and future are "
            "randomly mixed between train and test, so overlapping forward labels "
            "and autocorrelated neighbors can appear on both sides."
        ),
        "leaky_method": "sklearn train_test_split(shuffle=True) over all labeled rows",
        "train_rows": int(len(train_idx)),
        "fit_mode": fill_mode,
        "random_state": random_state,
        "accuracy_inflation_vs_honest": _finite(publish_shuf_acc - honest_acc),
        "model": model_name,
    })

    # 3) LEAKY: future-data feature = forward excess return (answer key).
    future_feature = (
        frame["forward_return"].to_numpy(dtype=float)
        - frame["benchmark_forward_return"].to_numpy(dtype=float)
    )
    x_leak = np.column_stack([x, future_feature])
    leak_true: list[np.ndarray] = []
    leak_pred: list[np.ndarray] = []
    leak_fit_modes: list[str] = []
    for split in splits:
        x_train = x_leak[split.train_start:split.train_end]
        y_train = y[split.train_start:split.train_end]
        x_test = x_leak[split.test_start:split.test_end]
        preds, mode = _fit_predict_generic(model_name, x_train, y_train, x_test)
        leak_fit_modes.append(mode)
        leak_true.append(y[split.test_start:split.test_end])
        leak_pred.append(preds)
    y_leak_true = np.concatenate(leak_true)
    y_leak_pred = np.concatenate(leak_pred)
    future_block = _accuracy_block(y_leak_true, y_leak_pred)
    future_acc = float(future_block["accuracy"] or 0.0)
    future_block.update({
        "label": "Leaky: future-data feature",
        "rule_broken": (
            "Adds future_10d_excess_return = forward_return - benchmark_forward_return "
            "as a feature. It is computed from closes 10 sessions into the future and "
            "is effectively the answer key for the label."
        ),
        "leaked_feature": "future_10d_excess_return",
        "leaky_method": "same purged walk-forward folds, but with a feature derived from the future target window",
        "folds": len(splits),
        "fit_mode": "fitted" if all(m == "fitted" for m in leak_fit_modes) else "fallback_used",
        "accuracy_inflation_vs_honest": _finite(future_acc - honest_acc),
        "model": model_name,
    })

    results = {
        "honest_walk_forward": honest_block,
        "leak_random_shuffle": shuffle_block,
        "leak_future_feature": future_block,
    }
    return {
        "available": True,
        "status": "ok",
        "demo": True,
        "what_not_to_do": True,
        "warning": LEAKAGE_DEMO_WARNING,
        "takeaway": LEAKAGE_DEMO_TAKEAWAY,
        "symbol": sym,
        "exchange": exchange,
        "model": model_name,
        "generated_at": generated_at,
        "data": data_meta,
        "results": results,
        "inflation_summary": {
            "honest_accuracy": _finite(honest_acc),
            "random_shuffle_inflation": shuffle_block["accuracy_inflation_vs_honest"],
            "future_feature_inflation": future_block["accuracy_inflation_vs_honest"],
        },
    }


def write_leakage_demo(
    payload: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    from src.ml.pipeline import _json_safe

    out_path = resolve_leakage_demo_path(cfg, path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(_json_safe(payload), indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "DEMONSTRATION ONLY — WHAT NOT TO DO: compare honest walk-forward "
            "accuracy with deliberately leaky random-shuffle and future-feature runs."
        )
    )
    parser.add_argument("--symbol", default=None, help="symbol to demonstrate (default: ml.explainability_symbol)")
    parser.add_argument("--model", default="logistic_regression", choices=list(MODEL_NAMES))
    parser.add_argument("--config", default=None, help="path to config.yaml")
    parser.add_argument("--db", default=None, help="path to SQLite DB (default: config/env)")
    parser.add_argument("--output", default=None, help="output JSON path")
    args = parser.parse_args(argv)

    from src.config import load_config
    cfg = load_config(args.config)
    payload = run_leakage_demo(
        cfg, args.db, symbol=args.symbol, model_name=args.model,
    )
    out_path = write_leakage_demo(payload, cfg=cfg, path=args.output)
    print(json.dumps({
        "status": payload.get("status"),
        "symbol": payload.get("symbol"),
        "warning": payload.get("warning"),
        "honest_accuracy": (payload.get("results", {}).get("honest_walk_forward", {}) or {}).get("accuracy"),
        "leak_random_shuffle_accuracy": (payload.get("results", {}).get("leak_random_shuffle", {}) or {}).get("accuracy"),
        "leak_future_feature_accuracy": (payload.get("results", {}).get("leak_future_feature", {}) or {}).get("accuracy"),
        "output_path": str(out_path),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
