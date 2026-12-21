"""Fair ML research pipeline tests: leakage, walk-forward splits, costs, API.

All tests use synthetic prices/bars; no fabricated live results are asserted.
"""
from __future__ import annotations

import json
import math
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src import storage
from src.marketdata.base import ProviderResult
from src.ml.constants import ML_DISCLAIMER, NO_ML_EDGE_MESSAGE
from src.ml.features import FEATURE_COLUMNS, build_feature_frame
from src.ml.pipeline import (
    fetch_ml_history,
    get_ml_settings,
    ml_symbols,
    run_ml_research,
    write_ml_report,
)
from src.ml.report import build_ml_api_payload, build_symbol_ml_view, load_ml_report
from src.ml.validation import (
    beats_all_baselines,
    buy_and_hold_metrics,
    classification_metrics,
    evaluate_models_and_baselines,
    expanding_walk_forward_splits,
    rebalance_schedule,
    select_best_model,
    simulate_strategy,
)
from src.validation import PriceBar

ROOT = Path(__file__).resolve().parent.parent


# ---------- synthetic helpers ----------
def _bar_rows(n: int = 700, *, seed: int = 7, start: date = date(2022, 1, 3),
              symbol: str = "TEST", source: str = "yahoo",
              drift: float = 0.0004, vol: float = 0.012) -> list[dict]:
    rng = np.random.default_rng(seed)
    closes = 100.0 * np.cumprod(1.0 + rng.normal(drift, vol, n))
    out = []
    d = pd.bdate_range(start, periods=n)
    for i, (day, close) in enumerate(zip(d, closes)):
        c = float(close)
        prev = float(closes[i - 1]) if i else c
        o = prev
        high = max(o, c) * 1.004
        low = min(o, c) * 0.996
        ts = day.tz_localize("UTC").replace(hour=3, minute=45)
        out.append({
            "symbol": symbol, "exchange": "NSE",
            "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "open": o, "high": high, "low": low, "close": c,
            "volume": 100_000 + 500 * (i % 17),
            "source": source, "frequency": "1d",
        })
    return out


def _bench_rows(n: int = 700, *, seed: int = 11, start: date = date(2022, 1, 3),
                symbol: str = "^NSEI") -> list[dict]:
    return _bar_rows(n, seed=seed, start=start, symbol=symbol, drift=0.00025, vol=0.009)


def _cfg_ml(tmp_path: Path, *, watchlist: list[str] | None = None,
            universe: list[str] | None = None, **ml_overrides) -> dict:
    ml = {
        "lookback_days": 1825,
        "benchmark_symbol": "^NSEI",
        "benchmark_exchange": "NSE",
        "target_horizon_days": 10,
        "min_train_days": 120,
        "test_days": 80,
        "gap_days": 10,
        "transaction_cost_pct": 0.2,
        "models": ["logistic_regression", "random_forest", "gradient_boosting"],
        "fetch": {"spacing_seconds": 3.0, "max_attempts": 3, "backoff_seconds": 2.0},
        "universe_exchange": "NSE",
        "universe": universe if universe is not None else [],
        "report_path": str(tmp_path / "ml_report.json"),
    }
    ml.update(ml_overrides)
    return {
        "data": {"default_source": "yahoo", "default_frequency": "1d", "provider": "yahoo"},
        "storage": {"sqlite_path": str(tmp_path / "ml.db")},
        "watchlist": [{"symbol": s, "exchange": "NSE"} for s in (watchlist or ["TEST"])],
        "strategy": {"entry": {"require_macd": True, "require_volume_confirm": False}},
        "analysis": {"sma_short": 20, "sma_long": 50, "rsi_period": 14,
                     "macd_fast": 12, "macd_slow": 26, "macd_signal": 9,
                     "atr_period": 14, "volume_window": 20},
        "ml": ml,
    }


