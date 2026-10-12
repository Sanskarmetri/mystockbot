"""Baseline trend-following evaluation. Deterministic, no LLM, no broker.

Precedence rules:
1. Data gates first: missing/stale/insufficient indicators -> NO-TRADE,
   with or without a position (exits on stale data are unsafe).
2. With an explicitly supplied matching position: evaluate exit triggers ->
   SELL if any fires, else HOLD. Position mismatch -> NO-TRADE.
3. Without a position: BUY candidate only if EVERY mandatory entry
   condition passes AND every evaluated risk check passes. Otherwise
   NO-TRADE. SELL/HOLD are never returned without a position.
4. Portfolio-level risk checks without portfolio data are NOT EVALUATED
   (never claimed as passed) and do not block entries; evaluated checks
   must all pass for a BUY.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone

from src.analysis.report import AnalysisReport
from src.strategy.models import (
    ConditionResult,
    PortfolioContext,
    Position,
    RiskCheckResult,
    SignalResult,
    StrategyConfig,
)


def _fmt(v: float | None, digits: int = 2) -> str:
    return "n/a" if v is None else f"{v:.{digits}f}"


def evaluate(
    analysis: AnalysisReport,
    config: StrategyConfig,
    position: Position | None = None,
    portfolio: PortfolioContext | None = None,
    now: datetime | None = None,
) -> SignalResult:
    ref = now or datetime.now(timezone.utc)
    pf = portfolio or PortfolioContext()
    params = analysis.parameters or {}
    required_history = max(
        params.get("sma_long", 50),
        params.get("macd_slow", 26) + params.get("macd_signal", 9) - 1,
        params.get("rsi_period", 14) + 1,
        params.get("atr_period", 14),
        params.get("volume_window", 20) + 1,
        config.min_bars,
    )
    ind = analysis.indicators_snapshot() if hasattr(analysis, "indicators_snapshot") else {}
    snap: dict[str, float | None] = {
        "close": analysis.latest_close,
        "sma_short": analysis.sma_short,
        "sma_long": analysis.sma_long,
        "rsi": analysis.rsi,
        "macd": analysis.macd,
        "macd_signal": analysis.macd_signal,
        "macd_histogram": analysis.macd_histogram,
        "atr": analysis.atr,
        "volume_ratio": analysis.volume_ratio,
    }
    res = SignalResult(
        symbol=analysis.symbol or (position.symbol if position else ""),
        exchange=analysis.exchange,
        signal="NO-TRADE",
        strategy_name=config.strategy_name,
        strategy_version=config.strategy_version,
        evaluated_at=ref,
        market_data_timestamp=analysis.latest_timestamp,
        data_source=analysis.data_source,
        data_freshness=analysis.data_freshness,
        indicators=snap,
        warnings=list(analysis.warnings),
    )

    needed = ("sma_short", "sma_long", "rsi", "macd", "macd_signal",
              "atr", "volume_ratio", "close")
    missing = [k for k in needed if res.indicators.get(k) is None]

    passed: list[ConditionResult] = []
    failed: list[ConditionResult] = []

    def add(name: str, ok: bool, detail: str, mandatory: bool = True) -> None:
        (passed if ok else failed).append(
            ConditionResult(name=name, passed=ok, mandatory=mandatory, detail=detail)
        )

    # ---- Data conditions (mandatory) ----
    add("data_indicators_available", not missing,
        ("all required indicators present" if not missing
         else f"missing: {', '.join(missing)} — values never invented"))
    add("data_sufficient_history", analysis.bar_count >= required_history,
        f"{analysis.bar_count} bar(s), need >= {required_history}")
    add("data_fresh", not analysis.stale,
        analysis.data_freshness if not analysis.stale
        else f"STALE — {analysis.data_freshness}")
    data_ok = all(c.passed for c in (passed + failed) if c.mandatory)

    # ---- Entry conditions (mandatory unless noted) ----
    if missing:
        skip = "skipped — indicators unavailable"
        add("trend_sma", False, skip)
        add("rsi_range", False, skip)
        if config.require_macd:
            add("macd_above_signal", False, skip)
        if config.require_volume_confirm:
            add("volume_confirm", False, skip, mandatory=False)
    else:
        s, lo = res.indicators["sma_short"], res.indicators["sma_long"]
        w_s, w_l = params.get("sma_short", 20), params.get("sma_long", 50)
        add("trend_sma", s > lo,
            f"SMA{w_s}={_fmt(s)} vs SMA{w_l}={_fmt(lo)} (require short above long)")
        rsi = res.indicators["rsi"]
        add("rsi_range", config.rsi_min <= rsi <= config.rsi_overbought,
            f"RSI={_fmt(rsi, 1)} required in [{config.rsi_min}, {config.rsi_overbought}]")
        if config.require_macd:
            m, sg = res.indicators["macd"], res.indicators["macd_signal"]
            add("macd_above_signal", m > sg,
                f"MACD={_fmt(m, 3)} vs signal={_fmt(sg, 3)}")
        if config.require_volume_confirm:
            vr = res.indicators["volume_ratio"]
            add("volume_confirm", vr >= config.volume_min_ratio,
                f"volume ratio={_fmt(vr)}x required >= {config.volume_min_ratio}x",
                mandatory=False)

    mandatory = [c for c in passed + failed if c.mandatory]
    n_pass = sum(1 for c in mandatory if c.passed)
    res.conditions_passed = sorted(passed, key=lambda c: c.name)
    res.conditions_failed = sorted(failed, key=lambda c: c.name)
    res.rule_completion = (n_pass / len(mandatory)) if mandatory else 0.0
    res.rule_count = f"{n_pass}/{len(mandatory)} mandatory entry rules passed"

    # ---- Risk checks (always evaluated; missing inputs -> NOT EVALUATED) ----
    risks: list[RiskCheckResult] = []
    close, atr = res.indicators["close"], res.indicators["atr"]
    risks.append(RiskCheckResult(
        name="data_quality", passed=analysis.bar_count > 0 and close is not None,
        detail=(f"{analysis.bar_count} valid bar(s)"
                if analysis.bar_count > 0 and close is not None
                else "no usable market data")))
    if atr is not None and close:
        pct = atr / close * 100
        risks.append(RiskCheckResult(
            name="volatility_cap", passed=pct <= config.max_atr_pct,
            detail=f"ATR {_fmt(atr)} = {pct:.2f}% of close (limit {config.max_atr_pct}%)"))
    else:
        risks.append(RiskCheckResult(
            name="volatility_cap", passed=False,
            detail="ATR/close unavailable — cannot verify volatility"))
    qty_est: int | None = None
    if pf.available_capital is not None and close:
        if pf.available_capital <= 0:
            risks.append(RiskCheckResult(
                name="position_sizing", passed=False,
                detail="available_capital <= 0 — nothing can be sized"))
        else:
            qty_est = math.floor(pf.available_capital * config.max_position_pct / 100 / close)
            risks.append(RiskCheckResult(
                name="position_sizing", passed=qty_est >= 1,
                detail=(f"illustrative qty ~{qty_est} shares "
                        f"({config.max_position_pct}% of capital at {_fmt(close)}) — "
                        f"estimate only, never an order"
                        if qty_est >= 1 else
                        f"price {_fmt(close)} exceeds {config.max_position_pct}% "
                        f"position allocation — cannot size even 1 share")))
    else:
        risks.append(RiskCheckResult(
            name="position_sizing", passed=False, evaluated=False,
            detail="NOT EVALUATED — available_capital not supplied"))
    if pf.current_exposure_pct is not None:
        risks.append(RiskCheckResult(
            name="portfolio_exposure",
            passed=pf.current_exposure_pct + config.max_position_pct <= config.max_total_exposure_pct,
            detail=(f"exposure {pf.current_exposure_pct:.2f}% + {config.max_position_pct}% "
                    f"vs limit {config.max_total_exposure_pct}%")))
    else:
        risks.append(RiskCheckResult(
            name="portfolio_exposure", passed=False, evaluated=False,
            detail="NOT EVALUATED — current_exposure_pct not supplied"))
    if pf.open_positions_count is not None:
        risks.append(RiskCheckResult(
            name="concurrent_positions",
            passed=pf.open_positions_count < config.max_concurrent_positions,
            detail=(f"{pf.open_positions_count} open vs max "
                    f"{config.max_concurrent_positions}")))
    else:
        risks.append(RiskCheckResult(
            name="concurrent_positions", passed=False, evaluated=False,
            detail="NOT EVALUATED — open_positions_count not supplied"))
    if (pf.available_capital is not None and pf.available_capital > 0
            and atr is not None and close and qty_est is not None and qty_est >= 1):
        stop = config.atr_stop_mult * atr
        risk_amt = qty_est * stop
        limit_amt = pf.available_capital * config.max_risk_per_trade_pct / 100
        risks.append(RiskCheckResult(
            name="per_trade_risk", passed=risk_amt <= limit_amt,
            detail=(f"est. risk ~Rs.{risk_amt:,.0f} ({config.atr_stop_mult}x ATR stop) "
                    f"vs limit Rs.{limit_amt:,.0f} ({config.max_risk_per_trade_pct}% of capital)")))
    else:
        risks.append(RiskCheckResult(
            name="per_trade_risk", passed=False, evaluated=False,
            detail="NOT EVALUATED — needs capital, ATR and a valid size estimate"))
    res.risk_checks = risks
    res.illustrative_qty = qty_est if qty_est and qty_est >= 1 else None
    evaluated_risks = [r for r in risks if r.evaluated]
    risks_ok = all(r.passed for r in evaluated_risks)

    # ---- Position path: SELL / HOLD / NO-TRADE ----
    if position is not None:
        if (position.symbol != res.symbol) or (position.exchange != res.exchange):
            res.warnings.append(
                f"position {position.symbol} ({position.exchange}) does not match "
                f"evaluated {res.symbol} ({res.exchange}) — ignored")
            res.reason = "NO-TRADE: supplied position does not match this instrument."
        elif not data_ok:
            res.reason = ("NO-TRADE: market data failed quality gates; "
                          "no exit evaluated on missing/stale data.")
        else:
            exits: list[str] = []
            s, lo = res.indicators["sma_short"], res.indicators["sma_long"]
            if config.exit_on_trend_break and s < lo:
                exits.append(f"trend break (SMA short {_fmt(s)} < SMA long {_fmt(lo)})")
            m, sg = res.indicators["macd"], res.indicators["macd_signal"]
            if config.exit_on_macd_cross_down and m < sg:
                exits.append("MACD crossed below signal line")
            if (config.exit_rsi_floor is not None
                    and res.indicators["rsi"] < config.exit_rsi_floor):
                exits.append(f"RSI {_fmt(res.indicators['rsi'], 1)} below floor "
                             f"{config.exit_rsi_floor}")
            if exits:
                res.signal = "SELL"
                res.reason = ("SELL: exit trigger(s) met for the supplied position: "
                              + "; ".join(exits) + ".")
            else:
                res.signal = "HOLD"
                res.reason = ("HOLD: supplied position shows no exit trigger; "
                              "entry rules are not re-evaluated as new orders.")
    else:
        if not data_ok:
            res.reason = ("NO-TRADE: data gates failed "
                          f"({res.rule_count}); indicators never invented.")
        elif not risks_ok:
            bad = ", ".join(r.name for r in evaluated_risks if not r.passed)
            res.reason = f"NO-TRADE: evaluated risk check(s) failed: {bad}."
        elif res.rule_completion == 1.0:
            res.signal = "BUY"
            res.reason = ("BUY candidate: all mandatory entry rules passed and all "
                          "evaluated risk checks passed. Preliminary research only — "
                          "not backtested, not a profit forecast.")
        else:
            missing_names = ", ".join(c.name for c in res.conditions_failed if c.mandatory)
            res.reason = (f"NO-TRADE: entry rules incomplete ({res.rule_count}); "
                          f"failing: {missing_names}.")

    not_eval = [r.name for r in risks if not r.evaluated]
    lines = [
        f"Signal: {res.signal} — {config.strategy_name} v{config.strategy_version}.",
        f"Rule completion: {res.rule_count} (rule-completion score, NOT a profit probability).",
        ("Entry rules passed: " + (", ".join(c.name for c in res.conditions_passed) or "none") + "."),
        ("Entry rules failed: " + (", ".join(c.name for c in res.conditions_failed) or "none") + "."),
        (f"Risk: {sum(1 for r in evaluated_risks if r.passed)}/{len(evaluated_risks)} "
         f"evaluated checks passed"
         + (f"; NOT EVALUATED: {', '.join(not_eval)} (no portfolio data)" if not_eval else "")
         + "."),
        (f"Position: supplied ({position.quantity} @ {position.entry_price}) — "
         f"exit evaluated, SELL/HOLD only."
         if position is not None and res.symbol == position.symbol
         else "Position: none supplied — SELL/HOLD unavailable; entries evaluated independently."),
        f"Basis: close={_fmt(close)}, SMA={_fmt(res.indicators['sma_short'])}/{_fmt(res.indicators['sma_long'])}, "
        f"RSI={_fmt(res.indicators['rsi'], 1)}, MACD={_fmt(res.indicators['macd'], 3)}/"
        f"{_fmt(res.indicators['macd_signal'], 3)}, ATR={_fmt(atr)}, "
        f"vol_ratio={_fmt(res.indicators['volume_ratio'])}x.",
        f"Data: {analysis.bar_count} bar(s) to "
        f"{analysis.latest_timestamp.isoformat() if analysis.latest_timestamp else 'n/a'}; "
        f"{analysis.data_freshness}.",
        res.reason,
        ("Illustrative size: ~" + str(res.illustrative_qty) + " shares (estimate only — "
         "never submitted to a broker)." if res.illustrative_qty else
         "No illustrative size (missing capital or price)."),
        "Experimental strategy — NOT backtested; not a guarantee of future returns.",
        "Execution: NOT EXECUTED — USER DECISION REQUIRED.",
    ]
    res.explanation = "\n".join(lines)
    res.warnings.append(
        "Strategy not validated by historical backtesting (Phase 5 pending).")
    return res
