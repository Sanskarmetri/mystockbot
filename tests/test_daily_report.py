"""Daily stock report tests: ranking, ATR stops, position sizing, provisional handling."""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from src import storage
from src.analysis.daily_report import (
    DISCLAIMER,
    build_daily_report,
    compute_risk_levels,
    get_report_settings,
    rank_report_entries,
    trend_strength_score,
)
from src.analysis.report import AnalysisReport

ROOT = Path(__file__).resolve().parent.parent


def _row(symbol: str, day: date, close: float, *, retrieved_at: str | None = None,
         exchange: str = "NSE", source: str = "yahoo", freq: str = "1d") -> dict:
    ts = datetime(day.year, day.month, day.day, 3, 45, tzinfo=timezone.utc).isoformat()
    if retrieved_at is None:
        # Post-close same session: 16:30 IST = 11:00 UTC (> 15:30 IST = 10:00 UTC).
        retrieved_at = datetime(day.year, day.month, day.day, 11, 0,
                                tzinfo=timezone.utc).isoformat()
    return {
        "symbol": symbol, "exchange": exchange, "timestamp": ts,
        "open": close - 0.5, "high": close + 1.0, "low": close - 1.0,
        "close": close, "volume": 100_000, "source": source, "frequency": freq,
        "retrieved_at": retrieved_at,
    }


def _series(symbol: str, start: date, n: int, fn, **kwargs) -> list[dict]:
    out = []
    d = start
    for i in range(n):
        out.append(_row(symbol, d, float(fn(i)), **kwargs))
        d += timedelta(days=1)
    return out


def _cfg(watchlist: list[tuple[str, str]] | None = None, **report) -> dict:
    base_report = {"account_size": 500_000.0, "risk_per_trade_pct": 1.0,
                   "reward_to_risk": 2.0, "atr_stop_mult": 2.0}
    base_report.update(report)
    return {
        "data": {"default_source": "yahoo", "default_frequency": "1d",
                 "freshness_ttl_minutes": 1440},
        "watchlist": [{"symbol": s, "exchange": e}
                      for s, e in (watchlist or [])],
        "report": base_report,
    }


# ---------- ranking ----------
def test_rank_by_rules_passed_then_trend_then_symbol():
    entries = [
        {"symbol": "LOW", "rules_passed": 4, "trend_strength": 3.0},
        {"symbol": "HIGH", "rules_passed": 5, "trend_strength": 0.1},
        {"symbol": "TIE_B", "rules_passed": 4, "trend_strength": 2.0},
        {"symbol": "TIE_A", "rules_passed": 4, "trend_strength": 2.0},
        {"symbol": "TREND", "rules_passed": 4, "trend_strength": 2.5},
    ]
    ranked = rank_report_entries(entries)
    assert [e["symbol"] for e in ranked] == ["HIGH", "LOW", "TREND", "TIE_A", "TIE_B"]
    assert [e["rank"] for e in ranked] == [1, 2, 3, 4, 5]
    assert all(e["status"] == "ranked" and e["excluded_from_ranking"] is False
               for e in ranked)
    assert still_original(entries, "LOW", 0)


def still_original(entries, symbol, idx):
    # Input dicts are not mutated by ranking.
    return "rank" not in entries[idx] and entries[idx]["symbol"] == symbol


def test_trend_strength_sma_spread_and_close_fallback():
    a = AnalysisReport(symbol="X", exchange="NSE", sma_short=105.0, sma_long=100.0,
                       latest_close=110.0)
    assert trend_strength_score(a) == pytest.approx(5.0)
    b = AnalysisReport(symbol="X", exchange="NSE", sma_short=100.0, latest_close=102.0)
    assert trend_strength_score(b) == pytest.approx(2.0)
    assert trend_strength_score(AnalysisReport(symbol="X", exchange="NSE")) == 0.0


