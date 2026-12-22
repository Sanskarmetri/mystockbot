"""False-positive hardening: multiple-testing control and window robustness.

Analysis-only helpers. No market data is fetched and no results are invented.
"""
from __future__ import annotations

import math
from typing import Any, Iterable, Sequence

import numpy as np

BASELINE_KEYS: tuple[str, ...] = ("rules_engine", "buy_and_hold", "nifty")

_METHOD_ALIASES = {
    "benjamini_hochberg": "benjamini_hochberg",
    "benjamini-hochberg": "benjamini_hochberg",
    "benjamini hochberg": "benjamini_hochberg",
    "bh": "benjamini_hochberg",
    "fdr_bh": "benjamini_hochberg",
    "bonferroni": "bonferroni",
    "bonf": "bonferroni",
}


def normalize_correction_method(method: str | None) -> str:
    """Return a canonical correction name or raise ValueError."""
    raw = "benjamini_hochberg" if method is None else str(method).strip().lower()
    if raw not in _METHOD_ALIASES:
        raise ValueError(
            f"unknown multiple-testing correction {method!r}; "
            "available: benjamini_hochberg, bonferroni"
        )
    return _METHOD_ALIASES[raw]


def binomial_upper_tail(k: int, n: int, p: float = 0.5) -> float:
    """One-sided exact binomial p-value P[X >= k] for X ~ Binomial(n, p).

    For ``p=0.5`` this is computed exactly with integer binomial coefficients.
    Other probabilities use a log-space tail sum for numerical safety.
    """
    if isinstance(n, bool) or isinstance(k, bool):
        raise ValueError("k and n must be integers")
    nn = int(n)
    kk = int(k)
    if nn < 0:
        raise ValueError("n must be >= 0")
    if kk < 0:
        raise ValueError("k must be >= 0")
    if not isinstance(p, (int, float)) or not math.isfinite(float(p)):
        raise ValueError("p must be finite")
    pp = float(p)
    if pp < 0.0 or pp > 1.0:
        raise ValueError("p must be in [0, 1]")
    if nn == 0:
        return 1.0
    if kk <= 0:
        return 1.0
    if kk > nn:
        return 0.0
    if pp == 0.0:
        return 0.0  # P[X >= k>=1] with X always 0
    if pp == 1.0:
        return 1.0
    if abs(pp - 0.5) < 1e-12:
        numerator = sum(math.comb(nn, j) for j in range(kk, nn + 1))
        return min(1.0, max(0.0, numerator / float(2 ** nn)))
    log_tail = -math.inf
    for j in range(kk, nn + 1):
        log_term = (
            math.lgamma(nn + 1)
            - math.lgamma(j + 1)
            - math.lgamma(nn - j + 1)
            + j * math.log(pp)
            + (nn - j) * math.log1p(-pp)
        )
        if log_tail == -math.inf:
            log_tail = log_term
        else:
            hi = max(log_tail, log_term)
            log_tail = hi + math.log(math.exp(log_tail - hi) + math.exp(log_term - hi))
    return min(1.0, max(0.0, math.exp(log_tail)))


def benjamini_hochberg(p_values: Sequence[float]) -> list[float]:
    """Benjamini-Hochberg FDR-adjusted p-values, returned in input order."""
    ps: list[float] = []
    for p in p_values:
        f = float(p)
        if not math.isfinite(f) or f < 0.0 or f > 1.0:
            raise ValueError("p-values must be finite and in [0, 1]")
        ps.append(f)
    m = len(ps)
    if m == 0:
        return []
    order = sorted(range(m), key=lambda i: (ps[i], i))
    adjusted = [0.0] * m
    running = 1.0
    for rank in range(m, 0, -1):
        idx = order[rank - 1]
        candidate = ps[idx] * m / rank
        running = min(running, candidate)
        adjusted[idx] = min(1.0, max(0.0, running))
    return adjusted


def bonferroni(p_values: Sequence[float]) -> list[float]:
    """Bonferroni adjusted p-values, returned in input order."""
    ps: list[float] = []
    for p in p_values:
        f = float(p)
        if not math.isfinite(f) or f < 0.0 or f > 1.0:
            raise ValueError("p-values must be finite and in [0, 1]")
        ps.append(f)
    m = len(ps)
    return [min(1.0, max(0.0, p * m)) for p in ps]


