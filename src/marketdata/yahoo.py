"""Yahoo Finance chart-API provider (research-only, read-only).

Endpoint: https://query1.finance.yahoo.com/v8/finance/chart/<TICKER>?interval=1d&range=<R>
No API key. Returns JSON with epoch timestamps + OHLCV arrays.

LIMITATIONS (must stay in sync with README):
- Unofficial endpoint: no SLA, rate limits (HTTP 429) are common when
  polling; personal research use only, no redistribution. Verify Yahoo's
  terms before any other use.
- Delayed EOD data for most NSE/BSE equities — NOT exchange real time.
- Daily bars only in this integration; timestamps are exchange instants
  (Asia/Kolkata sessions) stored as UTC.
- Prices are RAW (unadjusted for splits/dividends); corporate actions can
  create artificial gaps. No adjustment logic in this phase.
- Symbol mapping: NSE SYMBOL -> SYMBOL.NS, BSE SYMBOL -> SYMBOL.BO.
- Coverage is best-effort; delisted/unknown symbols return chart errors.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

import requests

from src.validation import PriceBar
from src.marketdata import http as http_err
from src.marketdata.base import ProviderResult

SOURCE_NAME = "yahoo"
BASE_URL = "https://query1.finance.yahoo.com/v8/finance/chart/"
SUPPORTED_FREQUENCIES = ("1d",)


def to_yahoo_symbol(symbol: str, exchange: str = "NSE") -> tuple[str, list[str]]:
    """Map app symbol -> Yahoo ticker. Returns (ticker, warnings).

    Index tickers already carrying Yahoo's ``^`` prefix (e.g. ``^NSEI`` for
    Nifty 50) are passed through unchanged; NSE/BSE equities keep the
    ``.NS``/``.BO`` suffix mapping.
    """
    clean = symbol.strip().upper().replace(" ", "-")
    if clean.startswith("^"):
        return clean, []
    suffix = ".NS" if exchange == "NSE" else ".BO"
    return f"{clean}{suffix}", []


def range_for_lookback(lookback_days: int) -> str:
    """Map requested history length onto Yahoo's fixed range grid."""
    if lookback_days <= 5:
        return "5d"
    if lookback_days <= 30:
        return "1mo"
    if lookback_days <= 90:
        return "3mo"
    if lookback_days <= 180:
        return "6mo"
    if lookback_days <= 365:
        return "1y"
    if lookback_days <= 730:
        return "2y"
    return "5y"


class YahooProvider:
    name = SOURCE_NAME

    def __init__(self, base_url: str = BASE_URL, timeout_seconds: int = 15):
        self.base_url = base_url.rstrip("/") + "/"
        self.timeout = timeout_seconds

    def get_history(
        self,
        symbol: str,
        exchange: str = "NSE",
        frequency: str = "1d",
        lookback_days: int = 90,
    ) -> ProviderResult:
        result = ProviderResult(source=self.name)
        sym = symbol.strip().upper()
        if not sym:
            result.errors.append("symbol required")
            return result
        if exchange not in ("NSE", "BSE"):
            result.errors.append(f"unsupported exchange: {exchange}")
            return result
        if frequency not in SUPPORTED_FREQUENCIES:
            result.errors.append(
                f"unsupported frequency {frequency!r}; supports {SUPPORTED_FREQUENCIES}"
            )
            return result

        ticker, map_warnings = to_yahoo_symbol(sym, exchange)
        result.warnings.extend(map_warnings)
        try:
            resp = requests.get(
                self.base_url + ticker,
                params={"interval": "1d", "range": range_for_lookback(lookback_days)},
                timeout=self.timeout,
                headers={"User-Agent": "MyStockBot-research/0.2"},
            )
        except requests.RequestException as e:
            result.errors.append(http_err.network_error(self.name, sym, e))
            return result

        if resp.status_code == 429:
            result.errors.append(http_err.rate_limit_error(self.name, sym))
            return result
        if 500 <= resp.status_code < 600:
            result.errors.append(http_err.server_error(self.name, sym, resp.status_code))
            return result
        if resp.status_code != 200:
            result.errors.append(http_err.http_error(self.name, sym, resp.status_code))
            return result

        text = resp.text or ""
        if not text.strip():
            result.errors.append(http_err.empty_error(self.name, sym))
            return result
        if http_err.looks_like_blocked_page(text):
            result.errors.append(http_err.blocked_error(self.name, sym))
            return result
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as e:
            result.errors.append(
                f"malformed response from {self.name} for {sym} (not JSON: {e}). "
                f"No records created."
            )
            return result
        if not isinstance(payload, dict):
            result.errors.append(
                f"malformed response from {self.name} for {sym} "
                f"(unexpected JSON shape). No records created."
            )
            return result
        return self.parse_chart(payload, sym, exchange, frequency, result)

    def parse_chart(
        self,
        payload: dict[str, Any],
        symbol: str,
        exchange: str,
        frequency: str,
        result: ProviderResult | None = None,
    ) -> ProviderResult:
        """Parse Yahoo chart JSON into validated PriceBars. Pure (no network)."""
        res = result or ProviderResult(source=self.name)
        chart = payload.get("chart") or {}
        if chart.get("error") is not None:
            err = chart.get("error") or {}
            res.errors.append(
                f"provider error from {self.name} for {symbol}: "
                f"{err.get('code', '?')} {err.get('description', '')}".strip()
            )
            return res
        results = chart.get("result") or []
        entry = results[0] if results else None
        if not entry:
            res.errors.append(http_err.empty_error(self.name, symbol))
            return res
        stamps = entry.get("timestamp") or []
        quotes = ((entry.get("indicators") or {}).get("quote") or [{}])[0]
        opens = quotes.get("open") or []
        highs = quotes.get("high") or []
        lows = quotes.get("low") or []
        closes = quotes.get("close") or []
        volumes = quotes.get("volume") or []
        n = len(stamps)
        if n == 0:
            res.errors.append(http_err.empty_error(self.name, symbol))
            return res

        for i in range(n):
            try:
                ts_raw = stamps[i] if i < len(stamps) else None
                o = opens[i] if i < len(opens) else None
                h = highs[i] if i < len(highs) else None
                lo = lows[i] if i < len(lows) else None
                c = closes[i] if i < len(closes) else None
                v = volumes[i] if i < len(volumes) else None
                if ts_raw is None or o is None or h is None or lo is None or c is None or v is None:
                    res.warnings.append(f"bar {i}: missing value(s); skipped")
                    continue
                bar = PriceBar(
                    symbol=symbol.strip().upper(),
                    exchange=exchange,  # type: ignore[arg-type]
                    timestamp=datetime.fromtimestamp(float(ts_raw), tz=timezone.utc),
                    open=float(o), high=float(h), low=float(lo), close=float(c),
                    volume=int(float(v)),
                    source=self.name, frequency=frequency,
                )
                res.bars.append(bar)
            except (ValueError, TypeError, OverflowError, OSError) as e:
                res.warnings.append(f"bar {i}: malformed ({e}); skipped")
                continue
            except Exception as e:
                res.warnings.append(f"bar {i}: invalid ({e}); skipped")
                continue

        if not res.bars and not res.errors:
            res.errors.append(
                f"no valid rows for {symbol}; {len(res.warnings)} bar(s) skipped"
            )
        res.bars.sort(key=lambda b: b.timestamp)
        return res


__all__ = [
    "YahooProvider",
    "SOURCE_NAME",
    "BASE_URL",
    "to_yahoo_symbol",
    "range_for_lookback",
]
