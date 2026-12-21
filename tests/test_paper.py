"""Paper portfolio tests: costs, timing, no-lookahead, comparison math, storage, API."""
from __future__ import annotations

import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src import storage
from src.paper.costs import (
    DEFAULT_COST_CONFIG,
    ZERO_COST_CONFIG,
    buy_for_contribution,
    normalize_cost_config,
    trade_costs,
)
from src.paper.portfolio import (
    DISCLAIMER,
    INDEX_AHEAD_MESSAGE,
    get_paper_settings,
    max_drawdown_pct,
    return_pct,
    simulate_paper_portfolio,
)

ROOT = Path(__file__).resolve().parent.parent


def _row(symbol: str, day: date, close: float, exchange: str = "NSE",
         source: str = "yahoo", freq: str = "1d") -> dict:
    ts = datetime(day.year, day.month, day.day, 3, 45, tzinfo=timezone.utc).isoformat()
    return {
        "symbol": symbol, "exchange": exchange, "timestamp": ts,
        "open": close - 0.5, "high": close + 1.0, "low": close - 1.0,
        "close": close, "volume": 100_000, "source": source, "frequency": freq,
        "retrieved_at": datetime(day.year, day.month, day.day, 12, 0, tzinfo=timezone.utc).isoformat(),
    }


def _series(symbol: str, start: date, end: date, fn) -> list[dict]:
    out = []
    d = start
    i = 0
    while d <= end:
        out.append(_row(symbol, d, float(fn(d, i))))
        d += timedelta(days=1)
        i += 1
    return out


def _base_cfg(**paper) -> dict:
    cfg = {
        "data": {"default_source": "yahoo", "default_frequency": "1d",
                 "freshness_ttl_minutes": 1440},
        "watchlist": [{"symbol": "AAA", "exchange": "NSE"},
                      {"symbol": "BBB", "exchange": "NSE"}],
        "paper": {"monthly_contribution": 1000.0, "index_symbol": "NIFTYBEES",
                  "index_exchange": "NSE", "top_n": 1, **paper},
    }
    return cfg


# ---------- cost calculation ----------
def test_cost_breakdown_and_solve_for_contribution():
    cfg = normalize_cost_config(
        {"brokerage_flat": 20.0, "brokerage_pct": 0.0, "stt_pct": 0.1,
         "exchange_txn_pct": 0.00325, "sebi_pct": 0.0001,
         "stamp_duty_pct": 0.015, "gst_pct": 18.0, "slippage_pct": 0.1},
        DEFAULT_COST_CONFIG,
    )
    fees = trade_costs(1000.0, cfg, "buy")
    assert fees["brokerage"] == pytest.approx(20.0)
    assert fees["stt"] == pytest.approx(1.0)
    assert fees["exchange_txn"] == pytest.approx(0.0325)
    assert fees["sebi"] == pytest.approx(0.001)
    assert fees["stamp_duty"] == pytest.approx(0.15)
    assert fees["gst"] == pytest.approx((20.0 + 0.0325 + 0.001) * 0.18)
    assert fees["total"] == pytest.approx(
        fees["brokerage"] + fees["stt"] + fees["exchange_txn"]
        + fees["sebi"] + fees["stamp_duty"] + fees["gst"]
    )
    # Stamp duty is buy-only.
    assert trade_costs(1000.0, cfg, "sell")["stamp_duty"] == 0.0

    buy = buy_for_contribution(1000.0, 100.0, cfg)
    assert buy["execution_price"] == pytest.approx(100.1)  # +0.1% slippage
    assert buy["gross_value"] + buy["fees_total"] == pytest.approx(1000.0)
    assert buy["units"] * buy["execution_price"] == pytest.approx(buy["gross_value"])
    assert buy["slippage_cost"] == pytest.approx(
        buy["units"] * (buy["execution_price"] - 100.0)
    )
    assert buy["total_cost"] == pytest.approx(buy["fees_total"] + buy["slippage_cost"])
    assert buy["cash_left"] == 0.0

    # Zero-cost index purchase: full contribution buys fractional units at close.
    zero = buy_for_contribution(1000.0, 100.0, ZERO_COST_CONFIG)
    assert zero["units"] == pytest.approx(10.0)
    assert zero["fees_total"] == 0.0 and zero["slippage_cost"] == 0.0

    # Contribution cannot cover flat fee: no trade, all cash retained.
    tiny = buy_for_contribution(10.0, 100.0, cfg)
    assert tiny["units"] == 0.0 and tiny["fees_total"] == 0.0
    assert tiny["cash_left"] == 10.0


