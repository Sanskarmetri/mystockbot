"""Paper-trading simulation: virtual monthly SIP on Nifty proxy vs bot picks.

Analysis only; no broker, no order placement, no real money. Uses stored daily
bars only (never invents prices, never fills gaps). Picks at each monthly
contribution date are ranked from stored bars with session date <= that date
(signals available then); future bars are never read for a past decision.
"""
from __future__ import annotations

import calendar
from datetime import date, datetime, time, timezone
from pathlib import Path
from typing import Any

from src import storage
from src.analysis import indicators as ind
from src.analysis.report import analyze_bars
from src.config import get_watchlist
from src.marketdata.trading_calendar import IST, to_ist
from src.paper.costs import (
    DEFAULT_COST_CONFIG,
    ZERO_COST_CONFIG,
    buy_for_contribution,
    normalize_cost_config,
)
from src.strategy.baseline import evaluate
from src.strategy.models import StrategyConfig

DISCLAIMER = "Educational analysis with virtual money, not investment advice."
INDEX_AHEAD_MESSAGE = (
    "The index SIP is ahead. Consider keeping your real money in the index fund."
)
DEFAULT_INDEX_SYMBOL = "NIFTYBEES"  # NSE Nifty 50 ETF proxy (Yahoo NIFTYBEES.NS)

_ANALYSIS_DEFAULTS = {
    "sma_short": ind.DEFAULT_SMA_SHORT,
    "sma_long": ind.DEFAULT_SMA_LONG,
    "rsi_period": ind.DEFAULT_RSI_PERIOD,
    "macd_fast": ind.DEFAULT_MACD_FAST,
    "macd_slow": ind.DEFAULT_MACD_SLOW,
    "macd_signal": ind.DEFAULT_MACD_SIGNAL,
    "atr_period": ind.DEFAULT_ATR_PERIOD,
    "volume_window": ind.DEFAULT_VOLUME_WINDOW,
}


def get_paper_settings(cfg: dict[str, Any]) -> dict[str, Any]:
    """Read + validate config.yaml → paper: without mutating the config."""
    raw = cfg.get("paper") or {}
    if not isinstance(raw, dict):
        raise ValueError("paper configuration must be a mapping")
    try:
        contribution = float(raw.get("monthly_contribution", 1000.0))
    except (TypeError, ValueError) as e:
        raise ValueError("paper.monthly_contribution must be numeric") from e
    if contribution <= 0:
        raise ValueError("paper.monthly_contribution must be > 0")
    index_symbol = str(raw.get("index_symbol", DEFAULT_INDEX_SYMBOL)).strip().upper()
    if not index_symbol:
        raise ValueError("paper.index_symbol must be non-empty")
    index_exchange = str(raw.get("index_exchange", "NSE")).strip().upper()
    if index_exchange not in ("NSE", "BSE"):
        raise ValueError("paper.index_exchange must be NSE or BSE")
    try:
        top_n = int(raw.get("top_n", 1))
    except (TypeError, ValueError) as e:
        raise ValueError("paper.top_n must be an integer") from e
    if top_n < 1:
        raise ValueError("paper.top_n must be >= 1")
    start_raw = raw.get("start_date")
    start_date: date | None = None
    if start_raw not in (None, ""):
        try:
            start_date = date.fromisoformat(str(start_raw))
        except ValueError as e:
            raise ValueError("paper.start_date must be YYYY-MM-DD") from e
    costs = normalize_cost_config(raw.get("costs"), DEFAULT_COST_CONFIG)
    index_costs = normalize_cost_config(raw.get("index_costs"), ZERO_COST_CONFIG)
    return {
        "monthly_contribution": contribution,
        "index_symbol": index_symbol,
        "index_exchange": index_exchange,
        "top_n": top_n,
        "start_date": start_date,
        "costs": costs,
        "index_costs": index_costs,
    }


def _analysis_params(cfg: dict[str, Any]) -> dict[str, int]:
    a_cfg = cfg.get("analysis", {}) or {}
    out: dict[str, int] = {}
    for k, default in _ANALYSIS_DEFAULTS.items():
        try:
            v = int(a_cfg.get(k, default))
        except (TypeError, ValueError):
            v = default
        if v > 0:
            out[k] = v
    return out


