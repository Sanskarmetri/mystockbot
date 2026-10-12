"""Baseline strategy tests — synthetic AnalysisReports, no network."""
from datetime import datetime, timedelta, timezone

import pytest

from src.analysis.report import analyze_bars
from src.strategy.baseline import evaluate
from src.strategy.models import PortfolioContext, Position, StrategyConfig

BASE = datetime(2026, 1, 5, tzinfo=timezone.utc)


def _rows(n, start=100.0, step=1.0, volume=1000):
    out = []
    for i in range(n):
        c = start + i * step
        out.append({
            "symbol": "T", "exchange": "NSE",
            "timestamp": (BASE + timedelta(days=i)).isoformat(),
            "open": c, "high": c + 1.0, "low": c - 1.0, "close": c,
            "volume": volume, "source": "test", "frequency": "1d",
            "retrieved_at": BASE.isoformat(),
        })
    return out


def _analysis(rows, **kw):
    now = datetime.fromisoformat(rows[-1]["timestamp"]) + timedelta(hours=1)
    return analyze_bars(rows, symbol="T", source="test",
                        ttl_minutes=1440, now=now, **kw)


def _cfg(**kw):
    base = dict(rsi_overbought=100.0)  # steady-rise fixture hits RSI 100
    base.update(kw)
    return StrategyConfig(**base).validate_semantics()


def _pos(**kw):
    base = dict(symbol="T", exchange="NSE", entry_price=120.0,
                quantity=10.0, entry_timestamp=BASE)
    base.update(kw)
    return Position(**base)


def test_valid_buy_candidate():
    rep = _analysis(_rows(80))
    res = evaluate(rep, _cfg())
    assert res.signal == "BUY"
    assert res.rule_completion == pytest.approx(1.0)
    assert res.execution_status == "NOT EXECUTED — USER DECISION REQUIRED"
    assert "NOT" in res.disclaimer and "backtest" in res.disclaimer.lower()
    assert "BUY candidate" in res.reason


def test_buy_blocked_by_insufficient_indicators():
    rep = _analysis(_rows(10))
    res = evaluate(rep, _cfg())
    assert res.signal == "NO-TRADE"
    assert res.rule_completion < 1.0
    assert any("insufficient history" in w for w in res.warnings)


def test_buy_blocked_by_stale_data():
    rows = _rows(80)
    rep = analyze_bars(rows, symbol="T", source="test", ttl_minutes=1440,
                       now=datetime.fromisoformat(rows[-1]["timestamp"]) + timedelta(days=30))
    assert rep.stale
    res = evaluate(rep, _cfg())
    assert res.signal == "NO-TRADE"
    assert any(c.name == "data_fresh" for c in res.conditions_failed)


def test_buy_blocked_by_conflicting_conditions():
    # Default config: steady rise gives RSI 100 > overbought 70.
    rep = _analysis(_rows(80))
    res = evaluate(rep, StrategyConfig().validate_semantics())
    assert res.signal == "NO-TRADE"
    assert any(c.name == "rsi_range" for c in res.conditions_failed)
    assert "rsi_range" in res.reason


def test_buy_blocked_by_failed_risk_check():
    rep = _analysis(_rows(80))
    res = evaluate(rep, _cfg(max_atr_pct=0.01))  # ATR% ~2% trips the cap
    assert res.signal == "NO-TRADE"
    assert "volatility_cap" in res.reason
    res2 = evaluate(rep, _cfg(), portfolio=PortfolioContext(available_capital=0.0))
    assert res2.signal == "NO-TRADE"
    assert "position_sizing" in res2.reason


def test_sell_with_explicit_position():
    rep = _analysis(_rows(80, start=200.0, step=-1.0))  # steady fall
    res = evaluate(rep, _cfg(), position=_pos())
    assert res.signal == "SELL"
    assert "exit trigger" in res.reason


def test_no_sell_or_hold_without_position():
    rep = _analysis(_rows(80, start=200.0, step=-1.0))
    res = evaluate(rep, _cfg())
    assert res.signal in ("BUY", "NO-TRADE")  # never SELL/HOLD
    assert res.signal == "NO-TRADE"  # falling: trend rule fails entry


def test_hold_with_existing_position():
    rep = _analysis(_rows(80))  # rising, no exit trigger under default exits
    cfg = StrategyConfig(rsi_overbought=100.0, exit_rsi_floor=None).validate_semantics()
    res = evaluate(rep, cfg, position=_pos())
    assert res.signal == "HOLD"
    assert "no exit trigger" in res.reason


def test_position_mismatch_is_no_trade():
    rep = _analysis(_rows(80))
    res = evaluate(rep, _cfg(), position=_pos(symbol="OTHER"))
    assert res.signal == "NO-TRADE"
    assert any("does not match" in w for w in res.warnings)


def test_missing_and_invalid_data_is_no_trade():
    rep = analyze_bars([], symbol="T", source="test")
    res = evaluate(rep, _cfg())
    assert res.signal == "NO-TRADE"
    assert res.rule_completion == pytest.approx(0.0)
    # NaN close must never sneak through as a tradable value
    assert res.indicators["close"] is None


def test_explanation_covers_final_signal():
    rep = _analysis(_rows(80))
    res = evaluate(rep, _cfg())
    for token in ("Signal: BUY", "Rule completion:", "NOT a profit probability",
                  "NOT EXECUTED", "Experimental strategy"):
        assert token in res.explanation
    names = {c.name for c in res.conditions_passed} | {c.name for c in res.conditions_failed}
    assert {"trend_sma", "rsi_range", "macd_above_signal", "data_fresh"} <= names
