"""False-positive hardening tests: corrections, window robustness, frozen forward.

All data is synthetic and deterministic; no network fetches and no invented live
results.  TATAMOTORS diagnostics assert recorded provider checks without
substituting a ticker automatically.
"""
from __future__ import annotations

import json
import shutil
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src import storage
from src.ml.constants import (
    ML_DISCLAIMER,
    NO_ML_EDGE_MESSAGE,
    SURVIVORSHIP_BIAS_WARNING,
)
from src.ml.failure_diagnostics import failure_diagnostic
from src.ml.features import FEATURE_COLUMNS, build_feature_frame
from src.ml.frozen import (
    evaluate_frozen_forward,
    format_frozen_status_label,
    freeze_trained_models,
    load_frozen_artifact,
)
from src.ml.hardening import (
    apply_multiple_testing_gate,
    benjamini_hochberg,
    binomial_upper_tail,
    bonferroni,
    multiple_testing_control,
    normalize_correction_method,
    summarize_walk_forward_windows,
)
from src.ml.pipeline import run_ml_research
from src.ml.report import build_ml_api_payload, build_symbol_ml_view
from src.ml.validation import evaluate_models_and_baselines, rebalance_schedule
from src.paper.portfolio import run_paper_portfolio, simulate_paper_portfolio

ROOT = Path(__file__).resolve().parent.parent


# ---------- synthetic helpers ----------
def _bar_rows(n: int = 420, *, seed: int = 21, start: date = date(2022, 1, 3),
              symbol: str = "TEST", drift: float = 0.0004, vol: float = 0.012) -> list[dict]:
    rng = np.random.default_rng(seed)
    closes = 100.0 * np.cumprod(1.0 + rng.normal(drift, vol, n))
    out: list[dict] = []
    days = pd.bdate_range(start, periods=n)
    for i, (day, close) in enumerate(zip(days, closes)):
        c = float(close)
        prev = float(closes[i - 1]) if i else c
        o = prev
        ts = day.tz_localize("UTC").replace(hour=3, minute=45)
        out.append({
            "symbol": symbol, "exchange": "NSE",
            "timestamp": ts.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "open": o, "high": max(o, c) * 1.004, "low": min(o, c) * 0.996,
            "close": c, "volume": 100_000 + 500 * (i % 17),
            "source": "yahoo", "frequency": "1d",
        })
    return out


def _bench_rows(n: int = 420, *, seed: int = 22, start: date = date(2022, 1, 3)) -> list[dict]:
    return _bar_rows(n, seed=seed, start=start, symbol="^NSEI", drift=0.00025, vol=0.009)


def _cfg(tmp_path: Path, **ml_overrides) -> dict:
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
        "universe": [],
        "report_path": str(tmp_path / "ml_report.json"),
        "frozen_model_path": str(tmp_path / "ml_frozen_models.joblib"),
        "frozen_metadata_path": str(tmp_path / "ml_frozen_models.json"),
    }
    ml.update(ml_overrides)
    return {
        "data": {"default_source": "yahoo", "default_frequency": "1d", "provider": "yahoo"},
        "storage": {"sqlite_path": str(tmp_path / "ml.db")},
        "watchlist": [{"symbol": "TEST", "exchange": "NSE"}],
        "strategy": {"entry": {"require_macd": True, "require_volume_confirm": False}},
        "analysis": {
            "sma_short": 20, "sma_long": 50, "rsi_period": 14,
            "macd_fast": 12, "macd_slow": 26, "macd_signal": 9,
            "atr_period": 14, "volume_window": 20,
        },
        "ml": ml,
    }


def _seed_db(db: Path, *, n: int = 420, mutate_after: str | None = None,
             factor: float = 1.7) -> None:
    storage.init_db(db)
    sym = _bar_rows(n, seed=21, symbol="TEST")
    bench = _bench_rows(n, seed=22)
    if mutate_after:
        mutated = []
        for row in sym:
            r = dict(row)
            if str(r["timestamp"])[:10] > mutate_after:
                for k in ("open", "high", "low", "close"):
                    r[k] = float(r[k]) * factor
                r["volume"] = int(r["volume"]) * 3
            mutated.append(r)
        sym = mutated
    for rows in (sym, bench):
        storage.save_bars(rows, db)


