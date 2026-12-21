"""Scheduled daily EOD refresh for the default watchlist (research-only).

Run:  python -m src.refresh [--force] [--now ISO8601] [--db PATH] [--config PATH]

What it does
------------
- Skips weekends and NSE trading holidays (``NSE_HOLIDAYS`` calendar) with a
  clear log line and exit code 0 — a closed market is not an error. ``--force``
  overrides the skip.
- Fetches every symbol in the configured watchlist via the configured provider
  (default ``yahoo``) using ``data.lookback_days`` (180) and the existing
  ``fetch_and_store`` path, so the 2-most-recent-sessions upsert applies.
- Waits ``refresh.spacing_seconds`` (3 s) between provider requests and retries
  each symbol up to ``refresh.max_attempts`` (3) total attempts with
  exponential backoff ``max(spacing, backoff * 2**(retry-1))``. A symbol that
  still fails is reported and logged, and never aborts the remaining symbols.
- After the run, checks each symbol's latest stored bar against the last
  completed NSE session (staleness) and against its own 15:30 IST close time
  (provisional) and logs a WARNING for each.

No broker, no orders, no live-trading code, no backtesting. Schedule it for
weekdays 16:15 IST (after the 15:30 IST NSE close) via cron or launchd — see
README "Scheduled daily EOD refresh".
"""
from __future__ import annotations

import argparse
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from src import storage
from src.config import get_watchlist, load_config
from src.logging_utils import get_logger
from src.marketdata import fetch_and_store, get_provider
from src.marketdata.base import MarketDataProvider
from src.marketdata.trading_calendar import (
    NSE_CLOSE,
    bar_staleness,
    calendar_years,
    holiday_name,
    holidays_from_config,
    is_provisional_bar,
    is_trading_day,
    is_weekend,
    last_completed_session,
    to_ist,
)

ROOT = Path(__file__).resolve().parent.parent
LOGGER_NAME = "mystockbot.refresh"
logger = logging.getLogger(LOGGER_NAME)

DEFAULT_SPACING_SECONDS = 3.0
DEFAULT_MAX_ATTEMPTS = 3
DEFAULT_BACKOFF_SECONDS = 2.0


def _resolve_db(cfg: dict[str, Any], db_path: str | Path | None) -> Path:
    if db_path is not None:
        return Path(db_path)
    env = os.getenv("MYSTOCKBOT_DB")
    if env:
        return Path(env)
    p = Path(cfg.get("storage", {}).get("sqlite_path", "data/mystockbot.db"))
    return p if p.is_absolute() else ROOT / p


def _num(value: Any, default: float, *, minimum: float = 0.0) -> float:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return default
    return out if out >= minimum else default