# ---------- ATR stop + position size ----------
def test_atr_stop_target_and_risk_based_position_size():
    settings = get_report_settings(_cfg())
    assert settings == {
        "account_size": 500_000.0, "risk_per_trade_pct": 1.0,
        "reward_to_risk": 2.0, "atr_stop_mult": 2.0, "risk_budget": 5000.0,
    }
    risk = compute_risk_levels(100.0, 5.0, settings)
    assert risk["stop_distance"] == pytest.approx(10.0)      # 2 * ATR(14)
    assert risk["stop_loss"] == pytest.approx(90.0)
    assert risk["risk_per_share"] == pytest.approx(10.0)
    assert risk["risk_budget"] == pytest.approx(5000.0)      # 1% of 5,00,000
    assert risk["position_size"] == 500                      # floor(5000 / 10)
    assert risk["position_value"] == pytest.approx(50_000.0)
    assert risk["position_pct_of_account"] == pytest.approx(10.0)
    assert risk["target_price"] == pytest.approx(120.0)      # 2R above entry
    assert risk["target_gain_per_share"] == pytest.approx(20.0)

    # Whole-share flooring: budget 5000 / stop distance 6 = 833.33 -> 833 shares.
    r2 = compute_risk_levels(200.0, 3.0, settings)
    assert r2["stop_loss"] == pytest.approx(194.0)
    assert r2["position_size"] == 833
    assert r2["target_price"] == pytest.approx(212.0)

    # Configurable values flow through.
    custom = get_report_settings(_cfg(account_size=100_000.0, risk_per_trade_pct=0.5,
                                      reward_to_risk=3.0, atr_stop_mult=1.5))
    assert custom["risk_budget"] == pytest.approx(500.0)
    r3 = compute_risk_levels(100.0, 4.0, custom)
    assert r3["stop_loss"] == pytest.approx(94.0)            # 1.5 * 4
    assert r3["position_size"] == 83                         # floor(500 / 6)
    assert r3["target_price"] == pytest.approx(118.0)        # 100 + 3 * 6


def test_risk_levels_never_invent_missing_or_invalid_inputs():
    settings = get_report_settings(_cfg())
    for close, atr in [(None, 5.0), (float("nan"), 5.0), (100.0, None),
                       (100.0, 0.0), (100.0, float("inf"))]:
        r = compute_risk_levels(close, atr, settings)
        assert r["stop_loss"] is None and r["target_price"] is None
        assert r["position_size"] == 0 and r["position_value"] == 0.0
        assert r["notes"], "missing inputs must be explained, not guessed"
    # ATR stop distance at/below zero is rejected.
    r = compute_risk_levels(100.0, 60.0, settings)
    assert r["stop_loss"] is None and r["position_size"] == 0 and r["notes"]
    # Risk budget too small for one share -> 0 qty with note.
    small = get_report_settings(_cfg(account_size=1000.0, risk_per_trade_pct=1.0))
    r = compute_risk_levels(100.0, 5.0, small)   # budget 10, risk/share 10
    assert r["position_size"] == 1
    r0 = compute_risk_levels(1000.0, 5.0, small)  # distance 10 > budget 10? budget 10 -> qty 1
    assert r0["position_size"] == 1
    r_tiny = compute_risk_levels(200.0, 50.0, small)  # distance 100 > budget 10, stop 100 > 0
    assert r_tiny["position_size"] == 0 and any("smaller" in n for n in r_tiny["notes"])


def test_report_settings_validation_and_fallbacks():
    defaults = get_report_settings({})
    assert defaults["account_size"] == 500_000.0
    assert defaults["risk_per_trade_pct"] == 1.0
    assert defaults["reward_to_risk"] == 2.0
    assert defaults["atr_stop_mult"] == 2.0
    risk_fallback = get_report_settings(
        {"risk": {"default_capital": 200_000.0, "max_risk_per_trade_pct": 2.0,
                  "atr_stop_mult": 3.0}}
    )
    assert risk_fallback["account_size"] == 200_000.0
    assert risk_fallback["risk_per_trade_pct"] == 2.0
    assert risk_fallback["atr_stop_mult"] == 3.0
    for bad in [
        {"account_size": 0}, {"account_size": "lots"},
        {"risk_per_trade_pct": 0}, {"risk_per_trade_pct": 101},
        {"reward_to_risk": -1}, {"atr_stop_mult": 0},
    ]:
        with pytest.raises(ValueError):
            get_report_settings(_cfg(**bad))
    with pytest.raises(ValueError):
        get_report_settings({"report": ["not", "a", "mapping"]})


