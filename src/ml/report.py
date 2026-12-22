"""Read and present the generated ML comparison report (no sklearn imports).

The full JSON comparison report is generated offline by ``src.ml.pipeline``.
Per-symbol ML views are only shown when the best model strictly beat every
OOS baseline AND survived the family-wide multiple-testing correction;
otherwise callers get the exact fallback message
``"No reliable ML edge found"`` and no model metrics.  Raw and corrected gate
statistics and the survivorship-bias warning remain visible additively.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

from src.ml.constants import (
    ML_DISCLAIMER,
    NO_ML_EDGE_MESSAGE,
    SURVIVORSHIP_BIAS_WARNING,
)

ROOT = Path(__file__).resolve().parent.parent.parent
DEFAULT_REPORT_RELATIVE_PATH = "reports/ml_model_comparison.json"


def resolve_report_path(cfg: dict[str, Any] | None = None) -> Path:
    env = os.getenv("MYSTOCKBOT_ML_REPORT")
    raw = env
    if not raw:
        ml_cfg = (cfg or {}).get("ml") or {}
        raw = ml_cfg.get("report_path") if isinstance(ml_cfg, dict) else None
    raw = raw or DEFAULT_REPORT_RELATIVE_PATH
    p = Path(str(raw))
    return p if p.is_absolute() else ROOT / p


def load_ml_report(cfg: dict[str, Any] | None = None) -> dict[str, Any] | None:
    """Load the generated JSON report if present and readable; else None."""
    path = resolve_report_path(cfg)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _base_view(symbol: str) -> dict[str, Any]:
    return {
        "symbol": symbol,
        "available": False,
        "status": "unavailable",
        "show_ml_view": False,
        "message": NO_ML_EDGE_MESSAGE,
        "disclaimer": ML_DISCLAIMER,
        "survivorship_bias_warning": SURVIVORSHIP_BIAS_WARNING,
    }


def _find_symbol(symbols: dict[str, Any], symbol: str) -> tuple[str | None, dict[str, Any] | None]:
    if symbol in symbols and isinstance(symbols[symbol], dict):
        return symbol, symbols[symbol]
    for k, v in symbols.items():
        if str(k).upper() == symbol and isinstance(v, dict):
            return str(k), v
    return None, None


def build_symbol_ml_view(report: dict[str, Any] | None, symbol: str) -> dict[str, Any]:
    """Per-symbol ML view: full metrics only when best model passed all gates.

    ``show_ml_view`` in the report already reflects raw-baseline dominance AND
    multiple-testing correction; legacy hand-built fixtures without correction
    metadata retain their explicit ``show_ml_view`` flag.
    """
    sym = str(symbol or "").strip().upper()
    view = _base_view(sym)
    if not report or not isinstance(report.get("symbols"), dict):
        view["detail"] = (
            "ML comparison report not generated yet — run "
            "`python -m src.ml.pipeline --fetch --report`."
        )
        return view
    key, entry = _find_symbol(report["symbols"], sym)
    if entry is None:
        view["detail"] = "Symbol not covered by the stored ML comparison report."
        view["status"] = "not_covered"
        return view
    if entry.get("show_ml_view") is True:
        full = copy.deepcopy(entry)
        full["symbol"] = str(full.get("symbol") or key or sym)
        full["available"] = True
        full["show_ml_view"] = True
        full["disclaimer"] = full.get("disclaimer") or ML_DISCLAIMER
        full["message"] = (
            full.get("message")
            or "Best model beat all OOS baselines in this research run."
        )
        full["generated_at"] = report.get("generated_at")
        full["settings"] = report.get("settings", {})
        full["survivorship_bias_warning"] = (
            report.get("survivorship_bias_warning")
            or SURVIVORSHIP_BIAS_WARNING
        )
        full["frozen_forward_test"] = report.get("frozen_forward_test")
        return full
    # No proven edge: do not expose model metrics in the per-symbol view.
    view.update({
        "symbol": entry.get("symbol") or key or sym,
        "exchange": entry.get("exchange"),
        "available": entry.get("status") == "evaluated",
        "status": entry.get("status", "evaluated"),
        "show_ml_view": False,
        "message": NO_ML_EDGE_MESSAGE,
        "detail": entry.get("detail")
        or "Best model did not beat all OOS baselines; no ML view is shown.",
        "disclaimer": entry.get("disclaimer") or ML_DISCLAIMER,
        "survivorship_bias_warning": (
            report.get("survivorship_bias_warning")
            or SURVIVORSHIP_BIAS_WARNING
        ),
        "generated_at": report.get("generated_at"),
        "multiple_testing": entry.get("multiple_testing"),
        "raw_gate_pass": entry.get("raw_gate_pass"),
        "corrected_gate_pass": entry.get("corrected_gate_pass"),
        "frozen_forward_test": report.get("frozen_forward_test"),
    })
    return view


def build_ml_api_payload(
    report: dict[str, Any] | None,
    symbol: str | None = None,
) -> dict[str, Any]:
    """Sanitized API payload: single per-symbol view or all views + summary."""
    if symbol:
        return build_symbol_ml_view(report, symbol)
    if not report:
        return {
            "available": False,
            "generated_at": None,
            "disclaimer": ML_DISCLAIMER,
            "settings": {},
            "summary": {},
            "message": NO_ML_EDGE_MESSAGE,
            "detail": (
                "ML comparison report not generated yet — run "
                "`python -m src.ml.pipeline --fetch --report`."
            ),
            "survivorship_bias_warning": SURVIVORSHIP_BIAS_WARNING,
            "warnings": [SURVIVORSHIP_BIAS_WARNING],
            "multiple_testing": None,
            "frozen_forward_test": None,
            "fetch_failure_diagnostics": {},
            "symbols": {},
        }
    symbols = report.get("symbols") if isinstance(report.get("symbols"), dict) else {}
    views = {
        str(sym): build_symbol_ml_view(report, str(sym))
        for sym in symbols.keys()
    }
    summary = dict(report.get("summary") or {})
    summary["no_edge_message"] = NO_ML_EDGE_MESSAGE
    mt_raw = report.get("multiple_testing")
    mt_public = None
    if isinstance(mt_raw, dict):
        # Sanitizer invariant: never expose per-symbol model/return metrics at
        # the top level while symbols are failing the show-view gate.  The full
        # per-combination raw/corrected results stay in the offline JSON report;
        # the API retains aggregate counts and passing-symbol names only.
        mt_public = copy.deepcopy({
            k: v for k, v in mt_raw.items() if k != "results"
        })
    warning = report.get("survivorship_bias_warning") or SURVIVORSHIP_BIAS_WARNING
    return {
        "available": True,
        "generated_at": report.get("generated_at"),
        "disclaimer": report.get("disclaimer") or ML_DISCLAIMER,
        "survivorship_bias_warning": warning,
        "warnings": list(report.get("warnings") or [warning]),
        "settings": report.get("settings", {}),
        "summary": summary,
        "multiple_testing": mt_public,
        "frozen_forward_test": report.get("frozen_forward_test"),
        "fetch_failure_diagnostics": report.get("fetch_failure_diagnostics") or {},
        "symbols": views,
    }
