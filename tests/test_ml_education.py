"""Observability & education tests: profiling, explainability, leaky demo,
scale benchmark, and the additive How-it-works API.

All market bars are deterministic synthetic fixtures; no network fetches and
no fabricated live results are asserted.
"""
from __future__ import annotations

import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
import yaml

from src import storage
from src.marketdata.base import ProviderResult
from src.ml.constants import NO_ML_EDGE_MESSAGE
from src.ml.education import build_how_it_works_payload
from src.ml.explainability import (
    EXPLAINABILITY_METHODOLOGY,
    FEATURE_DESCRIPTIONS,
    IMPORTANCE_NOT_CAUSATION,
    explain_symbol,
    resolve_explainability_path,
    write_explainability,
)
from src.ml.features import FEATURE_COLUMNS
from src.ml.leakage_demo import (
    LEAKAGE_DEMO_WARNING,
    resolve_leakage_demo_path,
    run_leakage_demo,
    write_leakage_demo,
)
from src.ml.models import MODEL_NAMES
from src.ml.pipeline import (
    fetch_ml_history,
    get_ml_settings,
    run_ml_research,
    write_ml_report,
)
from src.ml.profiling import (
    STAGES,
    PipelineProfiler,
    resolve_profile_path,
)
from src.ml.scale_benchmark import (
    DEFAULT_SIZES,
    SCALE_BENCHMARK_WARNING,
    benchmark_feature_calculation,
    resolve_scale_benchmark_path,
    write_scale_benchmark,
)
from src.validation import PriceBar


def _bar_rows(n: int = 520, *, seed: int = 21, start: date = date(2022, 1, 3),
              symbol: str = "TEST", drift: float = 0.0004,
              vol: float = 0.012) -> list[dict]:
    rng = np.random.default_rng(seed)
    closes = 100.0 * np.cumprod(1.0 + rng.normal(drift, vol, n))
    out: list[dict] = []
    for i, (day, close) in enumerate(zip(pd.bdate_range(start, periods=n), closes)):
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


def _bench_rows(n: int = 520, *, seed: int = 22,
                start: date = date(2022, 1, 3)) -> list[dict]:
    return _bar_rows(n, seed=seed, start=start, symbol="^NSEI",
                     drift=0.00025, vol=0.009)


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
        "models": list(MODEL_NAMES),
        "fetch": {
            "spacing_seconds": 3.0,
            "max_attempts": 3,
            "backoff_seconds": 2.0,
        },
        "universe_exchange": "NSE",
        "universe": [],
        "report_path": str(tmp_path / "ml_report.json"),
        "frozen_model_path": str(tmp_path / "ml_frozen_models.joblib"),
        "frozen_metadata_path": str(tmp_path / "ml_frozen_models.json"),
        "profile_path": str(tmp_path / "pipeline_profile.json"),
        "explainability_symbol": "TEST",
        "explainability_path": str(tmp_path / "ml_explainability.json"),
        "leakage_demo_path": str(tmp_path / "leakage_demo.json"),
        "scale_benchmark_path": str(tmp_path / "scale_benchmark.json"),
    }
    ml.update(ml_overrides)
    return {
        "data": {
            "default_source": "yahoo",
            "default_frequency": "1d",
            "provider": "yahoo",
        },
        "storage": {"sqlite_path": str(tmp_path / "ml.db")},
        "watchlist": [{"symbol": "TEST", "exchange": "NSE"}],
        "strategy": {
            "entry": {"require_macd": True, "require_volume_confirm": False}
        },
        "analysis": {
            "sma_short": 20, "sma_long": 50, "rsi_period": 14,
            "macd_fast": 12, "macd_slow": 26, "macd_signal": 9,
            "atr_period": 14, "volume_window": 20,
        },
        "ml": ml,
    }


def _seed_db(db: Path, *, n: int = 520) -> None:
    storage.init_db(db)
    storage.save_bars(_bar_rows(n), db)
    storage.save_bars(_bench_rows(n), db)