# ---------- 1. multiple-testing control ----------
def test_exact_binomial_and_p_value_corrections():
    assert binomial_upper_tail(5, 10, 0.5) == pytest.approx(638 / 1024)
    assert binomial_upper_tail(8, 10, 0.5) == pytest.approx(56 / 1024)
    assert binomial_upper_tail(9, 10, 0.5) == pytest.approx(11 / 1024)
    assert binomial_upper_tail(0, 10) == 1.0
    assert binomial_upper_tail(11, 10) == 0.0
    assert binomial_upper_tail(1, 0) == 1.0

    ps = [0.01, 0.04, 0.03, 0.002]
    bh = benjamini_hochberg(ps)
    assert bh == pytest.approx([0.02, 0.04, 0.04, 0.008])
    assert bonferroni(ps) == pytest.approx([0.04, 0.16, 0.12, 0.008])
    control = multiple_testing_control(ps, method="bh", alpha=0.03)
    assert control["method"] == "benjamini_hochberg"
    assert control["n_tests"] == 4
    assert control["adjusted_p_values"] == pytest.approx([0.02, 0.04, 0.04, 0.008])
    assert control["reject"] == [True, False, False, True]
    assert normalize_correction_method("benjamini-hochberg") == "benjamini_hochberg"
    with pytest.raises(ValueError):
        normalize_correction_method("bogus")


def _fake_entry(ret: float, raw_p: float, *, baseline_ret: float = 5.0) -> dict:
    metrics = {
        "return_pct": ret, "oos_accuracy": 0.57, "oos_precision": 0.55,
        "p_value_raw": raw_p, "effective_sample_size": 22, "effective_correct": 13,
    }
    return {
        "symbol": "X", "status": "evaluated",
        "best_model": "model_a",
        "models": {"model_a": dict(metrics)},
        "baselines": {
            "rules_engine": {"return_pct": baseline_ret},
            "buy_and_hold": {"return_pct": baseline_ret},
            "nifty": {"return_pct": baseline_ret},
        },
    }


def test_multiple_testing_gate_reports_raw_and_corrected_side_by_side():
    symbols = {
        "PASS": _fake_entry(20.0, 0.001),
        "WITHHELD": _fake_entry(20.0, 0.04),
        "WEAK": _fake_entry(20.0, 0.80),
        "NO_RAW": _fake_entry(1.0, 0.001),  # statistically strong but misses baselines
    }
    control = apply_multiple_testing_gate(symbols, model_order=["model_a"], alpha=0.05)
    assert control["combinations_tested"] == control["n_tests"] == 4
    assert control["symbol_model_combinations_tested"] == 4
    assert control["raw_passing_symbols"] == ["PASS", "WITHHELD", "WEAK"]
    assert control["corrected_passing_symbols"] == ["PASS"]
    assert control["withheld_after_correction"] == ["WITHHELD", "WEAK"]
    assert control["raw_passing_count"] == 3
    assert control["corrected_passing_count"] == 1

    # BH adjusted p-values across the 4 combinations (two tied at raw .001):
    # sorted .001*4=.004, .001*4/2=.002, .04*4/3=.05333, .8 -> monotone .002, .002, .05333, .8
    by_symbol = {r["symbol"]: r for r in control["results"]}
    assert by_symbol["PASS"]["p_value_raw"] == pytest.approx(0.001)
    assert by_symbol["PASS"]["p_value_adjusted"] == pytest.approx(0.002)
    assert by_symbol["PASS"]["raw_symbol_gate_pass"] is True
    assert by_symbol["PASS"]["corrected_symbol_gate_pass"] is True
    assert by_symbol["WITHHELD"]["p_value_raw"] == pytest.approx(0.04)
    assert by_symbol["WITHHELD"]["p_value_adjusted"] == pytest.approx(0.04 * 4 / 3)
    assert by_symbol["WITHHELD"]["raw_symbol_gate_pass"] is True
    assert by_symbol["WITHHELD"]["corrected_symbol_gate_pass"] is False
    assert by_symbol["NO_RAW"]["raw_symbol_gate_pass"] is False
    assert by_symbol["NO_RAW"]["corrected_symbol_gate_pass"] is False

    assert symbols["PASS"]["show_ml_view"] is True
    assert symbols["PASS"]["raw_show_ml_view"] is True
    assert symbols["WITHHELD"]["show_ml_view"] is False
    assert symbols["WITHHELD"]["raw_show_ml_view"] is True
    gate = symbols["WITHHELD"]["multiple_testing"]
    assert gate["raw"]["p_value_raw"] == pytest.approx(0.04)
    assert gate["raw"]["gate_pass"] is True
    assert gate["corrected"]["p_value_adjusted"] == pytest.approx(0.04 * 4 / 3)
    assert gate["corrected"]["gate_pass"] is False
    # Per-symbol gate metadata must be safe for the sanitized fallback payload.
    assert "return_pct" not in json.dumps(gate)
    assert symbols["WITHHELD"]["models"]["model_a"]["p_value_adjusted"] == pytest.approx(
        0.04 * 4 / 3
    )
    assert symbols["WITHHELD"]["models"]["model_a"]["significant_after_correction"] is False