def test_normalize_cost_config_rejects_unknown_and_negative():
    with pytest.raises(ValueError):
        normalize_cost_config({"bogus": 1}, DEFAULT_COST_CONFIG)
    with pytest.raises(ValueError):
        normalize_cost_config({"stt_pct": -1}, DEFAULT_COST_CONFIG)


# ---------- contribution timing + comparison math ----------
def test_monthly_contribution_timing_and_invested():
    bars = {
        ("NIFTYBEES", "NSE"): _series("NIFTYBEES", date(2026, 1, 1), date(2026, 3, 31), lambda d, i: 100.0),
        ("AAA", "NSE"): _series("AAA", date(2026, 1, 1), date(2026, 3, 31), lambda d, i: 100.0),
        ("BBB", "NSE"): _series("BBB", date(2026, 1, 1), date(2026, 3, 31), lambda d, i: 100.0 - i * 0.05),
    }
    cfg = _base_cfg(monthly_contribution=500.0)
    summary = simulate_paper_portfolio(cfg, bars)
    assert summary["status"] == "ok"
    assert summary["monthly_contribution"] == 500.0
    idx = summary["tracks"]["index"]
    picks = summary["tracks"]["picks"]
    assert idx["months_contributed"] == 3
    assert picks["months_contributed"] == 3
    assert idx["invested"] == pytest.approx(1500.0)
    assert picks["invested"] == pytest.approx(1500.0)
    # First stored session of each month is the contribution date for both tracks.
    idx_dates = [t["trade_date"] for t in summary["trades"] if t["track"] == "index"]
    pick_dates = [t["trade_date"] for t in summary["trades"] if t["track"] == "picks"]
    assert idx_dates == ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert pick_dates == ["2026-01-01", "2026-02-01", "2026-03-01"]
    assert [s["month"] for s in idx["snapshots"]] == ["2026-01", "2026-02", "2026-03"]
    assert idx["snapshots"][-1]["date"] == "2026-03-31"
    # Index costs are zero by default: constant price 100 -> value == invested.
    assert idx["fees_total"] == 0.0 and idx["slippage_total"] == 0.0
    assert idx["current_value"] == pytest.approx(1500.0)
    assert idx["return_pct"] == pytest.approx(0.0)
    # Picks paid explicit fees + slippage, so stay below the index.
    assert picks["fees_total"] > 0 and picks["slippage_total"] > 0
    assert picks["costs_total"] == pytest.approx(picks["fees_total"] + picks["slippage_total"])
    assert summary["leader"] == "index" and summary["index_ahead"] is True
    assert summary["behind_message"] == INDEX_AHEAD_MESSAGE


def test_start_date_skips_earlier_months():
    bars = {
        ("NIFTYBEES", "NSE"): _series("NIFTYBEES", date(2026, 1, 1), date(2026, 3, 31), lambda d, i: 100.0),
        ("AAA", "NSE"): _series("AAA", date(2026, 1, 1), date(2026, 3, 31), lambda d, i: 100.0 + i * 0.2),
    }
    cfg = _base_cfg(start_date="2026-02-15")
    summary = simulate_paper_portfolio(cfg, bars)
    assert summary["status"] == "ok"
    assert summary["tracks"]["index"]["months_contributed"] == 2
    assert summary["tracks"]["index"]["invested"] == pytest.approx(2000.0)
    first_idx = [t for t in summary["trades"] if t["track"] == "index"][0]
    assert first_idx["trade_date"] == "2026-02-15"