class _FakeProvider:
    name = "yahoo"

    def __init__(self):
        self.calls: list[tuple[str, str, str, int]] = []

    def get_history(self, symbol, exchange="NSE", frequency="1d", lookback_days=90):
        self.calls.append((symbol, exchange, frequency, lookback_days))
        bar = PriceBar(
            symbol=symbol, exchange=exchange,
            timestamp=datetime(2026, 1, 5, 3, 45, tzinfo=timezone.utc),
            open=100.0, high=102.0, low=99.0, close=101.0, volume=1000,
            source="yahoo", frequency=frequency,
        )
        return ProviderResult(bars=[bar], source="yahoo")


# ---------- 1. pipeline profiling ----------
def test_profiler_instruments_fetch_wall_time_rows_and_memory(tmp_path):
    cfg = _cfg(tmp_path, models=["logistic_regression"])
    prof = PipelineProfiler()
    result = fetch_ml_history(
        cfg, tmp_path / "fetch.db",
        provider=_FakeProvider(), sleep=lambda _: None, profiler=prof,
    )
    assert result["status"] == "ok"
    data = prof.to_dict()
    prof.close()
    assert data["stage_order"] == list(STAGES)
    fetch = data["stages"]["fetch"]
    assert fetch["status"] == "measured"
    assert fetch["calls"] == 1
    assert fetch["wall_time_seconds"] >= 0.0
    assert fetch["rows_in"] == 2  # TEST + ^NSEI
    assert fetch["rows_out"] == 2
    assert fetch["row_counts"]["symbols_ok"] == 2
    assert fetch["row_counts"]["rows_fetched"] == 2
    assert fetch["row_counts"]["rows_saved"] == 2
    assert fetch["operations"]["provider_fetch"]["calls"] == 1
    mem = fetch["memory"]
    assert mem["process_max_rss_mb"] > 0
    assert mem["tracemalloc_peak_mb"] >= 0
    assert all(math.isfinite(float(v)) for v in mem.values())
    for stage in ("feature_build", "walk_forward", "training", "evaluation"):
        assert data["stages"][stage]["status"] == "not_run"
    assert data["measurement"]["wall_clock"] and data["measurement"]["memory"]


def test_run_ml_research_writes_pipeline_profile_for_every_stage(tmp_path):
    db = tmp_path / "ml.db"
    _seed_db(db)
    cfg = _cfg(tmp_path, models=["logistic_regression"])
    prof = PipelineProfiler()
    report = run_ml_research(
        cfg, db, now="2026-12-22T00:00:00+00:00",
        profiler=prof, write_profile=True,
    )
    prof.close()
    assert report["summary"]["evaluated_symbols"] == 1
    out_path = resolve_profile_path(cfg)
    assert out_path == tmp_path / "pipeline_profile.json"
    assert out_path.exists()
    text = out_path.read_text(encoding="utf-8")
    assert "NaN" not in text
    assert str(tmp_path) not in text  # no server filesystem paths in artifact
    data = json.loads(text)
    assert data["profile_path"] == "pipeline_profile.json"
    assert data["stage_order"] == list(STAGES)
    for name in STAGES:
        stage = data["stages"][name]
        assert stage["status"] == "measured", name
        assert stage["calls"] >= 1, name
        assert stage["wall_time_seconds"] >= 0.0, name
        assert isinstance(stage["row_counts"], dict) and stage["row_counts"], name
        mem = stage["memory"]
        assert mem["process_max_rss_mb"] > 0
        assert mem["tracemalloc_peak_mb"] >= 0
    assert data["stages"]["fetch"]["row_counts"]["stored_bars"] > 0
    assert data["stages"]["feature_build"]["row_counts"]["feature_rows"] > 0
    assert data["stages"]["walk_forward"]["row_counts"]["folds"] > 0
    assert data["stages"]["training"]["row_counts"]["model_fits"] > 0
    assert data["stages"]["evaluation"]["row_counts"]["models_evaluated"] > 0
    assert data["stages"]["evaluation"]["row_counts"]["multiple_testing_tests"] > 0
    assert data["environment"]["python"]
    assert all(k in data["stages"]["evaluation"]["operations"] for k in (
        "model_metrics:logistic_regression",
        "baselines",
        "fold_robustness",
        "multiple_testing_and_summary",
    ))
    # Explicit writer honors the resolved cfg path without altering report shape.
    assert "pipeline_profile" not in report