def test_bonferroni_option_is_applied_to_gate_family():
    symbols = {"PASS": _fake_entry(20.0, 0.001), "WITHHELD": _fake_entry(20.0, 0.02)}
    control = apply_multiple_testing_gate(
        symbols, model_order=["model_a"], method="bonferroni", alpha=0.05
    )
    assert control["method"] == "bonferroni"
    # Bonferroni: .001*2=.002 passes; .02*2=.04 passes too. Use .03 -> .06 fails.
    symbols = {"PASS": _fake_entry(20.0, 0.001), "WITHHELD": _fake_entry(20.0, 0.03)}
    control = apply_multiple_testing_gate(
        symbols, model_order=["model_a"], method="bonferroni", alpha=0.05
    )
    assert control["corrected_passing_symbols"] == ["PASS"]
    assert symbols["WITHHELD"]["raw_show_ml_view"] is True
    assert symbols["WITHHELD"]["show_ml_view"] is False
    assert symbols["WITHHELD"]["models"]["model_a"]["p_value_adjusted"] == pytest.approx(0.06)


# ---------- 2. window robustness / effective sample size ----------
def test_window_robustness_counts_shares_and_effective_n():
    folds = [
        {
            "fold": 1, "test_start_date": "2025-01-01", "test_end_date": "2025-03-31",
            "rebalance_periods": 8,
            "models_return_pct": {"m": 5.0},
            "baselines_return_pct": {"rules_engine": 4.0, "buy_and_hold": 5.0, "nifty": 6.0},
        },
        {
            "fold": 2, "test_start_date": "2025-04-01", "test_end_date": "2025-06-30",
            "rebalance_periods": 8,
            "models_return_pct": {"m": 7.0},
            "baselines_return_pct": {"rules_engine": 1.0, "buy_and_hold": 3.0, "nifty": 5.0},
        },
        {
            "fold": 3, "test_start_date": "2025-07-01", "test_end_date": "2025-09-30",
            "rebalance_periods": 8,
            "models_return_pct": {"m": 2.0},
            "baselines_return_pct": {"rules_engine": -1.0, "buy_and_hold": 3.0, "nifty": 1.0},
        },
    ]
    summary = summarize_walk_forward_windows(
        folds, "m", effective_sample_size=7, horizon_days=10
    )
    assert summary["walk_forward_windows"] == 3
    assert summary["windows_total"] == 3
    assert summary["effective_sample_size"] == 7
    assert summary["overlap_adjusted_effective_sample_size"] == 7
    assert summary["horizon_days"] == 10
    assert summary["baselines"]["rules_engine"] == {
        "windows_beaten": 3, "windows_total": 3, "share": 1.0, "share_pct": 100.0,
    }
    assert summary["baselines"]["buy_and_hold"]["windows_beaten"] == 1
    assert summary["baselines"]["buy_and_hold"]["share_pct"] == pytest.approx(33.3333)
    assert summary["baselines"]["nifty"]["windows_beaten"] == 2
    assert summary["baselines"]["nifty"]["share_pct"] == pytest.approx(66.6667)
    assert summary["baseline_win_share_pct"]["rules_engine"] == 100.0
    assert len(summary["folds"]) == 3
    assert summary["folds"][0]["beats_baselines"] == {
        "rules_engine": True, "buy_and_hold": False, "nifty": False,
    }


