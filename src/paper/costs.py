"""Paper-trading cost model (pure, configurable, no broker/network).

Models Indian equity delivery charges for virtual trades only:
brokerage (flat + %), STT, exchange transaction, SEBI, stamp duty (buy),
GST on brokerage + exchange + SEBI, and price slippage.

Nothing here places an order or claims real execution.
"""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

COST_KEYS = (
    "brokerage_flat",
    "brokerage_pct",
    "stt_pct",
    "exchange_txn_pct",
    "sebi_pct",
    "stamp_duty_pct",
    "gst_pct",
    "slippage_pct",
)

# Illustrative defaults for the bot-picks track (all configurable in config.yaml).
DEFAULT_COST_CONFIG: dict[str, float] = {
    "brokerage_flat": 20.0,
    "brokerage_pct": 0.0,
    "stt_pct": 0.1,
    "exchange_txn_pct": 0.00325,
    "sebi_pct": 0.0001,
    "stamp_duty_pct": 0.015,
    "gst_pct": 18.0,
    "slippage_pct": 0.1,
}

# Index SIP is an index-fund-style benchmark by default (no explicit charges);
# override with paper.index_costs to model a tradable proxy's costs too.
ZERO_COST_CONFIG: dict[str, float] = {k: 0.0 for k in COST_KEYS}


def normalize_cost_config(
    raw: Mapping[str, Any] | None, base: Mapping[str, float]
) -> dict[str, float]:
    """Merge a config mapping over defaults; unknown keys are rejected."""
    out = {k: float(base[k]) for k in COST_KEYS}
    if raw is None:
        return out
    if not isinstance(raw, Mapping):
        raise ValueError("paper cost configuration must be a mapping")
    unknown = set(raw) - set(COST_KEYS)
    if unknown:
        raise ValueError(f"unknown paper cost key(s): {', '.join(sorted(unknown))}")
    for k, v in raw.items():
        try:
            val = float(v)
        except (TypeError, ValueError) as e:
            raise ValueError(f"paper cost {k} must be numeric (got {v!r})") from e
        if val < 0:
            raise ValueError(f"paper cost {k} must be >= 0 (got {val})")
        out[k] = val
    return out


def trade_costs(turnover: float, cost_cfg: Mapping[str, float], side: str = "buy") -> dict[str, float]:
    """Explicit charges for one trade at execution turnover (INR).

    GST applies to brokerage + exchange transaction + SEBI charges.
    Stamp duty applies to buys only. Slippage is not a cash fee; it is
    reported separately by ``buy_for_contribution`` as price impact.
    """
    t = max(0.0, float(turnover))
    if side not in ("buy", "sell"):
        raise ValueError("side must be 'buy' or 'sell'")
    brokerage = cost_cfg["brokerage_flat"] + t * cost_cfg["brokerage_pct"] / 100.0
    stt = t * cost_cfg["stt_pct"] / 100.0
    exchange_txn = t * cost_cfg["exchange_txn_pct"] / 100.0
    sebi = t * cost_cfg["sebi_pct"] / 100.0
    stamp_duty = t * cost_cfg["stamp_duty_pct"] / 100.0 if side == "buy" else 0.0
    gst = (brokerage + exchange_txn + sebi) * cost_cfg["gst_pct"] / 100.0
    total = brokerage + stt + exchange_txn + sebi + stamp_duty + gst
    return {
        "turnover": t,
        "brokerage": brokerage,
        "stt": stt,
        "exchange_txn": exchange_txn,
        "sebi": sebi,
        "stamp_duty": stamp_duty,
        "gst": gst,
        "total": total,
    }


def _zero_fees() -> dict[str, float]:
    return {
        "turnover": 0.0, "brokerage": 0.0, "stt": 0.0, "exchange_txn": 0.0,
        "sebi": 0.0, "stamp_duty": 0.0, "gst": 0.0, "total": 0.0,
    }


def buy_for_contribution(
    contribution: float,
    reference_price: float,
    cost_cfg: Mapping[str, float],
) -> dict[str, Any]:
    """Spend up to ``contribution`` on fractional units at close +/- slippage.

    Solves gross turnover T such that T + explicit_fees(T) == contribution
    (fees are linear in T: fixed brokerage+GST plus variable % charges).
    Returns the purchase details; leftover cash is explicit (zeros only if
    the contribution cannot cover fixed charges). No order is ever placed.
    """
    c = float(contribution)
    price = float(reference_price)
    if c < 0:
        raise ValueError("contribution must be >= 0")
    if price <= 0:
        raise ValueError("reference_price must be > 0")
    slip_rate = cost_cfg["slippage_pct"] / 100.0
    exec_price = price * (1.0 + slip_rate)
    gst_rate = cost_cfg["gst_pct"] / 100.0
    fixed_fee = cost_cfg["brokerage_flat"] * (1.0 + gst_rate)
    variable_rate = (
        cost_cfg["brokerage_pct"] + cost_cfg["stt_pct"]
        + cost_cfg["exchange_txn_pct"] + cost_cfg["sebi_pct"]
        + cost_cfg["stamp_duty_pct"]
    ) / 100.0 + gst_rate * (
        cost_cfg["brokerage_pct"] + cost_cfg["exchange_txn_pct"] + cost_cfg["sebi_pct"]
    ) / 100.0

    if c <= fixed_fee + 1e-12:
        return {
            "units": 0.0, "gross_value": 0.0, "execution_price": exec_price,
            "reference_price": price, "fees": _zero_fees(), "fees_total": 0.0,
            "slippage_cost": 0.0, "total_cost": 0.0,
            "cash_used": 0.0, "cash_left": c,
            "slippage_pct": cost_cfg["slippage_pct"],
        }

    gross = (c - fixed_fee) / (1.0 + variable_rate)
    units = gross / exec_price
    fees = trade_costs(gross, cost_cfg, "buy")
    fees_total = float(fees["total"])
    slippage_cost = units * (exec_price - price)
    cash_used = gross + fees_total
    cash_left = max(0.0, c - cash_used)
    if cash_left < 1e-9:
        cash_left = 0.0
    return {
        "units": units,
        "gross_value": gross,
        "execution_price": exec_price,
        "reference_price": price,
        "fees": fees,
        "fees_total": fees_total,
        "slippage_cost": slippage_cost,
        "total_cost": fees_total + slippage_cost,
        "cash_used": cash_used,
        "cash_left": cash_left,
        "slippage_pct": cost_cfg["slippage_pct"],
    }
