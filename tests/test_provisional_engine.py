"""Provisional-bar tests for analysis/engine — annotation only, no logic change.

A bar fetched before 3:30 PM IST on its own session date is provisional.
The engine must surface it as a warning without altering signal logic.
"""
import sqlite3
from datetime import datetime, timedelta, timezone

from src import storage
from src.analysis.report import analyze_symbol
from src.marketdata.trading_calendar import IST
from src.strategy.engine import evaluate_symbol
from src.validation import PriceBar


def _seed(db, n=80, end="2026-12-18", symbol="INFY", source="yahoo"):
    end_dt = datetime.fromisoformat(f"{end}T03:45:00+00:00")  # 09:15 IST session instant
    bars = []
    for i in range(n):
        px = 100.0 + i
        bars.append(PriceBar(
            symbol=symbol, exchange="NSE",
            timestamp=end_dt - timedelta(days=(n - 1 - i)),
            open=px, high=px + 1.0, low=px - 0.5, close=px + 0.5,
            volume=1000 + 10 * i, source=source, frequency="1d",
        ))
    assert storage.save_bars(bars, db) == n


def _set_retrieved(db, retrieved_at, symbol="INFY", timestamp_like=None):
    conn = sqlite3.connect(db)
    try:
        if timestamp_like is None:
            conn.execute("UPDATE market_bars SET retrieved_at=? WHERE symbol=?",
                         (retrieved_at, symbol))
        else:
            conn.execute(
                "UPDATE market_bars SET retrieved_at=? WHERE symbol=? AND timestamp LIKE ?",
                (retrieved_at, symbol, timestamp_like),
            )
        conn.commit()
    finally:
        conn.close()


def test_engine_marks_provisional_bar_without_changing_signal(tmp_path):
    db = tmp_path / "m.db"
    _seed(db)
    ref = datetime(2026, 12, 18, 16, 30, tzinfo=IST)  # after close, within TTL

    # Fetched at 12:00 IST on its own session date -> provisional.
    _set_retrieved(db, "2026-12-18T12:00:00+05:30")
    prov_analysis = analyze_symbol("INFY", "NSE", "yahoo", "1d", db, 1440, now=ref)
    prov = evaluate_symbol("INFY", "NSE", "yahoo", "1d", db, 1440, now=ref)

    # Fetched at 16:20 IST (after the 15:30 IST close) -> final.
    _set_retrieved(db, "2026-12-18T16:20:00+05:30")
    final_analysis = analyze_symbol("INFY", "NSE", "yahoo", "1d", db, 1440, now=ref)
    final = evaluate_symbol("INFY", "NSE", "yahoo", "1d", db, 1440, now=ref)

    prov_warnings = [w for w in prov.warnings if w.startswith("PROVISIONAL BAR:")]
    assert len(prov_warnings) == 1
    assert "2026-12-18" in prov_warnings[0] and "12:00 IST" in prov_warnings[0]
    assert any(w.startswith("PROVISIONAL BAR:") for w in prov_analysis.warnings)
    assert not any(w.startswith("PROVISIONAL BAR:") for w in final.warnings)
    assert not any(w.startswith("PROVISIONAL BAR:") for w in final_analysis.warnings)

    # Signal logic is untouched: identical decision, rules, indicators, text.
    assert prov.signal == final.signal
    assert prov.reason == final.reason
    assert prov.rule_count == final.rule_count
    assert prov.rule_completion == final.rule_completion
    assert [c.name for c in prov.conditions_passed] == [c.name for c in final.conditions_passed]
    assert [c.name for c in prov.conditions_failed] == [c.name for c in final.conditions_failed]
    assert prov.indicators == final.indicators
    assert prov.risk_checks == final.risk_checks
    assert prov.explanation == final.explanation
    assert [w for w in prov.warnings if not w.startswith("PROVISIONAL BAR:")] == final.warnings
    assert prov.execution_status == "NOT EXECUTED — USER DECISION REQUIRED"


def test_provisional_flag_applies_only_to_latest_bar(tmp_path):
    db = tmp_path / "m.db"
    _seed(db, n=10)
    ref = datetime(2026, 12, 18, 17, 0, tzinfo=IST)
    # Earlier bar (Dec 17) was fetched pre-close on its own date, but the
    # latest bar (Dec 18) was fetched post-close -> final, so no warning.
    _set_retrieved(db, "2026-12-17T12:00:00+05:30")  # all rows
    _set_retrieved(db, "2026-12-18T16:20:00+05:30", timestamp_like="2026-12-18%")
    rep = analyze_symbol("INFY", "NSE", "yahoo", "1d", db, 1440, now=ref)
    assert not any(w.startswith("PROVISIONAL BAR:") for w in rep.warnings)


def test_missing_retrieved_at_is_not_claimed_provisional(tmp_path):
    db = tmp_path / "m.db"
    _seed(db, n=10)
    conn = sqlite3.connect(db)
    try:
        conn.execute("UPDATE market_bars SET retrieved_at=''")
        conn.commit()
    finally:
        conn.close()
    rep = analyze_symbol("INFY", "NSE", "yahoo", "1d", db, 1440,
                         now=datetime(2026, 12, 18, 16, 30, tzinfo=IST))
    assert not any(w.startswith("PROVISIONAL BAR:") for w in rep.warnings)
