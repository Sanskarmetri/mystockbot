"""Fetch 5-minute bars for the watchlist into partitioned Parquet (no SQLite).

Research-only: uses the existing read-only market-data provider interface.
Requests are spaced (default 3 s) with retries/backoff and per-symbol failure
isolation. Only completed, regular-session 5m bars returned by the provider
are accepted; Parquet writes are atomic and gitignored under ``data/``.
"""
from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from src.marketdata import get_provider
from src.marketdata.base import MarketDataProvider
from src.ml.intraday_config import (
    INTRADAY_FREQUENCY,
    get_intraday_settings,
    intraday_watchlist_symbols,
    resolve_intraday_parquet_dir,
)
from src.ml.intraday_store import write_intraday_bars
from src.ml.profiling import PipelineProfiler, stage_ctx

ROOT = Path(__file__).resolve().parent.parent.parent
LOGGER_NAME = "mystockbot.ml.intraday"
logger = logging.getLogger(LOGGER_NAME)


def display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve())).replace(os.sep, "/")
    except Exception:
        return path.name


def fetch_intraday_history(
    cfg: dict[str, Any],
    *,
    provider: MarketDataProvider | None = None,
    parquet_dir: str | Path | None = None,
    sleep: Callable[[float], None] = time.sleep,
    log: logging.Logger | None = None,
    profiler: PipelineProfiler | None = None,
) -> dict[str, Any]:
    """Fetch longest-verified 5m window for the first configured watchlist symbols.

    Spacing/backoff/max attempts come from ``ml.intraday.fetch`` (default 3 s,
    3 attempts, 2 s backoff). A failed symbol is reported and never aborts the
    rest of the watchlist. Valid bars are stored only through the Parquet
    partition store; the SQLite daily schema is never touched.
    """
    lg = log or logger
    settings = get_intraday_settings(cfg)
    fetch_cfg = settings["fetch"]
    lookback = int(settings["lookback_days"])
    spacing = float(fetch_cfg["spacing_seconds"])
    max_attempts = int(fetch_cfg["max_attempts"])
    backoff = float(fetch_cfg["backoff_seconds"])
    root = Path(parquet_dir) if parquet_dir is not None else resolve_intraday_parquet_dir(cfg)
    symbols = intraday_watchlist_symbols(cfg, settings)
    data_cfg = cfg.get("data", {}) or {}
    prov = provider or get_provider(str(data_cfg.get("provider", "yahoo")), data_cfg)
    prov_name = str(getattr(prov, "name", "") or data_cfg.get("default_source", ""))

    report: dict[str, Any] = {
        "status": "ok",
        "provider": prov_name,
        "frequency": INTRADAY_FREQUENCY,
        "lookback_days": lookback,
        "spacing_seconds": spacing,
        "max_attempts": max_attempts,
        "backoff_seconds": backoff,
        "parquet_dir": display_path(root),
        "provider_verified_limit_days": 60,
        "results": [],
        "failed_symbols": [],
        "warnings": [],
    }
    if not symbols:
        report["status"] = "skipped"
        report["warnings"].append("watchlist is empty — no intraday symbols fetched")
        return report

    with stage_ctx(
        profiler, "fetch",
        rows_in=len(symbols),
        operation="provider_fetch_5m_and_parquet_store",
        row_counts={"symbols_requested": len(symbols)},
    ) as fetch_stage:
        requests_made = 0
        partitions_written = 0
        for item in symbols:
            sym, exch = item["symbol"], item["exchange"]
            entry: dict[str, Any] = {
                "symbol": sym,
                "exchange": exch,
                "status": "failed",
                "attempts": 0,
                "fetched": 0,
                "saved": 0,
                "partition_rows_after_write": 0,
                "partitions": [],
                "first_timestamp": None,
                "last_timestamp": None,
                "errors": [],
                "warnings": [],
            }
            for attempt in range(1, max_attempts + 1):
                if requests_made:
                    delay = spacing if attempt == 1 else max(
                        spacing, backoff * (2 ** (attempt - 2))
                    )
                    if delay > 0:
                        sleep(delay)
                requests_made += 1
                entry["attempts"] = attempt
                warnings: list[str] = []
                errors: list[str] = []
                fetched = 0
                error_text = ""
                try:
                    result = prov.get_history(
                        sym, exch, INTRADAY_FREQUENCY, lookback_days=lookback
                    )
                    fetched = len(result.bars)
                    warnings = list(result.warnings)
                    errors = list(result.errors)
                    if not errors and fetched <= 0:
                        errors = ["provider returned no usable completed 5m bars"]
                except Exception as e:  # noqa: BLE001 — isolate per symbol/retry
                    errors = [f"provider failure: {e}"]
                    result = None

                saved = 0
                partition_rows = 0
                partitions: list[str] = []
                first_ts = None
                last_ts = None
                if not errors and result is not None:
                    try:
                        store_summary = write_intraday_bars(
                            result.bars, root, frequency=INTRADAY_FREQUENCY
                        )
                        saved = int(store_summary["rows_received"])
                        partition_rows = int(store_summary["rows_written"])
                        partitions = list(store_summary["partitions"])
                        partitions_written += len(partitions)
                        stamps = [b.timestamp for b in result.bars]
                        if stamps:
                            first_ts = min(stamps).isoformat()
                            last_ts = max(stamps).isoformat()
                    except Exception as e:  # noqa: BLE001
                        errors = [f"parquet storage failure: {e}"]

                entry["fetched"] = int(fetched)
                entry["saved"] = int(saved)
                entry["partition_rows_after_write"] = int(partition_rows)
                entry["partitions"] = partitions
                entry["first_timestamp"] = first_ts
                entry["last_timestamp"] = last_ts
                entry["warnings"] = warnings
                entry["errors"] = errors
                if not errors:
                    entry["status"] = "ok"
                    lg.info(
                        "Intraday fetch %s %s: ok attempt %d/%d fetched=%d saved=%d",
                        sym, exch, attempt, max_attempts, fetched, saved,
                    )
                    break
                if attempt < max_attempts:
                    nxt = max(spacing, backoff * (2 ** (attempt - 1)))
                    lg.warning(
                        "Intraday fetch %s %s: attempt %d/%d failed (%s); retrying in %.1fs",
                        sym, exch, attempt, max_attempts, "; ".join(errors), nxt,
                    )
                else:
                    lg.error(
                        "Intraday fetch %s %s: failed after %d attempts (%s)",
                        sym, exch, attempt, "; ".join(errors),
                    )
            report["results"].append(entry)

        failed = [r for r in report["results"] if r["status"] != "ok"]
        ok = [r for r in report["results"] if r["status"] == "ok"]
        report["failed_symbols"] = [r["symbol"] for r in failed]
        if failed and ok:
            report["status"] = "partial_failure"
        elif failed:
            report["status"] = "failed"
        total_fetched = sum(int(r["fetched"]) for r in report["results"])
        total_saved = sum(int(r["saved"]) for r in report["results"])
        fetch_stage.rows_out = total_fetched
        fetch_stage.row_counts.update({
            "symbols_ok": len(ok),
            "symbols_failed": len(failed),
            "rows_fetched": total_fetched,
            "rows_saved": total_saved,
            "attempts": sum(int(r["attempts"]) for r in report["results"]),
            "partitions_written": partitions_written,
        })
    report["rows_fetched"] = int(sum(int(r["fetched"]) for r in report["results"]))
    report["rows_saved"] = int(sum(int(r["saved"]) for r in report["results"]))
    return report


__all__ = ["fetch_intraday_history", "display_path"]