def test_comparison_math_and_messages():
    assert return_pct(1100.0, 1000.0) == pytest.approx(10.0)
    assert return_pct(900.0, 1000.0) == pytest.approx(-10.0)
    assert return_pct(100.0, 0.0) == 0.0
    assert max_drawdown_pct([100.0, 120.0, 90.0, 130.0, 117.0]) == pytest.approx(25.0)
    assert max_drawdown_pct([]) == 0.0

    # Rising index vs expensive picks -> index ahead + exact behind message.
    bars = {
        ("NIFTYBEES", "NSE"): _series("NIFTYBEES", date(2026, 1, 1), date(2026, 3, 31), lambda d, i: 100.0 + i * 0.3),
        ("AAA", "NSE"): _series("AAA", date(2026, 1, 1), date(2026, 3, 31), lambda d, i: 100.0),
    }
    summary = simulate_paper_portfolio(_base_cfg(), bars)
    assert summary["leader"] == "index" and summary["index_ahead"] is True
    assert summary["behind_message"] == (
        "The index SIP is ahead. Consider keeping your real money in the index fund."
    )
    assert summary["benchmark"]["symbol"] == "NIFTYBEES"
    assert summary["disclaimer"] == DISCLAIMER
    assert "Educational analysis with virtual money, not investment advice." == DISCLAIMER
    idx = summary["tracks"]["index"]
    expected_ret = (idx["current_value"] - idx["invested"]) / idx["invested"] * 100.0
    assert idx["return_pct"] == pytest.approx(expected_ret)

    # Falling index vs rising pick -> picks ahead, no behind warning.
    bars2 = {
        ("NIFTYBEES", "NSE"): _series("NIFTYBEES", date(2026, 1, 1), date(2026, 3, 31), lambda d, i: 100.0 - i * 0.3),
        ("AAA", "NSE"): _series("AAA", date(2026, 1, 1), date(2026, 3, 31), lambda d, i: 100.0 + i * 0.5),
    }
    summary2 = simulate_paper_portfolio(_base_cfg(), bars2)
    assert summary2["leader"] == "picks" and summary2["index_ahead"] is False
    assert summary2["behind_message"] == ""
    assert "Bot picks are ahead" in summary2["summary_line"]


# ---------- no lookahead ----------
def test_picks_use_only_bars_up_to_each_contribution_date():
    start, end, cutoff = date(2025, 9, 1), date(2026, 3, 31), date(2026, 2, 1)
    bars = {
        ("NIFTYBEES", "NSE"): _series("NIFTYBEES", start, end, lambda d, i: 100.0 + i * 0.05),
        ("AAA", "NSE"): _series("AAA", start, end, lambda d, i: 100.0 + i * 0.25),
        ("BBB", "NSE"): _series("BBB", start, end, lambda d, i: 100.0 - i * 0.1),
    }
    cfg = _base_cfg()
    base = simulate_paper_portfolio(cfg, bars)
    base_picks = [t for t in base["trades"] if t["track"] == "picks"]
    assert base_picks, "expected at least one pick trade"
    # Through the Feb 2026 contribution date, only past data exists -> AAA picked.
    for t in base_picks:
        if t["trade_date"] <= cutoff.isoformat():
            assert t["symbol"] == "AAA"

    # Radically alter ALL bars after the cutoff (candidate AAA crashes, BBB soars).
    # Decisions through the cutoff must be byte-identical; later picks must change.
    def future_mutated(kind, day, i):
        if day <= cutoff:
            if kind == "AAA":
                return 100.0 + i * 0.25
            if kind == "BBB":
                return 100.0 - i * 0.1
            return 100.0 + i * 0.05
        if kind == "AAA":
            return 20.0 - i * 0.05
        if kind == "BBB":
            return 100.0 + i * 2.0
        return 100.0 - i * 0.05

    bars_future = {
        ("NIFTYBEES", "NSE"): _series("NIFTYBEES", start, end, lambda d, i: future_mutated("NIFTYBEES", d, i)),
        ("AAA", "NSE"): _series("AAA", start, end, lambda d, i: future_mutated("AAA", d, i)),
        ("BBB", "NSE"): _series("BBB", start, end, lambda d, i: future_mutated("BBB", d, i)),
    }
    alt = simulate_paper_portfolio(cfg, bars_future)
    before_base = [t for t in base["trades"] if t["trade_date"] <= cutoff.isoformat()]
    before_alt = [t for t in alt["trades"] if t["trade_date"] <= cutoff.isoformat()]
    assert before_alt == before_base

    # Later picks do change with the altered future (proves the mutation is effective).
    after_base = [t["symbol"] for t in base_picks if t["trade_date"] > cutoff.isoformat()]
    after_alt = [t["symbol"] for t in alt["trades"]
                 if t["track"] == "picks" and t["trade_date"] > cutoff.isoformat()]
    assert after_base and after_alt and after_base != after_alt


