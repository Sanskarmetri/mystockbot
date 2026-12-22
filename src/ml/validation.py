"""Expanding walk-forward validation, OOS classification metrics, and cost-aware
strategy simulation vs the 6-rule engine, buy-and-hold and Nifty.

Fairness / leakage invariants
-----------------------------
- Splits are chronological; training always starts at sample 0 (expanding) and
  never contains a test index. A gap of at least ``max(gap_days, horizon_days)``
  bars separates the last training row from the first test row so training
  labels (which look ``horizon_days`` ahead) cannot peek into the test window.
- There is no random shuffle of rows. Model internals use fixed seeds only.
- Strategies trade non-overlapping ``horizon_days`` periods and pay the
  configured round-trip ``cost_pct`` on every active trade.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Iterable

import numpy as np
import pandas as pd

from src.analysis.report import AnalysisReport
from src.ml.constants import ML_DISCLAIMER, NO_ML_EDGE_MESSAGE
from src.ml.features import FEATURE_COLUMNS
from src.ml.hardening import non_overlapping_accuracy
from src.ml.models import MODEL_NAMES, fit_predict
from src.ml.profiling import stage_ctx
from src.strategy.baseline import evaluate
from src.strategy.models import StrategyConfig

__all__ = [
    "ML_DISCLAIMER",
    "NO_ML_EDGE_MESSAGE",
    "WalkForwardSplit",
    "expanding_walk_forward_splits",
    "simulate_strategy",
]
BASELINE_KEYS = ("rules_engine", "buy_and_hold", "nifty")


@dataclass(frozen=True)
class WalkForwardSplit:
    """Chronological expanding split (all bounds are positional, end-exclusive)."""

    fold: int
    train_start: int
    train_end: int
    gap_start: int
    gap_end: int
    test_start: int
    test_end: int

    @property
    def train_size(self) -> int:
        return self.train_end - self.train_start

    @property
    def test_size(self) -> int:
        return self.test_end - self.test_start

    @property
    def gap_size(self) -> int:
        return self.gap_end - self.gap_start


def expanding_walk_forward_splits(
    n_samples: int,
    *,
    min_train_size: int,
    test_size: int,
    gap_days: int = 0,
    horizon_days: int = 0,
) -> list[WalkForwardSplit]:
    """Build purged expanding walk-forward splits over chronological samples.

    ``gap_days`` is the configured separation between train end and test start.
    Because labels look ``horizon_days`` forward, the effective purge gap is at
    least the label horizon (otherwise a training label could use a price from
    the test window). The first test starts after ``min_train_size`` train rows
    plus the effective gap; each subsequent test is the next contiguous block
    and the training window expands to include all older rows.
    """
    n = int(n_samples)
    min_train = int(min_train_size)
    test = int(test_size)
    gap = int(gap_days)
    horizon = int(horizon_days)
    if n < 0:
        raise ValueError("n_samples must be >= 0")
    if min_train < 1:
        raise ValueError("min_train_size must be >= 1")
    if test < 1:
        raise ValueError("test_size must be >= 1")
    if gap < 0:
        raise ValueError("gap_days must be >= 0")
    if horizon < 0:
        raise ValueError("horizon_days must be >= 0")

    effective_gap = max(gap, horizon)
    splits: list[WalkForwardSplit] = []
    test_start = min_train + effective_gap
    fold = 1
    while test_start < n:
        train_end = test_start - effective_gap
        test_end = min(test_start + test, n)
        if train_end < min_train:
            break
        splits.append(
            WalkForwardSplit(
                fold=fold,
                train_start=0,
                train_end=train_end,
                gap_start=train_end,
                gap_end=test_start,
                test_start=test_start,
                test_end=test_end,
            )
        )
        fold += 1
        test_start = test_end
    return splits


def split_indices(split: WalkForwardSplit) -> tuple[np.ndarray, np.ndarray]:
    """Return (train_indices, test_indices) arrays for a split."""
    return (
        np.arange(split.train_start, split.train_end, dtype=int),
        np.arange(split.test_start, split.test_end, dtype=int),
    )


def rebalance_schedule(n_rows: int, start_pos: int, horizon_days: int) -> list[int]:
    """Non-overlapping horizon-spaced rebalance rows starting at ``start_pos``."""
    h = int(horizon_days)
    if h < 1:
        raise ValueError("horizon_days must be >= 1")
    return list(range(max(0, int(start_pos)), int(n_rows), h))


def _max_drawdown_pct(values: Iterable[float]) -> float:
    peak = None
    mdd = 0.0
    for v in values:
        f = float(v)
        if not math.isfinite(f):
            continue
        if peak is None or f > peak:
            peak = f
        if peak and peak > 0:
            mdd = max(mdd, (peak - f) / peak * 100.0)
    return float(mdd)


def simulate_strategy(
    frame: pd.DataFrame,
    signals_by_pos: dict[int, bool | int],
    horizon_days: int,
    cost_pct: float,
    *,
    schedule: list[int] | None = None,
    first_pos: int | None = None,
    include_curve: bool = True,
) -> dict[str, Any]:
    """Compound non-overlapping long/cash strategy returns after costs.

    Each selected row uses its precomputed forward return (close[t+h]/close[t]-1)
    when the signal is truthy; otherwise the period earns 0 cash return. Every
    active trade pays ``cost_pct`` percent (round-trip, deducted from that
    trade's return). Drawdown and win rate are computed on the OOS periods.
    """
    cost = float(cost_pct)
    if not math.isfinite(cost) or cost < 0:
        raise ValueError("cost_pct must be finite and >= 0")
    if schedule is None:
        start = int(first_pos if first_pos is not None else 0)
        schedule = rebalance_schedule(len(frame), start, horizon_days)
    schedule = [int(p) for p in schedule if 0 <= int(p) < len(frame)]

    equity = 1.0
    gross_equity = 1.0
    peak = 1.0
    max_dd = 0.0
    wins = 0
    active_trades = 0
    curve: list[dict[str, Any]] = []
    cost_frac = cost / 100.0

    for pos in schedule:
        gross = float(frame["forward_return"].iloc[pos])
        if not math.isfinite(gross):
            gross = 0.0
        signal = bool(signals_by_pos.get(pos, 0))
        if signal:
            net = gross - cost_frac
            active_trades += 1
            if net > 0:
                wins += 1
            equity *= (1.0 + net)
            gross_equity *= (1.0 + gross)
        else:
            net = 0.0
        peak = max(peak, equity)
        if peak > 0:
            max_dd = max(max_dd, (peak - equity) / peak * 100.0)
        if include_curve and "date" in frame.columns:
            curve.append({"date": str(frame["date"].iloc[pos]), "equity": round(equity, 6)})

    total_return = (equity - 1.0) * 100.0
    gross_return = (gross_equity - 1.0) * 100.0
    out: dict[str, Any] = {
        "return_pct": round(total_return, 6),
        "strategy_return_pct": round(total_return, 6),
        "gross_return_pct": round(gross_return, 6),
        "cost_pct_per_trade": cost,
        "max_drawdown_pct": round(max_dd, 6),
        "win_rate_pct": round((wins / active_trades * 100.0) if active_trades else 0.0, 6),
        "trades": active_trades,
        "periods": len(schedule),
    }
    if include_curve:
        out["equity_curve"] = curve
    return out


def buy_and_hold_metrics(
    frame: pd.DataFrame,
    first_pos: int,
    last_pos: int,
    cost_pct: float,
    *,
    benchmark: bool = False,
    include_curve: bool = True,
) -> dict[str, Any]:
    """One buy-and-hold trade from first rebalance through the last forward end."""
    cost = float(cost_pct)
    if not math.isfinite(cost) or cost < 0:
        raise ValueError("cost_pct must be finite and >= 0")
    if len(frame) == 0 or last_pos < first_pos:
        return {
            "return_pct": 0.0, "strategy_return_pct": 0.0, "gross_return_pct": 0.0,
            "cost_pct_per_trade": cost, "max_drawdown_pct": 0.0,
            "win_rate_pct": 0.0, "trades": 0, "periods": 0,
        }
    start_col = "benchmark_close" if benchmark else "close"
    end_col = "benchmark_forward_end_close" if benchmark else "forward_end_close"
    start_px = float(frame[start_col].iloc[first_pos])
    end_px = float(frame[end_col].iloc[last_pos])
    if not (math.isfinite(start_px) and start_px > 0 and math.isfinite(end_px)):
        gross = 0.0
        start_px = 1.0
        end_px = 1.0
        prices = [1.0]
    else:
        gross = end_px / start_px - 1.0
        prices = [
            float(frame[start_col].iloc[p]) / start_px for p in range(first_pos, last_pos + 1)
        ]
        prices.append(end_px / start_px)
    frac = cost / 100.0
    net = gross - frac
    net_prices = [1.0] + [p * (1.0 - frac) for p in prices]
    mdd = _max_drawdown_pct(net_prices)
    out: dict[str, Any] = {
        "return_pct": round(net * 100.0, 6),
        "strategy_return_pct": round(net * 100.0, 6),
        "gross_return_pct": round(gross * 100.0, 6),
        "cost_pct_per_trade": cost,
        "max_drawdown_pct": round(mdd, 6),
        "win_rate_pct": 100.0 if net > 0 else 0.0,
        "trades": 1,
        "periods": 1,
    }
    if include_curve:
        out["equity_curve"] = (
            [{"date": str(frame["date"].iloc[first_pos]), "equity": 1.0},
             {"date": str(frame["date"].iloc[last_pos]), "equity": round(1.0 + net, 6)}]
        )
    return out


def classification_metrics(y_true: np.ndarray, y_pred: np.ndarray) -> dict[str, Any]:
    """OOS accuracy/precision for labels 1='beat Nifty over forward horizon'."""
    yt = np.asarray(y_true).astype(int)
    yp = np.asarray(y_pred).astype(int)
    if yt.size != yp.size:
        raise ValueError("y_true and y_pred length mismatch")
    n = int(yt.size)
    if n == 0:
        return {
            "oos_accuracy": None, "oos_precision": None,
            "test_predictions": 0, "predicted_positive": 0, "actual_positive": 0,
        }
    tp = int(np.sum((yp == 1) & (yt == 1)))
    fp = int(np.sum((yp == 1) & (yt == 0)))
    acc = float(np.mean(yt == yp))
    prec = (tp / (tp + fp)) if (tp + fp) > 0 else 0.0
    return {
        "oos_accuracy": round(acc, 6),
        "oos_precision": round(prec, 6),
        "test_predictions": n,
        "predicted_positive": int(np.sum(yp == 1)),
        "actual_positive": int(np.sum(yt == 1)),
    }


def rule_engine_buy_signal(
    row: pd.Series,
    *,
    symbol: str,
    exchange: str,
    strategy_cfg: StrategyConfig,
    analysis_params: dict[str, int] | None = None,
) -> bool:
    """Evaluate the actual 6-rule baseline as of one historical feature row.

    Uses only the trailing indicator values stored in that row and marks data
    fresh as of the bar's own session close (no historical row is judged stale
    against today's wall clock). Never uses future bars.
    """
    raw_ts = row.get("timestamp")
    try:
        ts = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        ts = datetime.now(timezone.utc)
    analysis = AnalysisReport(
        symbol=symbol,
        exchange=exchange,
        data_source="stored",
        frequency="1d",
        bar_count=int(row["bar_number"]),
        latest_timestamp=ts,
        latest_close=float(row["close"]),
        data_freshness="FRESH — historical evaluation as of bar close",
        stale=False,
        sma_short=float(row["raw_sma_short"]),
        sma_long=float(row["raw_sma_long"]),
        rsi=float(row["raw_rsi"]),
        macd=float(row["raw_macd"]),
        macd_signal=float(row["raw_macd_signal"]),
        macd_histogram=float(row["raw_macd_histogram"]),
        atr=float(row["raw_atr"]),
        volume_ratio=float(row["raw_volume_ratio"]),
        parameters=dict(analysis_params or {}),
    )
    result = evaluate(analysis, strategy_cfg, now=ts)
    return result.signal == "BUY"


def evaluate_models_and_baselines(
    frame: pd.DataFrame,
    splits: list[WalkForwardSplit],
    *,
    model_names: list[str] | tuple[str, ...] = MODEL_NAMES,
    horizon_days: int = 10,
    cost_pct: float = 0.2,
    strategy_cfg: StrategyConfig | None = None,
    symbol: str = "",
    exchange: str = "NSE",
    analysis_params: dict[str, int] | None = None,
    include_curves: bool = False,
    profiler: Any | None = None,
) -> dict[str, Any]:
    """Run OOS walk-forward models, rules engine and passive baselines.

    Returns models, baselines, classification metrics and strategy metrics.
    ``include_curves=False`` keeps report JSON compact (metrics only).
    """
    if not splits:
        raise ValueError("walk-forward splits required")
    if len(frame) == 0:
        raise ValueError("feature frame required")
    x = frame[FEATURE_COLUMNS].to_numpy(dtype=float)
    y = frame["label"].to_numpy(dtype=int)
    test_positions = np.concatenate(
        [np.arange(s.test_start, s.test_end, dtype=int) for s in splits]
    )
    first_test = int(splits[0].test_start)
    schedule = rebalance_schedule(len(frame), first_test, horizon_days)
    if not schedule:
        raise ValueError("no rebalance rows in OOS period")

    models: dict[str, dict[str, Any]] = {}
    model_predictions: dict[str, np.ndarray] = {}
    for name in model_names:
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
            metrics = simulate_strategy(
                frame, signals, horizon_days, cost_pct, schedule=schedule,
                include_curve=include_curves,
            )
            metrics.update(cls)
            # Raw one-sided p-value on non-overlapping horizon-spaced OOS periods.
            # The family-wide correction is applied after all symbols are evaluated.
            effective = non_overlapping_accuracy(y, preds, schedule)
            metrics.update(effective)
            metrics.update({
                "model": name,
                "folds": len(splits),
                "long_signals_in_schedule": int(sum(signals.values())),
            })
            models[name] = metrics

    cfg = strategy_cfg or StrategyConfig()
    rule_cache: dict[int, bool] = {}

    def rule_signal_at(pos: int) -> bool:
        if pos not in rule_cache:
            rule_cache[pos] = rule_engine_buy_signal(
                frame.iloc[pos], symbol=symbol, exchange=exchange,
                strategy_cfg=cfg, analysis_params=analysis_params,
            )
        return rule_cache[pos]

    with stage_ctx(
        profiler, "evaluation",
        rows_in=len(schedule), rows_out=len(schedule),
        row_counts={
            "baseline_evaluations": 3,
            "rebalance_periods": len(schedule),
        },
        operation="baselines",
    ):
        rule_signals: dict[int, bool] = {pos: rule_signal_at(pos) for pos in schedule}
        rules_metrics = simulate_strategy(
            frame, rule_signals, horizon_days, cost_pct, schedule=schedule,
            include_curve=include_curves,
        )
        rules_metrics.update({
            "label": "6-rule deterministic engine",
            "buy_signals_in_schedule": int(sum(rule_signals.values())),
        })

        first_pos, last_pos = schedule[0], schedule[-1]
        buy_hold = buy_and_hold_metrics(
            frame, first_pos, last_pos, cost_pct, benchmark=False,
            include_curve=include_curves,
        )
        buy_hold["label"] = "Buy & hold"
        nifty = buy_and_hold_metrics(
            frame, first_pos, last_pos, cost_pct, benchmark=True,
            include_curve=include_curves,
        )
        nifty["label"] = "Nifty 50 (^NSEI benchmark)"

    # Per-fold return breakdown for robustness diagnostics (window shares).
    fold_results: list[dict[str, Any]] = []
    with stage_ctx(
        profiler, "evaluation",
        rows_in=len(splits), row_counts={"folds_evaluated": len(splits)},
        operation="fold_robustness",
    ) as fold_stage:
        for split in splits:
            fold_schedule = rebalance_schedule(
                split.test_end, split.test_start, horizon_days
            )
            fold_schedule = [
                p for p in fold_schedule if split.test_start <= p < split.test_end
            ]
            if not fold_schedule:
                continue
            fold_stage.rows_out += len(fold_schedule)
            fold_model_returns: dict[str, float] = {}
            for name, preds in model_predictions.items():
                fold_signals = {p: bool(preds[p] == 1) for p in fold_schedule}
                fold_metrics = simulate_strategy(
                    frame, fold_signals, horizon_days, cost_pct,
                    schedule=fold_schedule, include_curve=False,
                )
                fold_model_returns[name] = float(fold_metrics["return_pct"])
            fold_rule_signals = {p: rule_signal_at(p) for p in fold_schedule}
            fold_rules = simulate_strategy(
                frame, fold_rule_signals, horizon_days, cost_pct,
                schedule=fold_schedule, include_curve=False,
            )
            fold_first, fold_last = fold_schedule[0], fold_schedule[-1]
            fold_bh = buy_and_hold_metrics(
                frame, fold_first, fold_last, cost_pct, benchmark=False,
                include_curve=False,
            )
            fold_nifty = buy_and_hold_metrics(
                frame, fold_first, fold_last, cost_pct, benchmark=True,
                include_curve=False,
            )
            fold_results.append({
                "fold": split.fold,
                "test_start_date": str(frame["date"].iloc[split.test_start]),
                "test_end_date": str(frame["date"].iloc[split.test_end - 1]),
                "rebalance_periods": len(fold_schedule),
                "models_return_pct": fold_model_returns,
                "baselines_return_pct": {
                    "rules_engine": float(fold_rules["return_pct"]),
                    "buy_and_hold": float(fold_bh["return_pct"]),
                    "nifty": float(fold_nifty["return_pct"]),
                },
            })

    return {
        "models": models,
        "baselines": {
            "rules_engine": rules_metrics,
            "buy_and_hold": buy_hold,
            "nifty": nifty,
        },
        "first_test_date": str(frame["date"].iloc[first_test]),
        "last_test_date": str(frame["date"].iloc[test_positions[-1]]),
        "rebalance_periods": len(schedule),
        "effective_sample_size": len(schedule),
        "effective_sample_size_definition": (
            "non-overlapping horizon-spaced OOS periods; overlapping "
            f"{int(horizon_days)}-day targets are not counted as independent samples"
        ),
        "fold_results": fold_results,
    }


def select_best_model(
    models: dict[str, dict[str, Any]],
    model_order: Iterable[str] = MODEL_NAMES,
) -> tuple[str | None, dict[str, Any] | None]:
    """Best model = highest OOS strategy return after costs (deterministic tie)."""
    if not models:
        return None, None
    order = [n for n in model_order if n in models]
    order += [n for n in models if n not in order]
    best_name = sorted(
        order,
        key=lambda n: (-float(models[n].get("return_pct", 0.0)), order.index(n)),
    )[0]
    return best_name, models[best_name]


def beats_all_baselines(
    best_metrics: dict[str, Any] | None,
    baselines: dict[str, dict[str, Any]],
) -> bool:
    """True only when best model's net OOS return strictly beats every baseline."""
    if not best_metrics:
        return False
    best_ret = float(best_metrics.get("return_pct", float("-inf")))
    if not math.isfinite(best_ret):
        return False
    for key in BASELINE_KEYS:
        base = baselines.get(key)
        if not base or "return_pct" not in base:
            return False
        base_ret = float(base["return_pct"])
        if not math.isfinite(base_ret) or not (best_ret > base_ret):
            return False
    return True


def walk_forward_windows(frame: pd.DataFrame, splits: list[WalkForwardSplit]) -> list[dict[str, Any]]:
    """Compact human-readable fold boundaries for the comparison report."""
    out = []
    for s in splits:
        out.append({
            "fold": s.fold,
            "train_start_date": str(frame["date"].iloc[s.train_start]),
            "train_end_date": str(frame["date"].iloc[s.train_end - 1]),
            "gap_start_date": str(frame["date"].iloc[s.gap_start]),
            "gap_end_date": str(frame["date"].iloc[s.gap_end - 1]),
            "test_start_date": str(frame["date"].iloc[s.test_start]),
            "test_end_date": str(frame["date"].iloc[s.test_end - 1]),
            "train_size": s.train_size,
            "gap_size": s.gap_size,
            "test_size": s.test_size,
        })
    return out
