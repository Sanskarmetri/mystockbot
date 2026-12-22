"""Additive 5-minute intraday research track tests.

All market bars here are deterministic synthetic fixtures except the explicit
provider HTTP request-parameter assertions (responses mocked, no network).
Covers verified provider-limit enforcement/filtering, Parquet round-trip and
atomic upsert, session-boundary leakage, trailing-only features, target
horizon purge gap, per-trade brokerage/STT/slippage costs, fetch spacing and
retry isolation, multiple-testing correction and additive profile reporting.
"""
from __future__ import annotations

import json
import math
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.marketdata.base import ProviderResult
from src.marketdata.yahoo import (
    FIVE_MINUTE_BOUNDARY_GUARD_SECONDS,
    FIVE_MINUTE_MAX_LOOKBACK_DAYS,
    YahooProvider,
)
from src.ml.intraday_config import get_intraday_settings
from src.ml.intraday_costs import intraday_trade_cost, simulate_intraday_strategy
from src.ml.intraday_features import (
    INTRADAY_FEATURE_COLUMNS,
    build_intraday_feature_frame,
)
from src.ml.intraday_fetch import fetch_intraday_history
from src.ml.intraday_pipeline import (
    _apply_intraday_multiple_testing,
    intraday_walk_forward_splits,
    run_intraday_research,
)
from src.ml.intraday_store import (
    bars_to_frame,
    load_intraday_bars,
    write_intraday_bars,
)
from src.ml.profiling import (
    INTRADAY_STAGES,
    PipelineProfiler,
    stage_ctx,
    write_pipeline_profile,
)
from src.validation import PriceBar

UTC = timezone.utc


def _bar(
    symbol: str,
    ts: datetime,
    price: float,
    *,
    volume: int = 1000,
    exchange: str = "NSE",
    frequency: str = "5m",
    close: float | None = None,
) -> PriceBar:
    c = float(price if close is None else close)
    o = float(price)
    return PriceBar(
        symbol=symbol,
        exchange=exchange,  # type: ignore[arg-type]
        timestamp=ts,
        open=o,
        high=max(o, c) * 1.0005,
        low=min(o, c) * 0.9995,
        close=c,
        volume=int(volume),
        source="yahoo",
        frequency=frequency,
    )


def _make_5m_bars(
    symbol: str,
    *,
    sessions: int = 2,
    n_bars: int = 75,
    start_date: str = "2026-12-21",
    seed: int = 7,
) -> list[PriceBar]:
    rng = np.random.default_rng(seed)
    bars: list[PriceBar] = []
    day = datetime.fromisoformat(start_date + "T03:45:00+00:00")
    made = 0
    price = 100.0
    while made < sessions:
        if day.weekday() < 5:
            for i in range(n_bars):
                ts = day + timedelta(minutes=5 * i)
                o = price
                c = o * (1.0 + float(rng.normal(0.0, 0.0015)))
                h = max(o, c) * 1.0004
                lo = min(o, c) * 0.9996
                bars.append(PriceBar(
                    symbol=symbol,
                    exchange="NSE",
                    timestamp=ts,
                    open=o,
                    high=h,
                    low=lo,
                    close=c,
                    volume=1000 + i * 7 + made,
                    source="yahoo",
                    frequency="5m",
                ))
                price = c
            made += 1
        day += timedelta(days=1)
    return bars


def _cfg(tmp_path: Path, **intraday_overrides) -> dict:
    intraday = {
        "frequency": "5m",
        "lookback_days": 60,
        "max_symbols": 2,
        "parquet_dir": str(tmp_path / "data"),
        "report_path": str(tmp_path / "intraday_report.json"),
        "target_horizon_bars": 3,
        "min_train_bars": 120,
        "test_bars": 80,
        "gap_bars": 3,
        "models": ["logistic_regression"],
        "fetch": {
            "spacing_seconds": 0.0,
            "max_attempts": 2,
            "backoff_seconds": 0.0,
        },
    }
    intraday.update(intraday_overrides)
    return {
        "data": {"provider": "yahoo"},
        "watchlist": [
            {"symbol": "AAA", "exchange": "NSE"},
            {"symbol": "BBB", "exchange": "NSE"},
        ],
        "ml": {
            "profile_path": str(tmp_path / "profile.json"),
            "multiple_testing": {"correction": "benjamini_hochberg", "alpha": 0.05},
            "intraday": intraday,
        },
    }