# ---------- additive storage migration ----------
def test_additive_paper_tables_preserve_existing_schema(tmp_path):
    db = tmp_path / "paper.db"
    storage.init_db(db)
    import sqlite3
    with sqlite3.connect(db) as conn:
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        existing_cols = [r[1] for r in conn.execute("PRAGMA table_info(paper_trades)").fetchall()]
        assert existing_cols == ["id", "instrument", "side", "qty", "price", "timestamp", "note"]
        assert "paper_portfolio_trades" in tables
        assert "paper_portfolio_snapshots" in tables
        # Original paper_trades table remains usable/unchanged.
        conn.execute("INSERT INTO paper_trades(instrument, side, qty, price, timestamp) "
                     "VALUES ('X','BUY',1,10,'2026-01-01')")
        conn.commit()
    trades = [{
        "track": "picks", "month": "2026-01", "trade_date": "2026-01-01",
        "symbol": "AAA", "exchange": "NSE", "side": "BUY", "quantity": 2.5,
        "price": 101.0, "close_price": 100.0, "gross_value": 252.5,
        "fees": {"brokerage": 20.0, "total": 23.6}, "fees_total": 23.6,
        "slippage_cost": 0.25, "total_cost": 23.85, "contribution": 300.0,
        "rules_passed": 4, "rules_total": 6, "signal": "NO-TRADE", "trend_strength": 1.2,
    }]
    snaps = [{
        "track": "picks", "month": "2026-01", "date": "2026-01-31",
        "contribution": 300.0, "invested": 300.0, "cash": 0.0,
        "market_value": 270.0, "value": 270.0, "return_pct": -10.0, "drawdown_pct": 10.0,
    }]
    assert storage.replace_paper_records(trades, snaps, db) == {"trades": 1, "snapshots": 1}
    storage.replace_paper_records(trades, snaps, db)  # idempotent replace, no duplicates
    listed = storage.list_paper_trades("picks", db)
    assert len(listed) == 1 and listed[0]["fees"]["brokerage"] == 20.0
    assert listed[0]["rules_passed"] == 4
    snap_rows = storage.list_paper_snapshots("picks", db)
    assert len(snap_rows) == 1 and snap_rows[0]["value"] == 270.0
    with pytest.raises(ValueError):
        storage.list_paper_trades("bad-track", db)


# ---------- API ----------
@pytest.fixture()
def paper_client(tmp_path, monkeypatch):
    cfg_copy = tmp_path / "config.yaml"
    shutil.copy(ROOT / "config.yaml", cfg_copy)
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_copy))
    db = tmp_path / "paper_api.db"
    monkeypatch.setenv("MYSTOCKBOT_DB", str(db))
    from src.api.app import create_app
    with TestClient(create_app()) as c:
        yield c, db


def test_paper_api_summary_trades_snapshots(paper_client):
    c, db = paper_client
    storage.add_watch("AAA", "NSE", db)
    rows = _series("NIFTYBEES", date(2025, 10, 1), date(2026, 3, 31), lambda d, i: 100.0 + i * 0.05)
    rows += _series("AAA", date(2025, 10, 1), date(2026, 3, 31), lambda d, i: 100.0 + i * 0.2)
    assert storage.save_bars(rows, db) == len(rows)

    r = c.get("/api/paper/summary")
    assert r.status_code == 200
    body = r.json()
    assert body["disclaimer"] == DISCLAIMER
    assert body["status"] == "ok"
    assert body["monthly_contribution"] == 1000.0
    assert body["tracks"]["index"]["symbol"] == "NIFTYBEES"
    assert body["benchmark"]["key"] == "index"
    assert body["tracks"]["picks"]["fees_total"] > 0
    assert body["leader"] in ("index", "picks", "tie")
    if body["index_ahead"]:
        assert body["behind_message"] == INDEX_AHEAD_MESSAGE

    trades = c.get("/api/paper/trades").json()
    snaps = c.get("/api/paper/snapshots").json()
    assert trades["count"] == len(body["trades"]) > 0
    assert snaps["count"] == sum(len(t["snapshots"]) for t in body["tracks"].values()) > 0
    assert c.get("/api/paper/trades?track=index").json()["count"] >= 1
    assert c.get("/api/paper/portfolio").status_code == 200
    assert c.post("/api/paper/run").status_code == 200
    # Re-running is idempotent (replace, no duplicate accumulation).
    assert c.get("/api/paper/trades").json()["count"] == trades["count"]
    assert c.get("/api/paper/trades?track=bogus").status_code == 400


def test_paper_api_insufficient_data_is_honest(paper_client):
    c, _db = paper_client
    r = c.get("/api/paper/summary")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "insufficient_data"
    assert body["leader"] == "insufficient_data"
    assert body["tracks"]["index"]["snapshots"] == []
    assert any("NIFTYBEES" in w for w in body["warnings"])