def test_pipeline_cli_report_writes_profile_and_keeps_report_contract(tmp_path):
    from src.ml.pipeline import main

    db = tmp_path / "ml.db"
    _seed_db(db)
    cfg = _cfg(tmp_path, models=["logistic_regression"])
    cfg_file = tmp_path / "config.yaml"
    cfg_file.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    rc = main(["--report", "--no-freeze", "--config", str(cfg_file), "--db", str(db)])
    assert rc == 0
    profile_path = tmp_path / "pipeline_profile.json"
    report_path = tmp_path / "ml_report.json"
    assert profile_path.exists() and report_path.exists()
    profile = json.loads(profile_path.read_text(encoding="utf-8"))
    assert all(profile["stages"][s]["status"] == "measured" for s in STAGES)
    report = json.loads(report_path.read_text(encoding="utf-8"))
    # Existing report contract preserved: no profile payload injected.
    assert "pipeline_profile" not in report
    assert report["summary"]["evaluated_symbols"] == 1
    assert report["survivorship_bias_warning"]


# ---------- 2. explainability ----------
def test_explainability_lists_features_importances_examples_and_causation_note(tmp_path):
    db = tmp_path / "ml.db"
    _seed_db(db)
    cfg = _cfg(tmp_path)
    payload = explain_symbol(cfg, db, symbol="TEST", n_repeats=2)
    assert payload["status"] == "ok"
    assert payload["available"] is True
    assert payload["symbol"] == "TEST"
    assert payload["exchange"] == "NSE"
    assert payload["methodology"] == EXPLAINABILITY_METHODOLOGY
    assert "not causation" in payload["importance_is_not_causation"]
    assert payload["importance_is_not_causation"] == IMPORTANCE_NOT_CAUSATION
    assert "shuffled" in payload["importance_is_not_causation"]
    # Feature list covers every trailing feature with a plain description.
    names = [f["name"] for f in payload["feature_list"]]
    assert names == FEATURE_COLUMNS
    assert all(f["description"] for f in payload["feature_list"])
    assert set(FEATURE_DESCRIPTIONS) == set(FEATURE_COLUMNS)
    # Every configured model gets feature importances on the held-out fold.
    assert set(payload["models"]) == set(MODEL_NAMES)
    for name, model in payload["models"].items():
        assert model["method"] == "permutation_importance"
        assert model["n_repeats"] == 2
        assert model["test_rows"] == payload["fold"]["test_rows"]
        assert 0.0 <= model["test_accuracy"] <= 1.0
        imps = model["feature_importances"]
        means = [f["importance_mean"] for f in imps]
        assert means == sorted(means, reverse=True)
        assert len(imps) == len(FEATURE_COLUMNS)
        assert {f["feature"] for f in imps} == set(FEATURE_COLUMNS)
        assert [f["rank"] for f in imps] == list(range(1, len(FEATURE_COLUMNS) + 1))
        for f in imps:
            assert math.isfinite(f["importance_mean"])
            assert f["importance_std"] >= 0.0
            assert f["description"]
    # The chosen fold is chronological with a purge gap and held-out examples.
    fold = payload["fold"]
    assert fold["train_end_date"] < fold["test_start_date"]
    assert fold["gap_rows"] >= payload["target_horizon_days"]
    assert fold["test_rows"] == 80  # complete holdout window preferred
    assert payload["best_model"] in payload["models"]
    assert payload["chosen_model"] == payload["best_model"]
    examples = payload["examples"]
    assert 1 <= len(examples) <= 3
    for ex in examples:
        assert fold["test_start_date"] <= ex["date"] <= fold["test_end_date"]
        assert ex["predicted_label"] in (0, 1)
        assert ex["actual_label"] in (0, 1)
        assert ex["correct"] == (ex["predicted_label"] == ex["actual_label"])
        assert 0.0 <= ex["predicted_probability"] <= 1.0
        assert ex["driving_features_basis"]
        drivers = ex["driving_features"]
        assert 1 <= len(drivers) <= 5
        for d in drivers:
            assert d["feature"] in FEATURE_COLUMNS
            assert d["description"]
            assert d["value"] is None or math.isfinite(d["value"])
            assert "log_odds_contribution" in d
    assert payload["data"]["feature_rows"] > 0
    assert payload["data"]["positive_label_rate"] is not None

    out = write_explainability(payload, cfg=cfg)
    assert out == tmp_path / "ml_explainability.json"
    assert out.exists()
    text = out.read_text(encoding="utf-8")
    assert "NaN" not in text
    assert str(tmp_path) not in text
    assert json.loads(text)["symbol"] == "TEST"