def run_refresh(
    cfg: dict[str, Any],
    db_path: str | Path | None = None,
    *,
    now: datetime | None = None,
    provider: MarketDataProvider | None = None,
    force: bool = False,
    sleep: Callable[[float], None] = time.sleep,
    log: logging.Logger | None = None,
    watchlist: list[dict[str, str]] | None = None,
) -> dict[str, Any]:
    """Refresh stored EOD bars for the configured watchlist; never raises per symbol.

    Returns a JSON-serialisable report:
      status: "ok" | "skipped" | "partial_failure" | "failed"
      skip_reason: None | "weekend" | "nse_holiday" | "empty_watchlist"
      results: per-symbol attempts/fetched/saved/errors/status
      failed_symbols / stale_symbols / provisional_symbols / missing_symbols
      last_completed_session, warnings
    """
    lg = log or logger
    ref = now or datetime.now(timezone.utc)
    now_ist = to_ist(ref)
    today = now_ist.date()
    holidays = holidays_from_config(cfg)  # validates extra_holidays up front
    data_cfg = cfg.get("data", {}) or {}
    refresh_cfg = cfg.get("refresh", {}) or {}
    spacing = _num(refresh_cfg.get("spacing_seconds"), DEFAULT_SPACING_SECONDS)
    backoff = _num(refresh_cfg.get("backoff_seconds"), DEFAULT_BACKOFF_SECONDS)
    max_attempts = max(1, int(_num(refresh_cfg.get("max_attempts"), DEFAULT_MAX_ATTEMPTS, minimum=1)))
    symbols = list(watchlist) if watchlist is not None else get_watchlist(cfg)
    frequency = str(data_cfg.get("default_frequency", "1d"))
    lookback = int(_num(data_cfg.get("lookback_days"), 180, minimum=1))
    db = _resolve_db(cfg, db_path)

    report: dict[str, Any] = {
        "status": "ok",
        "date": today.isoformat(),
        "started_at": now_ist.isoformat(),
        "ran": False,
        "skip_reason": None,
        "skip_detail": None,
        "provider": None,
        "results": [],
        "failed_symbols": [],
        "stale_symbols": [],
        "provisional_symbols": [],
        "missing_symbols": [],
        "last_completed_session": last_completed_session(ref, holidays).isoformat(),
        "warnings": [],
    }

    # ---- 1. Weekend / NSE holiday skip (a closed market is not an error) ----
    if not force:
        if is_weekend(today):
            return _skip(report, lg, "weekend", today.strftime("%A"),
                         f"EOD refresh SKIPPED: {today.isoformat()} is a {today.strftime('%A')} "
                         f"(weekend, NSE closed) — no fetch performed; not an error.")
        name = holiday_name(today, holidays)
        if name:
            return _skip(report, lg, "nse_holiday", name,
                         f"EOD refresh SKIPPED: {today.isoformat()} is an NSE trading holiday "
                         f"({name}) — no fetch performed; not an error.")
    elif is_weekend(today) or holiday_name(today, holidays):
        detail = holiday_name(today, holidays) or today.strftime("%A weekend")
        lg.info("EOD refresh FORCED on %s (%s) — running despite market closure.", today, detail)

    if today.year not in calendar_years(holidays):
        msg = (f"no NSE holiday calendar loaded for {today.year} — weekday holidays are not "
               f"detected; add the official list to refresh.extra_holidays in config.yaml "
               f"or update NSE_HOLIDAYS in src/marketdata/trading_calendar.py")
        report["warnings"].append(msg)
        lg.warning(msg)

    if now_ist.time() < NSE_CLOSE and is_trading_day(today, holidays):
        msg = (f"running at {now_ist.strftime('%H:%M')} IST, before the 15:30 IST NSE close — "
               f"today's bar is provisional (marked, and corrected by the post-close refresh)")
        report["warnings"].append(msg)
        lg.warning(msg)

    if not symbols:
        return _skip(report, lg, "empty_watchlist", None,
                     "EOD refresh SKIPPED: watchlist is empty — nothing to fetch.")

    prov = provider or get_provider(str(data_cfg.get("provider", "yahoo")), data_cfg)
    prov_name = str(getattr(prov, "name", "") or data_cfg.get("default_source", ""))
    report["provider"] = prov_name
    report["ran"] = True
    lg.info("EOD refresh START %s provider=%s symbols=%d lookback=%dd spacing=%.1fs max_attempts=%d",
            now_ist.isoformat(), prov_name, len(symbols), lookback, spacing, max_attempts)

    # ---- 2. Fetch each symbol with spacing + retries/backoff ----
    requests_made = 0
    for w in symbols:
        sym = str((w or {}).get("symbol", "")).strip().upper()
        exch = str((w or {}).get("exchange", "NSE"))
        if not sym:
            msg = f"skipping watchlist entry without a symbol: {w!r}"
            report["warnings"].append(msg)
            lg.warning(msg)
            continue
        entry: dict[str, Any] = {
            "symbol": sym, "exchange": exch, "status": "failed", "attempts": 0,
            "fetched": 0, "saved": 0, "errors": [], "warnings": [],
        }
        for attempt in range(1, max_attempts + 1):
            if requests_made:
                delay = spacing if attempt == 1 else max(spacing, backoff * (2 ** (attempt - 2)))
                if delay > 0:
                    sleep(delay)
            requests_made += 1
            entry["attempts"] = attempt
            try:
                summary = fetch_and_store(sym, exch, frequency, prov, db, lookback)
            except Exception as e:  # fetch_and_store guards most errors; never abort others
                summary = {"fetched": 0, "saved": 0,
                           "errors": [f"unexpected refresh error: {e}"], "warnings": []}
            errors = list(summary.get("errors") or [])
            fetched = int(summary.get("fetched") or 0)
            if not errors and fetched <= 0:
                errors = ["provider returned no usable bars"]
            entry["fetched"] = fetched
            entry["saved"] = int(summary.get("saved") or 0)
            entry["errors"] = errors
            entry["warnings"] = list(summary.get("warnings") or [])
            if not errors:
                entry["status"] = "ok"
                lg.info("refresh %s %s: ok on attempt %d/%d (fetched=%d, new_rows=%d, warnings=%d)",
                        sym, exch, attempt, max_attempts, fetched, entry["saved"],
                        len(entry["warnings"]))
                break
            if attempt < max_attempts:
                nxt = max(spacing, backoff * (2 ** (attempt - 1)))
                lg.warning("refresh %s %s: attempt %d/%d failed (%s); retrying in %.1fs",
                           sym, exch, attempt, max_attempts, "; ".join(errors), nxt)
            else:
                lg.error("refresh %s %s: failed after %d attempt(s) (%s) — continuing with "
                         "remaining symbols", sym, exch, attempt, "; ".join(errors))
        report["results"].append(entry)

    ok = [r for r in report["results"] if r["status"] == "ok"]
    failed = [r for r in report["results"] if r["status"] != "ok"]
    report["failed_symbols"] = [r["symbol"] for r in failed]
    if failed and ok:
        report["status"] = "partial_failure"
    elif failed:
        report["status"] = "failed"

    # ---- 3. Staleness + provisional check after the run ----
    last_completed = last_completed_session(ref, holidays)
    report["last_completed_session"] = last_completed.isoformat()
    for w in symbols:
        sym = str((w or {}).get("symbol", "")).strip().upper()
        exch = str((w or {}).get("exchange", "NSE"))
        if not sym:
            continue
        latest = storage.get_latest_bar(sym, exch, prov_name or None, frequency, db_path=db)
        if not latest:
            report["missing_symbols"].append(sym)
            msg = f"STALENESS: {sym} {exch} has no stored {frequency} bars after the refresh"
            report["warnings"].append(msg)
            lg.warning(msg)
            continue
        try:
            st = bar_staleness(latest["timestamp"], ref, holidays)
        except (TypeError, ValueError) as e:
            report["missing_symbols"].append(sym)
            msg = f"STALENESS: {sym} {exch} latest timestamp {latest.get('timestamp')!r} unreadable ({e})"
            report["warnings"].append(msg)
            lg.warning(msg)
            continue
        if st["stale_vs_trading_day"]:
            report["stale_symbols"].append(sym)
            msg = (f"STALENESS: {sym} {exch} latest bar session {st['latest_session']} is "
                   f"{st['trading_days_behind']} completed NSE trading day(s) behind last "
                   f"completed session {st['last_completed_session']}")
            report["warnings"].append(msg)
            lg.warning(msg)
        if is_provisional_bar(latest["timestamp"], latest.get("retrieved_at")):
            report["provisional_symbols"].append(sym)
            msg = (f"PROVISIONAL: {sym} {exch} latest bar {st['latest_session']} was fetched "
                   f"before the 15:30 IST close on its session date — marked provisional, "
                   f"not final")
            report["warnings"].append(msg)
            lg.warning(msg)

    lg.info("EOD refresh DONE: status=%s ok=%d failed=%d stale=%s provisional=%s",
            report["status"], len(ok), len(failed),
            report["stale_symbols"] or "none", report["provisional_symbols"] or "none")
    return report


