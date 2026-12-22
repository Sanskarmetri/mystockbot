"""Frozen ML forward-test artifacts and post-freeze evaluation.

Research-only.  Models are trained on history at or before ``frozen_on`` and
saved with that date.  The paper portfolio evaluates those exact saved models
only on stored daily rows whose session date is strictly after ``frozen_on``;
no pre-freeze evaluation row is passed to the frozen model.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import joblib
import numpy as np

from src import storage
from src.ml.constants import ML_DISCLAIMER
from src.ml.features import FEATURE_COLUMNS, build_feature_frame
from src.ml.hardening import BASELINE_KEYS
from src.ml.models import build_model

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_FROZEN_MODEL_RELATIVE_PATH = "reports/ml_frozen_models.joblib"
DEFAULT_FROZEN_METADATA_RELATIVE_PATH = "reports/ml_frozen_models.json"
FROZEN_EVALUATION_RULE = (
    "Only stored daily rows with session date strictly after frozen_on are "
    "evaluated by the frozen models; earlier rows are never passed to them."
)


def _ml_cfg(cfg: dict[str, Any] | None) -> dict[str, Any]:
    raw = (cfg or {}).get("ml")
    return raw if isinstance(raw, dict) else {}


def resolve_frozen_model_path(
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> Path:
    if path is not None:
        p = Path(path)
        return p if p.is_absolute() else ROOT / p
    env = os.getenv("MYSTOCKBOT_ML_FROZEN")
    raw = env if env else _ml_cfg(cfg).get("frozen_model_path")
    if not raw:
        raw = DEFAULT_FROZEN_MODEL_RELATIVE_PATH
    p = Path(str(raw))
    return p if p.is_absolute() else ROOT / p


def resolve_frozen_metadata_path(
    cfg: dict[str, Any] | None = None,
    *,
    artifact_path: str | Path | None = None,
    path: str | Path | None = None,
) -> Path:
    if path is not None:
        p = Path(path)
        return p if p.is_absolute() else ROOT / p
    env = os.getenv("MYSTOCKBOT_ML_FROZEN_METADATA")
    raw = env if env else _ml_cfg(cfg).get("frozen_metadata_path")
    if raw:
        p = Path(str(raw))
        return p if p.is_absolute() else ROOT / p
    art = resolve_frozen_model_path(cfg, artifact_path)
    return art.with_suffix(".json")


def _display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace(os.sep, "/")
    except Exception:
        return str(path)


def _parse_session_date(row: dict[str, Any]) -> date | None:
    raw = row.get("timestamp")
    if not raw:
        return None
    try:
        text = str(raw)
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc).date()


def _rows_on_or_before(rows: list[dict[str, Any]], cutoff: date) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        day = _parse_session_date(row)
        if day is not None and day <= cutoff:
            out.append(row)
    return out


def _rows_after(rows: list[dict[str, Any]], cutoff: date) -> list[dict[str, Any]]:
    out = []
    for row in rows:
        day = _parse_session_date(row)
        if day is not None and day > cutoff:
            out.append(row)
    return out


def _lookup_bars(
    bars_by_key: dict[tuple[str, str], list[dict[str, Any]]],
    symbol: str,
    exchange: str,
) -> list[dict[str, Any]]:
    key = (str(symbol).strip().upper(), str(exchange or "NSE").strip().upper())
    rows = bars_by_key.get(key)
    if rows is not None:
        return list(rows)
    # Be forgiving for callers using lower-case keys in synthetic tests.
    for k, v in bars_by_key.items():
        if (
            isinstance(k, tuple)
            and len(k) == 2
            and str(k[0]).upper() == key[0]
            and str(k[1]).upper() == key[1]
        ):
            return list(v)
    return []


def _latest_stored_session(
    cfg: dict[str, Any],
    db_path: str | Path,
    report: dict[str, Any],
) -> date:
    from src.ml.pipeline import _resolve_db, get_ml_settings
    settings = get_ml_settings(cfg)
    db = _resolve_db(cfg, db_path)
    data_cfg = cfg.get("data", {}) or {}
    source = data_cfg.get("default_source") or None
    frequency = str(data_cfg.get("default_frequency", "1d"))
    keys: list[tuple[str, str]] = [
        (settings["benchmark_symbol"], settings["benchmark_exchange"])
    ]
    for sym, entry in (report.get("symbols") or {}).items():
        if isinstance(entry, dict):
            keys.append((str(sym), str(entry.get("exchange") or "NSE")))
    latest: date | None = None
    for sym, exch in keys:
        rows = storage.get_bars(sym, exch, source, frequency, 10000, db)
        for row in rows:
            day = _parse_session_date(row)
            if day is not None and (latest is None or day > latest):
                latest = day
    return latest or datetime.now(timezone.utc).date()


def _fit_frozen_model(
    model_name: str,
    frame: Any,
) -> tuple[Any | None, str | None]:
    """Fit one model on a cutoff feature frame; never accepts post-cutoff rows."""
    if frame is None or len(frame) == 0:
        return None, "no labeled feature rows at or before frozen_on"
    dates = list(frame["date"])
    y = frame["label"].to_numpy(dtype=int)
    if len(np.unique(y)) < 2:
        return None, "single-class training labels in frozen window"
    x = frame[FEATURE_COLUMNS].to_numpy(dtype=float)
    if not np.all(np.isfinite(x)):
        return None, "non-finite feature values in frozen training frame"
    try:
        model = build_model(model_name)
        model.fit(x, y)
    except Exception as e:  # noqa: BLE001 — skip one symbol, never invent a model
        return None, f"model fit failed: {e}"
    return model, None


def freeze_trained_models(
    cfg: dict[str, Any],
    db_path: str | Path | None = None,
    *,
    report: dict[str, Any] | None = None,
    frozen_on: str | date | None = None,
    artifact_path: str | Path | None = None,
    metadata_path: str | Path | None = None,
    model_overrides: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Train/save each evaluated symbol's best reported model at ``frozen_on``.

    Only bars with session date <= ``frozen_on`` are passed to feature/label
    construction and fitting.  The saved artifact embeds the frozen date and
    trained model objects; a JSON metadata file and checksum are also written.
    """
    from src.ml.pipeline import _analysis_params, _json_safe, _resolve_db, get_ml_settings

    settings = get_ml_settings(cfg)
    db = _resolve_db(cfg, db_path)
    if report is None:
        from src.ml.report import load_ml_report
        report = load_ml_report(cfg)
    if not isinstance(report, dict) or not isinstance(report.get("symbols"), dict):
        raise ValueError(
            "ML report is required to freeze models; run "
            "`python -m src.ml.pipeline --report` first"
        )

    if frozen_on is None:
        frozen_date = _latest_stored_session(cfg, db, report)
    elif isinstance(frozen_on, datetime):
        frozen_date = frozen_on.date()
    elif isinstance(frozen_on, date):
        frozen_date = frozen_on
    else:
        try:
            frozen_date = date.fromisoformat(str(frozen_on))
        except ValueError as e:
            raise ValueError("frozen_on must be YYYY-MM-DD") from e
    frozen_iso = frozen_date.isoformat()
    frozen_at = datetime.now(timezone.utc).isoformat()

    h = int(settings["target_horizon_days"])
    cost = float(settings["transaction_cost_pct"])
    bench_symbol = settings["benchmark_symbol"]
    bench_exchange = settings["benchmark_exchange"]
    analysis_params = _analysis_params(cfg)
    data_cfg = cfg.get("data", {}) or {}
    source = data_cfg.get("default_source") or None
    source_name = str(data_cfg.get("default_source", "") or "")
    frequency = str(data_cfg.get("default_frequency", "1d"))

    art_path = resolve_frozen_model_path(cfg, artifact_path)
    meta_path = resolve_frozen_metadata_path(
        cfg, artifact_path=art_path, path=metadata_path
    )

    bench_all = storage.get_bars(
        bench_symbol, bench_exchange, source, frequency, 10000, db
    )
    bench_cut = _rows_on_or_before(bench_all, frozen_date)
    saved_symbols: dict[str, dict[str, Any]] = {}
    metadata_symbols: dict[str, dict[str, Any]] = {}
    skipped: list[dict[str, Any]] = []

    for sym, entry in (report.get("symbols") or {}).items():
        if not isinstance(entry, dict) or entry.get("status") != "evaluated":
            continue
        exchange = str(entry.get("exchange") or "NSE").strip().upper()
        model_name = (
            model_overrides.get(sym)
            if model_overrides is not None
            else entry.get("best_model")
        )
        if not model_name:
            skipped.append({"symbol": sym, "reason": "no selected model in report"})
            continue
        rows_all = storage.get_bars(sym, exchange, source, frequency, 10000, db)
        if not rows_all:
            skipped.append({"symbol": sym, "exchange": exchange, "reason": "no stored bars"})
            continue
        rows_cut = _rows_on_or_before(rows_all, frozen_date)
        if not rows_cut:
            skipped.append({
                "symbol": sym, "exchange": exchange,
                "reason": "no stored bars on or before frozen_on",
            })
            continue
        if not bench_cut:
            skipped.append({
                "symbol": sym, "exchange": exchange,
                "reason": "benchmark has no stored bars on or before frozen_on",
            })
            continue
        try:
            frame = build_feature_frame(
                rows_cut, bench_cut,
                horizon_days=h, **analysis_params,
            )
        except Exception as e:  # noqa: BLE001
            skipped.append({
                "symbol": sym, "exchange": exchange,
                "reason": f"feature build failed: {e}",
            })
            continue
        # Defensive boundary check: training frame must never contain a date
        # after the freeze date (labels also only use rows through frozen_on
        # because rows_cut/bench_cut were truncated before frame construction).
        if len(frame) and max(str(d) for d in frame["date"]) > frozen_iso:
            skipped.append({
                "symbol": sym, "exchange": exchange,
                "reason": "training frame crossed frozen_on boundary; skipped",
            })
            continue
        model, error = _fit_frozen_model(str(model_name), frame)
        if model is None:
            skipped.append({
                "symbol": sym, "exchange": exchange, "model": model_name,
                "reason": error or "fit failed",
            })
            continue
        train_end = str(frame["date"].iloc[-1]) if len(frame) else None
        train_start = str(frame["date"].iloc[0]) if len(frame) else None
        info = {
            "symbol": str(sym).upper(),
            "exchange": exchange,
            "model_name": str(model_name),
            "best_model": str(model_name),
            "model": model,
            "models": {str(model_name): model},
            "train_rows": int(len(frame)),
            "train_start_date": train_start,
            "train_end_date": train_end,
            "training_cutoff_date": frozen_iso,
            "frozen_on": frozen_iso,
        }
        saved_symbols[str(sym).upper()] = info
        metadata_symbols[str(sym).upper()] = {
            k: v for k, v in info.items() if k not in ("model", "models")
        }

    artifact: dict[str, Any] = {
        "schema_version": 1,
        "frozen_on": frozen_iso,
        "frozen_at": frozen_at,
        "horizon_days": h,
        "transaction_cost_pct": cost,
        "benchmark_symbol": bench_symbol,
        "benchmark_exchange": bench_exchange,
        "feature_columns": list(FEATURE_COLUMNS),
        "analysis_params": analysis_params,
        "target_definition": (
            f"label=1 when {h}-day forward return strictly beats "
            f"{bench_symbol} {h}-day forward return"
        ),
        "data_source": source_name,
        "frequency": frequency,
        "evaluation_rule": FROZEN_EVALUATION_RULE,
        "symbols": saved_symbols,
        "skipped": skipped,
    }
    art_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(artifact, art_path, compress=3)
    digest = hashlib.sha256(art_path.read_bytes()).hexdigest()

    metadata: dict[str, Any] = {
        "status": "frozen",
        "frozen_on": frozen_iso,
        "frozen_at": frozen_at,
        "artifact_path": _display_path(art_path),
        "metadata_path": _display_path(meta_path),
        "artifact_sha256": digest,
        "horizon_days": h,
        "transaction_cost_pct": cost,
        "benchmark_symbol": bench_symbol,
        "benchmark_exchange": bench_exchange,
        "models_saved": len(saved_symbols),
        "symbols_saved": sorted(saved_symbols.keys()),
        "symbols_skipped": [str(s["symbol"]) for s in skipped],
        "skipped": skipped,
        "evaluation_rule": FROZEN_EVALUATION_RULE,
        "status_label_template": (
            "frozen on {frozen_on}, {days} days of live out-of-sample"
        ),
        "symbols": metadata_symbols,
        "skipped_model_count": len(skipped),
    }
    meta_path.parent.mkdir(parents=True, exist_ok=True)
    meta_path.write_text(
        json.dumps(_json_safe(metadata), indent=2, allow_nan=False) + "\n",
        encoding="utf-8",
    )
    return metadata