# ---------- provider verified limits / filtering ----------
def test_yahoo_5m_request_window_limit_and_filtering(monkeypatch):
    calls = []
    now = datetime(2026, 12, 21, 9, 57, tzinfo=UTC)
    open_ts = int(datetime(2026, 12, 21, 3, 45, tzinfo=UTC).timestamp())

    def epoch(h: int, m: int, s: int = 0) -> int:
        return int(datetime(2026, 12, 21, h, m, s, tzinfo=UTC).timestamp())

    # 03:45 & 03:50 complete regular bars; 09:50 complete; 03:40 pre;
    # 09:55 forming (ends 10:00 > 09:57); 10:00 post; 07:22:48 off-grid.
    stamps = [epoch(3, 40), open_ts, epoch(3, 50), epoch(7, 22, 48),
              epoch(9, 50), epoch(9, 55), epoch(10, 0)]
    payload = {
        "chart": {
            "result": [{
                "meta": {"symbol": "RELIANCE.NS"},
                "timestamp": stamps,
                "indicators": {"quote": [{
                    "open": [100.0] * len(stamps),
                    "high": [101.0] * len(stamps),
                    "low": [99.0] * len(stamps),
                    "close": [100.5] * len(stamps),
                    "volume": [1000] * len(stamps),
                }]},
            }],
            "error": None,
        }
    }

    class Resp:
        status_code = 200
        text = json.dumps(payload)

    def fake_get(url, params=None, **kwargs):
        calls.append((url, params))
        return Resp()

    monkeypatch.setattr("src.marketdata.yahoo.requests.get", fake_get)
    provider = YahooProvider()

    res = provider.get_history("RELIANCE", "NSE", "5m", 60, now=now)
    assert not res.errors
    assert len(calls) == 1
    assert calls[0][1]["interval"] == "5m"
    assert calls[0][1]["period1"] == (
        int(now.timestamp()) - 60 * 86400 + FIVE_MINUTE_BOUNDARY_GUARD_SECONDS
    )
    assert calls[0][1]["period2"] == int(now.timestamp()) + 300
    # Provider-limit request stays strictly inside the verified 60-day window.
    assert calls[0][1]["period1"] > int(now.timestamp()) - 60 * 86400
    got = [b.timestamp for b in res.bars]
    assert got == [
        datetime(2026, 12, 21, 3, 45, tzinfo=UTC),
        datetime(2026, 12, 21, 3, 50, tzinfo=UTC),
        datetime(2026, 12, 21, 9, 50, tzinfo=UTC),
    ]
    assert any("off 5m grid" in w for w in res.warnings)
    assert any("outside regular session" in w for w in res.warnings)
    assert any("incomplete/forming" in w for w in res.warnings)
    # Parse-time reference should be honored via retrieved_at too.
    assert res.retrieved_at == now

    # Beyond the verified cap: explicit error, no network request.
    calls.clear()
    too_long = provider.get_history("RELIANCE", "NSE", "5m", 61, now=now)
    assert too_long.bars == []
    assert too_long.errors and "verified provider limit" in too_long.errors[0]
    assert calls == []
    zero = provider.get_history("RELIANCE", "NSE", "5m", 0, now=now)
    assert zero.errors and calls == []

    # Existing daily behavior/params untouched.
    monkeypatch.setattr(
        "src.marketdata.yahoo.requests.get",
        lambda url, params=None, **kw: (calls.append((url, params)) or type(
            "R", (), {"status_code": 200, "text": json.dumps({"chart": {"result": None, "error": None}})}
        )()),
    )
    daily = provider.get_history("RELIANCE", "NSE", "1d", 90, now=now)
    assert daily.bars == [] and daily.errors
    assert calls[-1][1] == {"interval": "1d", "range": "3mo"}