def test_pipeline_report_includes_correction_counts_windows_and_warning(tmp_path):
    db = tmp_path / "ml.db"
    _seed_db(db)
    cfg = _cfg(tmp_path)
    report = run_ml_research(cfg, db, now="2026-12-22T00:00:00+00:00")
    assert report["survivorship_bias_warning"] == SURVIVORSHIP_BIAS_WARNING == (
        "Universe is today's index constituents; historical results are optimistic."
    )
    assert SURVIVORSHIP_BIAS_WARNING in report["warnings"]
    assert report["settings"]["survivorship_bias_warning"] == SURVIVORSHIP_BIAS_WARNING
    assert report["summary"]["survivorship_bias_warning"] == SURVIVORSHIP_BIAS_WARNING
    control = report["multiple_testing"]
    assert control["combinations_tested"] == 3  # one evaluated symbol x three models
    assert control["combinations_tested"] == len(control["results"])
    assert control["method"] == "benjamini_hochberg"
    assert control["alpha"] == 0.05
    assert report["summary"]["combinations_tested"] == 3
    assert report["settings"]["multiple_testing"] == {
        "correction": "benjamini_hochberg", "alpha": 0.05,
    }
    assert report["summary"]["multiple_testing"]["combinations_tested"] == 3
    entry = report["symbols"]["TEST"]
    mt = entry["multiple_testing"]
    assert mt["raw"]["p_value_raw"] == pytest.approx(entry["models"][entry["best_model"]]["p_value_raw"])
    assert mt["corrected"]["p_value_adjusted"] == pytest.approx(
        entry["models"][entry["best_model"]]["p_value_adjusted"]
    )
    assert entry["raw_show_ml_view"] is mt["raw_gate_pass"]
    assert entry["show_ml_view"] is mt["corrected_gate_pass"]
    assert entry["show_ml_view"] is (
        entry["raw_gate_pass"] and mt["significant_after_correction"]
    )

    # Window count/share and overlap-adjusted effective sample size.
    wr = entry["window_robustness"]
    assert wr["best_model"] == entry["best_model"]
    assert wr["walk_forward_windows"] == entry["walk_forward"]["folds"] == len(wr["folds"])
    assert wr["folds"]
    for key in ("rules_engine", "buy_and_hold", "nifty"):
        stat = wr["baselines"][key]
        assert stat["windows_total"] == wr["walk_forward_windows"]
        assert 0 <= stat["windows_beaten"] <= stat["windows_total"]
        assert stat["share"] == pytest.approx(stat["windows_beaten"] / stat["windows_total"])
        assert stat["share_pct"] == pytest.approx(stat["share"] * 100.0)
        assert wr["baseline_win_share_pct"][key] == stat["share_pct"]
    for fold in wr["folds"]:
        assert set(fold["baseline_returns_pct"]) == {
            "rules_engine", "buy_and_hold", "nifty",
        }
        assert set(fold["beats_baselines"]) == {"rules_engine", "buy_and_hold", "nifty"}
        for key, baseline_ret in fold["baseline_returns_pct"].items():
            assert fold["beats_baselines"][key] is (
                float(fold["best_model_return_pct"]) > float(baseline_ret)
            )
    best_metrics = entry["models"][entry["best_model"]]
    assert wr["effective_sample_size"] == best_metrics["effective_sample_size"]
    frame = build_feature_frame(
        storage.get_bars("TEST", "NSE", "yahoo", "1d", 10000, db),
        storage.get_bars("^NSEI", "NSE", "yahoo", "1d", 10000, db),
        horizon_days=10, **cfg["analysis"],
    )
    # Effective N counts non-overlapping horizon-spaced OOS periods, not all rows.
    assert wr["effective_sample_size"] < best_metrics["test_predictions"]
    assert wr["effective_sample_size"] == len(rebalance_schedule(len(frame), 120 + 10, 10))

    # Strict JSON report stays loadable with no NaN/Inf.
    import src.ml.pipeline as pipeline_mod
    out = pipeline_mod.write_ml_report(report, cfg=cfg)
    text = out.read_text()
    assert "NaN" not in text and "Infinity" not in text
    assert json.loads(text)["multiple_testing"]["combinations_tested"] == 3

    # API additive exposure: warning, summary, and sanitization fallback.
    view = build_symbol_ml_view(report, "TEST")
    assert view["survivorship_bias_warning"] == SURVIVORSHIP_BIAS_WARNING
    assert view["multiple_testing"]["raw"]["p_value_raw"] == pytest.approx(
        mt["raw"]["p_value_raw"]
    )
    payload = build_ml_api_payload(report)
    assert payload["survivorship_bias_warning"] == SURVIVORSHIP_BIAS_WARNING
    assert payload["multiple_testing"]["combinations_tested"] == 3
    if not entry["show_ml_view"]:
        assert view["show_ml_view"] is False
        assert view["message"] == NO_ML_EDGE_MESSAGE
        assert "models" not in view and "baselines" not in view
        assert "return_pct" not in json.dumps(view)
        # The entire sanitized payload must not leak per-symbol metrics through
        # multiple_testing.results when no ML view is exposed.
        if not report["summary"]["symbols_with_ml_edge"]:
            assert "results" not in payload["multiple_testing"]
            assert "return_pct" not in json.dumps(payload)
    else:
        assert view["available"] is True
        assert view["models"] == entry["models"]


