"""Educational explainability for one chosen ML research symbol.

This is an analysis-only diagnostic. For the chosen symbol it:

- recreates the leakage-free trailing feature frame from stored bars only,
- trains each configured model on the *last chronological walk-forward training
  fold* (never on the test fold),
- computes permutation importance on that held-out test fold, and
- shows a few held-out predictions with the feature values that drove them.

Nothing here places orders, fetches data, or changes the existing ML gate. A
feature importance is a model-diagnostic number, not evidence of causation.
"""
from __future__ import annotations

import argparse
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.inspection import permutation_importance

from src import storage
from src.ml.features import FEATURE_COLUMNS, build_feature_frame
from src.ml.models import MODEL_NAMES, build_model
from src.ml.validation import (
    classification_metrics,
    expanding_walk_forward_splits,
)

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_EXPLAINABILITY_RELATIVE_PATH = "reports/ml_explainability.json"

FEATURE_DESCRIPTIONS: dict[str, str] = {
    "ret_1d": "1-session close-to-close return",
    "ret_5d": "5-session close-to-close return",
    "ret_10d": "10-session close-to-close return",
    "ret_20d": "20-session close-to-close return",
    "ret_60d": "60-session close-to-close return",
    "rsi_14": "Wilder RSI(14) from trailing closes",
    "macd_line": "MACD line (12,26) divided by close",
    "macd_signal": "MACD signal line (9) divided by close",
    "macd_histogram": "MACD histogram (line - signal) divided by close",
    "atr_pct": "Wilder ATR(14) as a percentage of close",
    "volatility_20d": "standard deviation of daily returns over the trailing 20 sessions",
    "ma20_dist": "close / 20-session simple moving average - 1",
    "ma50_dist": "close / 50-session simple moving average - 1",
    "ma20_ma50_spread": "20-session SMA / 50-session SMA - 1",
    "volume_change": "volume / prior 20-session average volume - 1",
    "rs_5d": "5-session stock return minus 5-session benchmark return",
    "rs_20d": "20-session stock return minus 20-session benchmark return",
    "rs_60d": "60-session stock return minus 60-session benchmark return",
}

IMPORTANCE_NOT_CAUSATION = (
    "Feature importance is not causation: permutation importance only measures "
    "how much this fitted model's held-out accuracy dropped when one feature's "
    "values were shuffled. It is specific to this model, fold and historical "
    "sample; correlated features can share or mask importance, and changing a "
    "feature in the real world would not necessarily change future returns."
)

EXPLAINABILITY_DISCLAIMER = (
    "Educational diagnostic of a historical research model; not investment "
    "advice and not a causal claim. Held-out metrics describe this sample only."
)

EXPLAINABILITY_METHODOLOGY = (
    "The chosen symbol's feature frame is rebuilt from stored daily bars only. "
    "The most recent complete chronological expanding walk-forward fold is used "
    "(falling back to the last fold if none is complete): every model is fitted "
    "on its training rows only and evaluated on its purged held-out test rows. "
    "Feature importances are sklearn permutation_importance "
    "(scoring='accuracy', 5 repeats, random_state=42) on those test rows; each "
    "value is the mean accuracy drop when that feature is shuffled. Example "
    "predictions are deterministic held-out rows; logistic examples also show "
    "standardized coefficient-times-value log-odds contributions."
)