# ---------- Parquet round-trip / atomic upsert / validation ----------
def test_intraday_parquet_partitioned_roundtrip_and_upsert(tmp_path):
    ts1 = datetime(2026, 11, 30, 3, 45, tzinfo=UTC)
    ts2 = datetime(2026, 12, 1, 3, 45, tzinfo=UTC)
    bars = [
        _bar("RELIANCE", ts1, 100.0, volume=10),
        _bar("RELIANCE", ts2, 101.0, volume=20),
        _bar("HDFCBANK", ts2, 200.0, volume=30),
    ]
    summary = write_intraday_bars(bars, tmp_path)
    assert summary["rows_received"] == 3
    assert summary["rows_written"] == 3
    assert sorted(summary["partitions"]) == [
        "frequency=5m/symbol=HDFCBANK/month=2026-12/part-00000.parquet",
        "frequency=5m/symbol=RELIANCE/month=2026-11/part-00000.parquet",
        "frequency=5m/symbol=RELIANCE/month=2026-12/part-00000.parquet",
    ]
    p = tmp_path / "frequency=5m/symbol=RELIANCE/month=2026-11/part-00000.parquet"
    assert p.exists()

    loaded = load_intraday_bars(tmp_path, symbol="RELIANCE")
    assert len(loaded) == 2
    assert list(loaded["timestamp_utc"]) == [pd.Timestamp(ts1), pd.Timestamp(ts2)]
    assert list(loaded["close"]) == [100.0, 101.0]
    assert loaded["session_date_ist"].tolist() == ["2026-11-30", "2026-12-01"]
    assert loaded["month"].tolist() == ["2026-11", "2026-12"]
    assert str(loaded["timestamp_utc"].dt.tz) == "UTC"
    assert int(loaded["volume"].sum()) == 30

    # Filter by month and load all; absent symbol is a shaped empty frame.
    dec = load_intraday_bars(tmp_path, symbol="RELIANCE", month="2026-12")
    assert len(dec) == 1 and dec["close"].iloc[0] == 101.0
    all_bars = load_intraday_bars(tmp_path)
    assert len(all_bars) == 3
    assert load_intraday_bars(tmp_path, symbol="TCS").empty

    # Re-fetch same bar with newer values: atomic upsert dedupes by timestamp,
    # retains existing other rows and does not duplicate.
    revised = _bar("RELIANCE", ts1, 100.0, close=111.0, volume=999)
    again = write_intraday_bars([revised], tmp_path)
    assert again["rows_written"] == 1  # touched partition total after dedupe
    reloaded = load_intraday_bars(tmp_path, symbol="RELIANCE", month="2026-11")
    assert len(reloaded) == 1
    assert reloaded["close"].iloc[0] == 111.0
    assert reloaded["volume"].iloc[0] == 999
    # Temp files are never left behind.
    assert not list(tmp_path.rglob("*.tmp"))

    # Invalid off-grid and out-of-session bars are rejected, not silently kept.
    offgrid = _bar("RELIANCE", datetime(2026, 12, 1, 7, 22, 48, tzinfo=UTC), 100.0)
    with pytest.raises(ValueError, match="5m grid"):
        write_intraday_bars([offgrid], tmp_path)
    premarket = _bar("RELIANCE", datetime(2026, 12, 1, 3, 40, tzinfo=UTC), 100.0)
    with pytest.raises(ValueError, match="outside regular session"):
        write_intraday_bars([premarket], tmp_path)