def test_corrected_gate_withheld_symbol_hides_metrics_in_api_but_shows_raw_vs_corrected():
    metrics = {
        "return_pct": 20.0, "oos_accuracy": 0.57, "oos_precision": 0.55,
        "max_drawdown_pct": 5.0, "win_rate_pct": 55.0, "trades": 8, "periods": 20,
    }
    report = {
        "generated_at": "2026-12-22T00:00:00+00:00",
        "disclaimer": ML_DISCLAIMER,
        "survivorship_bias_warning": SURVIVORSHIP_BIAS_WARNING,
        "settings": {},
        "summary": {},
        "symbols": {
            "RAW": {
                "symbol": "RAW", "exchange": "NSE", "status": "evaluated",
                "show_ml_view": False, "raw_show_ml_view": True,
                "best_model": "model_a", "message": NO_ML_EDGE_MESSAGE,
                "detail": "Withheld by multiple-testing correction.",
                "models": {"model_a": metrics},
                "baselines": {
                    "rules_engine": {**metrics, "return_pct": 5.0},
                    "buy_and_hold": {**metrics, "return_pct": 4.0},
                    "nifty": {**metrics, "return_pct": 3.0},
                },
                "multiple_testing": {
                    "raw": {"gate_pass": True, "p_value_raw": 0.04},
                    "corrected": {"gate_pass": False, "p_value_adjusted": 0.12},
                },
                "window_robustness": {"walk_forward_windows": 2, "baselines": {}},
            },
        },
    }
    view = build_symbol_ml_view(report, "RAW")
    assert view["show_ml_view"] is False
    assert view["message"] == NO_ML_EDGE_MESSAGE
    assert "models" not in view and "baselines" not in view
    assert "window_robustness" not in view
    assert "return_pct" not in json.dumps(view)
    assert view["multiple_testing"]["raw"]["gate_pass"] is True
    assert view["multiple_testing"]["corrected"]["p_value_adjusted"] == 0.12
    assert view["survivorship_bias_warning"] == SURVIVORSHIP_BIAS_WARNING