def resolve_explainability_path(
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    if path is not None:
        p = Path(path)
        return p if p.is_absolute() else ROOT / p
    env = os.getenv("MYSTOCKBOT_ML_EXPLAINABILITY")
    ml_cfg = (cfg or {}).get("ml") or {}
    raw = env or (
        ml_cfg.get("explainability_path")
        if isinstance(ml_cfg, dict) else None
    )
    raw = raw or DEFAULT_EXPLAINABILITY_RELATIVE_PATH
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
    return round(f, 6) if math.isfinite(f) else None


def _feature_list() -> list[dict[str, str]]:
    return [
        {"name": name, "description": FEATURE_DESCRIPTIONS.get(name, "")}
        for name in FEATURE_COLUMNS
    ]


def _unavailable(
    symbol: str,
    exchange: str,
    status: str,
    message: str,
    *,
    generated_at: str,
    data: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "available": True,
        "status": status,
        "symbol": symbol,
        "exchange": exchange,
        "generated_at": generated_at,
        "disclaimer": EXPLAINABILITY_DISCLAIMER,
        "importance_is_not_causation": IMPORTANCE_NOT_CAUSATION,
        "feature_list": _feature_list(),
        "models": {},
        "examples": [],
        "best_model": None,
        "data": data or {},
        "message": message,
    }


def _logistic_contributions(est: Any, row: np.ndarray) -> np.ndarray | None:
    named = getattr(est, "named_steps", None)
    if not named:
        return None
    final = named.get("model")
    coef = getattr(final, "coef_", None)
    if coef is None:
        return None
    coef_arr = np.asarray(coef, dtype=float)
    if coef_arr.ndim > 1:
        coef_arr = coef_arr[0]
    if coef_arr.shape[0] != row.shape[0]:
        return None
    transformed = row
    if "scale" in named:
        try:
            transformed = named["scale"].transform(row.reshape(1, -1))[0]
        except Exception:
            return None
    return np.asarray(coef_arr * transformed, dtype=float)


def _select_example_indices(
    preds: np.ndarray,
    y_test: np.ndarray,
    proba_pos: np.ndarray,
) -> list[tuple[int, str]]:
    """Pick at most three deterministic, varied held-out examples."""
    n = len(preds)
    if n == 0:
        return []
    ordered: list[tuple[int, str]] = []
    seen: set[int] = set()

    def add(idx: int, reason: str) -> None:
        i = int(idx)
        if 0 <= i < n and i not in seen:
            seen.add(i)
            ordered.append((i, reason))

    pos_idx = np.where(preds == 1)[0]
    if len(pos_idx):
        add(int(pos_idx[np.argmax(proba_pos[pos_idx])]), "highest-confidence long prediction")
    neg_idx = np.where(preds == 0)[0]
    if len(neg_idx):
        add(int(neg_idx[np.argmin(proba_pos[neg_idx])]), "lowest-confidence short/cash prediction")
    correct_idx = np.where(preds == y_test)[0]
    if len(correct_idx):
        margin = np.abs(proba_pos[correct_idx] - 0.5)
        add(int(correct_idx[np.argmax(margin)]), "highest-margin correct prediction")
    wrong = np.where(preds != y_test)[0]
    if len(wrong):
        add(int(wrong[0]), "held-out misclassification")
    add(0, "first held-out test row")
    return ordered[:3]


def explain_symbol(
    cfg: dict[str, Any],
    db_path: str | Path | None = None,
    *,
    symbol: str | None = None,
    model_names: list[str] | tuple[str, ...] | None = None,
    n_repeats: int = 5,
    now: Any = None,
) -> dict[str, Any]:
    """Build the explainability payload for one symbol from stored bars."""
    from src.ml.pipeline import (
        _analysis_params,
        _resolve_db,
        get_ml_settings,
    )

    settings = get_ml_settings(cfg)
    now_iso = (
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

    names = list(model_names or settings["models"])
    for name in names:
        if name not in MODEL_NAMES:
            raise ValueError(f"unknown model {name!r}; available: {', '.join(MODEL_NAMES)}")

    bench_rows = storage.get_bars(
        settings["benchmark_symbol"], settings["benchmark_exchange"],
        source, frequency, lookback_rows, db,
    )
    rows = storage.get_bars(sym, exchange, source, frequency, lookback_rows, db)
    if not rows:
        return _unavailable(
            sym, exchange, "insufficient_data",
            "No stored daily bars for the chosen symbol; nothing is fabricated.",
            generated_at=now_iso,
            data={"stored_rows": 0, "benchmark_rows": len(bench_rows)},
        )
    if not bench_rows:
        return _unavailable(
            sym, exchange, "insufficient_data",
            f"Benchmark {settings['benchmark_symbol']} has no stored bars; relative features cannot be built.",
            generated_at=now_iso,
            data={"stored_rows": len(rows), "benchmark_rows": 0},
        )

    horizon = int(settings["target_horizon_days"])
    frame = build_feature_frame(
        rows, bench_rows,
        horizon_days=horizon,
        **_analysis_params(cfg),
    )
    if frame.empty:
        return _unavailable(
            sym, exchange, "insufficient_data",
            "Insufficient aligned history after indicator warm-up and forward labels.",
            generated_at=now_iso,
            data={"stored_rows": len(rows), "benchmark_rows": len(bench_rows), "feature_rows": 0},
        )

    splits = expanding_walk_forward_splits(
        len(frame),
        min_train_size=settings["min_train_days"],
        test_size=settings["test_days"],
        gap_days=settings["gap_days"],
        horizon_days=horizon,
    )
    if not splits:
        return _unavailable(
            sym, exchange, "insufficient_data",
            f"Only {len(frame)} labeled feature rows; not enough for a walk-forward fold.",
            generated_at=now_iso,
            data={
                "stored_rows": len(rows),
                "benchmark_rows": len(bench_rows),
                "feature_rows": len(frame),
            },
        )

    splits_with_full_test = [
        s for s in splits if int(s.test_size) >= int(settings["test_days"])
    ]
    split = splits_with_full_test[-1] if splits_with_full_test else splits[-1]
    x = frame[FEATURE_COLUMNS].to_numpy(dtype=float)
    y = frame["label"].to_numpy(dtype=int)
    x_train = x[split.train_start:split.train_end]
    y_train = y[split.train_start:split.train_end]
    x_test = x[split.test_start:split.test_end]
    y_test = y[split.test_start:split.test_end]
    if len(x_test) == 0 or len(x_train) == 0:
        return _unavailable(
            sym, exchange, "insufficient_data",
            "The selected walk-forward fold has no train or test rows.",
            generated_at=now_iso,
        )
    if len(np.unique(y_train)) < 2:
        return _unavailable(
            sym, exchange, "insufficient_data",
            "The selected training fold has a single class label; model fitting and permutation importance are undefined.",
            generated_at=now_iso,
            data={
                "stored_rows": len(rows),
                "feature_rows": len(frame),
                "train_rows": len(x_train),
                "test_rows": len(x_test),
            },
        )

    train_mean = np.nanmean(x_train, axis=0)
    train_std = np.nanstd(x_train, axis=0)
    fitted: dict[str, Any] = {}
    model_payloads: dict[str, dict[str, Any]] = {}
    importance_maps: dict[str, dict[str, float]] = {}
    predictions: dict[str, np.ndarray] = {}

    for name in names:
        est = build_model(name)
        est.fit(x_train, y_train)
        fitted[name] = est
        preds = np.asarray(est.predict(x_test), dtype=int)
        predictions[name] = preds
        cls = classification_metrics(y_test, preds)
        perm = permutation_importance(
            est, x_test, y_test,
            scoring="accuracy",
            n_repeats=max(1, int(n_repeats)),
            random_state=42,
            n_jobs=1,
        )
        means = np.asarray(perm.importances_mean, dtype=float)
        stds = np.asarray(perm.importances_std, dtype=float)
        order = sorted(
            range(len(FEATURE_COLUMNS)),
            key=lambda j: (-float(means[j]), j),
        )
        importances: list[dict[str, Any]] = []
        imp_map: dict[str, float] = {}
        for rank, j in enumerate(order, start=1):
            feature = FEATURE_COLUMNS[j]
            mean_v = _finite(means[j])
            mean_clean = mean_v if mean_v is not None else 0.0
            imp_map[feature] = mean_clean
            importances.append({
                "rank": rank,
                "feature": feature,
                "description": FEATURE_DESCRIPTIONS.get(feature, ""),
                "importance_mean": mean_clean,
                "importance_std": _finite(stds[j]) or 0.0,
                "unit": "accuracy_drop_fraction",
            })
        importance_maps[name] = imp_map
        model_payloads[name] = {
            "model": name,
            "method": "permutation_importance",
            "scoring": "accuracy",
            "n_repeats": max(1, int(n_repeats)),
            "random_state": 42,
            "test_rows": int(len(y_test)),
            "test_accuracy": cls.get("oos_accuracy"),
            "test_precision": cls.get("oos_precision"),
            "feature_importances": importances,
        }

    # Prefer the symbol's report best model when available; otherwise the
    # highest held-out accuracy in deterministic configured order.
    selected_model: str | None = None
    selection_source = "highest_held_out_accuracy_in_configured_order"
    try:
        from src.ml.report import load_ml_report
        report = load_ml_report(cfg)
        entry = (report or {}).get("symbols", {}).get(sym) or {}
        candidate = entry.get("best_model") if isinstance(entry, dict) else None
        if candidate in model_payloads:
            selected_model = str(candidate)
            selection_source = "report.best_model"
    except Exception:
        pass
    if selected_model is None:
        selected_model = sorted(
            names,
            key=lambda n: (
                -float(model_payloads[n].get("test_accuracy") or 0.0),
                names.index(n),
            ),
        )[0]

    est = fitted[selected_model]
    preds = predictions[selected_model]
    if hasattr(est, "predict_proba"):
        try:
            proba = np.asarray(est.predict_proba(x_test), dtype=float)
            classes = list(getattr(est, "classes_", []))
            if 1 in classes:
                proba_pos = proba[:, classes.index(1)]
            elif proba.shape[1] >= 2:
                proba_pos = proba[:, 1]
            else:
                proba_pos = np.zeros(len(y_test), dtype=float)
        except Exception:
            proba_pos = np.where(preds == 1, 1.0, 0.0).astype(float)
    else:
        proba_pos = np.where(preds == 1, 1.0, 0.0).astype(float)

    importances_selected = model_payloads[selected_model]["feature_importances"]
    top_global = [item["feature"] for item in importances_selected[:5]]
    examples: list[dict[str, Any]] = []
    feature_index = {f: j for j, f in enumerate(FEATURE_COLUMNS)}
    for idx, reason in _select_example_indices(preds, y_test, proba_pos):
        row = x_test[idx]
        contributions = _logistic_contributions(est, row)
        if contributions is not None:
            top_idx = sorted(
                range(len(FEATURE_COLUMNS)),
                key=lambda j: (-abs(float(contributions[j])), j),
            )[:5]
            driving_features = []
            for j in top_idx:
                name = FEATURE_COLUMNS[j]
                fmean = float(train_mean[j]) if math.isfinite(float(train_mean[j])) else None
                fstd = float(train_std[j]) if math.isfinite(float(train_std[j])) else None
                z = (float(row[j]) - fmean) / fstd if fmean is not None and fstd not in (None, 0.0) else None
                driving_features.append({
                    "feature": name,
                    "description": FEATURE_DESCRIPTIONS.get(name, ""),
                    "value": _finite(row[j]),
                    "training_mean": _finite(fmean) if fmean is not None else None,
                    "training_std": _finite(fstd) if fstd is not None else None,
                    "z_score": _finite(z) if z is not None else None,
                    "importance_mean": _finite(importance_maps[selected_model].get(name)) or 0.0,
                    "log_odds_contribution": _finite(contributions[j]),
                })
            driving_basis = (
                "Top 5 features by absolute standardized log-odds contribution "
                "for this row (coefficient x scaled value)."
            )
        else:
            driving_features = []
            for name in top_global:
                j = feature_index[name]
                fmean = float(train_mean[j]) if math.isfinite(float(train_mean[j])) else None
                fstd = float(train_std[j]) if math.isfinite(float(train_std[j])) else None
                z = (float(row[j]) - fmean) / fstd if fmean is not None and fstd not in (None, 0.0) else None
                driving_features.append({
                    "feature": name,
                    "description": FEATURE_DESCRIPTIONS.get(name, ""),
                    "value": _finite(row[j]),
                    "training_mean": _finite(fmean) if fmean is not None else None,
                    "training_std": _finite(fstd) if fstd is not None else None,
                    "z_score": _finite(z) if z is not None else None,
                    "importance_mean": _finite(importance_maps[selected_model].get(name)) or 0.0,
                    "log_odds_contribution": None,
                })
            driving_basis = (
                "Top 5 features by this model's global permutation importance, "
                "with this held-out row's values and training-set z-scores."
            )
        frame_pos = split.test_start + idx
        examples.append({
            "date": str(frame["date"].iloc[frame_pos]),
            "row_index": int(frame_pos),
            "selection_reason": reason,
            "predicted_label": int(preds[idx]),
            "actual_label": int(y_test[idx]),
            "predicted_probability": _finite(proba_pos[idx]),
            "correct": bool(int(preds[idx]) == int(y_test[idx])),
            "forward_return_pct": _finite(float(frame["forward_return"].iloc[frame_pos]) * 100.0),
            "benchmark_forward_return_pct": _finite(
                float(frame["benchmark_forward_return"].iloc[frame_pos]) * 100.0
            ),
            "driving_features_basis": driving_basis,
            "driving_features": driving_features,
        })

    best_metrics = model_payloads[selected_model]
    return {
        "available": True,
        "status": "ok",
        "symbol": sym,
        "exchange": exchange,
        "generated_at": now_iso,
        "disclaimer": EXPLAINABILITY_DISCLAIMER,
        "methodology": EXPLAINABILITY_METHODOLOGY,
        "importance_is_not_causation": IMPORTANCE_NOT_CAUSATION,
        "target_horizon_days": horizon,
        "feature_list": _feature_list(),
        "selection_source": selection_source,
        "best_model": selected_model,
        "chosen_model": selected_model,
        "models": model_payloads,
        "chosen_model_metrics": {
            "test_accuracy": best_metrics.get("test_accuracy"),
            "test_precision": best_metrics.get("test_precision"),
            "test_rows": best_metrics.get("test_rows"),
        },
        "fold": {
            "fold": int(split.fold),
            "train_start_date": str(frame["date"].iloc[split.train_start]),
            "train_end_date": str(frame["date"].iloc[split.train_end - 1]),
            "test_start_date": str(frame["date"].iloc[split.test_start]),
            "test_end_date": str(frame["date"].iloc[split.test_end - 1]),
            "train_rows": int(len(x_train)),
            "test_rows": int(len(x_test)),
            "gap_rows": int(split.gap_size),
            "horizon_days": horizon,
        },
        "examples": examples,
        "data": {
            "stored_rows": len(rows),
            "benchmark_rows": len(bench_rows),
            "feature_rows": len(frame),
            "first_date": str(frame["date"].iloc[0]),
            "last_date": str(frame["date"].iloc[-1]),
            "positive_label_rate": _finite(float(y.mean())),
            "label_definition": (
                f"1 when the stock's {horizon}-session forward return strictly beats "
                f"{settings['benchmark_symbol']}'s {horizon}-session forward return"
            ),
        },
        "settings": {
            "min_train_days": settings["min_train_days"],
            "test_days": settings["test_days"],
            "gap_days": settings["gap_days"],
            "effective_gap_days": settings["effective_gap_days"],
            "target_horizon_days": horizon,
            "models": names,
        },
    }


def write_explainability(
    payload: dict[str, Any],
    *,
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    from src.ml.pipeline import _json_safe

    out_path = resolve_explainability_path(cfg, path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(_json_safe(payload), indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return out_path


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Educational explainability diagnostic for one ML research symbol "
            "(read-only, no orders, no data fetch)."
        )
    )
    parser.add_argument("--symbol", default=None, help="symbol to explain (default: ml.explainability_symbol)")
    parser.add_argument("--config", default=None, help="path to config.yaml")
    parser.add_argument("--db", default=None, help="path to SQLite DB (default: config/env)")
    parser.add_argument("--output", default=None, help="output JSON path")
    parser.add_argument("--repeats", type=int, default=5, help="permutation repeat count")
    args = parser.parse_args(argv)

    from src.config import load_config
    cfg = load_config(args.config)
    payload = explain_symbol(
        cfg, args.db, symbol=args.symbol, n_repeats=args.repeats,
    )
    out_path = write_explainability(payload, cfg=cfg, path=args.output)
    print(json.dumps({
        "status": payload.get("status"),
        "symbol": payload.get("symbol"),
        "best_model": payload.get("best_model"),
        "example_predictions": len(payload.get("examples") or []),
        "models": list((payload.get("models") or {}).keys()),
        "output_path": str(out_path),
        "message": payload.get("message"),
    }, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