# ---------- session-boundary leakage & trailing-only features/target ----------
def test_intraday_features_never_cross_session_boundaries():
    bars = _make_5m_bars("AAA", sessions=2, n_bars=75, start_date="2026-12-21")
    # Narrow to the two sessions created by the helper (Mon/Tue).
    bars = [b for b in bars if b.timestamp.date().isoformat() in ("2026-12-21", "2026-12-22")]
    assert len(bars) == 150
    frame = bars_to_frame(bars)
    raw = build_intraday_feature_frame(frame, horizon_bars=6, drop_incomplete=False)
    assert len(raw) == 150

    s1 = raw[raw["session_date_ist"] == "2026-12-21"].sort_values("bar_index_in_session")
    s2 = raw[raw["session_date_ist"] == "2026-12-22"].sort_values("bar_index_in_session")

    # Target at the last 6 bars of every session is absent; all valid targets
    # end within the same session (no overnight forward returns).
    for sess in (s1, s2):
        tail = sess[sess["bar_index_in_session"] >= 69]
        assert tail["forward_return"].isna().all()
        assert tail["label"].isna().all()
        assert tail["forward_end_timestamp"].isna().all()
        valid = sess[sess["forward_end_timestamp"].notna()]
        assert valid["forward_end_timestamp"].str.startswith(sess["session_date_ist"].iloc[0]).all()
        assert valid["bar_index_in_session"].max() == 68

    # Trailing features warm up only from within-session history.
    for sess in (s1, s2):
        sess = sess.sort_values("bar_index_in_session")
        assert sess.loc[sess["bar_index_in_session"] < 14, "rsi_14"].isna().all()
        assert pd.notna(sess.loc[sess["bar_index_in_session"] == 14, "rsi_14"].iloc[0])
        assert sess.loc[sess["bar_index_in_session"] == 0, "ret_1"].isna().all()
        assert pd.notna(sess.loc[sess["bar_index_in_session"] == 1, "ret_1"].iloc[0])
        assert sess.loc[sess["bar_index_in_session"] < 12, "ret_12"].isna().all()
        assert pd.notna(sess.loc[sess["bar_index_in_session"] == 12, "ret_12"].iloc[0])
        assert sess.loc[sess["bar_index_in_session"] < 6, "volatility_6"].isna().all()
        assert pd.notna(sess.loc[sess["bar_index_in_session"] == 6, "volatility_6"].iloc[0])
        assert sess["minutes_since_open"].iloc[0] == 0.0
        assert sess["minutes_since_open"].iloc[-1] == 370.0
        assert sess["time_of_day_sin"].notna().all() and sess["time_of_day_cos"].notna().all()

    # Altering every bar of session 1 by 10x must leave session 2 features
    # bit-for-bit identical: nothing leaks across the overnight boundary.
    altered_bars = []
    for b in bars:
        if b.timestamp.date().isoformat() == "2026-12-21":
            altered_bars.append(PriceBar(
                symbol=b.symbol, exchange=b.exchange, timestamp=b.timestamp,
                open=b.open * 10, high=b.high * 10, low=b.low * 10,
                close=b.close * 10, volume=b.volume * 7,
                source=b.source, frequency=b.frequency,
            ))
        else:
            altered_bars.append(b)
    altered = build_intraday_feature_frame(
        bars_to_frame(altered_bars), horizon_bars=6, drop_incomplete=False
    )
    a2 = altered[altered["session_date_ist"] == "2026-12-22"].sort_values("bar_index_in_session")
    for col in INTRADAY_FEATURE_COLUMNS:
        assert np.allclose(
            a2[col].to_numpy(dtype=float), s2[col].to_numpy(dtype=float),
            equal_nan=True, rtol=0.0, atol=1e-12,
        ), col

    # Trailing-only: changing a future bar's close/volume after row 20 cannot
    # change features at/before row 20, while it does change a target that
    # resolves on that future bar (bar 15 + 6-bar horizon -> bar 21).
    mutated_bars = []
    for b in bars:
        if b.timestamp.date().isoformat() == "2026-12-21" and b.timestamp.hour == 5 and b.timestamp.minute == 30:
            # 05:30 UTC = 11:00 IST = bar index 21 (09:15 + 21*5m).
            mutated_bars.append(PriceBar(
                symbol=b.symbol, exchange=b.exchange, timestamp=b.timestamp,
                open=b.open, high=b.high * 2, low=b.low * 0.5,
                close=b.close * 1.5, volume=b.volume + 5000,
                source=b.source, frequency=b.frequency,
            ))
        else:
            mutated_bars.append(b)
    mut = build_intraday_feature_frame(
        bars_to_frame(mutated_bars), horizon_bars=6, drop_incomplete=False
    )
    m1 = mut[mut["session_date_ist"] == "2026-12-21"].sort_values("bar_index_in_session")
    for col in INTRADAY_FEATURE_COLUMNS:
        assert np.allclose(
            m1.loc[m1["bar_index_in_session"] <= 20, col].to_numpy(dtype=float),
            s1.loc[s1["bar_index_in_session"] <= 20, col].to_numpy(dtype=float),
            equal_nan=True, rtol=0.0, atol=1e-12,
        ), col
    r15, mr15 = s1[s1["bar_index_in_session"] == 15].iloc[0], m1[m1["bar_index_in_session"] == 15].iloc[0]
    assert r15["forward_end_timestamp"] == mr15["forward_end_timestamp"]
    assert float(r15["forward_return"]) != float(mr15["forward_return"])

    # Default cleaned output drops all incomplete rows, labels are 0/1 ints
    # and no NaN survives in features/target.
    clean = build_intraday_feature_frame(frame, horizon_bars=6)
    assert len(clean) == 2 * (75 - 14 - 6) == 110
    assert not clean[INTRADAY_FEATURE_COLUMNS + ["forward_return", "label"]].isna().any().any()
    assert set(clean["label"].unique().tolist()) <= {0, 1}
    assert str(clean["label"].dtype).startswith("int")