def _session_date(ts: Any) -> date:
    if isinstance(ts, datetime):
        dt = ts
    else:
        raw = str(ts)
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return to_ist(dt).date()


def _prepare(rows: list[dict[str, Any]] | None) -> list[tuple[date, dict[str, Any]]]:
    out: list[tuple[date, dict[str, Any]]] = []
    for r in rows or []:
        if not r:
            continue
        try:
            out.append((_session_date(r["timestamp"]), r))
        except (KeyError, TypeError, ValueError):
            continue
    out.sort(key=lambda x: (x[0], str(x[1].get("timestamp", ""))))
    return out


def _asof_rows(prepared: list[tuple[date, dict[str, Any]]], day: date) -> list[dict[str, Any]]:
    return [r for d, r in prepared if d <= day]


def _price_asof(prepared: list[tuple[date, dict[str, Any]]], day: date) -> float | None:
    for d, r in reversed(prepared):
        if d <= day:
            try:
                px = float(r["close"])
            except (KeyError, TypeError, ValueError):
                continue
            return px if px > 0 else None
    return None


def trend_strength(analysis: Any) -> float:
    """Tie-break metric: SMA short/long spread %, or a close/SMA-short fallback."""
    close = analysis.latest_close
    short = analysis.sma_short
    long = analysis.sma_long
    if short is not None and long not in (None, 0):
        return (float(short) - float(long)) / float(long) * 100.0
    if close is not None and short not in (None, 0):
        return (float(close) - float(short)) / float(short) * 100.0
    return 0.0


def evaluate_candidate_asof(
    symbol: str, exchange: str, prepared: list[tuple[date, dict[str, Any]]],
    day: date, cfg: dict[str, Any], strategy_cfg: StrategyConfig,
    source: str, frequency: str, ttl_minutes: int,
) -> dict[str, Any] | None:
    """Evaluate one symbol with bars strictly session-dated <= ``day``."""
    rows = _asof_rows(prepared, day)
    if not rows:
        return None
    price = _price_asof(prepared, day)
    if price is None:
        return None
    ref = datetime.combine(day, time(16, 15), tzinfo=IST)  # after NSE close, as of day
    analysis = analyze_bars(
        rows, symbol=symbol, exchange=exchange, source=source, frequency=frequency,
        ttl_minutes=ttl_minutes, now=ref, **_analysis_params(cfg),
    )
    result = evaluate(analysis, strategy_cfg, now=ref)
    rules_passed = sum(1 for c in result.conditions_passed if c.mandatory)
    rules_total = rules_passed + sum(1 for c in result.conditions_failed if c.mandatory)
    return {
        "symbol": symbol, "exchange": exchange,
        "signal": result.signal,
        "rules_passed": rules_passed,
        "rules_total": rules_total,
        "rule_completion": result.rule_completion,
        "trend_strength": trend_strength(analysis),
        "price": price,
    }


def rank_candidates_asof(
    candidates: list[dict[str, str]],
    bars_by_key: dict[tuple[str, str], list[tuple[date, dict[str, Any]]]],
    day: date, cfg: dict[str, Any], strategy_cfg: StrategyConfig,
    source: str, frequency: str, ttl_minutes: int,
) -> list[dict[str, Any]]:
    """Rank candidates as of ``day``: rules passed, then trend strength, then symbol."""
    ranked: list[dict[str, Any]] = []
    for c in candidates:
        sym = str(c.get("symbol", "")).strip().upper()
        exch = str(c.get("exchange", "NSE")).strip().upper()
        if not sym:
            continue
        prepared = bars_by_key.get((sym, exch)) or []
        info = evaluate_candidate_asof(
            sym, exch, prepared, day, cfg, strategy_cfg,
            source, frequency, ttl_minutes,
        )
        if info is not None:
            ranked.append(info)
    ranked.sort(key=lambda x: (-x["rules_passed"], -x["trend_strength"], x["symbol"]))
    return ranked