# ---------- end-to-end report over stored bars ----------
def _seed_report_db(db: Path) -> None:
    start = date(2025, 9, 1)
    n = 90
    strong = _series("STRONG", start, n, lambda i: 100.0 + i * 0.18)
    weak = _series("WEAK", start, n, lambda i: 100.0 - i * 0.12)
    # Provisional latest bar: fetched at 09:15 IST on its own session date (pre-close).
    prov_dates = [start + timedelta(days=i) for i in range(n)]
    prov_last = prov_dates[-1]
    prov_retrieved = datetime(prov_last.year, prov_last.month, prov_last.day,
                              3, 45, tzinfo=timezone.utc).isoformat()
    provisional = []
    for i, d in enumerate(prov_dates):
        provisional.append(_row("PROV", d, 100.0 + i * 0.2,
                                retrieved_at=prov_retrieved if i == n - 1 else None))
    for sym, rows in [("STRONG", strong), ("WEAK", weak), ("PROV", provisional)]:
        storage.add_watch(sym, "NSE", db)
        storage.save_bars(rows, db)
    storage.add_watch("MISSING", "NSE", db)
    # save_bars stamps retrieved_at=now; set realistic retrieval times directly so
    # PROV's latest bar is a pre-close snapshot and the others are post-close.
    import sqlite3
    post_close = datetime(prov_last.year, prov_last.month, prov_last.day, 11, 0,
                          tzinfo=timezone.utc).isoformat()
    with sqlite3.connect(db) as conn:
        for sym, rows in [("STRONG", strong), ("WEAK", weak)]:
            conn.execute(
                "UPDATE market_bars SET retrieved_at=? WHERE symbol=? AND timestamp=?",
                (post_close, sym, rows[-1]["timestamp"]),
            )
        conn.execute(
            "UPDATE market_bars SET retrieved_at=? WHERE symbol='PROV' AND timestamp=?",
            (prov_retrieved, provisional[-1]["timestamp"]),
        )
        conn.commit()


def test_build_report_ranks_excludes_provisional_and_missing(tmp_path):
    db = tmp_path / "report.db"
    storage.init_db(db)
    _seed_report_db(db)
    now = datetime(2025, 12, 9, 12, 0, tzinfo=timezone.utc)
    report = build_daily_report(_cfg(), db, now=now)

    assert report["disclaimer"] == DISCLAIMER == (
        "Educational analysis, not investment advice. Signals are not guaranteed."
    )
    assert report["ranked"] and len(report["ranked"]) == 2
    symbols = [e["symbol"] for e in report["ranked"]]
    assert set(symbols) == {"STRONG", "WEAK"}
    assert "PROV" not in symbols and "MISSING" not in symbols
    assert report["provisional_symbols"] == ["PROV"]
    assert report["missing_symbols"] == ["MISSING"]
    assert [e["rank"] for e in report["ranked"]] == [1, 2]
    # Ranking invariant: rules passed desc, then trend strength desc, then symbol.
    keys = [(-e["rules_passed"], -e["trend_strength"], e["symbol"])
            for e in report["ranked"]]
    assert keys == sorted(keys)
    strong = next(e for e in report["ranked"] if e["symbol"] == "STRONG")
    weak = next(e for e in report["ranked"] if e["symbol"] == "WEAK")
    assert strong["rules_passed"] > weak["rules_passed"]
    assert symbols[0] == "STRONG"
    for e in report["ranked"]:
        assert e["signal"] in ("BUY", "SELL", "HOLD", "NO-TRADE")
        assert isinstance(e["conditions_passed"], list)
        assert isinstance(e["conditions_failed"], list)
        assert e["rules_total"] == len(e["conditions_passed"]) + len(e["conditions_failed"])
        assert e["rules_passed"] == len(e["conditions_passed"])
        assert e["reasons"], "plain-language reasons expected"
        assert any(r.startswith(("Passed:", "Failed:")) for r in e["reasons"])
        assert e["provisional"] is False and e["excluded_from_ranking"] is False
        risk = e["risk"]
        assert risk["stop_loss"] is not None and risk["target_price"] is not None
        assert risk["stop_loss"] < e["latest_close"] < risk["target_price"]
        assert risk["target_price"] == pytest.approx(
            e["latest_close"] + 2.0 * (e["latest_close"] - risk["stop_loss"])
        )
        assert isinstance(risk["position_size"], int) and risk["position_size"] >= 0
        assert risk["position_value"] == pytest.approx(risk["position_size"] * e["latest_close"])

    prov = next(e for e in report["excluded"] if e["symbol"] == "PROV")
    assert prov["provisional"] is True
    assert prov["excluded_from_ranking"] is True
    assert prov["status"] == "excluded_provisional"
    assert "provisional" in prov["exclusion_reason"].lower()
    assert prov["signal"] in ("BUY", "SELL", "HOLD", "NO-TRADE")
    assert any("PROVISIONAL BAR" in w for w in prov["warnings"])
    assert any("provisional" in n.lower() for n in prov["risk"]["notes"])
    missing = next(e for e in report["excluded"] if e["symbol"] == "MISSING")
    assert missing["status"] == "excluded_no_data"
    assert missing["signal"] is None and missing["latest_close"] is None
    assert missing["risk"]["stop_loss"] is None and missing["risk"]["position_size"] == 0
    assert any("PROV" in w and "provisional" in w.lower() for w in report["warnings"])
    assert json.loads(json.dumps(report, allow_nan=False))["settings"]["risk_budget"] == 5000.0