def adjust_p_values(
    p_values: Sequence[float],
    *,
    method: str = "benjamini_hochberg",
) -> list[float]:
    """Dispatch to the configured p-value correction."""
    canonical = normalize_correction_method(method)
    if canonical == "bonferroni":
        return bonferroni(p_values)
    return benjamini_hochberg(p_values)


def multiple_testing_control(
    p_values: Sequence[float],
    *,
    method: str = "benjamini_hochberg",
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Apply a family-wise/FDR correction and return adjusted results."""
    canonical = normalize_correction_method(method)
    try:
        a = float(alpha)
    except (TypeError, ValueError) as e:
        raise ValueError("alpha must be in (0, 1]") from e
    if not math.isfinite(a) or not (0.0 < a <= 1.0):
        raise ValueError("alpha must be in (0, 1]")
    adjusted = adjust_p_values(p_values, method=canonical)
    return {
        "method": canonical,
        "correction": canonical,
        "alpha": a,
        "n_tests": len(adjusted),
        "adjusted_p_values": adjusted,
        "reject": [bool(q <= a) for q in adjusted],
    }


def non_overlapping_accuracy(
    y_true: np.ndarray | Sequence[int],
    y_pred: np.ndarray | Sequence[int],
    schedule_positions: Iterable[int],
) -> dict[str, Any]:
    """Accuracy + raw one-sided binomial p-value on horizon-spaced OOS rows.

    Using only non-overlapping horizon-spaced rows prevents overlapping forward
    targets from inflating the effective sample size.
    """
    yt = np.asarray(y_true).astype(int)
    yp = np.asarray(y_pred).astype(int)
    if yt.size != yp.size:
        raise ValueError("y_true and y_pred length mismatch")
    positions = [int(p) for p in schedule_positions if 0 <= int(p) < yt.size]
    n = len(positions)
    if n == 0:
        return {
            "effective_sample_size": 0,
            "effective_correct": 0,
            "effective_accuracy": 0.0,
            "p_value_raw": 1.0,
        }
    correct = int(np.sum(yt[positions] == yp[positions]))
    return {
        "effective_sample_size": n,
        "effective_correct": correct,
        "effective_accuracy": round(correct / n, 6),
        "p_value_raw": float(binomial_upper_tail(correct, n, 0.5)),
    }


def _strictly_beats_all_baselines(
    metrics: dict[str, Any] | None,
    baselines: dict[str, dict[str, Any]] | None,
) -> bool:
    if not metrics or not isinstance(baselines, dict):
        return False
    try:
        ret = float(metrics.get("return_pct"))
    except (TypeError, ValueError):
        return False
    if not math.isfinite(ret):
        return False
    for key in BASELINE_KEYS:
        base = baselines.get(key)
        if not isinstance(base, dict) or "return_pct" not in base:
            return False
        try:
            base_ret = float(base["return_pct"])
        except (TypeError, ValueError):
            return False
        if not math.isfinite(base_ret) or not (ret > base_ret):
            return False
    return True


def apply_multiple_testing_gate(
    symbols: dict[str, dict[str, Any]],
    *,
    model_order: Sequence[str] | None = None,
    method: str = "benjamini_hochberg",
    alpha: float = 0.05,
) -> dict[str, Any]:
    """Correct all symbol x model p-values and enforce the show-view gate.

    Raw result = best model strictly beats all three OOS baselines after costs.
    Corrected result = raw result AND the best model's directional-accuracy
    p-value remains significant after the configured correction over every
    tested symbol x model combination. Entries are updated in place with
    side-by-side raw and corrected gate fields; the returned dict is the
    JSON-safe multiple-testing summary plus per-combination results.
    """
    canonical = normalize_correction_method(method)
    a = float(alpha)
    if not math.isfinite(a) or not (0.0 < a <= 1.0):
        raise ValueError("alpha must be in (0, 1]")
    order = list(model_order or [])
    combos: list[dict[str, Any]] = []
    best_by_symbol: dict[str, str | None] = {}
    for sym, entry in symbols.items():
        if not isinstance(entry, dict) or entry.get("status") != "evaluated":
            continue
        models = entry.get("models")
        if not isinstance(models, dict) or not models:
            best_by_symbol[sym] = None
            continue
        ordered_models = [n for n in order if n in models]
        ordered_models += [n for n in models if n not in ordered_models]
        best_name = entry.get("best_model")
        if best_name not in models:
            best_name = sorted(
                ordered_models,
                key=lambda n: (-float(models[n].get("return_pct", 0.0)),
                               ordered_models.index(n)),
            )[0]
        best_by_symbol[sym] = best_name
        for name in ordered_models:
            metrics = models[name]
            if "p_value_raw" not in metrics and all(
                k in metrics for k in ("effective_correct", "effective_sample_size")
            ):
                # Fallback for legacy/synthetic metrics without a saved raw p.
                p_raw = float(
                    binomial_upper_tail(
                        int(metrics["effective_correct"]),
                        int(metrics["effective_sample_size"]),
                        0.5,
                    )
                )
            else:
                raw = metrics.get("p_value_raw")
                p_raw = 1.0 if raw is None else float(raw)
            combos.append({
                "symbol": sym,
                "model": name,
                "is_best_model": bool(name == best_name),
                "return_pct": metrics.get("return_pct"),
                "oos_accuracy": metrics.get("oos_accuracy"),
                "effective_sample_size": metrics.get("effective_sample_size"),
                "effective_correct": metrics.get("effective_correct"),
                "p_value_raw": p_raw,
                "raw_beats_all_baselines": _strictly_beats_all_baselines(
                    metrics, entry.get("baselines")
                ),
            })
    adjusted = adjust_p_values([c["p_value_raw"] for c in combos], method=canonical)
    for combo, q in zip(combos, adjusted):
        sym = combo["symbol"]
        entry = symbols[sym]
        name = combo["model"]
        significant = bool(q <= a)
        combo["p_value_adjusted"] = float(q)
        combo["p_value_corrected"] = float(q)
        combo["significant_after_correction"] = significant
        best_name = best_by_symbol.get(sym)
        raw_beats = bool(combo["is_best_model"] and combo["raw_beats_all_baselines"])
        corrected = bool(raw_beats and significant)
        combo["raw_symbol_gate_pass"] = raw_beats
        combo["corrected_symbol_gate_pass"] = corrected
        combo["raw_result"] = "pass" if raw_beats else "fail"
        combo["corrected_result"] = "pass" if corrected else "fail"
        metrics = entry["models"][name]
        metrics["p_value_adjusted"] = float(q)
        metrics["p_value_corrected"] = float(q)
        metrics["significant_after_correction"] = significant

    raw_passing: list[str] = []
    corrected_passing: list[str] = []
    for sym, entry in symbols.items():
        if not isinstance(entry, dict) or entry.get("status") != "evaluated":
            continue
        best_name = best_by_symbol.get(sym)
        models = entry.get("models") if isinstance(entry.get("models"), dict) else {}
        best_metrics = models.get(best_name) if best_name else None
        raw_beats = _strictly_beats_all_baselines(best_metrics, entry.get("baselines"))
        if best_metrics is None:
            best_p_raw = 1.0
            best_p_adj = 1.0
            significant = False
        else:
            best_p_raw = float(best_metrics.get("p_value_raw", 1.0))
            best_p_adj = float(best_metrics.get("p_value_adjusted", 1.0))
            significant = bool(best_metrics.get("significant_after_correction", False))
        corrected = bool(raw_beats and significant)
        if raw_beats:
            raw_passing.append(sym)
        if corrected:
            corrected_passing.append(sym)
        entry["raw_gate_pass"] = raw_beats
        entry["corrected_gate_pass"] = corrected
        entry["raw_show_ml_view"] = raw_beats
        entry["show_ml_view"] = corrected
        entry["multiple_testing"] = {
            "method": canonical,
            "correction": canonical,
            "alpha": a,
            "family_size": len(combos),
            "raw_gate_pass": raw_beats,
            "corrected_gate_pass": corrected,
            "best_model": best_name,
            "best_model_p_value_raw": best_p_raw,
            "best_model_p_value_adjusted": best_p_adj,
            "significant_after_correction": significant,
            "raw": {
                "gate_pass": raw_beats,
                "best_model": best_name,
                "p_value_raw": best_p_raw,
            },
            "corrected": {
                "gate_pass": corrected,
                "best_model": best_name,
                "p_value_adjusted": best_p_adj,
                "significant_after_correction": significant,
            },
        }

    withheld = [s for s in raw_passing if s not in corrected_passing]
    return {
        "method": canonical,
        "correction": canonical,
        "alpha": a,
        "family": "symbol x model",
        "family_definition": "all evaluated symbol x model combinations",
        "test": (
            "one-sided exact binomial test of non-overlapping OOS directional "
            "accuracy > 0.5; overlapping horizon-spaced OOS rows excluded"
        ),
        "symbols_tested": sum(1 for v in best_by_symbol.values() if v is not None),
        "models_tested": sorted({c["model"] for c in combos}),
        "combinations_tested": len(combos),
        "symbol_model_combinations_tested": len(combos),
        "n_tests": len(combos),
        "raw_passing_symbols": raw_passing,
        "corrected_passing_symbols": corrected_passing,
        "raw_passing_count": len(raw_passing),
        "corrected_passing_count": len(corrected_passing),
        "withheld_after_correction": withheld,
        "results": combos,
    }


def summarize_walk_forward_windows(
    fold_results: Sequence[dict[str, Any]],
    best_model: str | None,
    *,
    effective_sample_size: int,
    horizon_days: int,
    baseline_keys: Sequence[str] = BASELINE_KEYS,
) -> dict[str, Any]:
    """Per-passing-symbol window count, share beating each baseline, effective n."""
    folds = list(fold_results or [])
    total = len(folds)
    baseline_summary: dict[str, dict[str, Any]] = {}
    baseline_share_pct: dict[str, float] = {}
    for key in baseline_keys:
        wins = 0
        counted = 0
        for fold in folds:
            model_rets = fold.get("models_return_pct") or {}
            baseline_rets = fold.get("baselines_return_pct") or {}
            if best_model not in model_rets or key not in baseline_rets:
                continue
            counted += 1
            if float(model_rets[best_model]) > float(baseline_rets[key]):
                wins += 1
        denom = counted or total
        share = (wins / denom) if denom else 0.0
        pct = round(share * 100.0, 4)
        baseline_summary[key] = {
            "windows_beaten": int(wins),
            "windows_total": int(denom),
            "share": round(share, 6),
            "share_pct": pct,
        }
        baseline_share_pct[key] = pct

    folds_out: list[dict[str, Any]] = []
    for fold in folds:
        model_rets = fold.get("models_return_pct") or {}
        baseline_rets = fold.get("baselines_return_pct") or {}
        best_ret = model_rets.get(best_model) if best_model else None
        beats = {
            key: bool(
                best_ret is not None
                and key in baseline_rets
                and float(best_ret) > float(baseline_rets[key])
            )
            for key in baseline_keys
        }
        folds_out.append({
            "fold": fold.get("fold"),
            "test_start_date": fold.get("test_start_date"),
            "test_end_date": fold.get("test_end_date"),
            "rebalance_periods": fold.get("rebalance_periods"),
            "best_model_return_pct": best_ret,
            "baseline_returns_pct": baseline_rets,
            "beats_baselines": beats,
        })
    return {
        "best_model": best_model,
        "walk_forward_windows": total,
        "windows_total": total,
        "baselines": baseline_summary,
        "baseline_win_share_pct": baseline_share_pct,
        "effective_sample_size": int(effective_sample_size),
        "overlap_adjusted_effective_sample_size": int(effective_sample_size),
        "horizon_days": int(horizon_days),
        "effective_sample_size_definition": (
            "non-overlapping horizon-spaced OOS periods; overlapping "
            f"{int(horizon_days)}-day targets are not counted as independent samples"
        ),
        "folds": folds_out,
    }


__all__ = [
    "BASELINE_KEYS",
    "adjust_p_values",
    "apply_multiple_testing_gate",
    "benjamini_hochberg",
    "binomial_upper_tail",
    "bonferroni",
    "multiple_testing_control",
    "non_overlapping_accuracy",
    "normalize_correction_method",
    "summarize_walk_forward_windows",
]