# ---------- purge gap sized to target horizon ----------
def test_intraday_walk_forward_purge_gap_covers_target_horizon(tmp_path):
    cfg = _cfg(tmp_path, target_horizon_bars=6, gap_bars=1,
               min_train_bars=30, test_bars=10)
    settings = get_intraday_settings(cfg)
    assert settings["effective_gap_bars"] == 6
    splits = intraday_walk_forward_splits(100, settings)
    assert splits
    for s in splits:
        assert s.gap_size == 6  # max(gap_bars=1, horizon=6)
        assert s.test_start - s.train_end >= 6
        # Last training row's target resolves strictly before test_start.
        assert (s.train_end - 1) + settings["target_horizon_bars"] < s.test_start
        assert s.train_end <= s.test_start

    cfg2 = _cfg(tmp_path, target_horizon_bars=6, gap_bars=10,
                min_train_bars=30, test_bars=10)
    settings2 = get_intraday_settings(cfg2)
    assert settings2["effective_gap_bars"] == 10
    for s in intraday_walk_forward_splits(100, settings2):
        assert s.gap_size == 10

    # Config validation rejects a lookback beyond the verified provider cap.
    bad = _cfg(tmp_path, lookback_days=FIVE_MINUTE_MAX_LOOKBACK_DAYS + 1)
    with pytest.raises(ValueError, match="verified provider 5m limit"):
        get_intraday_settings(bad)