# ---------- 3. frozen model forward-test ----------
def test_freeze_trains_only_through_cutoff_and_forward_uses_only_post_freeze_rows(tmp_path):
    db = tmp_path / "ml.db"
    _seed_db(db)
    cfg = _cfg(tmp_path)
    report = run_ml_research(cfg, db, now="2026-12-22T00:00:00+00:00")
    cutoff = "2023-04-03"

    metadata = freeze_trained_models(cfg, db, report=report, frozen_on=cutoff)
    assert metadata["status"] == "frozen"
    assert metadata["frozen_on"] == cutoff
    assert metadata["models_saved"] == 1
    assert metadata["symbols_saved"] == ["TEST"]
    assert metadata["evaluation_rule"] == (
        "Only stored daily rows with session date strictly after frozen_on are "
        "evaluated by the frozen models; earlier rows are never passed to them."
    )
    artifact_path = Path(metadata["artifact_path"])
    if not artifact_path.is_absolute():
        artifact_path = ROOT / artifact_path
    metadata_path = Path(metadata["metadata_path"])
    if not metadata_path.is_absolute():
        metadata_path = ROOT / metadata_path
    assert artifact_path.exists() and artifact_path.stat().st_size > 0
    assert metadata_path.exists()
    disk_meta = json.loads(metadata_path.read_text())
    assert disk_meta["frozen_on"] == cutoff
    assert disk_meta["artifact_sha256"] == metadata["artifact_sha256"]

    artifact = load_frozen_artifact(cfg)
    assert artifact is not None
    assert artifact["frozen_on"] == cutoff
    info = artifact["symbols"]["TEST"]
    assert info["model_name"] == report["symbols"]["TEST"]["best_model"]
    assert info["model"] is not None
    assert info["train_end_date"] <= cutoff

    # Training row count exactly matches the labeled frame built from bars on or
    # before the cutoff; post-freeze rows must not enter model fitting.
    sym_all = storage.get_bars("TEST", "NSE", "yahoo", "1d", 10000, db)
    bench_all = storage.get_bars("^NSEI", "NSE", "yahoo", "1d", 10000, db)
    assert any(str(r["timestamp"])[:10] > cutoff for r in sym_all)
    sym_pre = [r for r in sym_all if str(r["timestamp"])[:10] <= cutoff]
    bench_pre = [r for r in bench_all if str(r["timestamp"])[:10] <= cutoff]
    expected_frame = build_feature_frame(
        sym_pre, bench_pre, horizon_days=10, **cfg["analysis"]
    )
    assert info["train_rows"] == len(expected_frame)
    assert info["train_start_date"] == str(expected_frame["date"].iloc[0])
    assert info["train_end_date"] == str(expected_frame["date"].iloc[-1])
    assert max(expected_frame["date"]) <= cutoff

    # Mutating every post-freeze bar changes no fitted parameter: retrain at the
    # same freeze date in a separate DB and compare predictions/probabilities.
    alt_db = tmp_path / "ml_mutated.db"
    _seed_db(alt_db, mutate_after=cutoff, factor=1.7)
    alt_art_path = tmp_path / "alt_frozen.joblib"
    alt_meta_path = tmp_path / "alt_frozen.json"
    alt_meta = freeze_trained_models(
        cfg, alt_db, report=report, frozen_on=cutoff,
        artifact_path=alt_art_path, metadata_path=alt_meta_path,
    )
    alt_artifact = load_frozen_artifact(cfg, alt_art_path)
    assert alt_artifact is not None
    assert alt_meta["symbols"]["TEST"]["train_rows"] == info["train_rows"]
    assert alt_meta["symbols"]["TEST"]["train_end_date"] == info["train_end_date"]
    rng = np.random.default_rng(123)
    x_probe = rng.normal(0.0, 1.0, size=(25, len(FEATURE_COLUMNS)))
    model = info["model"]
    alt_model = alt_artifact["symbols"]["TEST"]["model"]
    assert np.allclose(model.predict(x_probe), alt_model.predict(x_probe))
    assert np.allclose(model.predict_proba(x_probe), alt_model.predict_proba(x_probe))

    # Forward evaluation: strict > frozen_on boundary; all predictions are post-freeze.
    bars = {
        ("TEST", "NSE"): sym_all,
        ("^NSEI", "NSE"): bench_all,
    }
    full_frame = build_feature_frame(
        sym_all, bench_all, horizon_days=10, **cfg["analysis"]
    )
    expected_post = full_frame[full_frame["date"].astype(str) > cutoff].reset_index(drop=True)
    assert 0 < len(expected_post) < len(full_frame)

    calls: list[np.ndarray] = []
    original = info["model"]

    class SpyModel:
        def predict(self, x):
            calls.append(np.asarray(x).copy())
            return original.predict(x)

    artifact["symbols"]["TEST"]["model"] = SpyModel()
    fwd = evaluate_frozen_forward(artifact, bars)
    assert fwd["status"] == "ok"
    assert fwd["frozen_on"] == cutoff
    post_dates = {
        str(r["timestamp"])[:10] for r in (sym_all + bench_all)
        if str(r["timestamp"])[:10] > cutoff
    }
    assert fwd["days_of_live_oos"] == len(post_dates)
    assert fwd["status_label"] == (
        f"frozen on {cutoff}, {len(post_dates)} days of live out-of-sample"
    )
    assert fwd["status_label"] == format_frozen_status_label(cutoff, len(post_dates))
    assert len(calls) == 1
    assert calls[0].shape == (len(expected_post), len(FEATURE_COLUMNS))
    assert len(fwd["predictions"]) == len(expected_post)
    assert all(p["date"] > cutoff for p in fwd["predictions"])
    assert min(p["date"] for p in fwd["predictions"]) > cutoff
    assert all(p["frozen_on"] == cutoff for p in fwd["predictions"])
    assert fwd["evaluated_symbols"][0]["first_forward_date"] > cutoff
    assert fwd["evaluated_symbols"][0]["predictions"] == len(expected_post)
    assert fwd["summary"]["evaluated_predictions"] == len(expected_post)

    # Frozen test flows through the paper portfolio summary and its additive API block.
    paper = simulate_paper_portfolio(
        cfg, bars, watchlist=[{"symbol": "TEST", "exchange": "NSE"}],
        frozen_artifact=artifact,
    )
    assert paper["frozen_forward_test"]["status_label"] == fwd["status_label"]
    assert all(p["date"] > cutoff for p in paper["frozen_forward_test"]["predictions"])

    monkeypatch_env = pytest.MonkeyPatch()
    try:
        monkeypatch_env.setenv("MYSTOCKBOT_ML_FROZEN", str(alt_art_path))
        run = run_paper_portfolio(cfg, db, persist=False)
        assert run["frozen_forward_test"]["frozen_on"] == cutoff
        assert run["frozen_forward_test"]["status"] == "ok"
        assert run["frozen_forward_test"]["status_label"] == fwd["status_label"]
        assert all(
            p["date"] > cutoff for p in run["frozen_forward_test"]["predictions"]
        )
    finally:
        monkeypatch_env.undo()