def load_frozen_artifact(
    cfg: dict[str, Any] | None = None,
    path: str | Path | None = None,
) -> dict[str, Any] | None:
    """Load the saved joblib artifact, or None when absent/unreadable."""
    art_path = resolve_frozen_model_path(cfg, path)
    if not art_path.exists():
        return None
    try:
        artifact = joblib.load(art_path)
    except Exception:  # noqa: BLE001 — paper page degrades honestly if artifact is bad
        return None
    if not isinstance(artifact, dict) or not isinstance(artifact.get("symbols"), dict):
        return None
    if not artifact.get("frozen_on"):
        return None
    return artifact


def format_frozen_status_label(frozen_on: str | None, days: int) -> str | None:
    if not frozen_on:
        return None
    return f"frozen on {frozen_on}, {int(days)} days of live out-of-sample"


def frozen_forward_unavailable(
    message: str = "No frozen ML models saved yet — run `python -m src.ml.pipeline --report` to freeze models.",
) -> dict[str, Any]:
    return {
        "status": "unavailable",
        "frozen_on": None,
        "frozen_at": None,
        "days_of_live_oos": 0,
        "status_label": None,
        "message": message,
        "evaluation_rule": FROZEN_EVALUATION_RULE,
        "models_frozen": 0,
        "evaluated_symbols": [],
        "awaiting_symbols": [],
        "symbols": {},
        "predictions": [],
        "summary": {
            "symbols_with_forward_outcomes": 0,
            "evaluated_predictions": 0,
            "periods": 0,
            "active_trades": 0,
            "win_rate_pct": 0.0,
            "oos_accuracy": 0.0,
            "mean_symbol_net_return_pct": 0.0,
        },
        "disclaimer": ML_DISCLAIMER,
    }


