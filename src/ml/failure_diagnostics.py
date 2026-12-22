"""Known fetch-failure diagnostics (analysis-only, no substitution).

The shipped universe still names ``TATAMOTORS``.  Yahoo returned HTTP 404 for
``TATAMOTORS.NS`` on 2026-12-22.  Candidate successor tickers were checked
against the configured Yahoo provider; their resolution is recorded here so the
report is honest, but none is substituted automatically.
"""
from __future__ import annotations

from typing import Any

_CHECKED_ON = "2026-12-22"
_PROVIDER = "yahoo"

TATAMOTORS_SUCCESSOR_CANDIDATES: list[dict[str, Any]] = [
    {
        "symbol": "TMPV",
        "exchange": "NSE",
        "yahoo_symbol": "TMPV.NS",
        "name": "Tata Motors Passenger Vehicles Limited",
        "resolved": True,
        "resolved_via": "Yahoo provider returned daily bars",
        "resolved_bars": 4,
        "last_resolved_session": "2026-12-18",
        "checked_on": _CHECKED_ON,
        "substituted": False,
    },
    {
        "symbol": "TMCV",
        "exchange": "NSE",
        "yahoo_symbol": "TMCV.NS",
        "name": "Tata Motors Limited",
        "resolved": True,
        "resolved_via": "Yahoo provider returned daily bars",
        "resolved_bars": 4,
        "last_resolved_session": "2026-12-18",
        "checked_on": _CHECKED_ON,
        "substituted": False,
    },
]


def failure_diagnostic(symbol: str, exchange: str = "NSE") -> dict[str, Any] | None:
    """Return verified diagnostic metadata for a known failed symbol, else None."""
    sym = str(symbol or "").strip().upper()
    exch = str(exchange or "NSE").strip().upper()
    if sym == "TATAMOTORS" and exch == "NSE":
        return {
            "symbol": sym,
            "exchange": exch,
            "provider": _PROVIDER,
            "failure": "yahoo HTTP 404 for TATAMOTORS (no stored bars created)",
            "likely_successor_tickers": [dict(c) for c in TATAMOTORS_SUCCESSOR_CANDIDATES],
            "substituted": False,
            "checked_on": _CHECKED_ON,
            "note": (
                "Likely successor tickers are listed only; TATAMOTORS is not "
                "substituted in ml.universe automatically. Confirm a ticker "
                "resolves to real data before fetching/using it."
            ),
        }
    return None


__all__ = ["TATAMOTORS_SUCCESSOR_CANDIDATES", "failure_diagnostic"]
