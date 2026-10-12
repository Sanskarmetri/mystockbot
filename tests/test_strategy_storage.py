"""Signal persistence (dedupe) + engine end-to-end — offline, tmp DBs."""
from datetime import datetime, timedelta, timezone

from src import storage
from src.analysis.report import analyze_bars
from src.strategy.baseline import evaluate
from src.strategy.engine import evaluate_symbol, evaluate_symbol_with_config
from src.strategy.models import StrategyConfig
from src.validation import PriceBar

BASE = datetime(2026, 1, 5, tzinfo=timezone.utc)


def _rep(n=80, symbol="T"):
    rows = []
    for i in range(n):
        c = 100.0 + i
        rows.append({
            "symbol": symbol, "exchange": "NSE",
            "timestamp": (BASE + timedelta(days=i)).isoformat(),
            "open": c, "high": c + 1.0, "low": c - 1.0, "close": c,
            "volume": 1000, "source": "test", "frequency": "1d",
            "retrieved_at": BASE.isoformat(),
        })
    now = datetime.fromisoformat(rows[-1]["timestamp"]) + timedelta(hours=1)
    return analyze_bars(rows, symbol=symbol, source="test", ttl_minutes=1440, now=now)


def test_repeated_evaluation_deduplicates(tmp_path):
    db = tmp_path / "s.db"
    res = evaluate(_rep(), StrategyConfig(rsi_overbought=100.0).validate_semantics())
    id1, ins1 = storage.save_signal_deduped(res.to_signal_payload(), db)
    id2, ins2 = storage.save_signal_deduped(res.to_signal_payload(), db)
    assert ins1 is True and ins2 is False and id1 == id2
    assert len(storage.list_signals(db_path=db)) == 1


def test_new_market_data_inserts_new_row(tmp_path):
    db = tmp_path / "s.db"
    res = evaluate(_rep(), StrategyConfig(rsi_overbought=100.0).validate_semantics())
    p1 = res.to_signal_payload()
    storage.save_signal_deduped(p1, db)
    p2 = dict(p1, market_data_timestamp="2026-12-31T00:00:00+00:00")
    id2, ins2 = storage.save_signal_deduped(p2, db)
    assert ins2 is True
    assert len(storage.list_signals(db_path=db)) == 2


def test_payload_rejects_incomplete():
    import pytest
    with pytest.raises(ValueError):
        storage.save_signal_deduped({"signal": "BUY"}, "/tmp/never.db")


def test_engine_end_to_end_offline(tmp_path):
    db = tmp_path / "s.db"
    bars = [PriceBar(symbol="INFY", exchange="NSE", timestamp=BASE + timedelta(days=i),
                     open=100 + i, high=101 + i, low=99 + i, close=100 + i,
                     volume=1000, source="stooq", frequency="1d") for i in range(80)]
    assert storage.save_bars(bars, db) == 80
    cfg = StrategyConfig(rsi_overbought=100.0).validate_semantics()
    now = BASE + timedelta(days=79, hours=1)
    res = evaluate_symbol("INFY", "NSE", source="stooq", db_path=db,
                          ttl_minutes=1440, strategy_config=cfg, now=now)
    assert res.signal == "BUY"
    assert res.market_data_timestamp is not None


def test_engine_with_app_config_offline(tmp_path):
    from src.config import load_config
    from pathlib import Path
    app_cfg = load_config(Path(__file__).resolve().parent.parent / "config.yaml")
    db = tmp_path / "s.db"
    bars = [PriceBar(symbol="TCS", exchange="NSE", timestamp=BASE + timedelta(days=i),
                     open=100 + i, high=101 + i, low=99 + i, close=100 + i,
                     volume=1000, source="stooq", frequency="1d") for i in range(80)]
    storage.save_bars(bars, db)
    now = BASE + timedelta(days=79, hours=1)
    res = evaluate_symbol_with_config(app_cfg, "TCS", "NSE", db_path=db, now=now)
    # Default YAML caps RSI at 70; steady rise hits 100 -> honest NO-TRADE.
    assert res.signal == "NO-TRADE"
    assert res.strategy_name == "trend-follow-baseline"
    assert "rsi_range" in res.explanation