def _build_post_freeze_frame(
    rows: list[dict[str, Any]],
    bench_rows: list[dict[str, Any]],
    frozen_date: date,
    horizon_days: int,
    analysis_params: dict[str, Any] | None = None,
) -> Any:
    """Build features with full trailing context, then keep ONLY rows > frozen_on.

    This helper is the forward evaluation boundary: the returned frame contains
    no observation dated on or before ``frozen_on``, so those rows can never be
    passed to a frozen model's ``predict`` or counted in forward metrics.
    """
    frame = build_feature_frame(
        rows, bench_rows,
        horizon_days=horizon_days,
        **(analysis_params or {}),
    )
    if frame.empty:
        return frame
    frozen_iso = frozen_date.isoformat()
    return frame[frame["date"].astype(str) > frozen_iso].reset_index(drop=True)


def evaluate_frozen_forward(
    artifact: dict[str, Any] | None,
    bars_by_key: dict[tuple[str, str], list[dict[str, Any]]],
    *,
    cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Evaluate saved frozen models strictly on stored rows after frozen_on."""
    del cfg  # artifact carries all settings needed for evaluation
    if not artifact:
        return frozen_forward_unavailable()
    symbols_art = artifact.get("symbols")
    if not isinstance(symbols_art, dict) or not artifact.get("frozen_on"):
        return frozen_forward_unavailable()
    try:
        frozen_date = date.fromisoformat(str(artifact["frozen_on"]))
    except ValueError:
        return frozen_forward_unavailable("Frozen model artifact has an invalid freeze date.")
    frozen_iso = frozen_date.isoformat()
    horizon = int(artifact.get("horizon_days") or 10)
    cost_pct = float(artifact.get("transaction_cost_pct") or 0.0)
    cost_frac = cost_pct / 100.0
    analysis_params = artifact.get("analysis_params") or {}
    if not isinstance(analysis_params, dict):
        analysis_params = {}
    bench_symbol = str(artifact.get("benchmark_symbol") or "^NSEI")
    bench_exchange = str(artifact.get("benchmark_exchange") or "NSE")
    bench_rows = _lookup_bars(bars_by_key, bench_symbol, bench_exchange)

    # Count distinct stored post-freeze sessions across frozen symbols + benchmark.
    live_dates: set[date] = set()
    all_keys = [
        (str(sym).upper(), str((info or {}).get("exchange") or "NSE").upper())
        for sym, info in symbols_art.items()
    ]
    all_keys.append((bench_symbol.upper(), bench_exchange.upper()))
    bar_cache: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for sym, exch in all_keys:
        key = (sym.upper(), exch.upper())
        rows = _lookup_bars(bars_by_key, sym, exch)
        bar_cache[key] = rows
        for row in rows:
            day = _parse_session_date(row)
            if day is not None and day > frozen_date:
                live_dates.add(day)
    days = len(live_dates)
    label = format_frozen_status_label(frozen_iso, days)

    predictions: list[dict[str, Any]] = []
    evaluated_symbols: list[dict[str, Any]] = []
    awaiting_symbols: list[dict[str, Any]] = []
    symbols_out: dict[str, dict[str, Any]] = {}

    for sym_raw, info in symbols_art.items():
        sym = str(sym_raw).upper()
        exch = str((info or {}).get("exchange") or "NSE").upper()
        model_name = str((info or {}).get("model_name") or (info or {}).get("best_model") or "")
        model = (info or {}).get("model")
        if model is None:
            models = (info or {}).get("models") or {}
            model = models.get(model_name) if isinstance(models, dict) else None
        if model is None:
            awaiting_symbols.append({
                "symbol": sym, "exchange": exch,
                "reason": "saved model object missing from artifact",
            })
            continue
        rows = bar_cache.get((sym, exch))
        if rows is None:
            rows = _lookup_bars(bars_by_key, sym, exch)
        if not rows:
            awaiting_symbols.append({
                "symbol": sym, "exchange": exch,
                "reason": "no stored bars available",
            })
            continue
        if not _rows_after(rows, frozen_date):
            awaiting_symbols.append({
                "symbol": sym, "exchange": exch,
                "reason": "no stored bars strictly after frozen_on",
            })
            continue
        if not bench_rows:
            awaiting_symbols.append({
                "symbol": sym, "exchange": exch,
                "reason": "benchmark bars unavailable for forward features",
            })
            continue
        try:
            frame = _build_post_freeze_frame(
                rows, bench_rows, frozen_date, horizon, analysis_params
            )
        except Exception as e:  # noqa: BLE001 — isolated per symbol
            awaiting_symbols.append({
                "symbol": sym, "exchange": exch,
                "reason": f"post-freeze feature build failed: {e}",
            })
            continue
        if frame.empty:
            awaiting_symbols.append({
                "symbol": sym, "exchange": exch,
                "reason": (
                    "awaiting realized forward outcomes strictly after frozen_on "
                    f"(needs {horizon}-day horizon and warm-up history)"
                ),
            })
            continue
        # Hard boundary assertion: every evaluation row is > frozen_on.
        if bool((frame["date"].astype(str) <= frozen_iso).any()):
            raise ValueError("frozen forward boundary violated: pre-freeze row present")
        x = frame[FEATURE_COLUMNS].to_numpy(dtype=float)
        try:
            raw_pred = np.asarray(model.predict(x))
            preds = raw_pred.astype(int).reshape(-1)
        except Exception as e:  # noqa: BLE001
            awaiting_symbols.append({
                "symbol": sym, "exchange": exch,
                "reason": f"frozen model prediction failed: {e}",
            })
            continue
        if len(preds) != len(frame):
            awaiting_symbols.append({
                "symbol": sym, "exchange": exch,
                "reason": "frozen model returned unexpected prediction length",
            })
            continue

        sym_preds: list[dict[str, Any]] = []
        for i in range(len(frame)):
            day = str(frame["date"].iloc[i])
            pred = int(preds[i])
            fwd = float(frame["forward_return"].iloc[i])
            bench_fwd = float(frame["benchmark_forward_return"].iloc[i])
            label_y = int(frame["label"].iloc[i])
            net = (fwd - cost_frac) if pred == 1 else 0.0
            rec = {
                "symbol": sym,
                "exchange": exch,
                "model": model_name,
                "date": day,
                "frozen_on": frozen_iso,
                "prediction": pred,
                "signal": "BUY" if pred == 1 else "NO-TRADE",
                "forward_return_pct": round(fwd * 100.0, 6),
                "benchmark_forward_return_pct": round(bench_fwd * 100.0, 6),
                "net_return_pct": round(net * 100.0, 6),
                "label": label_y,
                "correct": bool(pred == label_y),
            }
            sym_preds.append(rec)
            predictions.append(rec)

        # Overlap-aware simulation: non-overlapping horizon-spaced post-freeze rows.
        period_positions = list(range(0, len(frame), horizon))
        equity = 1.0
        active = 0
        wins = 0
        for pos in period_positions:
            if int(preds[pos]) != 1:
                continue
            fwd = float(frame["forward_return"].iloc[pos])
            net = fwd - cost_frac
            active += 1
            if net > 0:
                wins += 1
            equity *= (1.0 + net)
        correct = sum(1 for r in sym_preds if r["correct"])
        latest_date = str(frame["date"].iloc[-1])
        sym_result = {
            "symbol": sym,
            "exchange": exch,
            "model": model_name,
            "status": "evaluated",
            "first_forward_date": str(frame["date"].iloc[0]),
            "latest_forward_date": latest_date,
            "predictions": len(sym_preds),
            "effective_sample_size": len(period_positions),
            "periods": len(period_positions),
            "active_trades": active,
            "winning_trades": wins,
            "win_rate_pct": round((wins / active * 100.0) if active else 0.0, 6),
            "oos_accuracy": round(correct / len(sym_preds), 6),
            "net_return_pct": round((equity - 1.0) * 100.0, 6),
            "last_signal": "BUY" if int(preds[-1]) == 1 else "NO-TRADE",
            "latest_date": latest_date,
        }
        evaluated_symbols.append(sym_result)
        symbols_out[sym] = {
            **sym_result,
            "symbol_predictions": sym_preds,
        }

    status = "ok" if evaluated_symbols else "awaiting_forward_data"
    total_preds = len(predictions)
    total_correct = sum(1 for p in predictions if p["correct"])
    total_periods = sum(int(s["periods"]) for s in evaluated_symbols)
    total_active = sum(int(s["active_trades"]) for s in evaluated_symbols)
    total_wins = sum(int(s["winning_trades"]) for s in evaluated_symbols)
    agg_win_rate = (total_wins / total_active * 100.0) if total_active else 0.0
    mean_net = (
        sum(float(s["net_return_pct"]) for s in evaluated_symbols)
        / len(evaluated_symbols)
        if evaluated_symbols else 0.0
    )
    summary = {
        "symbols_with_forward_outcomes": len(evaluated_symbols),
        "symbols_awaiting": len(awaiting_symbols),
        "evaluated_predictions": total_preds,
        "periods": total_periods,
        "active_trades": total_active,
        "win_rate_pct": round(agg_win_rate, 6),
        "oos_accuracy": round((total_correct / total_preds) if total_preds else 0.0, 6),
        "mean_symbol_net_return_pct": round(mean_net, 6),
    }
    return {
        "status": status,
        "frozen_on": frozen_iso,
        "frozen_at": artifact.get("frozen_at"),
        "days_of_live_oos": days,
        "status_label": label,
        "message": label,
        "evaluation_rule": FROZEN_EVALUATION_RULE,
        "horizon_days": horizon,
        "transaction_cost_pct": cost_pct,
        "models_frozen": len(symbols_art),
        "evaluated_symbols": evaluated_symbols,
        "awaiting_symbols": awaiting_symbols,
        "symbols": symbols_out,
        "predictions": predictions,
        "summary": summary,
        "disclaimer": ML_DISCLAIMER,
    }


__all__ = [
    "DEFAULT_FROZEN_METADATA_RELATIVE_PATH",
    "DEFAULT_FROZEN_MODEL_RELATIVE_PATH",
    "FROZEN_EVALUATION_RULE",
    "evaluate_frozen_forward",
    "format_frozen_status_label",
    "freeze_trained_models",
    "frozen_forward_unavailable",
    "load_frozen_artifact",
    "resolve_frozen_metadata_path",
    "resolve_frozen_model_path",
]