def test_explainability_returns_honest_unavailable_without_data(tmp_path):
    cfg = _cfg(tmp_path)
    payload = explain_symbol(cfg, tmp_path / "empty.db", symbol="TEST")
    assert payload["status"] == "insufficient_data"
    assert payload["models"] == {}
    assert payload["examples"] == []
    assert "fabricated" in payload["message"]
    assert "not causation" in payload["importance_is_not_causation"]


# ---------- 3. leakage demonstration ----------
def test_leakage_demo_is_labeled_what_not_to_do_and_inflates_accuracy(tmp_path):
    db = tmp_path / "ml.db"
    _seed_db(db)
    cfg = _cfg(tmp_path)
    payload = run_leakage_demo(cfg, db, symbol="TEST")
    assert payload["status"] == "ok"
    assert payload["demo"] is True
    assert payload["what_not_to_do"] is True
    assert payload["warning"] == LEAKAGE_DEMO_WARNING
    assert "DEMONSTRATION ONLY" in payload["warning"]
    assert "WHAT NOT TO DO" in payload["warning"]
    assert "not a real result" in payload["warning"]
    assert "takeaway" in payload and payload["takeaway"]
    results = payload["results"]
    assert set(results) == {
        "honest_walk_forward", "leak_random_shuffle", "leak_future_feature",
    }
    honest = results["honest_walk_forward"]
    shuffled = results["leak_random_shuffle"]
    future = results["leak_future_feature"]
    for block in (honest, shuffled, future):
        assert 0.0 <= block["accuracy"] <= 1.0
        assert block["test_rows"] > 0
        assert 0.0 <= block["precision"] <= 1.0
    assert honest["folds"] > 0
    assert "chronological" in honest["rule_followed"].lower()
    assert "purge" in honest["rule_followed"].lower()
    assert "Chronological order" in shuffled["rule_broken"]
    assert "future" in future["rule_broken"].lower()
    assert future["leaked_feature"] == "future_10d_excess_return"
    assert future["folds"] == honest["folds"]
    # The future feature is essentially the answer key and inflates accuracy.
    assert future["accuracy"] > honest["accuracy"]
    assert future["accuracy"] >= 0.85
    assert future["accuracy_inflation_vs_honest"] == pytest.approx(
        future["accuracy"] - honest["accuracy"], abs=1e-5,
    )
    assert shuffled["accuracy_inflation_vs_honest"] == pytest.approx(
        shuffled["accuracy"] - honest["accuracy"], abs=1e-5,
    )
    assert payload["inflation_summary"]["honest_accuracy"] == honest["accuracy"]

    out = write_leakage_demo(payload, cfg=cfg)
    assert out == tmp_path / "leakage_demo.json"
    text = out.read_text(encoding="utf-8")
    assert "NaN" not in text
    assert str(tmp_path) not in text
    saved = json.loads(text)
    assert saved["what_not_to_do"] is True
    assert saved["warning"] == LEAKAGE_DEMO_WARNING


