"""Daily ranked stock analysis report with ATR-based risk levels.

Reuses the existing analysis + rules engine; no LLM, no broker, no orders.
- One report entry per watchlist symbol (signal, rules passed/failed,
  plain-language reasons).
- Ranked by mandatory rules passed, ties broken by trend strength, then symbol.
- Provisional bars (pre-close snapshots) are flagged and excluded from ranking.
- Risk levels computed only from stored bars: ATR(14) stop, whole-share position
  size from configurable account size + risk-per-trade, target at reward:risk.
"""
from __future__ import annotations

import math
from collections.abc import Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src import storage
from src.analysis import indicators as ind
from src.analysis.report import AnalysisReport, analyze_bars
from src.config import get_watchlist
from src.marketdata.trading_calendar import is_provisional_bar, provisional_warning
from src.strategy.baseline import evaluate
from src.strategy.models import SignalResult, StrategyConfig

DISCLAIMER = "Educational analysis, not investment advice. Signals are not guaranteed."

RULE_LABELS = {
    "data_indicators_available": "required indicators available",
    "data_sufficient_history": "sufficient stored history",
    "data_fresh": "data freshness",
    "trend_sma": "trend (short SMA above long SMA)",
    "rsi_range": "RSI inside entry range",
    "macd_above_signal": "MACD above signal line",
    "volume_confirm": "volume confirmation",
}

_ANALYSIS_DEFAULTS = {
    "sma_short": ind.DEFAULT_SMA_SHORT,
    "sma_long": ind.DEFAULT_SMA_LONG,
    "rsi_period": ind.DEFAULT_RSI_PERIOD,
    "macd_fast": ind.DEFAULT_MACD_FAST,
    "macd_slow": ind.DEFAULT_MACD_SLOW,
    "macd_signal": ind.DEFAULT_MACD_SIGNAL,
    "atr_period": ind.DEFAULT_ATR_PERIOD,
    "volume_window": ind.DEFAULT_VOLUME_WINDOW,
}


def _finite(v: Any) -> float | None:
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return f if math.isfinite(f) else None


def _analysis_params(cfg: dict[str, Any]) -> dict[str, int]:
    a_cfg = cfg.get("analysis", {}) or {}
    out: dict[str, int] = {}
    for k, default in _ANALYSIS_DEFAULTS.items():
        try:
            v = int(a_cfg.get(k, default))
        except (TypeError, ValueError):
            v = default
        if v > 0:
            out[k] = v
    return out


def get_report_settings(cfg: dict[str, Any]) -> dict[str, float]:
    """Configurable account size, risk-per-trade, reward:risk and ATR stop mult.

    Reads ``config.yaml -> report:`` (with fallbacks to ``risk:`` defaults).
    """
    raw = cfg.get("report")
    if raw is None:
        raw = cfg.get("daily_report") or {}
    if not isinstance(raw, Mapping):
        raise ValueError("report configuration must be a mapping")
    risk = cfg.get("risk") or {}
    if not isinstance(risk, Mapping):
        risk = {}

    def read_num(key: str, fallback: Any) -> float:
        val = raw.get(key, fallback)
        try:
            f = float(val)
        except (TypeError, ValueError) as e:
            raise ValueError(f"report.{key} must be numeric (got {val!r})") from e
        if not math.isfinite(f):
            raise ValueError(f"report.{key} must be finite")
        return f

    account = read_num("account_size", risk.get("default_capital", 500_000.0))
    risk_pct = read_num("risk_per_trade_pct", risk.get("max_risk_per_trade_pct", 1.0))
    reward_risk = read_num("reward_to_risk", 2.0)
    atr_mult = read_num("atr_stop_mult", risk.get("atr_stop_mult", 2.0))
    if account <= 0:
        raise ValueError("report.account_size must be > 0")
    if not (0 < risk_pct <= 100):
        raise ValueError("report.risk_per_trade_pct must be within (0, 100]")
    if reward_risk <= 0:
        raise ValueError("report.reward_to_risk must be > 0")
    if atr_mult <= 0:
        raise ValueError("report.atr_stop_mult must be > 0")
    return {
        "account_size": account,
        "risk_per_trade_pct": risk_pct,
        "reward_to_risk": reward_risk,
        "atr_stop_mult": atr_mult,
        "risk_budget": account * risk_pct / 100.0,
    }


