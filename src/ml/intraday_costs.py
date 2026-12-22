"""Explicit per-trade intraday cost model and long-or-cash simulation.

Models the three requested frictions for a long intraday trade:
- brokerage: flat INR per order + optional percentage of turnover, on both
  the buy (entry) and sell (exit) legs;
- STT: configured percentage applied to the sell/exit turnover only;
- slippage: configured basis points per side applied adversely to both the
  entry and exit notional.

The default values are explicit configurable research assumptions (see
``config.yaml`` -> ``ml.intraday.costs``), not a claim about any broker's
current tariff. All trades use the configured fixed notional; no orders or
broker code exist here.
"""
from __future__ import annotations

import math
from typing import Any, Mapping, Sequence

import pandas as pd

from src.ml.intraday_config import DEFAULT_INTRADAY_SETTINGS

DEFAULT_COSTS: dict[str, float] = dict(DEFAULT_INTRADAY_SETTINGS["costs"])


def _validated_costs(costs: Mapping[str, Any] | None) -> dict[str, float]:
    merged = dict(DEFAULT_COSTS)
    if costs:
        merged.update({k: costs[k] for k in DEFAULT_COSTS if k in costs})
        unknown = set(costs) - set(DEFAULT_COSTS)
        if unknown:
            raise ValueError(f"unknown intraday cost key(s): {sorted(unknown)}")
    out: dict[str, float] = {}
    for key, value in merged.items():
        if isinstance(value, bool):
            raise ValueError(f"intraday cost {key} must be a finite non-negative number")
        try:
            f = float(value)
        except (TypeError, ValueError) as e:
            raise ValueError(f"intraday cost {key} must be a finite non-negative number") from e
        if not math.isfinite(f) or f < 0.0:
            raise ValueError(f"intraday cost {key} must be a finite non-negative number")
        out[key] = f
    if out["trade_notional_inr"] <= 0.0:
        raise ValueError("intraday cost trade_notional_inr must be > 0")
    return out


def intraday_trade_cost(
    gross_return: float,
    costs: Mapping[str, Any] | None = None,
) -> dict[str, float]:
    """Return the exact cost breakdown for one long round-trip trade.

    ``gross_return`` is the close-to-close return over the holding horizon.
    The exit notional is ``entry_notional * (1 + gross_return)``. Entry and
    exit both pay brokerage and adverse slippage; STT is charged on the sell
    leg only. ``net_return = gross_return - total_cost_inr / entry_notional``.
    """
    cfg = _validated_costs(costs)
    try:
        gross = float(gross_return)
    except (TypeError, ValueError) as e:
        raise ValueError("gross_return must be a finite number > -1") from e
    if not math.isfinite(gross) or gross <= -1.0:
        raise ValueError("gross_return must be a finite number > -1")
    notional = cfg["trade_notional_inr"]
    exit_notional = notional * (1.0 + gross)

    brokerage_entry = (
        cfg["brokerage_flat_per_order_inr"]
        + cfg["brokerage_pct_per_order"] / 100.0 * notional
    )
    brokerage_exit = (
        cfg["brokerage_flat_per_order_inr"]
        + cfg["brokerage_pct_per_order"] / 100.0 * exit_notional
    )
    brokerage = brokerage_entry + brokerage_exit
    stt = cfg["stt_sell_pct"] / 100.0 * exit_notional
    slippage = cfg["slippage_bps_per_side"] / 10_000.0 * (notional + exit_notional)
    total_cost = brokerage + stt + slippage
    cost_pct = total_cost / notional * 100.0
    net_return = gross - total_cost / notional
    turnover = notional + exit_notional
    return {
        "gross_return": gross,
        "entry_notional_inr": notional,
        "exit_notional_inr": exit_notional,
        "turnover_inr": turnover,
        "brokerage_inr": brokerage,
        "stt_inr": stt,
        "slippage_inr": slippage,
        "total_cost_inr": total_cost,
        "brokerage_pct_of_entry": brokerage / notional * 100.0,
        "stt_pct_of_entry": stt / notional * 100.0,
        "slippage_pct_of_entry": slippage / notional * 100.0,
        "cost_pct_of_entry": cost_pct,
        "net_return": net_return,
    }