def test_leakage_demo_insufficient_data_invents_nothing(tmp_path):
    cfg = _cfg(tmp_path)
    payload = run_leakage_demo(cfg, tmp_path / "empty.db", symbol="TEST")
    assert payload["status"] == "insufficient_data"
    assert payload["results"] == {}
    assert payload["warning"] == LEAKAGE_DEMO_WARNING
    assert "fabricated" in payload["message"]


# ---------- 4. scale benchmark ----------
def test_scale_benchmark_methods_agree_and_report_timings(tmp_path):
    payload = benchmark_feature_calculation(sizes=[2_000, 10_000], repeats=1)
    assert payload["status"] == "ok"
    assert payload["synthetic"] is True
    assert payload["warning"] == SCALE_BENCHMARK_WARNING
    assert "synthetic" in payload["warning"].lower()
    assert payload["feature"]["name"] == "sma20_dist"
    assert payload["sizes"] == [2_000, 10_000]
    assert list(payload["methods"]) == [
        "python_loop", "pandas_vectorized", "numpy_vectorized",
    ]
    assert len(payload["results"]) == 2
    for row in payload["results"]:
        assert row["output_rows"] == row["rows"] - 20
        assert row["repeats"] == 1
        assert row["verified_equal"] is True
        for method in ("python_loop", "pandas_vectorized", "numpy_vectorized"):
            assert row["timings_seconds"][method] >= 0.0
            assert math.isfinite(row["timings_seconds"][method])
            assert len(row["raw_timings_seconds"][method]) == 1
            assert row["rows_per_second"][method] > 0
            assert row["allclose_vs_numpy"][method] is True
            assert row["max_abs_diff_vs_numpy"][method] <= 1e-8
    assert DEFAULT_SIZES == (10_000, 100_000, 1_000_000, 5_000_000)
    out = write_scale_benchmark(payload, cfg=_cfg(tmp_path))
    assert out == tmp_path / "scale_benchmark.json"
    assert json.loads(out.read_text(encoding="utf-8"))["synthetic"] is True

    # CLI accepts custom sizes and writes strict JSON.
    from src.ml.scale_benchmark import main as bench_main
    cli_out = tmp_path / "cli_bench.json"
    assert bench_main(["--sizes", "1000,5000", "--repeats", "1", "--output", str(cli_out)]) == 0
    saved = json.loads(cli_out.read_text(encoding="utf-8"))
    assert [r["rows"] for r in saved["results"]] == [1000, 5000]
    assert all(r["verified_equal"] for r in saved["results"])


# ---------- 5. additive How-it-works API ----------
def test_how_it_works_api_serves_artifacts_without_paths_or_changing_ml_report(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.app import create_app

    db = tmp_path / "api.db"
    _seed_db(db)
    cfg = _cfg(tmp_path, models=["logistic_regression"])
    # Generate all artifacts into tmp_path.
    report = run_ml_research(
        cfg, db, now="2026-12-22T00:00:00+00:00", write_profile=True,
    )
    write_ml_report(report, cfg=cfg)
    ex_payload = explain_symbol(cfg, db, symbol="TEST", n_repeats=1)
    write_explainability(ex_payload, cfg=cfg)
    leak_payload = run_leakage_demo(cfg, db, symbol="TEST")
    write_leakage_demo(leak_payload, cfg=cfg)
    bench_payload = benchmark_feature_calculation(sizes=[1_000], repeats=1)
    write_scale_benchmark(bench_payload, cfg=cfg)
    cfg_file = tmp_path / "api_config.yaml"
    cfg_file.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_file))
    monkeypatch.setenv("MYSTOCKBOT_DB", str(db))

    client = TestClient(create_app())
    res = client.get("/api/ml/how-it-works")
    assert res.status_code == 200
    body = res.json()
    assert body["available"] is True
    assert body["disclaimer"]
    assert body["pipeline_profile"]["available"] is True
    assert body["pipeline_profile"]["stages"]["training"]["status"] == "measured"
    assert body["explainability"]["status"] == "ok"
    assert body["explainability"]["symbol"] == "TEST"
    assert body["leakage_demo"]["what_not_to_do"] is True
    assert body["leakage_demo"]["warning"] == LEAKAGE_DEMO_WARNING
    assert body["scale_benchmark"]["synthetic"] is True
    assert body["scale_benchmark"]["results"][0]["rows"] == 1_000
    assert len(body["learning_guide"]) >= 10
    assert all(s["code_file"] and s["what_happens"] for s in body["learning_guide"])
    raw_text = json.dumps(body)
    assert str(tmp_path) not in raw_text
    assert body["pipeline_profile"]["profile_path"] == "pipeline_profile.json"
    # Existing /api/ml/report contract remains untouched/sanitized.
    old = client.get("/api/ml/report?symbol=TEST").json()
    assert old["message"] == NO_ML_EDGE_MESSAGE
    assert "models" not in old or old.get("models") in ({}, None)