# ---------- cost calculation / turnover / drag ----------
def test_intraday_cost_breakdown_and_simulation_drag():
    cost_cfg = {
        "trade_notional_inr": 100_000.0,
        "brokerage_flat_per_order_inr": 20.0,
        "brokerage_pct_per_order": 0.01,
        "stt_sell_pct": 0.025,
        "slippage_bps_per_side": 10.0,
    }
    trade = intraday_trade_cost(0.002, cost_cfg)
    exit_notional = 100_000.0 * 1.002
    exp_brokerage = (20.0 + 0.0001 * 100_000.0) + (20.0 + 0.0001 * exit_notional)
    exp_stt = 0.00025 * exit_notional
    exp_slip = 0.001 * (100_000.0 + exit_notional)
    exp_total = exp_brokerage + exp_stt + exp_slip
    assert trade["exit_notional_inr"] == pytest.approx(exit_notional)
    assert trade["turnover_inr"] == pytest.approx(100_000.0 + exit_notional)
    assert trade["brokerage_inr"] == pytest.approx(exp_brokerage)
    assert trade["stt_inr"] == pytest.approx(exp_stt)
    assert trade["slippage_inr"] == pytest.approx(exp_slip)
    assert trade["total_cost_inr"] == pytest.approx(exp_total)
    assert trade["cost_pct_of_entry"] == pytest.approx(exp_total / 1000.0)
    assert trade["net_return"] == pytest.approx(0.002 - exp_total / 100_000.0)
    # STT is sell-side only; slippage/brokerage appear on both legs.
    assert trade["stt_inr"] < trade["slippage_inr"]
    assert trade["net_return"] < trade["gross_return"]

    frame = pd.DataFrame({
        "timestamp": ["t0", "t1", "t2", "t3"],
        "forward_return": [0.002, -0.001, 0.003, 0.004],
    })
    signals = {0: True, 1: False, 2: True, 3: True}
    sim = simulate_intraday_strategy(frame, signals, 1, cost_cfg, schedule=[0, 1, 2, 3])
    nets = [
        intraday_trade_cost(0.002, cost_cfg)["net_return"],
        intraday_trade_cost(0.003, cost_cfg)["net_return"],
        intraday_trade_cost(0.004, cost_cfg)["net_return"],
    ]
    exp_net = (1.0 + nets[0]) * (1.0 + nets[1]) * (1.0 + nets[2]) - 1.0
    exp_gross = 1.002 * 1.003 * 1.004 - 1.0
    assert sim["trades"] == 3 and sim["periods"] == 4
    assert sim["gross_return_pct"] == pytest.approx(exp_gross * 100.0, abs=1e-6)
    assert sim["return_pct"] == pytest.approx(exp_net * 100.0, abs=1e-6)
    assert sim["cost_drag_pct"] == pytest.approx(sim["gross_return_pct"] - sim["return_pct"], abs=1e-5)
    assert sim["cost_drag_pct"] > 0.0
    assert sim["turnover_inr"] == pytest.approx(
        sum(intraday_trade_cost(g, cost_cfg)["turnover_inr"] for g in (0.002, 0.003, 0.004)),
        abs=0.01,
    )
    assert sim["brokerage_inr"] + sim["stt_inr"] + sim["slippage_inr"] == pytest.approx(
        sim["total_cost_inr"], abs=0.02
    )
    # 0.002 gross is below round-trip cost (~0.29%) so only 2/3 active trades win net.
    assert intraday_trade_cost(0.002, cost_cfg)["net_return"] < 0.0
    assert sim["win_rate_pct"] == pytest.approx(2.0 / 3.0 * 100.0, abs=1e-4)

    cash = simulate_intraday_strategy(frame, {}, 1, cost_cfg, schedule=[0, 1, 2, 3])
    assert cash["trades"] == 0 and cash["return_pct"] == 0.0
    assert cash["turnover_inr"] == 0.0 and cash["total_cost_inr"] == 0.0
    assert cash["cost_drag_pct"] == 0.0

    with pytest.raises(ValueError):
        intraday_trade_cost(-1.0, cost_cfg)


# ---------- fetch spacing / retry / failure isolation ----------
def test_intraday_fetch_spacing_retries_and_failure_isolation(tmp_path):
    bar_a = _bar("AAA", datetime(2026, 12, 21, 3, 45, tzinfo=UTC), 100.0)
    bar_b = _bar("BBB", datetime(2026, 12, 21, 3, 45, tzinfo=UTC), 200.0)

    class FlakyProvider:
        name = "fake"
        def __init__(self):
            self.calls = []
        def get_history(self, symbol, exchange="NSE", frequency="1d", lookback_days=90):
            self.calls.append((symbol, exchange, frequency, lookback_days))
            if len(self.calls) == 1:
                raise RuntimeError("transient test failure")
            if symbol == "AAA":
                return ProviderResult(source="fake", bars=[bar_a])
            return ProviderResult(source="fake", bars=[bar_b])

    cfg = _cfg(
        tmp_path,
        max_symbols=2,
        fetch={"spacing_seconds": 3.0, "max_attempts": 2, "backoff_seconds": 2.0},
    )
    sleeps: list[float] = []
    provider = FlakyProvider()
    report = fetch_intraday_history(
        cfg, provider=provider, sleep=sleeps.append,
        log=__import__("logging").getLogger("test.intraday.fetch"),
    )
    assert report["status"] == "ok"
    assert report["frequency"] == "5m" and report["lookback_days"] == 60
    assert len(provider.calls) == 3
    assert all(freq == "5m" and lookback == 60 for _, _, freq, lookback in provider.calls)
    assert provider.calls[0][0] == "AAA" and provider.calls[1][0] == "AAA"
    assert provider.calls[2][0] == "BBB"
    # Sleeps: spacing/backoff before retry and spacing before next symbol.
    assert sleeps == pytest.approx([3.0, 3.0])
    by_sym = {r["symbol"]: r for r in report["results"]}
    assert by_sym["AAA"]["attempts"] == 2 and by_sym["AAA"]["fetched"] == 1
    assert by_sym["BBB"]["attempts"] == 1 and by_sym["BBB"]["saved"] == 1
    assert report["rows_fetched"] == 2 and report["failed_symbols"] == []
    assert len(load_intraday_bars(tmp_path / "data", symbol="AAA")) == 1
    assert len(load_intraday_bars(tmp_path / "data", symbol="BBB")) == 1

    class DownProvider:
        name = "fake"
        def __init__(self):
            self.calls = 0
        def get_history(self, *a, **kw):
            self.calls += 1
            raise RuntimeError("down")

    cfg2 = _cfg(
        tmp_path / "down",
        max_symbols=2,
        fetch={"spacing_seconds": 0.0, "max_attempts": 2, "backoff_seconds": 0.0},
    )
    down = DownProvider()
    sleep2: list[float] = []
    failed = fetch_intraday_history(cfg2, provider=down, sleep=sleep2.append)
    assert failed["status"] == "failed"
    assert failed["failed_symbols"] == ["AAA", "BBB"]
    assert down.calls == 4  # both symbols retried; isolation preserved
    assert sleep2 == []