def compute_risk_levels(
    close: float | None,
    atr: float | None,
    settings: Mapping[str, Any],
) -> dict[str, Any]:
    """ATR-based long-entry stop, risk-sized whole-share quantity, and R target.

    - stop distance = atr_stop_mult * ATR(14); stop_loss = close - stop distance
    - risk budget = account_size * risk_per_trade_pct / 100
    - position_size = floor(risk_budget / stop distance) whole shares
    - target_price = close + reward_to_risk * stop distance
    Never invents a value: missing/non-positive inputs yield None/0 with notes.
    """
    account = float(settings.get("account_size", 500_000.0))
    risk_pct = float(settings.get("risk_per_trade_pct", 1.0))
    reward_risk = float(settings.get("reward_to_risk", 2.0))
    atr_mult = float(settings.get("atr_stop_mult", 2.0))
    risk_budget = float(settings.get("risk_budget", account * risk_pct / 100.0))
    out: dict[str, Any] = {
        "basis": "long entry at latest close; ATR(14) stop; target at reward:risk",
        "entry_price": None,
        "atr": None,
        "atr_stop_mult": atr_mult,
        "stop_distance": None,
        "stop_loss": None,
        "risk_per_share": None,
        "risk_budget": risk_budget,
        "risk_per_trade_pct": risk_pct,
        "reward_to_risk": reward_risk,
        "target_price": None,
        "target_gain_per_share": None,
        "position_size": 0,
        "position_value": 0.0,
        "position_pct_of_account": 0.0,
        "notes": [],
    }
    px = _finite(close)
    a = _finite(atr)
    if px is None or px <= 0:
        out["notes"].append("latest close unavailable — risk levels not computed")
        return out
    out["entry_price"] = px
    if a is None or a <= 0:
        out["notes"].append("ATR(14) unavailable — ATR stop and position size not computed")
        return out
    out["atr"] = a
    stop_distance = atr_mult * a
    stop_loss = px - stop_distance
    out["stop_distance"] = stop_distance
    out["risk_per_share"] = stop_distance
    if stop_loss <= 0:
        out["notes"].append(
            "ATR stop distance is >= entry price — cannot place a positive long stop"
        )
        return out
    out["stop_loss"] = stop_loss
    target_price = px + reward_risk * stop_distance
    out["target_price"] = target_price
    out["target_gain_per_share"] = target_price - px
    raw_qty = risk_budget / stop_distance if stop_distance > 0 else 0.0
    qty = max(0, math.floor(raw_qty + 1e-9))
    if qty == 0:
        out["notes"].append(
            "risk budget is smaller than one share's stop risk — suggested quantity 0"
        )
    out["position_size"] = qty
    out["position_value"] = qty * px
    if account > 0:
        out["position_pct_of_account"] = out["position_value"] / account * 100.0
    return out


def trend_strength_score(analysis: AnalysisReport) -> float:
    """Trend strength % = SMA short/long spread, else close vs SMA short."""
    close = _finite(analysis.latest_close)
    short = _finite(analysis.sma_short)
    long = _finite(analysis.sma_long)
    if short is not None and long is not None and long != 0:
        return (short - long) / long * 100.0
    if close is not None and short is not None and short != 0:
        return (close - short) / short * 100.0
    return 0.0