def test_frozen_forward_api_exposes_status_after_loading_saved_artifact(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.app import create_app

    db = tmp_path / "api_ml.db"
    _seed_db(db)
    cfg = _cfg(tmp_path)
    report = run_ml_research(cfg, db, now="2026-12-22T00:00:00+00:00")
    cutoff = "2023-04-03"
    artifact_path = tmp_path / "api_frozen.joblib"
    meta = freeze_trained_models(
        cfg, db, report=report, frozen_on=cutoff,
        artifact_path=artifact_path,
        metadata_path=tmp_path / "api_frozen.json",
    )
    cfg_copy = tmp_path / "config.yaml"
    shutil.copy(ROOT / "config.yaml", cfg_copy)
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_copy))
    monkeypatch.setenv("MYSTOCKBOT_DB", str(db))
    monkeypatch.setenv("MYSTOCKBOT_ML_FROZEN", str(artifact_path))
    with TestClient(create_app()) as client:
        response = client.get("/api/paper/summary")
        assert response.status_code == 200
        body = response.json()
        fwd = body["frozen_forward_test"]
        assert fwd["frozen_on"] == cutoff
        assert fwd["status"] == "ok"
        assert fwd["days_of_live_oos"] > 0
        expected_label = (
            f"frozen on {cutoff}, {fwd['days_of_live_oos']} days of live out-of-sample"
        )
        assert fwd["status_label"] == expected_label
        assert meta["symbols_saved"] == ["TEST"]
        assert all(p["date"] > cutoff for p in fwd["predictions"])
        assert fwd["evaluated_symbols"][0]["symbol"] == "TEST"
        # Existing paper summary contract still intact.
        assert "tracks" in body and "trades" in body and "config" in body


