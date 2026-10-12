"""Shared HTTP-response classification for market-data providers.

Every branch produces an explicit error string; no ambiguous body may
reach a price parser. HTML/JS challenge pages are NEVER parsed as data.
"""
from __future__ import annotations

BLOCKED_MARKERS = (
    "<html",
    "<!doctype html",
    "requires javascript to verify your browser",
    "enable javascript and reload",
    "challenge-platform",
    "cf-chl-",
    "captcha",
    "access denied",
    "request blocked",
    "just a moment...",
)


def looks_like_blocked_page(text: str) -> bool:
    """True when a 200-body is an HTML/bot-check page rather than data."""
    lowered = (text or "").strip().lower()
    if not lowered:
        return False
    return any(m in lowered for m in BLOCKED_MARKERS)


def blocked_error(provider: str, symbol: str, hint: str = "") -> str:
    return (
        f"provider blocked by {provider} for {symbol}: server returned a "
        f"bot-check/HTML page instead of market data (HTTP 200){hint}. "
        f"No prices parsed; no records created."
    )


def empty_error(provider: str, symbol: str) -> str:
    return (
        f"empty response from {provider} for {symbol} "
        f"(unknown symbol or no history). No records created."
    )


def rate_limit_error(provider: str, symbol: str, detail: str = "HTTP 429") -> str:
    return f"rate limited by {provider} ({detail}) for {symbol}"


def server_error(provider: str, symbol: str, status: int) -> str:
    return (
        f"server error from {provider} (HTTP {status}) for {symbol}. "
        f"No records created."
    )


def http_error(provider: str, symbol: str, status: int) -> str:
    return f"{provider} HTTP {status} for {symbol}. No records created."


def network_error(provider: str, symbol: str, exc: Exception) -> str:
    return f"network error fetching {symbol} via {provider}: {exc}"