def max_drawdown_pct(values: list[float]) -> float:
    """Largest peak-to-trough decline as a positive percentage (0 if none)."""
    peak: float | None = None
    worst = 0.0
    for v in values:
        if v is None:
            continue
        v = float(v)
        if peak is None or v > peak:
            peak = v
        if peak and peak > 0:
            dd = (peak - v) / peak * 100.0
            if dd > worst:
                worst = dd
    return worst


def return_pct(value: float, invested: float) -> float:
    if invested <= 0:
        return 0.0
    return (float(value) - float(invested)) / float(invested) * 100.0


def _month_list(start: date, end: date) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    y, m = start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        if m == 12:
            y, m = y + 1, 1
        else:
            m += 1
    return out


def _empty_track(key: str, label: str, benchmark: bool, symbol: str | None = None,
                 exchange: str | None = None) -> dict[str, Any]:
    return {
        "key": key, "label": label, "benchmark": benchmark,
        "symbol": symbol, "exchange": exchange,
        "invested": 0.0, "current_value": 0.0, "return_pct": 0.0,
        "max_drawdown_pct": 0.0, "months_contributed": 0,
        "fees_total": 0.0, "slippage_total": 0.0, "costs_total": 0.0,
        "holdings": [], "snapshots": [],
    }


def _holdings_from(
    units: dict[tuple[str, str], float],
    bars_by_key: dict[tuple[str, str], list[tuple[date, dict[str, Any]]]],
    final_date: date,
) -> list[dict[str, Any]]:
    out = []
    for (sym, exch), qty in sorted(units.items()):
        if qty <= 0:
            continue
        px = _price_asof(bars_by_key.get((sym, exch)) or [], final_date)
        if px is None:
            continue
        out.append({
            "symbol": sym, "exchange": exch, "units": qty,
            "last_close": px, "value": qty * px,
        })
    return out