def test_frozen_forward_unavailable_when_artifact_missing():
    fwd = evaluate_frozen_forward(None, {})
    assert fwd["status"] == "unavailable"
    assert fwd["frozen_on"] is None
    assert fwd["days_of_live_oos"] == 0
    assert fwd["predictions"] == []
    assert "No frozen ML models saved yet" in fwd["message"]
    # No post-freeze stored bars => honest awaiting status with exact label.
    artifact = {
        "frozen_on": "2026-12-21",
        "horizon_days": 10,
        "benchmark_symbol": "^NSEI",
        "benchmark_exchange": "NSE",
        "symbols": {"TEST": {"exchange": "NSE", "model_name": "m", "model": None}},
    }
    fwd2 = evaluate_frozen_forward(artifact, {("TEST", "NSE"): [], ("^NSEI", "NSE"): []})
    assert fwd2["status"] == "awaiting_forward_data"
    assert fwd2["days_of_live_oos"] == 0
    assert fwd2["status_label"] == "frozen on 2026-12-21, 0 days of live out-of-sample"


# ---------- 4. TATAMOTORS failure diagnosis ----------
def test_tatamotors_diagnostic_lists_verified_successors_without_substitution(tmp_path):
    diag = failure_diagnostic("TATAMOTORS", "NSE")
    assert diag is not None
    assert diag["symbol"] == "TATAMOTORS"
    assert "404" in diag["failure"]
    assert diag["substituted"] is False
    candidates = diag["likely_successor_tickers"]
    assert [c["symbol"] for c in candidates] == ["TMPV", "TMCV"]
    by_symbol = {c["symbol"]: c for c in candidates}
    assert by_symbol["TMPV"]["yahoo_symbol"] == "TMPV.NS"
    assert by_symbol["TMCV"]["yahoo_symbol"] == "TMCV.NS"
    for candidate in candidates:
        assert candidate["resolved"] is True
        assert candidate["resolved_bars"] > 0
        assert candidate["resolved_via"] == "Yahoo provider returned daily bars"
        assert candidate["checked_on"] == "2026-12-22"
        assert candidate["substituted"] is False
    assert failure_diagnostic("OTHER", "NSE") is None

    # Shipped universe still names TATAMOTORS and was not silently substituted.
    from src.config import load_config
    cfg = load_config(str(ROOT / "config.yaml"))
    assert "TATAMOTORS" in cfg["ml"]["universe"]
    assert "TMPV" not in cfg["ml"]["universe"]
    assert "TMCV" not in cfg["ml"]["universe"]

    # An insufficient TATAMOTORS report entry carries the diagnostics.
    empty_db = tmp_path / "empty.db"
    cfg_ml = _cfg(tmp_path, universe=[])
    cfg_ml["watchlist"] = [{"symbol": "TATAMOTORS", "exchange": "NSE"}]
    report = run_ml_research(cfg_ml, empty_db)
    entry = report["symbols"]["TATAMOTORS"]
    assert entry["status"] != "evaluated"
    assert entry["failure_diagnostics"]["likely_successor_tickers"][0]["symbol"] == "TMPV"
    assert report["fetch_failure_diagnostics"]["TATAMOTORS"]["substituted"] is False