# ---------- multiple-testing correction gate ----------
def test_intraday_multiple_testing_gate_uses_correction():
    base_cfg = {
        "watchlist": [{"symbol": "AAA", "exchange": "NSE"}],
        "ml": {
            "intraday": {"max_symbols": 1, "models": ["logistic_regression"]},
            "multiple_testing": {"correction": "benjamini_hochberg", "alpha": 0.05},
        },
    }
    settings = get_intraday_settings(base_cfg)
    assert settings["multiple_testing"]["correction"] == "benjamini_hochberg"

    def family(p_a: float):
        def entry(p: float, ret: float):
            return {
                "status": "evaluated",
                "best_model": "logistic_regression",
                "models": {
                    "logistic_regression": {
                        "return_pct": ret, "p_value_raw": p,
                        "effective_sample_size": 200, "effective_correct": 120,
                        "oos_accuracy": 0.6, "gross_return_pct": ret + 10.0,
                        "cost_drag_pct": 10.0,
                    },
                },
                "baselines": {
                    "always_long": {"return_pct": 1.0},
                    "cash": {"return_pct": 0.0},
                },
            }
        return {
            "AAA": entry(p_a, 5.0),
            "BBB": entry(0.5, -2.0),
        }

    symbols = family(0.03)
    ctrl = _apply_intraday_multiple_testing(symbols, settings)
    # BH adjusted p for the smallest of 2 tests: 0.03 * 2 / 1 = 0.06.
    assert ctrl["combinations_tested"] == 2
    assert ctrl["results"][0]["p_value_adjusted"] == pytest.approx(0.06)
    assert ctrl["corrected_passing_symbols"] == []
    assert symbols["AAA"]["corrected_gate_pass"] is False
    assert symbols["AAA"]["raw_gate_pass"] is True
    assert ctrl["withheld_after_correction"] == ["AAA"]

    symbols2 = family(0.001)
    ctrl2 = _apply_intraday_multiple_testing(symbols2, settings)
    assert ctrl2["results"][0]["p_value_adjusted"] == pytest.approx(0.002)
    assert ctrl2["corrected_passing_symbols"] == ["AAA"]
    assert symbols2["AAA"]["corrected_gate_pass"] is True
    assert symbols2["AAA"]["show_intraday_view"] is True
    assert symbols2["BBB"]["corrected_gate_pass"] is False