def simulate_paper_portfolio(
    cfg: dict[str, Any],
    bars_by_key: dict[tuple[str, str], list[dict[str, Any]]],
    watchlist: list[dict[str, str]] | None = None,
    *,
    frozen_artifact: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Pure simulation from stored-style bar rows (no network, no DB writes).

    ``frozen_artifact`` (optional) adds an additive frozen ML forward-test that
    evaluates saved models only on rows strictly after ``frozen_on``.
    """
    settings = get_paper_settings(cfg)
    contribution = settings["monthly_contribution"]
    index_symbol, index_exchange = settings["index_symbol"], settings["index_exchange"]
    top_n = settings["top_n"]
    data_cfg = cfg.get("data", {}) or {}
    source = str(data_cfg.get("default_source", "yahoo"))
    frequency = str(data_cfg.get("default_frequency", "1d"))
    ttl_minutes = int(data_cfg.get("freshness_ttl_minutes", 1440))
    strategy_cfg = StrategyConfig.from_app_config(cfg)

    raw_watch = watchlist if watchlist is not None else get_watchlist(cfg)
    candidates: list[dict[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for w in raw_watch or []:
        sym = str((w or {}).get("symbol", "")).strip().upper()
        exch = str((w or {}).get("exchange", "NSE")).strip().upper()
        if not sym or (sym, exch) in seen:
            continue
        seen.add((sym, exch))
        candidates.append({"symbol": sym, "exchange": exch})

    index_key = (index_symbol, index_exchange)
    bars_by_key = dict(bars_by_key or {})
    prepared = {k: _prepare(v) for k, v in bars_by_key.items()}
    for c in candidates:
        prepared.setdefault((c["symbol"], c["exchange"]), [])
    prepared.setdefault(index_key, [])

    warnings: list[str] = []
    index_prepared = prepared.get(index_key, [])
    cand_prepared = {(c["symbol"], c["exchange"]): prepared[(c["symbol"], c["exchange"])]
                     for c in candidates}
    index_track = _empty_track("index", "Index SIP (Nifty 50 proxy)", True,
                               index_symbol, index_exchange)
    picks_track = _empty_track("picks", "Bot picks", False)
    status = "ok"

    if not index_prepared:
        warnings.append(
            f"index proxy {index_symbol} ({index_exchange}) has no stored daily bars — "
            f"fetch its history to populate the index SIP benchmark"
        )
        status = "insufficient_data"
    if not any(cand_prepared.values()):
        warnings.append("watchlist has no stored daily bars — bot picks cannot be simulated")
        status = "insufficient_data"

    all_dates = sorted({d for rows in prepared.values() for d, _ in rows})
    if status == "ok":
        if not all_dates:
            status = "insufficient_data"
            warnings.append("no stored bars available for paper simulation")
        else:
            index_dates = [d for d, _ in index_prepared]
            cand_dates = [d for rows in cand_prepared.values() for d, _ in rows]
            first_eligible = max(min(index_dates), min(cand_dates))
            start = first_eligible
            if settings["start_date"] and settings["start_date"] > start:
                start = settings["start_date"]
            latest_date = all_dates[-1]
            if start > latest_date:
                status = "insufficient_data"
                warnings.append("no stored bars on/after paper.start_date")

    trades: list[dict[str, Any]] = []
    snapshots_by_track: dict[str, list[dict[str, Any]]] = {"index": [], "picks": []}
    index_units = 0.0
    index_cash = 0.0
    pick_units: dict[tuple[str, str], float] = {}
    pick_cash = 0.0
    invested = 0.0
    index_fees = index_slip = 0.0
    pick_fees = pick_slip = 0.0
    index_peak = pick_peak = 0.0
    index_mdd = pick_mdd = 0.0
    final_snapshot_date: date | None = None

    if status == "ok":
        for (y, m) in _month_list(start, latest_date):
            month_dates = [d for d in all_dates if d.year == y and d.month == m and d >= start]
            if not month_dates:
                continue
            contribution_date = min(month_dates)
            snapshot_date = max(month_dates)
            month_key = f"{y:04d}-{m:02d}"
            invested += contribution

            # ---- Index SIP ----
            idx_price = _price_asof(index_prepared, contribution_date)
            if idx_price is None:
                index_cash += contribution
                warnings.append(
                    f"{month_key}: no index proxy price on/before {contribution_date.isoformat()}; "
                    f"contribution held in cash"
                )
            else:
                buy = buy_for_contribution(contribution, idx_price, settings["index_costs"])
                index_units += buy["units"]
                index_cash += buy["cash_left"]
                index_fees += buy["fees_total"]
                index_slip += buy["slippage_cost"]
                if buy["units"] > 0:
                    trades.append({
                        "track": "index", "month": month_key,
                        "trade_date": contribution_date.isoformat(),
                        "symbol": index_symbol, "exchange": index_exchange,
                        "side": "BUY", "quantity": buy["units"],
                        "price": buy["execution_price"],
                        "close_price": idx_price,
                        "gross_value": buy["gross_value"],
                        "fees": buy["fees"], "fees_total": buy["fees_total"],
                        "slippage_cost": buy["slippage_cost"],
                        "total_cost": buy["total_cost"],
                        "contribution": contribution,
                    })

            # ---- Bot picks ----
            ranked = rank_candidates_asof(
                candidates, cand_prepared, contribution_date, cfg, strategy_cfg,
                source, frequency, ttl_minutes,
            )
            selected = ranked[:top_n]
            if not selected:
                pick_cash += contribution
                warnings.append(
                    f"{month_key}: no ranked pick available on {contribution_date.isoformat()}; "
                    f"contribution held in cash"
                )
            else:
                allocation = contribution / len(selected)
                for pick in selected:
                    sym, exch = pick["symbol"], pick["exchange"]
                    key = (sym, exch)
                    buy = buy_for_contribution(allocation, pick["price"], settings["costs"])
                    pick_units[key] = pick_units.get(key, 0.0) + buy["units"]
                    pick_cash += buy["cash_left"]
                    pick_fees += buy["fees_total"]
                    pick_slip += buy["slippage_cost"]
                    if buy["units"] > 0:
                        trades.append({
                            "track": "picks", "month": month_key,
                            "trade_date": contribution_date.isoformat(),
                            "symbol": sym, "exchange": exch,
                            "side": "BUY", "quantity": buy["units"],
                            "price": buy["execution_price"],
                            "close_price": pick["price"],
                            "gross_value": buy["gross_value"],
                            "fees": buy["fees"], "fees_total": buy["fees_total"],
                            "slippage_cost": buy["slippage_cost"],
                            "total_cost": buy["total_cost"],
                            "contribution": allocation,
                            "rules_passed": pick["rules_passed"],
                            "rules_total": pick["rules_total"],
                            "signal": pick["signal"],
                            "trend_strength": pick["trend_strength"],
                        })

            # ---- Month-end mark-to-market snapshots ----
            idx_mark = _price_asof(index_prepared, snapshot_date)
            idx_value = index_cash + index_units * (idx_mark if idx_mark is not None else 0.0)
            index_peak = max(index_peak, idx_value)
            idx_dd = ((index_peak - idx_value) / index_peak * 100.0) if index_peak > 0 else 0.0
            index_mdd = max(index_mdd, idx_dd)
            snapshots_by_track["index"].append({
                "month": month_key, "date": snapshot_date.isoformat(),
                "contribution": contribution, "invested": invested,
                "cash": index_cash, "market_value": idx_value - index_cash,
                "value": idx_value, "return_pct": return_pct(idx_value, invested),
                "drawdown_pct": idx_dd,
            })

            pick_mv = 0.0
            for (sym, exch), qty in pick_units.items():
                px = _price_asof(prepared[(sym, exch)], snapshot_date)
                if px is not None:
                    pick_mv += qty * px
            pick_value = pick_cash + pick_mv
            pick_peak = max(pick_peak, pick_value)
            pick_dd = ((pick_peak - pick_value) / pick_peak * 100.0) if pick_peak > 0 else 0.0
            pick_mdd = max(pick_mdd, pick_dd)
            snapshots_by_track["picks"].append({
                "month": month_key, "date": snapshot_date.isoformat(),
                "contribution": contribution, "invested": invested,
                "cash": pick_cash, "market_value": pick_mv,
                "value": pick_value, "return_pct": return_pct(pick_value, invested),
                "drawdown_pct": pick_dd,
            })
            final_snapshot_date = snapshot_date

    if final_snapshot_date is not None:
        idx_snaps = snapshots_by_track["index"]
        pick_snaps = snapshots_by_track["picks"]
        index_track.update({
            "invested": idx_snaps[-1]["invested"],
            "current_value": idx_snaps[-1]["value"],
            "return_pct": idx_snaps[-1]["return_pct"],
            "max_drawdown_pct": index_mdd,
            "months_contributed": len(idx_snaps),
            "fees_total": index_fees, "slippage_total": index_slip,
            "costs_total": index_fees + index_slip,
            "holdings": _holdings_from(
                {index_key: index_units} if index_units > 0 else {}, prepared, final_snapshot_date
            ),
            "snapshots": idx_snaps,
        })
        picks_track.update({
            "invested": pick_snaps[-1]["invested"],
            "current_value": pick_snaps[-1]["value"],
            "return_pct": pick_snaps[-1]["return_pct"],
            "max_drawdown_pct": pick_mdd,
            "months_contributed": len(pick_snaps),
            "fees_total": pick_fees, "slippage_total": pick_slip,
            "costs_total": pick_fees + pick_slip,
            "holdings": _holdings_from(pick_units, prepared, final_snapshot_date),
            "snapshots": pick_snaps,
        })

    if status == "ok":
        idx_ret = index_track["return_pct"]
        pick_ret = picks_track["return_pct"]
        diff = pick_ret - idx_ret
        if abs(diff) < 1e-9:
            leader, index_ahead = "tie", False
            summary_line = f"Both tracks are tied at {idx_ret:.2f}% return (paper)."
            behind_message = ""
        elif diff > 0:
            leader, index_ahead = "picks", False
            summary_line = (
                f"Bot picks are ahead: {pick_ret:.2f}% vs index SIP {idx_ret:.2f}% "
                f"(difference {diff:.2f} pp)."
            )
            behind_message = ""
        else:
            leader, index_ahead = "index", True
            summary_line = (
                f"Index SIP is ahead: {idx_ret:.2f}% vs bot picks {pick_ret:.2f}% "
                f"(difference {-diff:.2f} pp)."
            )
            behind_message = INDEX_AHEAD_MESSAGE
    else:
        leader, index_ahead = "insufficient_data", False
        summary_line = "Not enough stored data to compare the two paper tracks."
        behind_message = ""

    from src.ml.frozen import evaluate_frozen_forward, frozen_forward_unavailable
    if frozen_artifact is not None:
        frozen_forward_test = evaluate_frozen_forward(
            frozen_artifact, bars_by_key, cfg=cfg
        )
    else:
        frozen_forward_test = frozen_forward_unavailable()

    return {
        "status": status,
        "disclaimer": DISCLAIMER,
        "as_of_date": final_snapshot_date.isoformat() if final_snapshot_date else None,
        "monthly_contribution": contribution,
        "tracks": {"index": index_track, "picks": picks_track},
        "benchmark": index_track,
        "leader": leader,
        "index_ahead": index_ahead,
        "summary_line": summary_line,
        "behind_message": behind_message,
        "trades": trades,
        "warnings": warnings,
        "frozen_forward_test": frozen_forward_test,
        "config": {
            "monthly_contribution": contribution,
            "index_symbol": index_symbol,
            "index_exchange": index_exchange,
            "top_n": top_n,
            "start_date": settings["start_date"].isoformat() if settings["start_date"] else None,
            "costs": settings["costs"],
            "index_costs": settings["index_costs"],
        },
    }


def _load_inputs(
    cfg: dict[str, Any],
    db_path: str | Path,
    *,
    extra_keys: list[tuple[str, str]] | None = None,
) -> tuple[list[dict[str, str]], dict[tuple[str, str], list[dict[str, Any]]]]:
    settings = get_paper_settings(cfg)
    data_cfg = cfg.get("data", {}) or {}
    source = data_cfg.get("default_source")
    frequency = str(data_cfg.get("default_frequency", "1d"))
    stored = storage.list_watch(db_path)
    watchlist = stored if stored else get_watchlist(cfg)
    keys: list[tuple[str, str]] = []
    seen: set[tuple[str, str]] = set()
    for w in watchlist or []:
        sym = str((w or {}).get("symbol", "")).strip().upper()
        exch = str((w or {}).get("exchange", "NSE")).strip().upper()
        if sym and (sym, exch) not in seen:
            seen.add((sym, exch))
            keys.append((sym, exch))
    idx_key = (settings["index_symbol"], settings["index_exchange"])
    if idx_key not in seen:
        seen.add(idx_key)
        keys.append(idx_key)
    for raw_sym, raw_exch in extra_keys or []:
        sym = str(raw_sym or "").strip().upper()
        exch = str(raw_exch or "NSE").strip().upper()
        if sym and exch in ("NSE", "BSE") and (sym, exch) not in seen:
            seen.add((sym, exch))
            keys.append((sym, exch))
    bars_by_key: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for sym, exch in keys:
        bars_by_key[(sym, exch)] = storage.get_bars(
            sym, exch, source, frequency, 5000, db_path=db_path
        )
    return watchlist or [], bars_by_key


def run_paper_portfolio(
    cfg: dict[str, Any], db_path: str | Path, *, persist: bool = True,
) -> dict[str, Any]:
    """Load stored bars, simulate both paper tracks, persist trades/snapshots.

    When a frozen ML artifact exists, its symbols and benchmark are loaded too
    so the additive forward-test can evaluate only stored rows after frozen_on.
    """
    from src.ml.frozen import load_frozen_artifact
    artifact = load_frozen_artifact(cfg)
    extra_keys: list[tuple[str, str]] = []
    if artifact:
        for sym, info in (artifact.get("symbols") or {}).items():
            exch = (info or {}).get("exchange") if isinstance(info, dict) else None
            extra_keys.append((str(sym), str(exch or "NSE")))
        extra_keys.append((
            str(artifact.get("benchmark_symbol") or "^NSEI"),
            str(artifact.get("benchmark_exchange") or "NSE"),
        ))
    watchlist, bars_by_key = _load_inputs(cfg, db_path, extra_keys=extra_keys)
    summary = simulate_paper_portfolio(
        cfg, bars_by_key, watchlist=watchlist, frozen_artifact=artifact
    )
    if persist:
        snapshots = [
            {**snap, "track": track_key}
            for track_key, track in summary["tracks"].items()
            for snap in track["snapshots"]
        ]
        storage.replace_paper_records(summary["trades"], snapshots, db_path)
    return summary
