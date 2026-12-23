"""Read-only learning dashboard payload built from existing research artifacts.

This module never fetches market data, rebuilds features, retrains models or
invents numbers.  It reads the JSON artifacts written by the research-only
scripts and, for the frozen forward-test section, reuses the existing
paper-portfolio summary helper without persisting anything.

Missing or unreadable artifacts are reported honestly with the exact status
``"not generated yet"``.  The additive API endpoint is ``GET
/api/learning/summary``; existing API contracts are untouched.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.ml.constants import ML_DISCLAIMER, SURVIVORSHIP_BIAS_WARNING
from src.ml.explainability import resolve_explainability_path
from src.ml.frozen import format_frozen_status_label, resolve_frozen_metadata_path
from src.ml.intraday_config import resolve_intraday_report_path
from src.ml.leakage_demo import resolve_leakage_demo_path
from src.ml.profiling import resolve_profile_path
from src.ml.report import load_ml_report
from src.ml.scale_benchmark import resolve_scale_benchmark_path

ROOT = Path(__file__).resolve().parent.parent.parent
NOT_GENERATED = "not generated yet"

LEARNING_DATA_POLICY = (
    "Built only from existing saved reports and the existing paper summary. "
    "No market-data refetch, model retraining, backtest recomputation, or "
    "order placement happens on this page."
)

DAILY_TAKEAWAY_SUFFIX = "raw passes is about what chance produces"
INTRADAY_TAKEAWAY = (
    "After brokerage, STT and slippage, every intraday model loses money — "
    "costs decide intraday outcomes."
)
LEAKAGE_TAKEAWAY = (
    "The deliberately leaky methods inflate accuracy far above the honest "
    "walk-forward result — this is what NOT to do."
)
TIME_TAKEAWAY = (
    "Model training takes most of the pipeline wall-clock time, not fetching "
    "or feature building."
)
SCALE_TAKEAWAY = (
    "Vectorized pandas and NumPy handle larger row counts dramatically faster "
    "than the plain Python loop."
)
FROZEN_TAKEAWAY = (
    "The frozen models are judged only on live out-of-sample sessions after "
    "the freeze date, with the paper portfolio compared against Nifty once "
    "outcomes exist."
)
LIMITS_TAKEAWAY = (
    "Today's constituents, a short intraday sample and an unofficial Yahoo "
    "feed mean these results are optimistic and provisional."
)
EXPLAINABILITY_TAKEAWAY = (
    "Feature importance describes this fitted model on one held-out fold and "
    "is not causation."
)
WHAT_WOULD_CHANGE_MY_MIND = [
    "A model beats all baselines after costs.",
    "It survives multiple-testing correction.",
    "It holds up in frozen forward data over 3–6 months.",
]

STAGE_LABELS: dict[str, str] = {
    "fetch": "Fetch",
    "feature_build": "Features",
    "training": "Training",
    "walk_forward": "Walk-forward",
    "evaluation": "Evaluation",
}


def _missing_section() -> dict[str, Any]:
    return {
        "available": False,
        "status": NOT_GENERATED,
        "message": NOT_GENERATED,
    }


def _load_json(path: Path) -> dict[str, Any] | None:
    try:
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        return data
    except Exception:
        return None


def _artifact_ok(doc: dict[str, Any] | None) -> bool:
    return (
        isinstance(doc, dict)
        and doc.get("available") is not False
        and doc.get("status") in (None, "ok")
    )


def _safe_number(value: Any) -> int | float | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, (int, float)):
        return value
    return None


def _daily_section(cfg: dict[str, Any] | None) -> dict[str, Any]:
    report = load_ml_report(cfg)
    if not isinstance(report, dict):
        return _missing_section()
    mt = report.get("multiple_testing")
    if not isinstance(mt, dict):
        mt = {}
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    smt = summary.get("multiple_testing") if isinstance(summary.get("multiple_testing"), dict) else {}

    def pick(*keys: str) -> Any:
        for source in (mt, smt, summary):
            for key in keys:
                if source.get(key) is not None:
                    return source.get(key)
        return None

    combinations = pick("combinations_tested", "n_tests")
    raw_count = pick("raw_passing_count")
    corrected_count = pick("corrected_passing_count")
    if combinations is None or raw_count is None or corrected_count is None:
        return _missing_section()

    def pick_list(*keys: str) -> list[Any]:
        for source in (mt, smt, summary):
            for key in keys:
                value = source.get(key)
                if isinstance(value, list):
                    return value
        return []

    raw_symbols = pick_list("raw_passing_symbols", "symbols_with_ml_edge_raw")
    corrected_symbols = pick_list("corrected_passing_symbols", "symbols_with_ml_edge")
    withheld = pick_list("withheld_after_correction", "symbols_withheld_after_correction")
    warning = report.get("survivorship_bias_warning") or SURVIVORSHIP_BIAS_WARNING
    chance_note = f"{raw_count} {DAILY_TAKEAWAY_SUFFIX}"
    return {
        "available": True,
        "status": "ok",
        "source": "reports/ml_model_comparison.json",
        "generated_at": report.get("generated_at"),
        "takeaway": (
            f"After correction, {corrected_count} of {combinations} tested "
            f"combinations remain confirmed, while {chance_note}."
        ),
        "chance_note": chance_note,
        "combinations_tested": combinations,
        "tests": combinations,
        "raw_passing_count": raw_count,
        "corrected_passing_count": corrected_count,
        "raw_passing_symbols": raw_symbols,
        "corrected_passing_symbols": corrected_symbols,
        "withheld_after_correction": withheld,
        "multiple_testing": {
            "method": mt.get("method") or smt.get("method"),
            "correction": mt.get("correction") or smt.get("correction"),
            "alpha": mt.get("alpha") if mt.get("alpha") is not None else smt.get("alpha"),
            "combinations_tested": combinations,
            "raw_passing_count": raw_count,
            "corrected_passing_count": corrected_count,
        },
        "survivorship_bias_warning": warning,
        "disclaimer": report.get("disclaimer") or ML_DISCLAIMER,
    }


def _leakage_section(cfg: dict[str, Any] | None) -> dict[str, Any]:
    doc = _load_json(resolve_leakage_demo_path(cfg))
    if not _artifact_ok(doc):
        return _missing_section()
    results = doc.get("results") if isinstance(doc.get("results"), dict) else {}
    honest = results.get("honest_walk_forward") if isinstance(results.get("honest_walk_forward"), dict) else None
    if honest is None or honest.get("accuracy") is None:
        return _missing_section()
    inflation = doc.get("inflation_summary") if isinstance(doc.get("inflation_summary"), dict) else {}
    return {
        "available": True,
        "status": "ok",
        "source": "reports/leakage_demo.json",
        "generated_at": doc.get("generated_at"),
        "takeaway": LEAKAGE_TAKEAWAY,
        "what_not_to_do": True,
        "warning": doc.get("warning"),
        "artifact_takeaway": doc.get("takeaway"),
        "symbol": doc.get("symbol"),
        "exchange": doc.get("exchange"),
        "model": doc.get("model"),
        "honest_accuracy": honest.get("accuracy"),
        "inflation_summary": inflation,
        "results": results,
        "disclaimer": ML_DISCLAIMER,
    }


def _intraday_section(cfg: dict[str, Any] | None) -> dict[str, Any]:
    report = _load_json(resolve_intraday_report_path(cfg))
    if not isinstance(report, dict):
        return _missing_section()
    summary = report.get("summary") if isinstance(report.get("summary"), dict) else {}
    raw_by_model = summary.get("by_model") if isinstance(summary.get("by_model"), dict) else {}
    if not raw_by_model:
        return _missing_section()
    by_model: dict[str, dict[str, Any]] = {}
    for model, raw in raw_by_model.items():
        if not isinstance(raw, dict):
            continue
        by_model[str(model)] = {
            "model": str(model),
            "gross_return_pct": raw.get("mean_gross_return_pct"),
            "net_return_pct": raw.get("mean_return_pct"),
            "cost_drag_pct": raw.get("mean_cost_drag_pct"),
            "mean_gross_return_pct": raw.get("mean_gross_return_pct"),
            "mean_return_pct": raw.get("mean_return_pct"),
            "mean_cost_drag_pct": raw.get("mean_cost_drag_pct"),
            "mean_oos_accuracy": raw.get("mean_oos_accuracy"),
            "symbols": raw.get("symbols"),
            "total_trades": raw.get("total_trades"),
            "total_turnover_inr": raw.get("total_turnover_inr"),
            "mean_effective_sample_size": raw.get("mean_effective_sample_size"),
        }
    if not by_model:
        return _missing_section()

    symbols_doc = report.get("symbols") if isinstance(report.get("symbols"), dict) else {}
    sessions_by_symbol: dict[str, Any] = {}
    for sym, row in symbols_doc.items():
        data = row.get("data") if isinstance(row, dict) and isinstance(row.get("data"), dict) else {}
        if data.get("sessions") is not None:
            sessions_by_symbol[str(sym)] = data.get("sessions")
    session_values = list(sessions_by_symbol.values())
    sessions: Any = None
    if session_values and len({str(v) for v in session_values}) == 1:
        sessions = session_values[0]
    elif session_values:
        sessions = sessions_by_symbol

    fetch_doc = report.get("fetch") if isinstance(report.get("fetch"), dict) else {}
    provider = report.get("provider") if isinstance(report.get("provider"), dict) else {}
    mt = summary.get("multiple_testing") if isinstance(summary.get("multiple_testing"), dict) else {}
    return {
        "available": True,
        "status": "ok",
        "source": "reports/ml_intraday_report.json",
        "generated_at": report.get("generated_at"),
        "takeaway": INTRADAY_TAKEAWAY,
        "combinations_tested": summary.get("combinations_tested"),
        "symbols_requested": summary.get("symbols_requested"),
        "evaluated_symbols": summary.get("evaluated_symbols"),
        "by_model": by_model,
        "multiple_testing": mt,
        "message": summary.get("message"),
        "sample": {
            "symbols": summary.get("evaluated_symbols"),
            "sessions": sessions,
            "sessions_per_symbol": sessions_by_symbol,
            "symbol_names": list(symbols_doc.keys()),
            "bars_fetched": fetch_doc.get("rows_fetched"),
        },
        "provider": provider,
        "disclaimer": report.get("disclaimer") or ML_DISCLAIMER,
    }


def _profile_section(cfg: dict[str, Any] | None) -> dict[str, Any]:
    profile = _load_json(resolve_profile_path(cfg))
    if not isinstance(profile, dict):
        return _missing_section()
    raw_stages = profile.get("stages") if isinstance(profile.get("stages"), dict) else {}
    if not raw_stages:
        return _missing_section()
    order = profile.get("stage_order")
    if not isinstance(order, list) or not order:
        order = list(raw_stages.keys())
    stages: dict[str, dict[str, Any]] = {}
    for key in order:
        raw = raw_stages.get(key)
        if not isinstance(raw, dict):
            continue
        stages[str(key)] = {
            "key": str(key),
            "label": STAGE_LABELS.get(str(key), str(key)),
            "status": raw.get("status"),
            "calls": raw.get("calls"),
            "wall_time_seconds": raw.get("wall_time_seconds"),
            "rows_in": raw.get("rows_in"),
            "rows_out": raw.get("rows_out"),
            "row_counts": raw.get("row_counts") or {},
            "memory": raw.get("memory") or {},
            "operations": raw.get("operations") or {},
        }
    if not stages:
        return _missing_section()
    return {
        "available": True,
        "status": "ok",
        "source": "reports/pipeline_profile.json",
        "generated_at": profile.get("generated_at"),
        "takeaway": TIME_TAKEAWAY,
        "stage_order": [k for k in order if k in stages],
        "stages": stages,
        "total_wall_time_seconds": profile.get("total_wall_time_seconds"),
        "instrumented_stages_wall_time_seconds": profile.get("instrumented_stages_wall_time_seconds"),
        "environment": profile.get("environment") or {},
        "measurement": profile.get("measurement") or {},
        "disclaimer": profile.get("disclaimer"),
    }


def _scale_section(cfg: dict[str, Any] | None) -> dict[str, Any]:
    doc = _load_json(resolve_scale_benchmark_path(cfg))
    if not _artifact_ok(doc):
        return _missing_section()
    raw_rows = doc.get("results")
    if not isinstance(raw_rows, list) or not raw_rows:
        return _missing_section()
    rows: list[dict[str, Any]] = []
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        rows.append({
            "rows": row.get("rows"),
            "output_rows": row.get("output_rows"),
            "repeats": row.get("repeats"),
            "timings_seconds": row.get("timings_seconds") or {},
            "rows_per_second": row.get("rows_per_second") or {},
            "verified_equal": row.get("verified_equal"),
        })
    if not rows:
        return _missing_section()
    return {
        "available": True,
        "status": "ok",
        "source": "reports/scale_benchmark.json",
        "generated_at": doc.get("generated_at"),
        "takeaway": SCALE_TAKEAWAY,
        "chart_scale": "log",
        "synthetic": doc.get("synthetic"),
        "warning": doc.get("warning"),
        "feature": doc.get("feature") or {},
        "methods": doc.get("methods") or {},
        "sizes": doc.get("sizes") or [r.get("rows") for r in rows],
        "results": rows,
        "disclaimer": ML_DISCLAIMER,
    }


def _explainability_section(cfg: dict[str, Any] | None) -> dict[str, Any]:
    doc = _load_json(resolve_explainability_path(cfg))
    if not _artifact_ok(doc):
        return _missing_section()
    out = dict(doc)
    out["available"] = True
    out["status"] = "ok"
    out.setdefault("takeaway", EXPLAINABILITY_TAKEAWAY)
    return out


def _resolve_db_path(cfg: dict[str, Any] | None, db_path: str | Path | None) -> Path:
    if db_path is not None:
        return Path(db_path)
    env = os.getenv("MYSTOCKBOT_DB")
    if env:
        return Path(env)
    raw = ((cfg or {}).get("storage") or {}).get("sqlite_path", "data/mystockbot.db")
    p = Path(str(raw))
    return p if p.is_absolute() else ROOT / p


def _paper_result(paper: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(paper, dict) or paper.get("status") != "ok":
        detail = None
        paper_status = None
        if isinstance(paper, dict):
            paper_status = paper.get("status")
            detail = paper.get("summary_line") or paper.get("message")
        return {
            "available": False,
            "status": NOT_GENERATED,
            "message": NOT_GENERATED,
            "detail": detail,
            "paper_status": paper_status,
            "as_of_date": paper.get("as_of_date") if isinstance(paper, dict) else None,
        }

    def track(key: str) -> dict[str, Any]:
        tracks = paper.get("tracks") if isinstance(paper.get("tracks"), dict) else {}
        raw = tracks.get(key) if isinstance(tracks.get(key), dict) else {}
        return {
            "key": raw.get("key", key),
            "label": raw.get("label"),
            "symbol": raw.get("symbol"),
            "exchange": raw.get("exchange"),
            "invested": raw.get("invested"),
            "current_value": raw.get("current_value"),
            "return_pct": raw.get("return_pct"),
            "max_drawdown_pct": raw.get("max_drawdown_pct"),
            "months_contributed": raw.get("months_contributed"),
        }

    index_track = track("index")
    picks_track = track("picks")
    config = paper.get("config") if isinstance(paper.get("config"), dict) else {}
    return {
        "available": True,
        "status": "ok",
        "as_of_date": paper.get("as_of_date"),
        "leader": paper.get("leader"),
        "index_ahead": paper.get("index_ahead"),
        "summary_line": paper.get("summary_line"),
        "monthly_contribution": paper.get("monthly_contribution"),
        "benchmark_symbol": config.get("index_symbol"),
        "benchmark": index_track,
        "picks": picks_track,
        "tracks": {"index": index_track, "picks": picks_track},
        "benchmark_return_pct": index_track.get("return_pct"),
        "picks_return_pct": picks_track.get("return_pct"),
    }


def _frozen_section(cfg: dict[str, Any] | None, db_path: str | Path | None) -> dict[str, Any]:
    meta = _load_json(resolve_frozen_metadata_path(cfg))
    if not isinstance(meta, dict) or not meta.get("frozen_on"):
        return _missing_section()

    paper: dict[str, Any] | None = None
    db = _resolve_db_path(cfg, db_path)
    if db.exists():
        try:
            # Reuse the existing paper-summary implementation read-only so this
            # endpoint never persists or changes existing paper records.
            from src.paper import run_paper_portfolio

            paper = run_paper_portfolio(cfg or {}, db, persist=False)
        except Exception:
            paper = None

    fwd = (
        paper.get("frozen_forward_test")
        if isinstance(paper, dict) and isinstance(paper.get("frozen_forward_test"), dict)
        else {}
    )
    frozen_on = fwd.get("frozen_on") or meta.get("frozen_on")
    days = fwd.get("days_of_live_oos")
    if not isinstance(days, int) or isinstance(days, bool):
        days = 0
    label = fwd.get("status_label") or format_frozen_status_label(str(frozen_on), days)
    paper_result = _paper_result(paper)
    return {
        "available": True,
        "status": "ok",
        "source": "reports/ml_frozen_models.json",
        "generated_at": meta.get("frozen_at"),
        "takeaway": FROZEN_TAKEAWAY,
        "frozen_on": frozen_on,
        "frozen_at": meta.get("frozen_at"),
        "days_of_live_oos": days,
        "status_label": label,
        "evaluation_status": fwd.get("status") or ("awaiting_forward_data" if days == 0 else "ok"),
        "evaluation_rule": fwd.get("evaluation_rule") or meta.get("evaluation_rule"),
        "horizon_days": meta.get("horizon_days") if meta.get("horizon_days") is not None else fwd.get("horizon_days"),
        "transaction_cost_pct": (
            meta.get("transaction_cost_pct")
            if meta.get("transaction_cost_pct") is not None
            else fwd.get("transaction_cost_pct")
        ),
        "models_frozen": meta.get("models_saved") if meta.get("models_saved") is not None else fwd.get("models_frozen"),
        "artifact_sha256": meta.get("artifact_sha256"),
        "summary": fwd.get("summary"),
        "evaluated_symbols": fwd.get("evaluated_symbols") or [],
        "awaiting_symbols": fwd.get("awaiting_symbols") or [],
        "paper": paper_result,
        "disclaimer": ML_DISCLAIMER,
    }


def _limits_section(
    daily: dict[str, Any],
    intraday: dict[str, Any],
    explainability: dict[str, Any],
) -> dict[str, Any]:
    daily_ok = daily.get("available") is True
    intraday_ok = intraday.get("available") is True
    explain_ok = explainability.get("available") is True
    if not any((daily_ok, intraday_ok, explain_ok)):
        return _missing_section()

    warning = (
        daily.get("survivorship_bias_warning")
        if daily_ok
        else None
    ) or None
    if daily_ok and not warning:
        warning = SURVIVORSHIP_BIAS_WARNING

    if intraday_ok:
        sample = intraday.get("sample") or {}
        sessions = sample.get("sessions")
        symbols = sample.get("symbols")
        if isinstance(symbols, int):
            sample_takeaway = (
                f"Small intraday sample: {symbols} symbols and {sessions} sessions "
                "per symbol — too short to conclude an intraday edge."
            )
        else:
            sample_takeaway = "Small intraday sample — too short to conclude an intraday edge."
        intraday_sample: dict[str, Any] = {
            "available": True,
            "status": "ok",
            "sessions": sessions,
            "symbols": symbols,
            "sessions_per_symbol": sample.get("sessions_per_symbol") or {},
            "symbol_names": sample.get("symbol_names") or [],
            "bars_fetched": sample.get("bars_fetched"),
            "takeaway": sample_takeaway,
        }
        provider = intraday.get("provider") if isinstance(intraday.get("provider"), dict) else {}
        yahoo_source: dict[str, Any] = {
            "available": True,
            "status": "ok",
            "name": provider.get("name") or "yahoo",
            "unofficial": True,
            "limit_note": provider.get("provider_limit_note"),
            "note": (
                "Yahoo is an unofficial data source; bars can be delayed, "
                "limited, incomplete or revised."
            ),
        }
    else:
        intraday_sample = _missing_section()
        yahoo_source = _missing_section()

    if explain_ok:
        explain_note: dict[str, Any] = {
            "available": True,
            "status": "ok",
            "symbol": explainability.get("symbol"),
            "chosen_model": explainability.get("chosen_model") or explainability.get("best_model"),
            "importance_is_not_causation": explainability.get("importance_is_not_causation"),
            "takeaway": explainability.get("takeaway") or EXPLAINABILITY_TAKEAWAY,
        }
    else:
        explain_note = _missing_section()

    return {
        "available": True,
        "status": "ok",
        "takeaway": LIMITS_TAKEAWAY,
        "survivorship_bias_warning": warning,
        "survivorship_warning": warning,
        "intraday_sessions": intraday_sample.get("sessions") if intraday_ok else None,
        "intraday_symbols": intraday_sample.get("symbols") if intraday_ok else None,
        "small_intraday_sample": intraday_sample,
        "yahoo_source": yahoo_source,
        "explainability": explain_note,
    }


def build_learning_summary(
    cfg: dict[str, Any] | None = None,
    *,
    db_path: str | Path | None = None,
) -> dict[str, Any]:
    """Return the additive learning dashboard payload from stored artifacts."""
    daily = _daily_section(cfg)
    leakage = _leakage_section(cfg)
    intraday = _intraday_section(cfg)
    profile = _profile_section(cfg)
    scale = _scale_section(cfg)
    frozen = _frozen_section(cfg, db_path)
    explainability = _explainability_section(cfg)
    limits = _limits_section(daily, intraday, explainability)

    sections = {
        "daily_ml": daily,
        "leakage_demo": leakage,
        "intraday": intraday,
        "where_time_goes": profile,
        "scale_benchmark": scale,
        "frozen_forward_test": frozen,
        "limits": limits,
    }
    available = any(section.get("available") is True for section in sections.values())
    return {
        "available": available,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "disclaimer": ML_DISCLAIMER,
        "data_policy": LEARNING_DATA_POLICY,
        "what_would_change_my_mind": list(WHAT_WOULD_CHANGE_MY_MIND),
        "daily_ml": daily,
        "leakage_demo": leakage,
        "intraday": intraday,
        "pipeline_profile": profile,
        "where_time_goes": profile,
        "scale_benchmark": scale,
        "frozen_forward_test": frozen,
        "limits": limits,
        "explainability": explainability,
        "sections": sections,
    }


__all__ = [
    "LEARNING_DATA_POLICY",
    "NOT_GENERATED",
    "WHAT_WOULD_CHANGE_MY_MIND",
    "build_learning_summary",
]
