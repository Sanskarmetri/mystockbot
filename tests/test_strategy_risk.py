"""Risk, portfolio, and config tests — offline, synthetic only."""
from datetime import datetime, timedelta, timezone

import pytest

from src.analysis.report import analyze_bars
from src.strategy.baseline import evaluate
from src.strategy.models import PortfolioContext, StrategyConfig

BASE = datetime(2026, 1, 5, tzinfo=timezone.utc)


def _rep(n=80):
    rows = []
    for i in range(n):
        c = 100.0 + i
        rows.append({
            "symbol": "T", "exchange": "NSE",
            "timestamp": (BASE + timedelta(days=i)).isoformat(),
            "open": c, "high": c + 1.0, "low": c - 1.0, "close": c,
            "volume": 1000, "source": "test", "frequency": "1d",
            "retrieved_at": BASE.isoformat(),
        })
    now = datetime.fromisoformat(rows[-1]["timestamp"]) + timedelta(hours=1)
    return analyze_bars(rows, symbol="T", source="test", ttl_minutes=1440, now=now)


def _cfg(**kw):
    base = dict(rsi_overbought=100.0)
    base.update(kw)
    return StrategyConfig(**base).validate_semantics()


def test_missing_portfolio_marks_not_evaluated_not_passed():
    res = evaluate(_rep(), _cfg())
    by_name = {r.name: r for r in res.risk_checks}
    for name in ("position_sizing", "portfolio_exposure", "concurrent_positions",
                 "per_trade_risk"):
        assert by_name[name].evaluated is False, name
        assert by_name[name].passed is False, name
    assert res.signal == "BUY"  # unevaluated portfolio checks do not block
    assert "NOT EVALUATED" in res.explanation


def test_full_portfolio_evaluates_all_checks():
    pf = PortfolioContext(available_capital=500000.0, current_exposure_pct=0.0,
                          open_positions_count=2)
    res = evaluate(_rep(), _cfg(), portfolio=pf)
    assert all(r.evaluated for r in res.risk_checks)
    assert all(r.passed for r in res.risk_checks if r.evaluated)
    assert res.illustrative_qty is not None and res.illustrative_qty >= 1
    assert res.signal == "BUY"


def test_exposure_limit_blocks():
    pf = PortfolioContext(available_capital=500000.0, current_exposure_pct=24.0,
                          open_positions_count=0)
    res = evaluate(_rep(), _cfg(), portfolio=pf)  # 24 + 5 > 25
    assert res.signal == "NO-TRADE"
    assert "portfolio_exposure" in res.reason


def test_concurrent_position_limit_blocks():
    pf = PortfolioContext(available_capital=500000.0, current_exposure_pct=0.0,
                          open_positions_count=10)
    res = evaluate(_rep(), _cfg(), portfolio=pf)
    assert res.signal == "NO-TRADE"
    assert "concurrent_positions" in res.reason


def test_invalid_risk_config_rejected():
    with pytest.raises(ValueError):
        StrategyConfig(max_position_pct=0).validate_semantics()
    with pytest.raises(ValueError):
        StrategyConfig(max_total_exposure_pct=101).validate_semantics()
    with pytest.raises(ValueError):
        StrategyConfig(rsi_min=80, rsi_overbought=70).validate_semantics()
    with pytest.raises(ValueError):
        StrategyConfig(max_concurrent_positions=0).validate_semantics()
    with pytest.raises(ValueError):
        StrategyConfig(atr_stop_mult=-1).validate_semantics()
    with pytest.raises(ValueError):
        StrategyConfig.from_app_config({
            "strategy": {"entry": {"rsi_min": 90, "rsi_overbought": 70}}, "risk": {}})


def test_negative_portfolio_rejected():
    with pytest.raises(ValueError):
        PortfolioContext(available_capital=-5)
    with pytest.raises(ValueError):
        PortfolioContext(open_positions_count=-1)


def test_strategy_config_loads_from_yaml():
    from src.config import load_config
    from pathlib import Path
    cfg = StrategyConfig.from_app_config(
        load_config(Path(__file__).resolve().parent.parent / "config.yaml"))
    assert cfg.strategy_name == "trend-follow-baseline"
    assert cfg.strategy_version == "0.1.0"
    assert cfg.rsi_min == 50.0 and cfg.rsi_overbought == 70.0
    assert cfg.exit_rsi_floor == 30.0
    assert cfg.max_concurrent_positions == 10
