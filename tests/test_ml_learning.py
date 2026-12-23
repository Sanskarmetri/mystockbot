"""Additive learning dashboard API tests (artifact-only, no recomputation)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from src.config import load_config
from src.ml.constants import ML_DISCLAIMER
from src.ml.learning import NOT_GENERATED, build_learning_summary

ROOT = Path(__file__).resolve().parent.parent

ARTIFACT_ENV = [
    "MYSTOCKBOT_ML_REPORT",
    "MYSTOCKBOT_ML_PROFILE",
    "MYSTOCKBOT_ML_EXPLAINABILITY",
    "MYSTOCKBOT_ML_LEAKAGE_DEMO",
    "MYSTOCKBOT_ML_SCALE_BENCHMARK",
    "MYSTOCKBOT_ML_FROZEN",
    "MYSTOCKBOT_ML_FROZEN_METADATA",
    "MYSTOCKBOT_INTRADAY_REPORT",
]


def _clear_env(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ARTIFACT_ENV:
        monkeypatch.delenv(name, raising=False)


def _write_json(path: Path, payload: dict) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, indent=1), encoding="utf-8")
    return path


def _marker_artifacts(tmp_path: Path) -> dict[str, Path]:
    paths = {
        "report": tmp_path / "ml_model_comparison.json",
        "profile": tmp_path / "pipeline_profile.json",
        "explainability": tmp_path / "ml_explainability.json",
        "leakage": tmp_path / "leakage_demo.json",
        "scale": tmp_path / "scale_benchmark.json",
        "intraday": tmp_path / "ml_intraday_report.json",
        "frozen_metadata": tmp_path / "ml_frozen_models.json",
    }
    _write_json(
        paths["report"],
        {
            "generated_at": "2026-11-01T00:00:00+00:00",
            "disclaimer": ML_DISCLAIMER,
            "survivorship_bias_warning": "MARKER tiny universe warning.",
            "multiple_testing": {
                "method": "benjamini_hochberg",
                "correction": "benjamini_hochberg",
                "alpha": 0.05,
                "combinations_tested": 12,
                "raw_passing_count": 3,
                "corrected_passing_count": 1,
                "raw_passing_symbols": ["AAA", "BBB", "CCC"],
                "corrected_passing_symbols": ["AAA"],
                "withheld_after_correction": ["BBB", "CCC"],
            },
            "summary": {
                "evaluated_symbols": 2,
                "multiple_testing": {
                    "combinations_tested": 12,
                    "raw_passing_count": 3,
                    "corrected_passing_count": 1,
                },
            },
        },
    )
    _write_json(
        paths["leakage"],
        {
            "generated_at": "2026-11-01T00:00:00+00:00",
            "available": True,
            "status": "ok",
            "what_not_to_do": True,
            "symbol": "MARK",
            "exchange": "NSE",
            "model": "logistic_regression",
            "warning": "MARKER leakage warning.",
            "takeaway": "MARKER leakage takeaway.",
            "inflation_summary": {
                "honest_accuracy": 0.41,
                "random_shuffle_inflation": 0.14,
                "future_feature_inflation": 0.58,
            },
            "results": {
                "honest_walk_forward": {
                    "label": "Honest marker",
                    "accuracy": 0.41,
                    "rule_followed": "MARKER chronological folds.",
                    "test_rows": 50,
                },
                "leak_random_shuffle": {
                    "label": "Random leak marker",
                    "accuracy": 0.55,
                    "accuracy_inflation_vs_honest": 0.14,
                    "rule_broken": "MARKER shuffled rows.",
                },
                "leak_future_feature": {
                    "label": "Future leak marker",
                    "accuracy": 0.99,
                    "accuracy_inflation_vs_honest": 0.58,
                    "rule_broken": "MARKER future row read.",
                    "leaked_feature": "next_close",
                },
            },
        },
    )
    _write_json(
        paths["intraday"],
        {
            "generated_at": "2026-11-01T00:00:00+00:00",
            "disclaimer": ML_DISCLAIMER,
            "provider": {
                "name": "yahoo",
                "provider_limit_note": "MARKER provider cap.",
            },
            "fetch": {"rows_fetched": 90},
            "symbols": {
                "MARKA": {"data": {"sessions": 9}},
                "MARKB": {"data": {"sessions": 9}},
            },
            "summary": {
                "symbols_requested": 2,
                "evaluated_symbols": 2,
                "combinations_tested": 6,
                "message": "MARKER no intraday edge after costs.",
                "multiple_testing": {
                    "method": "benjamini_hochberg",
                    "alpha": 0.05,
                    "raw_passing_count": 0,
                    "corrected_passing_count": 0,
                },
                "by_model": {
                    "logistic_regression": {
                        "symbols": 2,
                        "mean_oos_accuracy": 0.48,
                        "mean_gross_return_pct": -1.25,
                        "mean_return_pct": -5.75,
                        "mean_cost_drag_pct": 4.5,
                        "total_trades": 44,
                    }
                },
            },
        },
    )
    _write_json(
        paths["profile"],
        {
            "generated_at": "2026-11-01T00:00:00+00:00",
            "disclaimer": "MARKER profile disclaimer.",
            "stage_order": [
                "fetch",
                "feature_build",
                "walk_forward",
                "training",
                "evaluation",
            ],
            "total_wall_time_seconds": 12.75,
            "instrumented_stages_wall_time_seconds": 12.5,
            "environment": {"python": "marker"},
            "measurement": {"clock": "perf_counter"},
            "stages": {
                "fetch": {"status": "ok", "calls": 11, "wall_time_seconds": 1.25},
                "feature_build": {"status": "ok", "calls": 2, "wall_time_seconds": 0.75},
                "walk_forward": {"status": "ok", "calls": 3, "wall_time_seconds": 0.5},
                "training": {"status": "ok", "calls": 7, "wall_time_seconds": 8.5},
                "evaluation": {"status": "ok", "calls": 4, "wall_time_seconds": 1.5},
            },
        },
    )
    _write_json(
        paths["scale"],
        {
            "generated_at": "2026-11-01T00:00:00+00:00",
            "status": "ok",
            "synthetic": True,
            "warning": "MARKER synthetic benchmark warning.",
            "feature": {"name": "marker_feature", "formula": "close / sma_marker"},
            "methods": {
                "python_loop": "MARKER python loop",
                "pandas_vectorized": "MARKER pandas",
                "numpy_vectorized": "MARKER numpy",
            },
            "sizes": [10000, 100000, 1000000, 5000000],
            "results": [
                {
                    "rows": rows,
                    "output_rows": rows - 19,
                    "repeats": 3,
                    "timings_seconds": {
                        "python_loop": 0.01 if rows == 10000 else rows / 1e7,
                        "pandas_vectorized": 0.002 if rows == 10000 else rows / 5e7,
                        "numpy_vectorized": 0.001 if rows == 10000 else rows / 1e8,
                    },
                    "verified_equal": True,
                }
                for rows in (10000, 100000, 1000000, 5000000)
            ],
        },
    )
    _write_json(
        paths["explainability"],
        {
            "generated_at": "2026-11-01T00:00:00+00:00",
            "available": True,
            "status": "ok",
            "symbol": "MARK",
            "exchange": "NSE",
            "chosen_model": "gradient_boosting",
            "importance_is_not_causation": "MARKER importance is not causation.",
            "models": {
                "gradient_boosting": {
                    "feature_importances": [
                        {"rank": 1, "feature": "marker_feature", "importance_mean": 0.07}
                    ]
                }
            },
        },
    )
    _write_json(
        paths["frozen_metadata"],
        {
            "frozen_on": "2026-11-01",
            "frozen_at": "2026-11-01T00:00:00+00:00",
            "models_saved": 3,
            "horizon_days": 10,
            "transaction_cost_pct": 0.2,
            "evaluation_rule": "MARKER forward rule.",
            "artifact_sha256": "marker-sha",
        },
    )
    return paths


def _marker_paper() -> dict:
    return {
        "status": "ok",
        "as_of_date": "2026-11-15",
        "leader": "index",
        "index_ahead": True,
        "summary_line": "MARKER paper vs Nifty: Nifty 4.20% vs picks 1.10%.",
        "monthly_contribution": 1000,
        "config": {"index_symbol": "MARKNIFTY"},
        "tracks": {
            "index": {
                "key": "index",
                "label": "MARKER Nifty benchmark",
                "symbol": "MARKNIFTY",
                "exchange": "NSE",
                "invested": 2000,
                "current_value": 2084,
                "return_pct": 4.2,
                "max_drawdown_pct": 1.0,
                "months_contributed": 2,
            },
            "picks": {
                "key": "picks",
                "label": "MARKER paper picks",
                "symbol": None,
                "exchange": None,
                "invested": 2000,
                "current_value": 2022,
                "return_pct": 1.1,
                "max_drawdown_pct": 2.0,
                "months_contributed": 2,
            },
        },
        "frozen_forward_test": {
            "status": "ok",
            "frozen_on": "2026-11-01",
            "frozen_at": "2026-11-01T00:00:00+00:00",
            "days_of_live_oos": 12,
            "status_label": "frozen on 2026-11-01, 12 days of live out-of-sample",
            "models_frozen": 3,
            "evaluation_rule": "MARKER forward rule.",
            "horizon_days": 10,
            "transaction_cost_pct": 0.2,
            "summary": {
                "symbols_with_forward_outcomes": 1,
                "symbols_awaiting": 1,
                "evaluated_predictions": 4,
            },
            "evaluated_symbols": [
                {
                    "symbol": "MARKA",
                    "exchange": "NSE",
                    "model": "logistic_regression",
                    "status": "evaluated",
                    "predictions": 4,
                    "periods": 2,
                    "active_trades": 1,
                    "winning_trades": 1,
                    "win_rate_pct": 100.0,
                    "oos_accuracy": 1.0,
                    "net_return_pct": 0.5,
                }
            ],
            "awaiting_symbols": [
                {"symbol": "MARKB", "exchange": "NSE", "reason": "no forward rows"}
            ],
        },
    }


def _write_config(tmp_path: Path, paths: dict[str, Path]) -> Path:
    raw = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
    ml = raw.setdefault("ml", {})
    ml["report_path"] = str(paths["report"])
    ml["profile_path"] = str(paths["profile"])
    ml["explainability_path"] = str(paths["explainability"])
    ml["leakage_demo_path"] = str(paths["leakage"])
    ml["scale_benchmark_path"] = str(paths["scale"])
    ml["frozen_metadata_path"] = str(paths["frozen_metadata"])
    ml["frozen_model_path"] = str(tmp_path / "missing_frozen_models.joblib")
    intraday = ml.setdefault("intraday", {})
    if not isinstance(intraday, dict):
        intraday = {}
        ml["intraday"] = intraday
    intraday["report_path"] = str(paths["intraday"])
    cfg_path = tmp_path / "config.marker.yaml"
    cfg_path.write_text(yaml.safe_dump(raw, sort_keys=False), encoding="utf-8")
    return cfg_path


def test_learning_endpoint_full_data_aggregates_only_saved_reports(
    tmp_path, monkeypatch
):
    from fastapi.testclient import TestClient
    from src.api.app import create_app

    _clear_env(monkeypatch)
    paths = _marker_artifacts(tmp_path)
    cfg_path = _write_config(tmp_path, paths)
    db_path = tmp_path / "paper_marker.db"
    db_path.touch()
    calls: list[tuple[Path, bool]] = []

    def fake_paper(cfg, db, *, persist=True):
        calls.append((Path(db), persist))
        return _marker_paper()

    monkeypatch.setattr("src.paper.run_paper_portfolio", fake_paper)
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_path))
    monkeypatch.setenv("MYSTOCKBOT_DB", str(db_path))

    client = TestClient(create_app())
    res = client.get("/api/learning/summary")
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["available"] is True
    assert body["disclaimer"] == ML_DISCLAIMER
    assert body["what_would_change_my_mind"] == [
        "A model beats all baselines after costs.",
        "It survives multiple-testing correction.",
        "It holds up in frozen forward data over 3–6 months.",
    ]
    assert str(tmp_path) not in res.text
    assert "/Users/" not in res.text

    # a. Daily ML counts/correction copied verbatim from the report artifact.
    daily = body["daily_ml"]
    assert daily["available"] is True and daily["status"] == "ok"
    assert daily["combinations_tested"] == 12
    assert daily["raw_passing_count"] == 3
    assert daily["corrected_passing_count"] == 1
    assert daily["raw_passing_symbols"] == ["AAA", "BBB", "CCC"]
    assert daily["corrected_passing_symbols"] == ["AAA"]
    assert daily["chance_note"] == "3 raw passes is about what chance produces"
    assert "3 raw passes is about what chance produces" in daily["takeaway"]
    assert "MARKER tiny universe warning." in daily["takeaway"] or (
        daily["survivorship_bias_warning"] == "MARKER tiny universe warning."
    )

    # b. Leakage honest vs inflated methods copied verbatim.
    leakage = body["leakage_demo"]
    assert leakage["available"] is True
    assert leakage["what_not_to_do"] is True
    assert leakage["honest_accuracy"] == 0.41
    assert leakage["results"]["leak_random_shuffle"]["accuracy"] == 0.55
    assert leakage["results"]["leak_future_feature"]["accuracy"] == 0.99
    assert leakage["results"]["leak_future_feature"]["leaked_feature"] == "next_close"
    assert "MARKER leakage warning." == leakage["warning"]

    # c. Intraday gross/net/drag copied, sample sessions/symbols from report.
    intraday = body["intraday"]
    assert intraday["available"] is True
    model = intraday["by_model"]["logistic_regression"]
    assert model["gross_return_pct"] == -1.25
    assert model["net_return_pct"] == -5.75
    assert model["cost_drag_pct"] == 4.5
    assert model["mean_gross_return_pct"] == -1.25
    assert model["mean_return_pct"] == -5.75
    assert model["mean_cost_drag_pct"] == 4.5
    assert intraday["sample"]["sessions"] == 9
    assert intraday["sample"]["symbols"] == 2
    assert intraday["sample"]["bars_fetched"] == 90

    # d. Stage timings copied, pending profile section alias available.
    profile = body["pipeline_profile"]
    assert profile == body["where_time_goes"]
    assert profile["available"] is True
    assert profile["stage_order"] == [
        "fetch", "feature_build", "walk_forward", "training", "evaluation"
    ]
    assert profile["stages"]["fetch"]["wall_time_seconds"] == 1.25
    assert profile["stages"]["training"]["wall_time_seconds"] == 8.5
    assert profile["total_wall_time_seconds"] == 12.75

    # e. Scale rows/methods copied; no benchmark values computed.
    scale = body["scale_benchmark"]
    assert scale["available"] is True
    assert [r["rows"] for r in scale["results"]] == [
        10000, 100000, 1000000, 5000000
    ]
    assert scale["results"][0]["timings_seconds"]["python_loop"] == 0.01
    assert scale["results"][3]["timings_seconds"]["numpy_vectorized"] == 0.05
    assert scale["warning"] == "MARKER synthetic benchmark warning."

    # f. Frozen label/paper result from metadata + existing paper helper.
    frozen = body["frozen_forward_test"]
    assert frozen["available"] is True
    assert frozen["status_label"] == (
        "frozen on 2026-11-01, 12 days of live out-of-sample"
    )
    assert frozen["days_of_live_oos"] == 12
    assert frozen["models_frozen"] == 3
    assert frozen["paper"]["available"] is True
    assert frozen["paper"]["benchmark_return_pct"] == 4.2
    assert frozen["paper"]["picks_return_pct"] == 1.1
    assert frozen["paper"]["benchmark"]["label"] == "MARKER Nifty benchmark"
    assert calls == [(db_path, False)]

    # g. Limits derive exposure from artifacts.
    limits = body["limits"]
    assert limits["available"] is True
    assert limits["survivorship_bias_warning"] == "MARKER tiny universe warning."
    assert limits["intraday_sessions"] == 9
    assert limits["intraday_symbols"] == 2
    assert limits["small_intraday_sample"]["sessions"] == 9
    assert limits["small_intraday_sample"]["symbols"] == 2
    assert limits["yahoo_source"]["name"] == "yahoo"
    assert limits["yahoo_source"]["unofficial"] is True
    assert limits["yahoo_source"]["limit_note"] == "MARKER provider cap."
    assert limits["explainability"]["importance_is_not_causation"] == (
        "MARKER importance is not causation."
    )
    assert body["explainability"]["models"]["gradient_boosting"][
        "feature_importances"
    ][0]["feature"] == "marker_feature"

    # Additive sections index mirrors exact page order.
    assert list(body["sections"]) == [
        "daily_ml",
        "leakage_demo",
        "intraday",
        "where_time_goes",
        "scale_benchmark",
        "frozen_forward_test",
        "limits",
    ]


def test_learning_endpoint_missing_artifacts_returns_not_generated_yet(
    tmp_path, monkeypatch
):
    from fastapi.testclient import TestClient
    from src.api.app import create_app

    _clear_env(monkeypatch)
    missing = tmp_path / "does_not_exist"
    paths = {
        "report": missing / "ml_model_comparison.json",
        "profile": missing / "pipeline_profile.json",
        "explainability": missing / "ml_explainability.json",
        "leakage": missing / "leakage_demo.json",
        "scale": missing / "scale_benchmark.json",
        "intraday": missing / "ml_intraday_report.json",
        "frozen_metadata": missing / "ml_frozen_models.json",
    }
    cfg_path = _write_config(tmp_path, paths)
    db_path = tmp_path / "must_not_be_created.db"
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_path))
    monkeypatch.setenv("MYSTOCKBOT_DB", str(db_path))

    client = TestClient(create_app())
    res = client.get("/api/learning/summary")
    assert res.status_code == 200, res.text
    body = res.json()

    assert body["available"] is False
    assert body["disclaimer"] == ML_DISCLAIMER
    for key in (
        "daily_ml",
        "leakage_demo",
        "intraday",
        "pipeline_profile",
        "where_time_goes",
        "scale_benchmark",
        "frozen_forward_test",
        "limits",
        "explainability",
    ):
        sec = body[key]
        assert sec["available"] is False, key
        assert sec["status"] == NOT_GENERATED, key
        assert sec["message"] == NOT_GENERATED, key
    for key, sec in body["sections"].items():
        assert sec["status"] == NOT_GENERATED, key
    assert not db_path.exists()


def test_learning_endpoint_one_missing_artifact_only_empties_that_section(
    tmp_path, monkeypatch
):
    from fastapi.testclient import TestClient
    from src.api.app import create_app

    _clear_env(monkeypatch)
    paths = _marker_artifacts(tmp_path)
    paths["scale"].unlink()
    cfg_path = _write_config(tmp_path, paths)
    db_path = tmp_path / "paper_marker.db"
    db_path.touch()
    monkeypatch.setattr(
        "src.paper.run_paper_portfolio",
        lambda cfg, db, *, persist=True: _marker_paper(),
    )
    monkeypatch.setenv("MYSTOCKBOT_CONFIG", str(cfg_path))
    monkeypatch.setenv("MYSTOCKBOT_DB", str(db_path))

    body = TestClient(create_app()).get("/api/learning/summary").json()
    assert body["scale_benchmark"]["available"] is False
    assert body["scale_benchmark"]["status"] == NOT_GENERATED
    assert body["scale_benchmark"]["message"] == NOT_GENERATED
    assert body["daily_ml"]["available"] is True
    assert body["leakage_demo"]["available"] is True
    assert body["intraday"]["available"] is True
    assert body["pipeline_profile"]["available"] is True
    assert body["frozen_forward_test"]["available"] is True
    assert body["limits"]["available"] is True


def test_learning_summary_reads_committed_artifact_values_without_db_or_raw_data(
    tmp_path, monkeypatch
):
    _clear_env(monkeypatch)
    db_path = tmp_path / "absent.db"

    def fail_if_called(*args, **kwargs):
        raise AssertionError("learning summary must not run paper/raw computation without DB")

    monkeypatch.setattr("src.paper.run_paper_portfolio", fail_if_called)
    cfg = load_config(str(ROOT / "config.yaml"))
    out = build_learning_summary(cfg, db_path=db_path)

    assert out["available"] is True
    assert out["disclaimer"] == ML_DISCLAIMER
    daily = out["daily_ml"]
    assert daily["combinations_tested"] == 150
    assert daily["raw_passing_count"] == 6
    assert daily["corrected_passing_count"] == 0
    assert daily["chance_note"] == "6 raw passes is about what chance produces"
    assert daily["survivorship_bias_warning"] == (
        "Universe is today's index constituents; historical results are optimistic."
    )

    leakage = out["leakage_demo"]
    assert leakage["honest_accuracy"] == 0.496124
    assert leakage["results"]["leak_random_shuffle"]["accuracy"] == 0.558219
    assert leakage["results"]["leak_future_feature"]["accuracy"] == 0.975637

    by_model = out["intraday"]["by_model"]
    assert by_model["logistic_regression"]["gross_return_pct"] == 0.952633
    assert by_model["logistic_regression"]["net_return_pct"] == -15.461363
    assert by_model["logistic_regression"]["cost_drag_pct"] == 16.413996
    assert by_model["random_forest"]["gross_return_pct"] == -0.18865
    assert by_model["gradient_boosting"]["cost_drag_pct"] == 15.173552

    stages = out["pipeline_profile"]["stages"]
    assert stages["fetch"]["wall_time_seconds"] == 0.372388
    assert stages["feature_build"]["wall_time_seconds"] == 1.982373
    assert stages["training"]["wall_time_seconds"] == 50.488718
    assert stages["walk_forward"]["wall_time_seconds"] == 0.001664
    assert stages["evaluation"]["wall_time_seconds"] == 7.101467

    scale = out["scale_benchmark"]
    assert [row["rows"] for row in scale["results"]] == [
        10000, 100000, 1000000, 5000000
    ]

    frozen = out["frozen_forward_test"]
    assert frozen["status_label"] == (
        "frozen on 2026-12-21, 0 days of live out-of-sample"
    )
    assert frozen["days_of_live_oos"] == 0
    assert frozen["models_frozen"] == 50
    assert frozen["paper"]["available"] is False
    assert frozen["paper"]["status"] == NOT_GENERATED

    limits = out["limits"]
    assert limits["intraday_sessions"] == 41
    assert limits["intraday_symbols"] == 5
    assert limits["yahoo_source"]["name"] == "yahoo"
    assert limits["yahoo_source"]["unofficial"] is True
    assert "unofficial" in limits["yahoo_source"]["note"].lower()
    assert limits["explainability"]["chosen_model"] == "gradient_boosting"

    explain = out["explainability"]
    assert explain["symbol"] == "RELIANCE"
    assert explain["models"]["gradient_boosting"]["feature_importances"][0][
        "feature"
    ] == "rs_60d"
    assert "not causation" in explain["importance_is_not_causation"].lower()
    assert not db_path.exists()
