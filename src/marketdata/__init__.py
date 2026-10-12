"""Market-data package: provider interface + providers + service."""
from typing import Any

from src.marketdata.base import MarketDataProvider, ProviderResult
from src.marketdata.stooq import StooqProvider
from src.marketdata.yahoo import YahooProvider
from src.marketdata.service import fetch_and_store


def get_provider(name: str, data_cfg: dict[str, Any] | None = None) -> MarketDataProvider:
    """Build the configured provider. Unknown names raise (never default silently)."""
    cfg = data_cfg or {}
    timeout = int(cfg.get("timeout_seconds", 15))
    if name == StooqProvider.name:
        return StooqProvider(
            base_url=cfg.get("stooq_base_url", "https://stooq.com/q/d/l/"),
            timeout_seconds=timeout,
        )
    if name == YahooProvider.name:
        return YahooProvider(timeout_seconds=timeout)
    raise ValueError(
        f"unknown market-data provider {name!r}; choose "
        f"'{StooqProvider.name}' or '{YahooProvider.name}'"
    )


__all__ = [
    "MarketDataProvider",
    "ProviderResult",
    "StooqProvider",
    "YahooProvider",
    "fetch_and_store",
    "get_provider",
]