# ---------- features / leakage ----------
def test_features_use_past_only_and_target_uses_future_only():
    n = 500
    sym = _bar_rows(n, seed=3)
    bench = _bench_rows(n, seed=4)
    frame = build_feature_frame(sym, bench, horizon_days=10)
    assert not frame.empty
    assert not frame[FEATURE_COLUMNS].isna().any().any()
    assert list(frame["date"]) == sorted(frame["date"])
    # No raw target/future columns are model features.
    for banned in ("label", "forward_return", "forward_end_close", "timestamp"):
        assert banned not in FEATURE_COLUMNS

    # Pick a cutoff with enough rows after it; mutate ONLY future bars.
    cutoff_pos = 300
    cutoff_date = frame["date"].iloc[cutoff_pos]
    mutated = []
    for row in sym:
        r = dict(row)
        if r["timestamp"][:10] > cutoff_date:
            for k in ("open", "high", "low", "close"):
                r[k] = float(r[k]) * 1.7
            r["volume"] = int(r["volume"]) * 3
        mutated.append(r)
    frame2 = build_feature_frame(mutated, bench, horizon_days=10)
    # Same indexed rows through cutoff; features unchanged (no future leakage).
    a = frame.iloc[:cutoff_pos + 1].reset_index(drop=True)
    b = frame2.iloc[:cutoff_pos + 1].reset_index(drop=True)
    assert list(a["date"]) == list(b["date"])
    for col in FEATURE_COLUMNS:
        np.testing.assert_allclose(a[col].to_numpy(), b[col].to_numpy(), rtol=0, atol=0,
                                   err_msg=f"feature {col} leaked future data")
    # Features do change for rows after cutoff whose trailing windows include mutated bars.
    assert not np.allclose(
        frame.iloc[cutoff_pos + 5:][FEATURE_COLUMNS].to_numpy(),
        frame2.iloc[cutoff_pos + 5:][FEATURE_COLUMNS].to_numpy(),
        equal_nan=True,
    )

    # Labels at row t use closes t .. t+10. Rows whose forward endpoint is on/before
    # the cutoff date must be unchanged; rows whose endpoint is after it must change.
    dates = pd.to_datetime(frame["date"])
    cutoff_dt = pd.Timestamp(cutoff_date)
    endpoint_idx = [min(i + 10, len(dates) - 1) for i in range(len(frame))]
    unaffected = [i for i in range(len(frame)) if dates.iloc[endpoint_idx[i]] <= cutoff_dt]
    affected = [i for i in range(len(frame)) if dates.iloc[endpoint_idx[i]] > cutoff_dt]
    assert unaffected and affected
    for i in unaffected:
        assert a_i_label(frame, i) == a_i_label(frame2, i)
    assert any(a_i_label(frame, i) != a_i_label(frame2, i) for i in affected)


def a_i_label(frame: pd.DataFrame, i: int) -> int:
    return int(frame["label"].iloc[i])


