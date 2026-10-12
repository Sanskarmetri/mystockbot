"""Fetch-and-store orchestration. Keeps retrieval separate from strategy logic.

Strategy engine must NOT call providers directly; it reads validated rows
from SQLite. This module never fabricates bars and never fills gaps.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src import storage
from src.marketdata.base import MarketDataProvider, ProviderResult


def fetch_and_store(
    symbol: str,
    exchange: str = "NSE",
    frequency: str = "1d",
    provider: MarketDataProvider | None = None,
    db_path: str | Path = "data/mystockbot.db",
    lookback_days: int = 90,
) -> dict[str, Any]:
    """Fetch history via provider, persist valid bars, return summary.

    Summary keys: symbol, exchange, source, retrieved_at, fetched, saved,
    warnings, errors, latest (dict|None). Errors never raise — they are
    reported so the dashboard can show them.
    """
    from src.marketdata.stooq import StooqProvider

    sym = symbol.strip().upper()
    prov: MarketDataProvider = provider or StooqProvider()
    summary: dict[str, Any] = {
        "symbol": sym,
        "exchange": exchange,
        "source": getattr(prov, "name", "unknown"),
        "retrieved_at": datetime.now(timezone.utc).isoformat(),
        "fetched": 0,
        "saved": 0,
        "warnings": [],
        "errors": [],
        "latest": None,
    }
    if not sym:
        summary["errors"].append("symbol required")
        return summary
    try:
        result: ProviderResult = prov.get_history(sym, exchange, frequency, lookback_days)
    except Exception as e:
        summary["errors"].append(f"provider failure: {e}")
        return summary

    summary["source"] = result.source or summary["source"]
    summary["warnings"].extend(result.warnings)
    summary["errors"].extend(result.errors)
    summary["fetched"] = len(result.bars)

    # Duplicate timestamps inside one payload (defensive; provider already skips).
    seen: set[str] = set()
    unique_bars = []
    for b in result.bars:
        key = b.timestamp.isoformat()
        if key in seen:
            summary["warnings"].append(f"duplicate timestamp {key}; skipped")
            continue
        seen.add(key)
        unique_bars.append(b)

    if unique_bars:
        try:
            saved = storage.save_bars(unique_bars, db_path)
            summary["saved"] = saved
        except Exception as e:
            summary["errors"].append(f"storage failure: {e}")
            return summary
        try:
            # Bars carry their own source; look up latest with the stored
            # source (normally identical to result.source).
            bar_source = getattr(unique_bars[0], "source", summary["source"])
            latest = storage.get_latest_bar(sym, exchange, bar_source, frequency, db_path)
            summary["latest"] = latest
        except Exception as e:
            summary["warnings"].append(f"latest-bar lookup failed: {e}")

    try:
        storage.log_event(
            "INFO" if not summary["errors"] else "WARNING",
            f"fetch {sym} {exchange} {frequency}: "
            f"fetched={summary['fetched']} saved={summary['saved']} "
            f"errors={len(summary['errors'])}",
            db_path,
        )
    except Exception:
        pass
    return summary