def simulate_intraday_strategy(
    frame: pd.DataFrame,
    signals_by_pos: Mapping[int, bool | int],
    horizon_bars: int,
    costs: Mapping[str, Any] | None = None,
    *,
    schedule: Sequence[int] | None = None,
    include_curve: bool = False,
) -> dict[str, Any]:
    """Compound a long-or-cash intraday strategy with explicit trade costs.

    Only positions in ``schedule`` are traded, each for one non-overlapping
    ``horizon_bars`` forward period using the precomputed same-session
    ``forward_return`` in ``frame``. Active signals pay the full cost model;
    cash periods pay nothing. Reports gross/net return, cost drag, turnover
    and aggregated cost components so the cost drag is visible next to the
    signal metrics.
    """
    h = int(horizon_bars)
    if h < 1:
        raise ValueError("horizon_bars must be >= 1")
    if "forward_return" not in frame.columns:
        raise ValueError("frame must contain forward_return")
    cfg = _validated_costs(costs)
    if schedule is None:
        positions = list(range(0, len(frame), h))
    else:
        positions = [int(p) for p in schedule if 0 <= int(p) < len(frame)]
    equity = 1.0
    gross_equity = 1.0
    peak = 1.0
    max_dd = 0.0
    wins = 0
    active_trades = 0
    total_cost_pct_sum = 0.0
    totals = {
        "turnover_inr": 0.0,
        "brokerage_inr": 0.0,
        "stt_inr": 0.0,
        "slippage_inr": 0.0,
        "total_cost_inr": 0.0,
    }
    curve: list[dict[str, Any]] = []
    for pos in positions:
        try:
            gross = float(frame["forward_return"].iloc[pos])
        except (TypeError, ValueError) as e:
            raise ValueError(f"non-numeric forward_return at row {pos}") from e
        if not math.isfinite(gross) or gross <= -1.0:
            raise ValueError(f"invalid forward_return at row {pos}: {gross!r}")
        signal = bool(signals_by_pos.get(pos, 0))
        net = 0.0
        if signal:
            trade = intraday_trade_cost(gross, cfg)
            net = trade["net_return"]
            active_trades += 1
            if net > 0.0:
                wins += 1
            equity *= 1.0 + net
            gross_equity *= 1.0 + gross
            total_cost_pct_sum += trade["cost_pct_of_entry"]
            for key in totals:
                totals[key] += trade[key]
        peak = max(peak, equity)
        if peak > 0.0:
            max_dd = max(max_dd, (peak - equity) / peak * 100.0)
        if include_curve:
            label = None
            for col in ("timestamp", "date"):
                if col in frame.columns:
                    label = str(frame[col].iloc[pos])
                    break
            curve.append({
                "position": pos,
                "timestamp": label,
                "signal": signal,
                "equity": round(equity, 6),
            })
    gross_return_pct = (gross_equity - 1.0) * 100.0
    net_return_pct = (equity - 1.0) * 100.0
    out: dict[str, Any] = {
        "return_pct": round(net_return_pct, 6),
        "strategy_return_pct": round(net_return_pct, 6),
        "gross_return_pct": round(gross_return_pct, 6),
        "cost_drag_pct": round(gross_return_pct - net_return_pct, 6),
        "total_cost_pct_sum": round(total_cost_pct_sum, 6),
        "avg_cost_pct_per_active_trade": round(
            (total_cost_pct_sum / active_trades) if active_trades else 0.0, 6
        ),
        "trades": active_trades,
        "periods": len(positions),
        "max_drawdown_pct": round(max_dd, 6),
        "win_rate_pct": round(
            (wins / active_trades * 100.0) if active_trades else 0.0, 6
        ),
        "turnover_inr": round(totals["turnover_inr"], 2),
        "turnover_per_period_inr": round(
            (totals["turnover_inr"] / len(positions)) if positions else 0.0, 2
        ),
        "turnover_per_active_trade_inr": round(
            (totals["turnover_inr"] / active_trades) if active_trades else 0.0, 2
        ),
        "brokerage_inr": round(totals["brokerage_inr"], 2),
        "stt_inr": round(totals["stt_inr"], 2),
        "slippage_inr": round(totals["slippage_inr"], 2),
        "total_cost_inr": round(totals["total_cost_inr"], 2),
        "horizon_bars": h,
    }
    if include_curve:
        out["equity_curve"] = curve
    return out


__all__ = [
    "DEFAULT_COSTS",
    "intraday_trade_cost",
    "simulate_intraday_strategy",
]