def test_target_is_strict_relative_forward_return_and_tail_rows_dropped():
    n = 85
    start = date(2022, 1, 3)
    days = pd.bdate_range(start, periods=n)
    # Deterministic: stock rises 1% every 2 days, benchmark flat -> all beats.
    sym_closes = [100.0 * (1.01 ** (i // 2)) for i in range(n)]
    bench_closes = [100.0] * n

    def rows_for(closes, symbol):
        out = []
        for i, (day, c) in enumerate(zip(days, closes)):
            o = closes[i - 1] if i else c
            out.append({
                "symbol": symbol, "exchange": "NSE",
                "timestamp": day.tz_localize("UTC").replace(hour=3, minute=45).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "open": o, "high": max(o, c) * 1.001, "low": min(o, c) * 0.999,
                "close": c, "volume": 100_000, "source": "yahoo", "frequency": "1d",
            })
        return out

    frame = build_feature_frame(rows_for(sym_closes, "UP"), rows_for(bench_closes, "^NSEI"),
                                horizon_days=5)
    assert not frame.empty
    assert set(frame["label"].unique()) == {1}
    # Last horizon bars have no known forward label and are absent from the frame.
    assert frame["date"].iloc[-1] < days[-1].strftime("%Y-%m-%d")
    assert frame["date"].iloc[-1] <= days[-(6)].strftime("%Y-%m-%d")
    # Forward return column is exactly close[t+5]/close[t]-1 for the matched row.
    row = frame.iloc[0]
    idx = list(days.strftime("%Y-%m-%d")).index(row["date"])
    expected = sym_closes[idx + 5] / sym_closes[idx] - 1.0
    assert row["forward_return"] == pytest.approx(expected)
    # Strict "beats": equal forward returns label 0.
    equal = build_feature_frame(rows_for(bench_closes, "FLAT"),
                                rows_for(bench_closes, "^NSEI"), horizon_days=5)
    assert not equal.empty and set(equal["label"].unique()) == {0}


# ---------- walk-forward splits ----------
def test_expanding_walk_forward_splits_are_chronological_purged_and_expanding():
    splits = expanding_walk_forward_splits(
        1000, min_train_size=252, test_size=126, gap_days=5, horizon_days=10
    )
    assert len(splits) >= 4
    first = splits[0]
    # Effective gap is max(gap_days, horizon_days) = 10 to purge look-ahead labels.
    assert (first.train_start, first.train_end) == (0, 252)
    assert (first.gap_start, first.gap_end) == (252, 262)
    assert (first.test_start, first.test_end) == (262, 388)
    assert first.gap_size == 10
    prev = None
    for s in splits:
        assert s.train_start == 0
        assert s.train_end - s.train_start >= 252
        assert s.gap_end == s.test_start and s.gap_start == s.train_end
        assert s.test_start - s.train_end >= 10
        # Training label at last train row uses up to train_end - 1 + horizon,
        # which is strictly before test_start.
        assert (s.train_end - 1) + 10 < s.test_start
        assert s.test_end <= 1000 and s.test_end > s.test_start
        assert s.train_end <= s.test_start
        # Expanding: train windows grow; test windows move forward and never overlap.
        if prev:
            assert s.train_end > prev.train_end
            assert s.test_start == prev.test_end
            assert s.test_start > prev.test_start
            assert s.train_end >= prev.train_end
        prev = s
    assert splits[-1].test_end == 1000

    # gap_days=20 dominates horizon=10.
    wide = expanding_walk_forward_splits(1000, min_train_size=252, test_size=100,
                                         gap_days=20, horizon_days=10)
    assert wide[0].test_start == 272 and wide[0].gap_size == 20
    # Too few rows -> no folds at all (never emit an invalid split).
    assert expanding_walk_forward_splits(261, min_train_size=252, test_size=10,
                                         gap_days=10, horizon_days=10) == []
    with pytest.raises(ValueError):
        expanding_walk_forward_splits(100, min_train_size=0, test_size=10)
    with pytest.raises(ValueError):
        expanding_walk_forward_splits(100, min_train_size=10, test_size=0)
    with pytest.raises(ValueError):
        expanding_walk_forward_splits(100, min_train_size=10, test_size=10, gap_days=-1)


def test_models_fit_only_on_past_train_windows_with_gap(monkeypatch):
    frame = build_feature_frame(_bar_rows(500, seed=5), _bench_rows(500, seed=6),
                                horizon_days=10)
    splits = expanding_walk_forward_splits(len(frame), min_train_size=100,
                                           test_size=80, gap_days=10, horizon_days=10)
    seen: list[tuple[str, int, int, int, int]] = []

    def fake_fit_predict(name, x_train, y_train, x_test):
        # Reconstruct row positions by matching unique x_train first row count is not
        # enough; use lengths and call order via wrapper in evaluate below instead.
        seen.append((name, len(x_train), len(y_train), len(x_test), 0))
        return np.zeros(len(x_test), dtype=int)

    monkeypatch.setattr("src.ml.validation.fit_predict", fake_fit_predict)
    result = evaluate_models_and_baselines(
        frame, splits, model_names=("logistic_regression",), horizon_days=10,
        cost_pct=0.2, symbol="TEST",
    )
    assert len(seen) == len(splits)
    # Each fold's training arrays are sizes of train slices only (never test rows).
    for split, (name, n_train, n_y, n_test, _) in zip(splits, seen):
        assert name == "logistic_regression"
        assert n_train == split.train_size == n_y
        assert n_test == split.test_size
    assert result["models"]["logistic_regression"]["folds"] == len(splits)


def test_walk_forward_training_features_never_overlap_test_positions():
    # Direct split check with actual positional ranges.
    splits = expanding_walk_forward_splits(600, min_train_size=252, test_size=100,
                                           gap_days=10, horizon_days=10)
    for s in splits:
        train = set(range(s.train_start, s.train_end))
        gap = set(range(s.gap_start, s.gap_end))
        test = set(range(s.test_start, s.test_end))
        assert train.isdisjoint(test) and train.isdisjoint(gap) and gap.isdisjoint(test)
        assert max(train) < min(gap) < min(test)
        assert len(gap) >= 10


# ---------- costs / metrics ----------
def _tiny_frame(returns: list[float]) -> pd.DataFrame:
    return pd.DataFrame({
        "date": [f"2024-01-{i + 1:02d}" for i in range(len(returns))],
        "forward_return": returns,
        "close": [100.0] * len(returns),
    })


def test_simulate_strategy_costs_drawdown_win_rate_exact_math():
    # horizon=2 -> rebalance rows 0, 2, 4.
    frame = _tiny_frame([0.10, 0.5, -0.05, 0.5, 0.10, 0.5])
    schedule = rebalance_schedule(len(frame), 0, 2)
    assert schedule == [0, 2, 4]
    signals = {0: True, 2: True, 4: True}

    gross = simulate_strategy(frame, signals, 2, 0.0, schedule=schedule)
    assert gross["return_pct"] == pytest.approx((1.10 * 0.95 * 1.10 - 1) * 100)
    assert gross["win_rate_pct"] == pytest.approx(2 / 3 * 100)
    assert gross["trades"] == 3 and gross["periods"] == 3
    assert gross["max_drawdown_pct"] == pytest.approx((1.10 - 1.10 * 0.95) / 1.10 * 100)
    assert gross["gross_return_pct"] == gross["return_pct"]

    net = simulate_strategy(frame, signals, 2, 0.2, schedule=schedule)
    expected_eq = 1.098 * (1.0 - 0.052) * 1.098
    assert net["return_pct"] == pytest.approx((expected_eq - 1) * 100)
    assert net["return_pct"] < gross["return_pct"]
    assert net["gross_return_pct"] == pytest.approx(gross["return_pct"])

    # Cost can flip a marginal win into a loss (win rate responds too).
    marginal = _tiny_frame([0.001, 0, 0.001, 0])
    msig = {0: True, 2: True}
    assert simulate_strategy(marginal, msig, 2, 0.0)["win_rate_pct"] == 100.0
    assert simulate_strategy(marginal, msig, 2, 0.2)["win_rate_pct"] == 0.0
    assert simulate_strategy(marginal, msig, 2, 0.2)["return_pct"] < 0

    # No active signal = cash return 0, no trades, no drawdown.
    cash = simulate_strategy(frame, {0: False, 2: False, 4: False}, 2, 0.2)
    assert cash["return_pct"] == 0.0 and cash["trades"] == 0
    assert cash["max_drawdown_pct"] == 0.0 and cash["win_rate_pct"] == 0.0
    with pytest.raises(ValueError):
        simulate_strategy(frame, signals, 2, -0.1)


def test_buy_and_hold_metrics_apply_roundtrip_cost_and_classification_metrics():
    frame = pd.DataFrame({
        "date": ["2024-01-01", "2024-01-02", "2024-01-03"],
        "close": [100.0, 105.0, 110.0],
        "benchmark_close": [100.0, 100.0, 100.0],
        "forward_return": [0.05, 0.0, 0.0],
        "forward_end_close": [110.0, 110.0, 110.0],
        "benchmark_forward_end_close": [100.0, 100.0, 100.0],
    })
    bh0 = buy_and_hold_metrics(frame, 0, 2, 0.0)
    assert bh0["return_pct"] == pytest.approx(10.0)
    assert bh0["max_drawdown_pct"] == pytest.approx(0.0)
    bh = buy_and_hold_metrics(frame, 0, 2, 0.2)
    assert bh["return_pct"] == pytest.approx(9.8)
    nifty = buy_and_hold_metrics(frame, 0, 2, 0.2, benchmark=True)
    assert nifty["return_pct"] == pytest.approx(-0.2)

    cm = classification_metrics(np.array([1, 1, 0, 0, 0]), np.array([1, 0, 1, 0, 0]))
    assert cm["oos_accuracy"] == pytest.approx(0.6)   # 3/5 right
    assert cm["oos_precision"] == pytest.approx(0.5)  # 1 TP / (1TP + 1FP)
    none_pos = classification_metrics(np.array([1, 0]), np.array([0, 0]))
    assert none_pos["oos_precision"] == 0.0  # explicit, not NaN


def test_best_model_must_strictly_beat_all_baselines():
    models = {
        "logistic_regression": {"return_pct": 5.0},
        "random_forest": {"return_pct": 8.0},
        "gradient_boosting": {"return_pct": 7.0},
    }
    name, best = select_best_model(models)
    assert name == "random_forest" and best is models["random_forest"]
    baselines = {
        "rules_engine": {"return_pct": 4.0},
        "buy_and_hold": {"return_pct": 7.0},
        "nifty": {"return_pct": 6.0},
    }
    assert beats_all_baselines(best, baselines) is True
    # A tie with ANY baseline is not beating it.
    for key in baselines:
        tied = dict(baselines)
        tied[key] = {"return_pct": 8.0}
        assert beats_all_baselines(best, tied) is False
    assert beats_all_baselines(best, {"rules_engine": {"return_pct": 1.0}}) is False
    assert beats_all_baselines(None, baselines) is False
    # Deterministic tie-break in configured model order.
    tied_models = {"logistic_regression": {"return_pct": 5.0},
                   "random_forest": {"return_pct": 5.0}}
    assert select_best_model(tied_models)[0] == "logistic_regression"


def test_configurable_cost_changes_model_returns_in_evaluation():
    frame = build_feature_frame(_bar_rows(420, seed=9), _bench_rows(420, seed=10),
                                horizon_days=10)
    splits = expanding_walk_forward_splits(len(frame), min_train_size=100,
                                           test_size=80, gap_days=10, horizon_days=10)
    zero = evaluate_models_and_baselines(
        frame, splits, model_names=("logistic_regression",), horizon_days=10,
        cost_pct=0.0, symbol="TEST",
    )
    paid = evaluate_models_and_baselines(
        frame, splits, model_names=("logistic_regression",), horizon_days=10,
        cost_pct=0.5, symbol="TEST",
    )
    z = zero["models"]["logistic_regression"]
    p = paid["models"]["logistic_regression"]
    # Same model/folds/predictions; only configured cost changes returns.
    assert z["long_signals_in_schedule"] == p["long_signals_in_schedule"]
    assert z["oos_accuracy"] == p["oos_accuracy"]
    assert z["return_pct"] == z["gross_return_pct"]
    assert p["return_pct"] <= z["return_pct"]


# ---------- settings / fetch spacing + retries + existing schema ----------
def test_ml_settings_validation_and_defaults(tmp_path):
    defaults = get_ml_settings({})
    assert defaults["lookback_days"] == 1825
    assert defaults["benchmark_symbol"] == "^NSEI"
    assert defaults["target_horizon_days"] == 10
    assert defaults["transaction_cost_pct"] == 0.2
    assert defaults["spacing_seconds"] == 3.0
    assert defaults["models"] == ["logistic_regression", "random_forest", "gradient_boosting"]
    assert defaults["universe"] == []
    cfg = _cfg_ml(tmp_path, universe=["ZZZ", {"symbol": "yyy", "exchange": "bse"}],
                  target_horizon_days=5, gap_days=3)
    s = get_ml_settings(cfg)
    assert s["effective_gap_days"] == 5  # purged to label horizon
    assert s["universe"] == [
        {"symbol": "ZZZ", "exchange": "NSE"},
        {"symbol": "YYY", "exchange": "BSE"},
    ]
    syms = ml_symbols(cfg, s)
    assert [x["symbol"] for x in syms] == ["TEST", "ZZZ", "YYY", "^NSEI"]
    for bad in (
        {"target_horizon_days": 0}, {"min_train_days": 0}, {"test_days": 0},
        {"gap_days": -1}, {"transaction_cost_pct": -0.1},
        {"models": []}, {"models": ["unknown_model"]},
        {"universe": "RELIANCE"}, {"universe": [{"symbol": ""}]},
        {"universe": ["X"], "universe_exchange": "NASDAQ"},
        {"fetch": {"spacing_seconds": -1}}, {"benchmark_symbol": ""},
    ):
        with pytest.raises(ValueError):
            get_ml_settings({"ml": bad})
    with pytest.raises(ValueError):
        get_ml_settings({"ml": ["not", "a", "mapping"]})


class _FakeProvider:
    name = "yahoo"

    def __init__(self, *, fail_plan: dict[str, int] | None = None):
        self.calls: list[tuple[str, str, str, int]] = []
        self.fail_plan = dict(fail_plan or {})
        self.successes: dict[str, int] = {}

    def get_history(self, symbol, exchange="NSE", frequency="1d", lookback_days=90):
        self.calls.append((symbol, exchange, frequency, lookback_days))
        remaining = self.fail_plan.get(symbol, 0)
        if remaining > 0:
            self.fail_plan[symbol] = remaining - 1
            return ProviderResult(errors=["temporary rate limit"], source=self.name)
        n = self.successes.get(symbol, 0)
        self.successes[symbol] = n + 1
        day = date(2026, 1, 5) + timedelta(days=n)
        bar = PriceBar(
            symbol=symbol,
            exchange=exchange, timestamp=datetime(day.year, day.month, day.day, 3, 45,
                                                  tzinfo=timezone.utc),
            open=100.0 + n, high=102.0 + n, low=99.0 + n, close=101.0 + n,
            volume=1000 + n, source=self.name, frequency=frequency,
        )
        return ProviderResult(bars=[bar], source=self.name)


def test_fetch_ml_history_spacing_retries_lookback_and_no_abort(tmp_path):
    cfg = _cfg_ml(
        tmp_path, watchlist=["AAA"], universe=["BBB", "AAA"],
        fetch={"spacing_seconds": 3.0, "max_attempts": 3, "backoff_seconds": 8.0},
        report_path=str(tmp_path / "report.json"),
    )
    prov = _FakeProvider(fail_plan={"AAA": 2, "BBB": 3})  # AAA succeeds on 3rd; BBB fails all
    sleeps: list[float] = []
    db = tmp_path / "fetch.db"
    result = fetch_ml_history(cfg, db, provider=prov, sleep=sleeps.append)
    assert [c[0] for c in prov.calls] == [
        "AAA", "AAA", "AAA", "BBB", "BBB", "BBB", "^NSEI"
    ]
    assert [c[3] for c in prov.calls] == [1825] * len(prov.calls)
    # No sleep before first request; retry waits exponential backoff; 3s spacing otherwise.
    assert sleeps == [
        8.0, 16.0,        # AAA retry 1 and 2: max(3, 8*1), max(3, 8*2)
        3.0, 8.0, 16.0,   # BBB first try spacing 3; then retry waits
        3.0,              # ^NSEI first try spacing after BBB's final failure
    ]
    assert result["status"] == "partial_failure"
    assert result["failed_symbols"] == ["BBB"]
    by_sym = {r["symbol"]: r for r in result["results"]}
    assert by_sym["AAA"]["status"] == "ok" and by_sym["AAA"]["attempts"] == 3
    assert by_sym["^NSEI"]["status"] == "ok"
    assert result["lookback_days"] == 1825 and result["spacing_seconds"] == 3.0
    # Existing schema was used (no migrations) and successful bars persisted.
    storage.init_db(db)
    assert storage.get_latest_bar("AAA", "NSE", "yahoo", "1d", db) is not None
    assert storage.get_latest_bar("^NSEI", "NSE", "yahoo", "1d", db) is not None
    assert storage.get_latest_bar("BBB", "NSE", "yahoo", "1d", db) is None


def test_fetch_default_spacing_is_3s_and_uses_existing_2session_upsert(tmp_path):
    cfg = _cfg_ml(tmp_path, watchlist=["ONE", "TWO"], universe=[])
    # Default ml.fetch absent -> 3s spacing from DEFAULT.
    cfg["ml"].pop("fetch", None)
    assert get_ml_settings(cfg)["spacing_seconds"] == 3.0
    prov = _FakeProvider()
    sleeps: list[float] = []
    result = fetch_ml_history(cfg, tmp_path / "f.db", provider=prov, sleep=sleeps.append)
    assert result["status"] == "ok"
    assert sleeps == [3.0, 3.0]  # between ONE->TWO and TWO->^NSEI
    # Existing table schema columns unchanged (additive none in Task 2).
    import sqlite3
    db = tmp_path / "f.db"
    storage.init_db(db)
    with sqlite3.connect(db) as conn:
        cols = [r[1] for r in conn.execute("PRAGMA table_info(market_bars)").fetchall()]
    assert cols == [
        "symbol", "exchange", "timestamp", "open", "high", "low", "close",
        "volume", "source", "frequency", "retrieved_at",
    ]


# ---------- pipeline report / API ----------
def _seed_ml_db(db: Path, *, n: int = 420) -> None:
    storage.init_db(db)
    for rows in (_bar_rows(n, seed=21, symbol="TEST"),
                 _bench_rows(n, seed=22)):
        storage.save_bars(rows, db)


def test_run_ml_research_report_is_honest_disclaimed_and_strict_with_baselines(tmp_path):
    db = tmp_path / "ml.db"
    _seed_ml_db(db)
    cfg = _cfg_ml(tmp_path, watchlist=["TEST"], universe=[], min_train_days=120,
                  test_days=80, gap_days=10, target_horizon_days=10)
    report = run_ml_research(cfg, db, now="2026-12-21T00:00:00+00:00")
    assert report["disclaimer"] == ML_DISCLAIMER == (
        "Educational analysis, not investment advice. Past performance does not predict future results."
    )
    assert report["settings"]["target_horizon_days"] == 10
    assert report["settings"]["transaction_cost_pct"] == 0.2
    assert report["benchmark"]["symbol"] == "^NSEI"
    entry = report["symbols"]["TEST"]
    assert entry["status"] == "evaluated"
    assert set(entry["models"]) == {
        "logistic_regression", "random_forest", "gradient_boosting"
    }
    assert set(entry["baselines"]) == {"rules_engine", "buy_and_hold", "nifty"}
    for name, metrics in entry["models"].items():
        assert 0.0 <= metrics["oos_accuracy"] <= 1.0
        assert 0.0 <= metrics["oos_precision"] <= 1.0
        assert metrics["trades"] >= 0 and metrics["periods"] > 0
        assert metrics["max_drawdown_pct"] >= 0
        assert 0.0 <= metrics["win_rate_pct"] <= 100.0
        assert metrics["model"] == name
    # show_ml_view obeys strict beat of ALL three baselines, no matter the outcome.
    best_name, best = select_best_model(entry["models"])
    expected_show = beats_all_baselines(best, entry["baselines"])
    assert entry["show_ml_view"] is expected_show
    assert entry["best_model"] == best_name
    if expected_show:
        assert entry["message"] != NO_ML_EDGE_MESSAGE
    else:
        assert entry["message"] == NO_ML_EDGE_MESSAGE
    # JSON report is strict (no NaN/Inf) and loadable.
    out = write_ml_report(report, cfg=cfg)
    loaded = json.loads(out.read_text())
    assert "NaN" not in out.read_text() and "Infinity" not in out.read_text()
    assert loaded["disclaimer"] == ML_DISCLAIMER
    assert load_ml_report(cfg) == loaded
    view = build_symbol_ml_view(loaded, "TEST")
    assert view["show_ml_view"] is expected_show
    assert view["disclaimer"] == ML_DISCLAIMER
    if expected_show:
        assert view["available"] is True and "models" in view
    else:
        assert view["message"] == "No reliable ML edge found"
        assert "models" not in view and "baselines" not in view
        assert "return_pct" not in json.dumps(view)


def test_run_ml_research_insufficient_data_returns_exact_fallback(tmp_path):
    db = tmp_path / "ml_empty.db"
    cfg = _cfg_ml(tmp_path, watchlist=["TEST"], universe=[])
    report = run_ml_research(cfg, db)
    entry = report["symbols"]["TEST"]
    assert entry["status"] == "insufficient_data"
    assert entry["show_ml_view"] is False
    assert entry["message"] == NO_ML_EDGE_MESSAGE
    assert entry["disclaimer"] == ML_DISCLAIMER
    view = build_symbol_ml_view(report, "TEST")
    assert view["show_ml_view"] is False
    assert view["message"] == NO_ML_EDGE_MESSAGE
    assert view["disclaimer"] == ML_DISCLAIMER
    payload = build_ml_api_payload(report)
    assert payload["summary"]["no_edge_message"] == NO_ML_EDGE_MESSAGE
    assert payload["symbols"]["TEST"]["show_ml_view"] is False
    missing_payload = build_ml_api_payload(None, symbol="TEST")
    assert missing_payload["show_ml_view"] is False
    assert missing_payload["message"] == NO_ML_EDGE_MESSAGE


def test_yahoo_index_prefix_passthrough():
    from src.marketdata.yahoo import to_yahoo_symbol
    assert to_yahoo_symbol("^NSEI", "NSE") == ("^NSEI", [])
    assert to_yahoo_symbol("RELIANCE", "NSE") == ("RELIANCE.NS", [])
    assert to_yahoo_symbol("TCS", "BSE") == ("TCS.BO", [])


def test_api_ml_report_only_exposes_view_when_best_beats_all(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.app import create_app

    cfg_copy = tmp_path / "config.yaml"
    shutil.copy(ROOT / "config.yaml", cfg_copy)
    report_path = tmp_path / "ml_api_report.json"
    metrics = {
        "return_pct": 6.0, "gross_return_pct": 7.0, "max_drawdown_pct": 5.0,
        "win_rate_pct": 55.0, "trades": 10, "periods": 20,
        "oos_accuracy": 0.6, "oos_precision": 0.58,
    }
    report = {
        "generated_at": "2026-12-21T00:00:00+00:00",
        "disclaimer": ML_DISCLAIMER,
        "settings": {"target_horizon_days": 10, "transaction_cost_pct": 0.2},
        "summary": {"symbols_total": 2, "symbols_with_ml_edge": ["BEAT"]},
        "symbols": {
            "BEAT": {
                "symbol": "BEAT", "exchange": "NSE", "status": "evaluated",
                "show_ml_view": True, "best_model": "random_forest",
                "message": "Best model beat all OOS baselines in this research run.",
                "models": {"random_forest": metrics},
                "baselines": {"rules_engine": {**metrics, "return_pct": 3.0}},
                "disclaimer": ML_DISCLAIMER,
            },
            "NOPE": {
                "symbol": "NOPE", "exchange": "NSE", "status": "evaluated",
                "show_ml_view": False, "best_model": "logistic_regression",
                "message": NO_ML_EDGE_MESSAGE,
                "models": {"logistic_regression": metrics},
                "baselines": {"nifty": {**metrics, "return_pct": 8.0}},
                "disclaimer": ML_DISCLAIMER,
            },
        },
    }
    report_path.write_text(json.dumps(report), encoding="utf-8")
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_copy))
    monkeypatch.setenv("MYSTOCKBOT_DB", str(tmp_path / "api.db"))
    monkeypatch.setenv("MYSTOCKBOT_ML_REPORT", str(report_path))
    with TestClient(create_app()) as c:
        beat = c.get("/api/ml/report?symbol=BEAT")
        assert beat.status_code == 200
        b = beat.json()
        assert b["show_ml_view"] is True and b["available"] is True
        assert b["disclaimer"] == ML_DISCLAIMER
        assert "random_forest" in b["models"]

        nope = c.get("/api/ml/report?symbol=NOPE")
        assert nope.status_code == 200
        nb = nope.json()
        assert nb["show_ml_view"] is False
        assert nb["message"] == "No reliable ML edge found"
        assert nb["disclaimer"] == ML_DISCLAIMER
        assert "models" not in nb and "baselines" not in nb
        assert "return_pct" not in json.dumps(nb)

        unknown = c.get("/api/ml/report?symbol=UNKNOWN").json()
        assert unknown["show_ml_view"] is False
        assert unknown["message"] == "No reliable ML edge found"

        whole = c.get("/api/ml/report").json()
        assert whole["available"] is True
        assert whole["symbols"]["BEAT"]["show_ml_view"] is True
        assert whole["symbols"]["NOPE"]["show_ml_view"] is False
        assert "models" not in whole["symbols"]["NOPE"]
        assert whole["summary"]["no_edge_message"] == "No reliable ML edge found"

        # Existing route still available/unmodified.
        assert c.get("/api/health").status_code == 200

    monkeypatch.setenv("MYSTOCKBOT_ML_REPORT", str(tmp_path / "missing_report.json"))
    with TestClient(create_app()) as c:
        missing = c.get("/api/ml/report?symbol=BEAT").json()
        assert missing["show_ml_view"] is False
        assert missing["message"] == "No reliable ML edge found"
        assert missing["disclaimer"] == ML_DISCLAIMER