def rank_report_entries(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Rank by mandatory rules passed, then trend strength, then symbol."""
    ordered = sorted(
        entries,
        key=lambda e: (
            -int(e.get("rules_passed", 0) or 0),
            -float(e.get("trend_strength", 0.0) or 0.0),
            str(e.get("symbol", "")),
        ),
    )
    out: list[dict[str, Any]] = []
    for i, entry in enumerate(ordered, start=1):
        e = dict(entry)
        e["rank"] = i
        e["status"] = "ranked"
        e["excluded_from_ranking"] = False
        e["exclusion_reason"] = None
        out.append(e)
    return out


def _iso(v: Any) -> str | None:
    if v is None:
        return None
    if isinstance(v, datetime):
        return v.isoformat()
    return str(v)


def _condition_reasons(result: SignalResult) -> list[str]:
    reasons: list[str] = []
    for c in result.conditions_passed:
        label = RULE_LABELS.get(c.name, c.name.replace("_", " "))
        reasons.append(f"Passed: {label} — {c.detail}")
    for c in result.conditions_failed:
        label = RULE_LABELS.get(c.name, c.name.replace("_", " "))
        reasons.append(f"Failed: {label} — {c.detail}")
    return reasons


def _entry_from_analysis(
    symbol: str,
    exchange: str,
    rows: list[dict[str, Any]],
    analysis: AnalysisReport,
    result: SignalResult,
    settings: Mapping[str, Any],
    provisional: bool,
) -> dict[str, Any]:
    mandatory = [c for c in (*result.conditions_passed, *result.conditions_failed)
                 if c.mandatory]
    rules_passed = sum(1 for c in result.conditions_passed if c.mandatory)
    rules_total = len(mandatory)
    risk = compute_risk_levels(analysis.latest_close, analysis.atr, settings)
    warnings = list(result.warnings)
    latest = rows[-1] if rows else {}
    if provisional:
        w = provisional_warning(latest.get("timestamp"), latest.get("retrieved_at"))
        if w not in warnings:
            warnings.append(w)
        risk["notes"].append(
            "Computed from a provisional (pre-close) bar — excluded from ranking "
            "until a post-close bar is fetched."
        )
    return {
        "rank": None,
        "status": "excluded_provisional" if provisional else "ranked",
        "excluded_from_ranking": provisional,
        "exclusion_reason": (
            "provisional bar — fetched before the 15:30 IST NSE close on its "
            "session date; excluded from ranking until confirmed"
            if provisional else None
        ),
        "symbol": symbol,
        "exchange": exchange,
        "signal": result.signal,
        "rules_passed": rules_passed,
        "rules_total": rules_total,
        "rule_count": result.rule_count,
        "rule_completion": result.rule_completion,
        "trend_strength": round(trend_strength_score(analysis), 6),
        "latest_close": analysis.latest_close,
        "latest_timestamp": _iso(analysis.latest_timestamp),
        "data_freshness": analysis.data_freshness,
        "stale": analysis.stale,
        "provisional": provisional,
        "reason": result.reason,
        "explanation": result.explanation,
        "reasons": _condition_reasons(result),
        "conditions_passed": [c.model_dump(mode="json") for c in result.conditions_passed],
        "conditions_failed": [c.model_dump(mode="json") for c in result.conditions_failed],
        "risk_checks": [r.model_dump(mode="json") for r in result.risk_checks],
        "indicators": result.indicators,
        "risk": risk,
        "warnings": warnings,
    }


def _excluded_no_data(symbol: str, exchange: str, settings: Mapping[str, Any]) -> dict[str, Any]:
    return {
        "rank": None,
        "status": "excluded_no_data",
        "excluded_from_ranking": True,
        "exclusion_reason": "no stored daily bars — nothing invented",
        "symbol": symbol,
        "exchange": exchange,
        "signal": None,
        "rules_passed": 0,
        "rules_total": 0,
        "rule_count": "0/0",
        "rule_completion": 0.0,
        "trend_strength": None,
        "latest_close": None,
        "latest_timestamp": None,
        "data_freshness": "no data",
        "stale": True,
        "provisional": False,
        "reason": "no stored market data for this symbol",
        "explanation": "Fetch stored daily history first; risk levels and signals are not invented.",
        "reasons": [],
        "conditions_passed": [],
        "conditions_failed": [],
        "risk_checks": [],
        "indicators": {},
        "risk": compute_risk_levels(None, None, settings),
        "warnings": ["no stored daily bars"],
    }


def build_daily_report(
    cfg: dict[str, Any],
    db_path: str | Path = "data/mystockbot.db",
    *,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Build the ranked daily report for every watchlist symbol from stored bars."""
    settings = get_report_settings(cfg)
    strategy_cfg = StrategyConfig.from_app_config(cfg)
    data_cfg = cfg.get("data", {}) or {}
    source = data_cfg.get("default_source") or data_cfg.get("provider")
    frequency = str(data_cfg.get("default_frequency", "1d"))
    ttl_minutes = int(data_cfg.get("freshness_ttl_minutes", 1440))
    params = _analysis_params(cfg)
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)

    watch = storage.list_watch(db_path)
    if not watch:
        watch = get_watchlist(cfg)
    seen: set[tuple[str, str]] = set()
    symbols: list[tuple[str, str]] = []
    for w in watch or []:
        sym = str((w or {}).get("symbol", "")).strip().upper()
        exch = str((w or {}).get("exchange", "NSE")).strip().upper()
        if sym and (sym, exch) not in seen:
            seen.add((sym, exch))
            symbols.append((sym, exch))

    ranked_inputs: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    provisional_symbols: list[str] = []
    missing_symbols: list[str] = []
    global_warnings: list[str] = []

    for sym, exch in symbols:
        rows = storage.get_bars(sym, exch, source, frequency, 400, db_path=db_path)
        if not rows:
            missing_symbols.append(sym)
            excluded.append(_excluded_no_data(sym, exch, settings))
            global_warnings.append(f"{sym}: no stored daily bars — excluded from ranking")
            continue
        latest = rows[-1]
        provisional = is_provisional_bar(latest.get("timestamp"), latest.get("retrieved_at"))
        analysis = analyze_bars(
            rows, symbol=sym, exchange=exch, source=source or "",
            frequency=frequency, ttl_minutes=ttl_minutes, now=ref, **params,
        )
        result = evaluate(analysis, strategy_cfg, now=ref)
        entry = _entry_from_analysis(
            sym, exch, rows, analysis, result, settings, provisional
        )
        if provisional:
            provisional_symbols.append(sym)
            excluded.append(entry)
            global_warnings.append(
                f"{sym}: provisional bar — excluded from ranking (unfinished session)"
            )
        else:
            ranked_inputs.append(entry)

    ranked = rank_report_entries(ranked_inputs)
    return {
        "generated_at": ref.astimezone(timezone.utc).isoformat(),
        "disclaimer": DISCLAIMER,
        "settings": settings,
        "ranked": ranked,
        "excluded": excluded,
        "provisional_symbols": provisional_symbols,
        "missing_symbols": missing_symbols,
        "warnings": global_warnings,
    }
