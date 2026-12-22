"""Load educational/observability artifacts for the additive How it works API.

This module only reads JSON files written by the research-only scripts. It
never fetches market data, places orders, or exposes server filesystem paths.
Missing artifacts are reported honestly as ``available: false``.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.ml.explainability import resolve_explainability_path
from src.ml.leakage_demo import resolve_leakage_demo_path
from src.ml.profiling import resolve_profile_path
from src.ml.scale_benchmark import resolve_scale_benchmark_path

HOW_IT_WORKS_DISCLAIMER = (
    "Educational walkthrough of the research-only ML pipeline. Timing, "
    "importance, leakage and scale artifacts are diagnostics of historical "
    "or synthetic data; nothing here is investment advice or an order."
)

LEARNING_GUIDE: list[dict[str, str]] = [
    {
        "key": "data",
        "title": "1. Raw data & storage",
        "code_file": "src/ml/pipeline.py + src/storage.py (also src/refresh.py)",
        "what_happens": (
            "Daily bars and the Nifty benchmark come from the existing provider "
            "into SQLite market_bars. --fetch spaces requests and isolates "
            "failures; --report reads stored bars only. Today's index "
            "constituents create survivorship bias, so the warning always shows."
        ),
    },
    {
        "key": "features",
        "title": "2. Features & forward label",
        "code_file": "src/ml/features.py",
        "what_happens": (
            "Trailing-only indicators (returns, RSI, MACD, ATR, volatility, MA "
            "distances, volume change, relative strength) are built using bars "
            "at or before each row. The label is 1 when the stock's next "
            "10-session return strictly beats the benchmark's; the final horizon "
            "rows with unknown labels are dropped."
        ),
    },
    {
        "key": "splits",
        "title": "3. Walk-forward splits & purge gap",
        "code_file": "src/ml/validation.py (expanding_walk_forward_splits)",
        "what_happens": (
            "Time order is never shuffled. Each expanding fold trains on the "
            "past and tests on the next block, separated by a purge gap at "
            "least as large as the label horizon so training labels cannot peek "
            "into the test window."
        ),
    },
    {
        "key": "models",
        "title": "4. Model training",
        "code_file": "src/ml/models.py",
        "what_happens": (
            "Logistic regression, random forest and gradient boosting are "
            "recreated freshly for every fold. fit_predict trains on that fold's "
            "training rows and predicts the held-out test rows."
        ),
    },
    {
        "key": "evaluation",
        "title": "5. Cost-aware OOS evaluation",
        "code_file": "src/ml/validation.py (evaluate_models_and_baselines)",
        "what_happens": (
            "Models trade long-or-cash only on non-overlapping horizon-spaced "
            "rebalance dates and pay round-trip costs. They are compared with "
            "the 6-rule engine, buy-and-hold and Nifty. Accuracy uses all OOS "
            "predictions; significance uses only non-overlapping periods."
        ),
    },
    {
        "key": "false_positives",
        "title": "6. False-positive control",
        "code_file": "src/ml/hardening.py + src/ml/pipeline.py",
        "what_happens": (
            "Every symbol x model combination gets a one-sided exact binomial "
            "directional-accuracy p-value. Before a symbol can show an ML view, "
            "the best model must beat all baselines after costs AND survive "
            "Benjamini-Hochberg (or Bonferroni) correction across the whole "
            "family. Raw and corrected results are reported side by side; the "
            "fallback message is 'No reliable ML edge found'."
        ),
    },
    {
        "key": "frozen",
        "title": "7. Frozen forward test",
        "code_file": "src/ml/frozen.py + src/paper/portfolio.py",
        "what_happens": (
            "The selected models are saved with a freeze date. The paper "
            "portfolio evaluates only rows strictly after that date, so later "
            "bars cannot retrain the frozen model. The UI shows 'frozen on "
            "<date>, N days of live out-of-sample'."
        ),
    },
    {
        "key": "profiling",
        "title": "8. Pipeline profiling",
        "code_file": "src/ml/profiling.py + src/ml/pipeline.py",
        "what_happens": (
            "Fetch/load, feature build, walk-forward split construction, model "
            "training and evaluation are timed with wall-clock time, row counts "
            "and memory statistics, then written to reports/pipeline_profile.json."
        ),
    },
    {
        "key": "explainability",
        "title": "9. Explainability (importance is not causation)",
        "code_file": "src/ml/explainability.py",
        "what_happens": (
            "For one chosen symbol, each model is trained on the last "
            "walk-forward training fold. Permutation importance shuffles one "
            "feature at a time on the held-out test fold and measures the "
            "accuracy drop. Example predictions show their feature values; "
            "importance describes this model, not real-world cause and effect."
        ),
    },
    {
        "key": "leakage",
        "title": "10. Leakage demonstration — WHAT NOT TO DO",
        "code_file": "src/ml/leakage_demo.py",
        "what_happens": (
            "A clearly labeled demo runs the honest walk-forward result next to "
            "two deliberately broken methods: random row shuffle and a future "
            "excess-return feature. The inflated leaky accuracy is an artifact "
            "and is never used by the real gate."
        ),
    },
    {
        "key": "scale",
        "title": "11. Scale experiment",
        "code_file": "src/ml/scale_benchmark.py",
        "what_happens": (
            "The same trailing SMA-distance feature is computed by a plain "
            "Python loop, vectorized pandas and NumPy on synthetic rows "
            "(10k, 100k, 1M, 5M). Outputs are verified equal; timings compare "
            "implementation cost only."
        ),
    },
    {
        "key": "api_ui",
        "title": "12. API, UI & safety boundary",
        "code_file": "src/ml/report.py + src/api/app.py + frontend/src/pages/HowItWorks.tsx",
        "what_happens": (
            "The existing /api/ml/report contract stays sanitized and unchanged. "
            "New additive JSON artifacts are served by /api/ml/how-it-works and "
            "rendered on the How it works page. Research only: no broker, no "
            "live-trading code, no orders."
        ),
    },
]


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        data = dict(data)
        data.setdefault("available", True)
        return data
    except Exception:
        return None


def _missing(section: str, hint: str) -> dict[str, Any]:
    return {
        "available": False,
        "status": "not_generated",
        "message": f"{section} has not been generated yet. {hint}",
    }


def build_how_it_works_payload(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    """Return additive payload combining saved observability/education artifacts."""
    profile = _load_json(resolve_profile_path(cfg))
    explainability = _load_json(resolve_explainability_path(cfg))
    leakage = _load_json(resolve_leakage_demo_path(cfg))
    benchmark = _load_json(resolve_scale_benchmark_path(cfg))
    return {
        "available": any(x is not None for x in (profile, explainability, leakage, benchmark)),
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "disclaimer": HOW_IT_WORKS_DISCLAIMER,
        "pipeline_profile": profile or _missing(
            "Pipeline profile",
            "Run `python -m src.ml.pipeline --report` to measure stages.",
        ),
        "explainability": explainability or _missing(
            "Feature explainability",
            "Run `python -m src.ml.explainability` to build the chosen-symbol explanation.",
        ),
        "leakage_demo": leakage or _missing(
            "Leakage demonstration",
            "Run `python -m src.ml.leakage_demo` to generate the WHAT-NOT-TO-DO comparison.",
        ),
        "scale_benchmark": benchmark or _missing(
            "Scale benchmark",
            "Run `python -m src.ml.scale_benchmark` to time the synthetic experiment.",
        ),
        "learning_guide": list(LEARNING_GUIDE),
    }