def _skip(report: dict[str, Any], lg: logging.Logger, reason: str,
          detail: str | None, message: str) -> dict[str, Any]:
    report["status"] = "skipped"
    report["skip_reason"] = reason
    report["skip_detail"] = detail
    report["ran"] = False
    lg.info(message)
    return report


def main(
    argv: list[str] | None = None,
    *,
    provider: MarketDataProvider | None = None,
    sleep: Callable[[float], None] = time.sleep,
) -> int:
    """CLI entry point. Exit 0 = ok/skipped, 1 = failed/partial_failure."""
    parser = argparse.ArgumentParser(
        prog="python -m src.refresh",
        description="Fetch EOD daily bars for the configured watchlist (skips weekends and "
                    "NSE holidays; retries with backoff; logs staleness/provisional warnings).",
    )
    parser.add_argument("--config", default=None,
                        help="Path to config.yaml (default: project config.yaml)")
    parser.add_argument("--db", default=None,
                        help="SQLite DB path (default: storage.sqlite_path / MYSTOCKBOT_DB)")
    parser.add_argument("--now", default=None,
                        help="Override current time (ISO 8601; include +05:30 for IST). "
                             "For testing/backfill.")
    parser.add_argument("--force", action="store_true",
                        help="Run even on weekends/NSE holidays (explicit override, logged)")
    args = parser.parse_args(argv)

    try:
        cfg = load_config(args.config)
    except (FileNotFoundError, ValueError) as e:
        parser.error(str(e))
    logging_cfg = cfg.get("logging", {}) or {}
    log = get_logger(
        LOGGER_NAME,
        level=str(logging_cfg.get("level", "INFO")),
        log_file=str(ROOT / str(logging_cfg.get("file", "logs/mystockbot.log"))),
    )
    now: datetime | None = None
    if args.now:
        try:
            now = datetime.fromisoformat(args.now)
        except ValueError:
            parser.error(f"--now must be ISO 8601 (got {args.now!r})")
    report = run_refresh(cfg, db_path=args.db, now=now, provider=provider,
                         force=args.force, sleep=sleep, log=log)
    return 0 if report["status"] in ("ok", "skipped") else 1


if __name__ == "__main__":
    raise SystemExit(main())
