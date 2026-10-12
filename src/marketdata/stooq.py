"""Stooq free daily CSV provider (research-only, read-only).

Endpoint: https://stooq.com/q/d/l/?s=<sym>.in&i=d
No API key. Returns Date,Open,High,Low,Close,Volume.

LIMITATIONS (must stay in sync with README):
- Unofficial, delayed end-of-day data — NOT exchange-authoritative real time.
- Daily frequency only in Phase 2; timestamps are trading dates (midnight UTC).
- Symbol mapping is best-effort: NSE SYMBOL -> sym.in (lowercase).
  BSE uses the same mapping with a warning; verify symbols manually.
- Gaps, corporate-action adjustments, and coverage quirks are possible.
- Rate limits apply; hammering the endpoint will be throttled.
- Personal research use; verify Stooq terms before any redistribution.
- OBSERVED 2026-10-13: stooq.com answers plain-HTTP clients with a
  JavaScript bot-check HTML page (HTTP 200, text/html) instead of CSV.
  The provider reports this as an explicit blocked error; HTML is never
  parsed as prices. See README "Provider status".
"""
from __future__ import annotations

import csv
import io
from datetime import datetime, timezone

import requests

from src.validation import PriceBar
from src.marketdata.base import ProviderResult
from src.marketdata import http as http_err
from src.marketdata.errors import (
    BlockedError,
    EmptyResponseError,
    NetworkError,
    ProviderError,
    RateLimitError,
    SymbolNotFoundError,
)

SOURCE_NAME = "stooq"
BASE_URL = "https://stooq.com/q/d/l/"
SUPPORTED_FREQUENCIES = ("1d",)


def to_stooq_symbol(symbol: str, exchange: str = "NSE") -> tuple[str, list[str]]:
    """Map app symbol -> Stooq ticker. Returns (ticker, warnings)."""
    clean = symbol.strip().lower()
    warnings: list[str] = []
    if exchange == "BSE":
        warnings.append(
            f"BSE symbol {symbol}: Stooq '.in' series tracks India-listed "
            "securities best-effort; verify against NSE/BSE before use."
        )
    return f"{clean}.in", warnings


def _parse_date(date_str: str) -> datetime:
    # Stooq daily CSV gives YYYY-MM-DD. Store as midnight UTC; documented limitation.
    dt = datetime.strptime(date_str.strip(), "%Y-%m-%d")
    return dt.replace(tzinfo=timezone.utc)


class StooqProvider:
    name = SOURCE_NAME

    def __init__(self, base_url: str = BASE_URL, timeout_seconds: int = 15):
        self.base_url = base_url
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
                f"unsupported frequency {frequency!r}; Phase 2 supports {SUPPORTED_FREQUENCIES}"
            )
            return result

        ticker, map_warnings = to_stooq_symbol(sym, exchange)
        result.warnings.extend(map_warnings)

        try:
            resp = requests.get(
                self.base_url,
                params={"s": ticker, "i": "d"},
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
        if "Exceeded the daily hits limit" in text:
            result.errors.append(
                http_err.rate_limit_error(self.name, sym, "daily hits limit"))
            return result
        return self.parse_csv(text, sym, exchange, frequency, result)

    def parse_csv(
        self,
        text: str,
        symbol: str,
        exchange: str,
        frequency: str,
        result: ProviderResult | None = None,
    ) -> ProviderResult:
        """Parse Stooq CSV text into validated PriceBars. Pure function (no network)."""
        res = result or ProviderResult(source=self.name)
        reader = csv.DictReader(io.StringIO(text))
        expected = {"Date", "Open", "High", "Low", "Close", "Volume"}
        if not reader.fieldnames or not expected.issubset(set(reader.fieldnames)):
            res.errors.append(
                f"unexpected CSV columns {reader.fieldnames}; "
                "treating as unknown symbol or provider change"
            )
            return res

        seen: set[str] = set()
        n_rows = 0
        for lineno, row in enumerate(reader, start=2):
            n_rows += 1
            try:
                date_s = (row.get("Date") or "").strip()
                o_s = (row.get("Open") or "").strip()
                h_s = (row.get("High") or "").strip()
                l_s = (row.get("Low") or "").strip()
                c_s = (row.get("Close") or "").strip()
                v_s = (row.get("Volume") or "").strip()
                if not all([date_s, o_s, h_s, l_s, c_s, v_s]):
                    res.warnings.append(f"row {lineno}: missing value(s); skipped")
                    continue
                if date_s in seen:
                    res.warnings.append(f"row {lineno}: duplicate timestamp {date_s}; skipped")
                    continue
                ts = _parse_date(date_s)
                bar = PriceBar(
                    symbol=symbol.strip().upper(),
                    exchange=exchange,  # type: ignore[arg-type]
                    timestamp=ts,
                    open=float(o_s),
                    high=float(h_s),
                    low=float(l_s),
                    close=float(c_s),
                    volume=int(float(v_s)),
                    source=self.name,
                    frequency=frequency,
                )
                seen.add(date_s)
                res.bars.append(bar)
            except ValueError as e:
                # Covers bad dates, non-numeric OHLCV, and Pydantic-style
                # range errors raised as ValueError (e.g. OHLC inconsistency).
                res.warnings.append(f"row {lineno}: malformed ({e}); skipped")
                continue
            except Exception as e:  # pydantic ValidationError subclasses ValueError,
                # but keep a defensive branch for unexpected shapes.
                res.warnings.append(f"row {lineno}: invalid ({e}); skipped")
                continue

        if n_rows == 0:
            res.errors.append(f"empty response for {symbol} (unknown symbol or no history)")
        elif not res.bars and not res.errors:
            res.errors.append(
                f"no valid rows for {symbol}; {len(res.warnings)} row(s) skipped"
            )
        res.bars.sort(key=lambda b: b.timestamp)
        return res


# Re-export error names for convenience.
__all__ = [
    "StooqProvider",
    "SOURCE_NAME",
    "BASE_URL",
    "ProviderError",
    "NetworkError",
    "RateLimitError",
    "SymbolNotFoundError",
    "EmptyResponseError",
    "BlockedError",
    "to_stooq_symbol",
]