def test_report_uses_custom_risk_settings(tmp_path):
    db = tmp_path / "report.db"
    storage.init_db(db)
    _seed_report_db(db)
    now = datetime(2025, 12, 9, 12, 0, tzinfo=timezone.utc)
    cfg = _cfg(account_size=100_000.0, risk_per_trade_pct=0.5,
               reward_to_risk=3.0, atr_stop_mult=1.0)
    report = build_daily_report(cfg, db, now=now)
    assert report["settings"]["account_size"] == 100_000.0
    assert report["settings"]["risk_budget"] == 500.0
    e = next(x for x in report["ranked"] if x["symbol"] == "STRONG")
    atr = e["risk"]["atr"]
    assert e["risk"]["stop_loss"] == pytest.approx(e["latest_close"] - 1.0 * atr)
    assert e["risk"]["target_price"] == pytest.approx(
        e["latest_close"] + 3.0 * (e["latest_close"] - e["risk"]["stop_loss"])
    )


# ---------- API ----------
@pytest.fixture()
def report_client(tmp_path, monkeypatch):
    cfg_copy = tmp_path / "config.yaml"
    shutil.copy(ROOT / "config.yaml", cfg_copy)
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_copy))
    db = tmp_path / "report_api.db"
    monkeypatch.setenv("MYSTOCKBOT_DB", str(db))
    from src.api.app import create_app
    with TestClient(create_app()) as c:
        yield c, db, cfg_copy


def test_analysis_report_endpoint(report_client):
    c, db, _cfg_path = report_client
    storage.init_db(db)
    _seed_report_db(db)
    r = c.get("/api/analysis/report")
    assert r.status_code == 200
    body = r.json()
    assert body["disclaimer"] == DISCLAIMER
    assert {e["symbol"] for e in body["ranked"]} == {"STRONG", "WEAK"}
    assert body["provisional_symbols"] == ["PROV"]
    assert body["missing_symbols"] == ["MISSING"]
    for e in body["ranked"]:
        assert e["risk"]["stop_loss"] is not None
        assert e["risk"]["target_price"] is not None
    # Existing contract remains available/unchanged.
    assert c.get("/api/analysis?symbol=STRONG&exchange=NSE").status_code == 200
    assert c.get("/api/analysis/series?symbol=STRONG&exchange=NSE").status_code == 200


def test_analysis_report_endpoint_rejects_bad_risk_config(report_client):
    c, db, cfg_path = report_client
    storage.init_db(db)
    _seed_report_db(db)
    import yaml
    raw = yaml.safe_load(cfg_path.read_text())
    raw["report"]["account_size"] = -5
    cfg_path.write_text(yaml.safe_dump(raw, sort_keys=False))
    r = c.get("/api/analysis/report")
    assert r.status_code == 400
    assert "account_size" in r.json()["detail"]