def test_how_it_works_api_reports_missing_artifacts_honestly(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient
    from src.api.app import create_app

    cfg = _cfg(tmp_path)
    cfg_file = tmp_path / "empty_config.yaml"
    cfg_file.write_text(yaml.safe_dump(cfg), encoding="utf-8")
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_file))
    monkeypatch.setenv("MYSTOCKBOT_DB", str(tmp_path / "empty.db"))
    client = TestClient(create_app())
    res = client.get("/api/ml/how-it-works")
    assert res.status_code == 200
    body = res.json()
    assert body["available"] is False
    for key in ("pipeline_profile", "explainability", "leakage_demo", "scale_benchmark"):
        assert body[key]["available"] is False
        assert body[key]["status"] == "not_generated"
        assert body[key]["message"]
    assert body["learning_guide"]
    assert str(tmp_path) not in json.dumps(body)


# ---------- 6. config path resolution & validation ----------
def test_ml_education_paths_resolve_from_config_and_env(tmp_path, monkeypatch):
    cfg = _cfg(tmp_path)
    settings = get_ml_settings(cfg)
    assert settings["explainability_symbol"] == "TEST"
    assert resolve_profile_path(cfg) == tmp_path / "pipeline_profile.json"
    assert resolve_explainability_path(cfg) == tmp_path / "ml_explainability.json"
    assert resolve_leakage_demo_path(cfg) == tmp_path / "leakage_demo.json"
    assert resolve_scale_benchmark_path(cfg) == tmp_path / "scale_benchmark.json"
    # Defaults exist and are non-empty when omitted.
    bare = _cfg(tmp_path)
    for key in (
        "explainability_symbol", "profile_path", "explainability_path",
        "leakage_demo_path", "scale_benchmark_path",
    ):
        bare["ml"].pop(key, None)
    defaults = get_ml_settings(bare)
    assert defaults["explainability_symbol"] == "RELIANCE"
    assert defaults["profile_path"] == "reports/pipeline_profile.json"
    # Env overrides take precedence for artifact paths.
    monkeypatch.setenv("MYSTOCKBOT_ML_PROFILE", str(tmp_path / "env_profile.json"))
    monkeypatch.setenv("MYSTOCKBOT_ML_EXPLAINABILITY", str(tmp_path / "env_ex.json"))
    monkeypatch.setenv("MYSTOCKBOT_ML_LEAKAGE_DEMO", str(tmp_path / "env_leak.json"))
    monkeypatch.setenv("MYSTOCKBOT_ML_SCALE_BENCHMARK", str(tmp_path / "env_bench.json"))
    assert resolve_profile_path(cfg) == tmp_path / "env_profile.json"
    assert resolve_explainability_path(cfg) == tmp_path / "env_ex.json"
    assert resolve_leakage_demo_path(cfg) == tmp_path / "env_leak.json"
    assert resolve_scale_benchmark_path(cfg) == tmp_path / "env_bench.json"
    # Validation rejects empty path/symbol values.
    bad = _cfg(tmp_path, explainability_symbol="   ")
    with pytest.raises(ValueError):
        get_ml_settings(bad)
    bad2 = _cfg(tmp_path, profile_path="  ")
    with pytest.raises(ValueError):
        get_ml_settings(bad2)