# ---------- end-to-end research + additive profile ----------
def test_intraday_pipeline_and_profile_extension_are_additive(tmp_path):
    cfg = _cfg(tmp_path)
    settings = get_intraday_settings(cfg)
    assert settings["effective_gap_bars"] == 3
    # Store synthetic bars in Parquet partitions (not SQLite).
    for sym, seed in (("AAA", 11), ("BBB", 23)):
        write_intraday_bars(
            _make_5m_bars(sym, sessions=24, seed=seed), tmp_path / "data"
        )

    # Existing daily profile with a measured stage must survive untouched.
    daily = PipelineProfiler(trace_python=True)
    with stage_ctx(daily, "evaluation", rows_in=5, rows_out=4, row_counts={"daily_symbols": 5}):
        pass
    write_pipeline_profile(daily, cfg=cfg)
    before = json.loads((tmp_path / "profile.json").read_text(encoding="utf-8"))
    daily_generated = before["generated_at"]
    daily_stages = before["stages"]

    prof = PipelineProfiler(stage_order=INTRADAY_STAGES, track="intraday_5m")
    report = run_intraday_research(
        cfg, profiler=prof, write_profile=True, write_report=True,
        generated_at="2026-12-22T00:00:00+00:00",
    )
    assert report["generated_at"] == "2026-12-22T00:00:00+00:00"
    assert report["provider"]["frequency"] == "5m"
    assert report["settings"]["effective_gap_bars"] == 3
    assert report["settings"]["target_horizon_bars"] == 3
    assert report["summary"]["evaluated_symbols"] == 2
    assert report["summary"]["combinations_tested"] == 2
    assert report["summary"]["insufficient_or_error_symbols"] == []
    assert report["data_source"]["sqlite_schema_touched"] is False
    for sym in ("AAA", "BBB"):
        entry = report["symbols"][sym]
        assert entry["status"] == "evaluated"
        assert entry["walk_forward"]["effective_gap_bars"] == 3
        assert entry["walk_forward"]["gap_bars"] == 3
        assert entry["walk_forward"]["target_horizon_bars"] == 3
        assert entry["walk_forward"]["folds"] >= 1
        metrics = entry["models"]["logistic_regression"]
        assert metrics["effective_sample_size"] == entry["rebalance_periods"]
        assert metrics["trades"] > 0
        assert metrics["cost_drag_pct"] > 0.0
        assert metrics["turnover_inr"] > 0.0
        assert math.isfinite(metrics["p_value_adjusted"])
        assert 0.0 <= metrics["p_value_adjusted"] <= 1.0
        assert "always_long" in entry["baselines"] and "cash" in entry["baselines"]
        assert entry["baselines"]["cash"]["return_pct"] == 0.0
        assert entry["corrected_gate_pass"] in (True, False)
    report_file = json.loads((tmp_path / "intraday_report.json").read_text(encoding="utf-8"))
    assert report_file["summary"]["evaluated_symbols"] == 2
    assert "NaN" not in (tmp_path / "intraday_report.json").read_text(encoding="utf-8")
    # No SQLite DB or stray daily-data file was created by intraday research.
    assert not (tmp_path / "data" / "mystockbot.db").exists()

    after = json.loads((tmp_path / "profile.json").read_text(encoding="utf-8"))
    # Daily profile section unchanged, including timestamps/stages.
    assert after["generated_at"] == daily_generated
    assert after["stages"] == daily_stages
    assert after["intraday"]["track"] == "intraday_5m"
    assert after["intraday"]["stage_order"] == list(INTRADAY_STAGES)
    intraday_stages = after["intraday"]["stages"]
    for name in INTRADAY_STAGES:
        assert intraday_stages[name]["status"] == "measured"
        assert intraday_stages[name]["calls"] >= 1
        assert intraday_stages[name]["wall_time_seconds"] >= 0.0
    assert intraday_stages["fetch"]["row_counts"].get("rows_fetched", 0) == 0  # report-only load
    assert intraday_stages["fetch"]["row_counts"]["bars_rows"] == 2 * 24 * 75
    assert intraday_stages["feature_build"]["row_counts"]["sessions"] == 48
    assert intraday_stages["walk_forward"]["row_counts"]["folds"] >= 2
    assert intraday_stages["training"]["row_counts"]["model_fits"] >= 2
    assert intraday_stages["evaluation"]["row_counts"]["multiple_testing_tests"] == 2
    assert after["intraday"]["metadata"]["evaluated_symbols"] == 2
    assert after["intraday"]["metadata"]["frequency"] == "5m"
    assert after["intraday"]["total_wall_time_seconds"] >= 0.0
    assert after["intraday"]["instrumented_stages_wall_time_seconds"] >= 0.0

    # Writing a later daily profile preserves the additive intraday section.
    daily2 = PipelineProfiler(trace_python=True)
    write_pipeline_profile(daily2, cfg=cfg)
    latest = json.loads((tmp_path / "profile.json").read_text(encoding="utf-8"))
    assert latest["intraday"] == after["intraday"]
    assert latest["stage_order"] == list(INTRADAY_STAGES)  # daily default STAGES equal names
